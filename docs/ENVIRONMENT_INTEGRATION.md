# EmberScope non-weather integrations (initial snapshot integration)

Use only in the existing unified `emberscope.html`. The collector runs separately; simply opening HTML never calls external APIs.

## Run

```powershell
py scripts/install_environment_tab.py
py scripts/collect_environment.py
py scripts/build_unified_dashboard.py --iem-daily live/california_sources/iem/iem_daily_station_summary_2025.csv --iem-quality live/california_sources/iem/iem_2025_station_quality_tiers.csv --output emberscope.html
py -m unittest discover -s tests -p 'test_environment_sources.py' -v
```

Optional NASA FIRMS: set `NASA_FIRMS_MAP_KEY` in your local environment. Never put keys in source files, snapshots, generated HTML or Git.

The collector attempts: NIFC/IRWIN current incident locations, NIFC current fire perimeter **approximate centers**, CAL FIRE historical perimeter **approximate centers**, NASA FIRMS satellite thermal anomalies (requires MAP_KEY), USDM weekly drought categories and USGS 3DEP elevation for six reference locations. Errors are visible in the dashboard instead of being interpreted as no fire activity. Some APIs can rate-limit or return partial/truncated data.

LANDFIRE vegetation/fuel data is currently a linked **versioned raster acquisition step**, not ingested fuel values. AirNow currently links to provider docs pending registration and verification of their revised 2026 endpoints. This initial integration does not claim those two datasets are loaded.

**Limitations:** geographic query box ≠ California's true outline; a polygon's bounding-box center is not its perimeter or ignition point. NIFC incidents may include non-wildfire event categories and source updates can be delayed. Satellite heat detections are not confirmed wildfire incidents. A working collector is not a permanently live hosted feed. Never use EmberScope as an emergency planning tool.

Local snapshot: `live/california_sources/environment/snapshot.json` — do not commit it. Historical weather and AI pipeline remain unchanged.

Official sources: https://firms.modaps.eosdis.nasa.gov/api/ ; https://www.nifc.gov/fire-information/maps ; https://www.fire.ca.gov/incidents/ ; https://www.landfire.gov/data ; https://epqs.nationalmap.gov/v1/docs ; https://droughtmonitor.unl.edu/ ; https://docs.airnowapi.org/webservices .
