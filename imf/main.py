"""IMF app router.

Proxies the endpoints used by the widgets in this folder's widgets.json
to the local OpenBB Platform API.
"""

import base64
import os
from pathlib import Path

import httpx
from fastapi import APIRouter, Request, Response

PLATFORM_URL = os.environ.get("OPENBB_PLATFORM_URL", "https://127.0.0.1:6901")

_LOGO_FILE = Path(__file__).parent / "nixtla_logo.png"
NIXTLA_LOGO_URI = (
    "data:image/png;base64," + base64.b64encode(_LOGO_FILE.read_bytes()).decode()
    if _LOGO_FILE.is_file()
    else None
)

# Every endpoint referenced by widgets.json in this folder
# (widget `endpoint` and param `optionsEndpoint` values).
PROXY_PATHS = [
    "/api/v1/economy/direction_of_trade",
]

router = APIRouter()


async def _proxy(request: Request) -> Response:
    """Forward the request to the OpenBB Platform API and return the raw response."""
    async with httpx.AsyncClient(verify=False, timeout=120) as client:
        upstream = await client.get(
            f"{PLATFORM_URL}{request.url.path}",
            params=request.query_params.multi_items(),
        )
    return Response(
        content=upstream.content,
        status_code=upstream.status_code,
        media_type=upstream.headers.get("content-type"),
    )


for path in PROXY_PATHS:
    router.add_api_route(path, _proxy, methods=["GET"])


@router.get("/imf/direction_of_trade_forecast")
async def direction_of_trade_forecast(
    country: str = "united_states",
    counterpart: str = "world",
    direction: str = "balance",
    frequency: str = "month",
    start_date: str = "2010-01-01",
    horizon: int = 12,
    model: str = "timegpt-2.1",
    level: int = 80,
    finetune_steps: int = 0,
    finetune_depth: int = 1,
    finetune_loss: str = "default",
    multivariate: bool = False,
    theme: str = "dark",
):
    """Forecast IMF Direction of Trade data with Nixtla TimeGPT and return a Plotly figure."""
    import json

    import pandas as pd
    from fastapi import HTTPException
    from nixtla import NixtlaClient

    api_key = os.environ.get("NIXTLA_API_KEY")
    if not api_key:
        raise HTTPException(
            status_code=500,
            detail="NIXTLA_API_KEY is not set. Add it to the environment (or .env) and restart the backend.",
        )

    async with httpx.AsyncClient(verify=False, timeout=120) as client:
        upstream = await client.get(
            f"{PLATFORM_URL}/api/v1/economy/direction_of_trade",
            params={
                "provider": "imf",
                "country": country,
                "counterpart": counterpart,
                "direction": direction,
                "frequency": frequency,
                "start_date": start_date,
            },
        )
    if upstream.status_code != 200:
        raise HTTPException(status_code=upstream.status_code, detail=upstream.text)

    rows = upstream.json().get("results", [])
    df = pd.DataFrame(rows)
    if df.empty:
        raise HTTPException(
            status_code=404,
            detail=f"No data for {country} vs {counterpart} ({direction}).",
        )
    df["unique_id"] = df["country"] + " → " + df["counterpart"] + " (" + df["title"] + ")"
    df = df[["date", "unique_id", "value"]].dropna()
    df["date"] = pd.to_datetime(df["date"])
    df = df.sort_values(["unique_id", "date"])

    try:
        nixtla_client = NixtlaClient(api_key=api_key)
        fcst = nixtla_client.forecast(
            df,
            h=horizon,
            id_col="unique_id",
            time_col="date",
            target_col="value",
            model=model,
            level=[level],
            finetune_steps=finetune_steps,
            finetune_depth=finetune_depth,
            finetune_loss=finetune_loss,
            multivariate=multivariate,
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Nixtla forecast failed: {exc}")

    return json.loads(_forecast_figure(df, fcst, theme, per_series=multivariate).to_json())


def _forecast_figure(history, fcst, theme, per_series=False):
    """History + forecast + confidence band, one color per series."""
    import plotly.graph_objects as go

    text_color = "#333333" if theme == "light" else "#ffffff"
    history_colors = ["#0088CC", "#2EBD85", "#9B30D9", "#EFC617", "#F5335D"]
    forecast_color = "#FF8000"
    forecast_col = next(
        c for c in fcst.columns
        if c not in ("unique_id", "date") and "-lo-" not in c and "-hi-" not in c
    )
    lo_col = next((c for c in fcst.columns if "-lo-" in c), None)
    hi_col = next((c for c in fcst.columns if "-hi-" in c), None)

    fig = go.Figure()
    for i, uid in enumerate(history["unique_id"].unique()):
        color = history_colors[i % len(history_colors)]
        fc_color = _lighten(color) if per_series else forecast_color
        hist = history[history["unique_id"] == uid]
        pred = fcst[fcst["unique_id"] == uid]
        # bridge the gap so the forecast line connects to the last observation
        last = hist.iloc[[-1]]
        fig.add_trace(go.Scatter(
            x=hist["date"], y=hist["value"], name=str(uid), mode="lines",
            line=dict(color=color, width=2), legendgroup=str(uid),
        ))
        if hi_col and lo_col:
            fig.add_trace(go.Scatter(
                x=pd_concat_dates(last, pred), y=list(last["value"]) + list(pred[hi_col]), mode="lines",
                line=dict(width=0), showlegend=False, legendgroup=str(uid), hoverinfo="skip",
            ))
            fig.add_trace(go.Scatter(
                x=pd_concat_dates(last, pred), y=list(last["value"]) + list(pred[lo_col]), mode="lines",
                line=dict(width=0), fill="tonexty", fillcolor=_rgba(fc_color, 0.18),
                showlegend=False, legendgroup=str(uid), hoverinfo="skip",
            ))
        fig.add_trace(go.Scatter(
            x=pd_concat_dates(last, pred), y=list(last["value"]) + list(pred[forecast_col]),
            name=f"{uid} forecast", mode="lines", line=dict(color=fc_color, width=2.5),
            legendgroup=str(uid),
        ))

    if NIXTLA_LOGO_URI:
        fig.add_layout_image(dict(
            source=NIXTLA_LOGO_URI, xref="paper", yref="paper",
            x=0.5, y=0.5, xanchor="center", yanchor="middle",
            sizex=0.4, sizey=0.4, sizing="contain",
            opacity=0.10 if theme == "light" else 0.15, layer="below",
        ))

    fig.update_layout(
        font=dict(color=text_color),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        xaxis=dict(gridcolor="rgba(128,128,128,0.2)"),
        yaxis=dict(gridcolor="rgba(128,128,128,0.2)"),
        legend=dict(orientation="h", yanchor="bottom", y=1.02),
        margin=dict(l=40, r=20, t=60, b=40),
    )
    return fig


def pd_concat_dates(last, pred):
    return list(last["date"]) + list(pred["date"])


def _rgba(hex_color, alpha):
    r, g, b = (int(hex_color[i:i + 2], 16) for i in (1, 3, 5))
    return f"rgba({r},{g},{b},{alpha})"


def _lighten(hex_color, factor=0.45):
    r, g, b = (int(hex_color[i:i + 2], 16) for i in (1, 3, 5))
    r, g, b = (int(c + (255 - c) * factor) for c in (r, g, b))
    return f"#{r:02x}{g:02x}{b:02x}"
