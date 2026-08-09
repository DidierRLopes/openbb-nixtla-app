"""Multi-app backend for OpenBB Workspace.

Every subfolder containing an `app.json` is an app. The contract per folder:

    <app-name>/
    ├── app.json        # app definition: name, tabs, layout
    ├── widgets.json    # widget definitions for that app
    └── main.py         # APIRouter with the app's endpoints (auto-mounted)

This file discovers the folders, merges their app/widget definitions into
/apps.json and /widgets.json, and mounts each folder's router.
"""

import importlib.util
import json
import logging
import os
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("nixtla-backend")

ROOT_PATH = Path(__file__).parent.resolve()

# Load .env (e.g. NIXTLA_API_KEY) before app folders import their config
_env_file = ROOT_PATH / ".env"
if _env_file.is_file():
    for line in _env_file.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, _, value = line.partition("=")
            os.environ.setdefault(key.strip(), value.strip().strip("'\""))

app = FastAPI(
    title="Nixtla Apps Backend",
    description="Standalone multi-app backend for OpenBB Workspace",
    version="1.0.0",
)

origins = [
    "https://pro.openbb.co",
    "https://pro.openbb.dev",
    "http://localhost:1420",
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def app_folders() -> list[Path]:
    """Every direct subfolder holding an app.json is an app."""
    return sorted(
        p for p in ROOT_PATH.iterdir() if p.is_dir() and (p / "app.json").is_file()
    )


# Mount each app folder's router at startup (routes can't be added per-request).
for folder in app_folders():
    module_file = folder / "main.py"
    if not module_file.is_file():
        logger.warning("%s has no main.py, skipping router mount", folder.name)
        continue
    spec = importlib.util.spec_from_file_location(f"apps.{folder.name}", module_file)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    app.include_router(module.router, tags=[folder.name])
    logger.info("Mounted router for app '%s'", folder.name)


@app.get("/")
def read_root():
    """List the discovered apps."""
    return {
        "message": "Nixtla Apps Backend",
        "apps": [p.name for p in app_folders()],
    }


@app.get("/assets/{filename}")
def get_asset(filename: str):
    """Serve shared static assets (app thumbnails, logos)."""
    path = ROOT_PATH / "assets" / filename
    if "/" in filename or ".." in filename or not path.is_file():
        raise HTTPException(status_code=404, detail="Asset not found")
    return FileResponse(path)


@app.get("/apps.json")
def get_apps():
    """Merge every folder's app.json into one list (read fresh on each request)."""
    return JSONResponse(
        content=[
            json.load((p / "app.json").open()) for p in app_folders()
        ]
    )


@app.get("/widgets.json")
def get_widgets():
    """Merge every folder's widgets.json into one dict (read fresh on each request)."""
    merged: dict = {}
    for folder in app_folders():
        widgets_file = folder / "widgets.json"
        if not widgets_file.is_file():
            continue
        widgets = json.load(widgets_file.open())
        for widget_id in widgets.keys() & merged.keys():
            logger.warning(
                "Duplicate widget id '%s' in '%s' overrides an earlier definition",
                widget_id,
                folder.name,
            )
        merged.update(widgets)
    return JSONResponse(content=merged)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=5403)
