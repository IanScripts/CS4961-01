# EmberScope geographic Fire & Environment map upgrade

Use from `C:\Users\ianbp\Downloads\CS4961-01-git` on the existing
`feature/fire-environment-integrations` branch. The ZIP installs *only* an
additive geographic view under the existing Fire & Environment tab; it does not
change the AI pipeline or the dashboard builder.

## Install

1. Download ZIP to Windows Downloads.
2. `Expand-Archive -Path "$env:USERPROFILE\Downloads\EmberScope_California_Fire_Map_Upgrade.zip" -DestinationPath . -Force`
3. `py .\scripts\upgrade_environment_map.py`
4. `py -m unittest discover -s tests -p "test_environment*.py" -v`
5. `py .\scripts\collect_environment.py` (same terminal if NASA MAP_KEY was only set for that session).
6. Rebuild existing dashboard with original `--iem-daily` and `--iem-quality` flags.
7. Open `emberscope.html` and select **Fire & Environment**.

## Data semantics

- NIFC and CAL FIRE polygon records: the *source polygon geometries* are carried
  into the timestamped snapshot and shown as translucent filled outlines. To
  bound HTML size, long rings are sampled and coordinate precision limited. They
  are **display-generalized representations**, not official exact boundaries.
- NASA FIRMS: satellite thermal anomalies, **not confirmed wildfire incidents**.
- Incidents: reported point locations when the selected source returns them.
- IEM stations: the existing catalog's *station locations*, not live current
  meteorological readings; default hidden for readability.
- Current and historical data are separate selectable layers. The source query
  still samples/truncates perimeters; do not infer California totals from counts.
- `open-street-map` background tiles are loaded from the network by Chrome. The
  built HTML contains the map point/polygon data, but requires internet for the
  basemap. No NASA key is embedded in the browser or generated HTML.
- Only geographic map is upgraded; LANDFIRE rasters and AirNow remain pending.
- Drought Monitor sample classifications are *not* validated in this upgrade.

## Tests and review

`py -m unittest discover -s tests -p "test_environment*.py" -v`

`git status` and `git diff --stat` before staging. Backups are placed in the
ignored `live/backups` folder. Neither `snapshot.json` nor `NASA_FIRMS_MAP_KEY`
should be committed.

## Before committing to GitHub

The install-time `map_upgrade_payload/` and `scripts/upgrade_environment_map.py`
are not needed after a successful install. Remove them once the tests pass:

```powershell
Remove-Item .\map_upgrade_payload -Recurse -Force
Remove-Item .\scripts\upgrade_environment_map.py
```

Stage only the changed source, tests, docs, and generated unified HTML (if you
want it tracked). Do not stage `live/` or API keys.
