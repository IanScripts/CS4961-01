# EmberScope: LANDFIRE fuel preview and AirNow AQI integration

## Purpose and scope

This is an **additive** integration inside the existing unified `emberscope.html` dashboard.
It does not touch AI model code, existing wildfire occurrence labels, or weather datasets.
The collected data is saved under `live/california_sources/environment/` and remains ignored by Git.

### LANDFIRE

- Source: LANDFIRE official [WMS/WCS service list](https://landfire.gov/data/lf_wcs_wms).
- Dataset: LANDFIRE **FBFM40** (40 Scott/Burgan surface fire behavior fuel models), LF **2024** by default; LF **2025** may be requested if available at the service.
- `scripts/collect_landfire_preview.py` reads the official WMS **GetCapabilities**, discovers the actual named FBFM40 layer, then requests a bounded, 960x840 **styled PNG** using WMS 1.1.1, EPSG:4326, longitude/latitude coordinates.
- The PNG and provenance JSON are cached under `live/california_sources/environment/landfire/`.
- The offline map shows a transparent WMS preview **off by default**, with a separate checkbox. Fire perimeters, FIRMS detections, and stations remain separate.
- **This is a visual-only, screen-resolution preview.** It does **not** provide exact pixel fuel classes, training labels, raster coverage, or continuous fuel condition updates. A later WCS or LF Product Service workflow should download georeferenced pixels for model research.
- WMS success cannot be guaranteed in advance: the upstream service can be slow, rate-limited, unavailable, or have different layer names. If unavailable, the dashboard continues without the preview and reports its status.

### AirNow

- Source: [EPA AirNow API web services](https://docs.airnowapi.org/webservices).
- Uses the **post-September-2026** `/aq/observation/current/ziplatlong/` current-observation service and never the retired `observation/latLong/current` endpoint.
- Requires a separate `AIRNOW_API_KEY`. The code samples up to six fixed reference coordinates and displays **reported reporting-area AQI** by pollutant (including provider date/hour when available). This is **not a monitor located at the reference city's coordinates**, nor a PM2.5 concentration or attribution to wildfire smoke.
- Requests are made **when running the collector**, not when browsing the HTML. Do not poll it continuously. Returned reporting areas may repeat across nearby points.
- Keys are never saved to the snapshot. Network exception strings are redacted. Missing API results remain explicitly unavailable, not zero AQI.
- The endpoint's precise response may evolve; an unexpected response is rejected rather than silently guessed.

## Windows setup

From repository root on a **new feature branch**:

```powershell
cd C:\Users\ianbp\Downloads\CS4961-01-git
git switch -c feature/landfire-airnow
# Save and extract the provided ZIP into this repository folder
py .\scripts\install_landfire_airnow.py
py -m unittest discover -s tests -p "test_environment*.py" -v
```

Request a small LANDFIRE styled preview:

```powershell
py .\scripts\collect_landfire_preview.py --year 2024
```

If this service is unavailable, this step is optional; do not claim LANDFIRE is connected until the script confirms the PNG was saved.

AirNow key can be obtained after account registration at https://docs.airnowapi.org/ . In PowerShell, set it with a masked prompt, in the **same terminal**:

```powershell
$secret = Read-Host "Enter AirNow API key" -AsSecureString
$env:AIRNOW_API_KEY = (New-Object System.Management.Automation.PSCredential ('unused', $secret)).GetNetworkCredential().Password
Remove-Variable secret
```

Then refresh the snapshot, preserving your existing FIRMS key in the same session if it has been set:

```powershell
py .\scripts\collect_environment.py
py .\scripts\build_unified_dashboard.py `
  --iem-daily .\live\california_sources\iem\iem_daily_station_summary_2025.csv `
  --iem-quality .\live\california_sources\iem\iem_2025_station_quality_tiers.csv `
  --output .\emberscope.html
Start-Process chrome.exe -ArgumentList (Resolve-Path '.\emberscope.html').Path
```

## Integrity and project rules

- The installer modifies only `src/environment/sources.py`, `src/environment/map_view.py`, and `src/environment/dashboard.py`, with backups under ignored `live/backups`.
- Existing unified builder remains unchanged. No standalone dashboard is created.
- Do not commit keys, `snapshot.json`, WMS PNGs, or other `live/` content.
- Always label source version, collection timestamps, reporting area, and visualization-only resolution.
- Test both a populated and an unavailable-source case before merging into `main`.

References: LANDFIRE data access, WMS/WCS service documentation, LANDFIRE fuel model description; EPA AirNow current observations documentation and September 2026 service retirement notice.
