# Nixtla Forecasting Apps for OpenBB Workspace

A standalone, multi-app backend for [OpenBB Workspace](https://pro.openbb.co) that pairs data from a local [OpenBB Platform API](https://github.com/OpenBB-finance/OpenBB) with time-series forecasting by [Nixtla TimeGPT](https://www.nixtla.io).

<img width="3242" height="1782" alt="CleanShot 2026-08-08 at 22 47 27@2x" src="https://github.com/user-attachments/assets/6c2725b9-a12c-4cd8-a83b-7c0f9236be15" />

<img width="3246" height="1116" alt="CleanShot 2026-08-08 at 22 44 48@2x" src="https://github.com/user-attachments/assets/fbcac437-31d0-4b10-b696-d7c202c86c1b" />

Each app lives in its own folder. A single root `main.py` discovers them all and serves them on one port — adding a new app never requires touching the root.

## The apps

| App | Data | Forecast widget |
| --- | --- | --- |
| **BLS Forecasting** | BLS series search + series table | Click a row in BLS Search → the series table *and* the TimeGPT forecast update to that series |
| **FRED Forecasting** | FRED search + multi-series table | Multi-series: with **Multivariate** on (default) all series are forecast jointly; off → the **first** series is the target and the rest act as historical exogenous drivers |
| **DOTS Forecasting** | IMF Direction of Trade Statistics | Country / counterpart / direction / frequency parameters drive both the table and the forecast |

All forecast widgets share the same conventions:

- **Run button** — TimeGPT credits are only spent when you explicitly press Run.
- **Two parameter rows** — data parameters on top; Nixtla parameters (horizon,
  model, confidence level, finetune steps/depth/loss, multivariate) on a second row.
- **Models** — `timegpt-2.1` (default), `timegpt-2-pro`, `timegpt-2-lab`, `timegpt-2-mini`.
- **Chart style** — history in the series color; forecast in Nixtla orange with a
  soft orange confidence band (in multivariate mode each forecast is a lighter
  shade of its own series color); centered Nixtla watermark.

## Architecture

```
nixtla/
├── main.py              # root backend (port 5403): discovers app folders, serves
│                        #   merged /apps.json + /widgets.json, mounts each app's
│                        #   router, serves /assets/* (thumbnails)
├── requirements.txt
├── .env                 # NIXTLA_API_KEY lives here (see .env.example)
├── assets/              # composite app thumbnails (app logo + Nixtla mark)
├── bls/                 # ── one folder per app ──
│   ├── app.json         #   app definition: name, tabs, layout, parameter groups
│   ├── widgets.json     #   widget definitions for this app
│   ├── main.py          #   APIRouter: proxy routes + custom forecast endpoint
│   └── nixtla_logo.png  #   watermark for the forecast chart
├── fred/                #   (same contract)
└── imf/                 #   (same contract)
```

How the root ties it together:

- **Discovery** — every direct subfolder containing an `app.json` is an app.
  `/apps.json` and `/widgets.json` are merged from all folders and re-read on
  every request, so JSON edits show up on refresh. Router changes (`main.py`)
  need a restart.
- **Data** — each folder's router proxies the platform endpoints its widgets use
  (`endpoint` *and* any param `optionsEndpoint` values — forgetting the latter
  silently breaks dropdowns) and adds custom endpoints, like the TimeGPT
  forecasts, as plain FastAPI routes.

## Prerequisites

1. **Python 3.10+**
2. **A local OpenBB Platform API** on `https://127.0.0.1:6901` (override with the
   `OPENBB_PLATFORM_URL` env var). Its self-signed certificate is expected —
   the proxy disables TLS verification. The platform needs the `fred`, `bls`,
   and `imf` providers with FRED/BLS API keys configured; the app and widget
   definitions in each folder were snapshotted from this API's own
   `/apps.json` and `/widgets.json`.
3. **A Nixtla API key** — get one at <https://nixtla.io/dashboard>.

## Quick start

```bash
cd apps/nixtla
pip install -r requirements.txt

cp .env.example .env       # then put your NIXTLA_API_KEY in .env
python main.py             # serves on http://localhost:5403
```

Then in OpenBB Workspace:

1. **Connections → Connect Backend** → `http://127.0.0.1:5403`
2. Go to **Apps** — the three app cards appear. Click one to create a dashboard.

Sanity checks from the terminal:

```bash
curl http://127.0.0.1:5403/            # {"apps": ["bls", "fred", "imf"]}
curl http://127.0.0.1:5403/apps.json   # merged app definitions
curl "http://127.0.0.1:5403/fred/fred_series_forecast?symbol=PCE,RPI&horizon=4"
```

## Adding a new app

1. `mkdir nixtla/<app-name>`
2. **`widgets.json`** — widget definitions. To reuse platform widgets, copy their
   entries verbatim from `https://127.0.0.1:6901/widgets.json`.
3. **`main.py`** — expose `router = APIRouter()`. For platform widgets, copy an
   existing folder's proxy block and list every `endpoint` / `optionsEndpoint`
   path in `PROXY_PATHS`; add custom routes (e.g. a forecast) as regular
   FastAPI endpoints.
4. **`app.json`** — name, tabs, layout referencing your widget IDs, and groups
   (see below).
5. Restart `python main.py`, then in Workspace **refresh the backend**
   (Connections page) and instantiate the app fresh.

## Parameter grouping (the part that's easy to get wrong)

Cross-widget parameter sync ("click a search row → the chart updates") only
works with this exact recipe:

- Groups are `{"type": "param", "paramName": "...", "defaultValue": ...}` in the
  app's top-level `groups` array.
- Membership is declared **per layout item**: `"groups": ["Group 1", ...]` on
  each widget entry in the tab layout. (`widgetIds` on the group alone does
  *not* bind the params.)
- A click-source table needs **both**:
  - `"renderFn": "cellOnClick"` with
    `"renderFnParams": {"actionType": "groupBy", "groupBy": {"paramName": "symbol", "valueField": "<column>"}}`
    on the clickable column, and
  - the target parameter on the widget itself — hidden is fine:
    `{"paramName": "symbol", "type": "text", "value": "...", "show": false}`.
    Without it the click handler finds no group and silently does nothing.
- Group `defaultValue` overrides widget-level defaults on instantiation.

**After changing groups, re-instantiate the app** — existing dashboards keep the
group topology they were created with (widget-definition changes propagate on a
backend refresh, group structure does not).

## Troubleshooting

- **Forecast widget errors with "NIXTLA_API_KEY is not set"** — put the key in
  `apps/nixtla/.env` and restart. Quotes around the value are handled.
- **Widgets load but a dropdown is empty** — its `optionsEndpoint` path is
  probably missing from the folder's `PROXY_PATHS`.
- **Changes not visible in Workspace** — restart the backend, refresh it on the
  Connections page, and (for app/group changes) create a fresh dashboard from
  the app card rather than reusing an old one.
- **Platform API down** — the bls/fred/imf data widgets and forecasts all proxy
  `https://127.0.0.1:6901`; start it first.
