"""Embed a lightweight fire/environment snapshot into the existing EmberScope HTML.

Offline dashboard, no browser-side API keys, no additional dashboard file.
"""
from __future__ import annotations

from html import escape
import json
from pathlib import Path

from src.environment.map_view import build_fire_map, layer_controls
from src.environment.airnow_observations import airnow_panel  # EmberScope LANDFIRE/AirNow feature patch

SOURCE_URLS = {
    "NIFC incidents (IRWIN)": "https://www.nifc.gov/fire-information/maps",
    "NIFC current perimeters": "https://data-nifc.opendata.arcgis.com/",
    "CAL FIRE historical perimeters": "https://www.fire.ca.gov/what-we-do/fire-resource-assessment-program/fire-perimeters",
    "NASA FIRMS": "https://firms.modaps.eosdis.nasa.gov/api/",
    "U.S. Drought Monitor": "https://droughtmonitor.unl.edu/",
    "USGS 3DEP elevation": "https://apps.nationalmap.gov/epqs/",
    "LANDFIRE vegetation & fuels": "https://www.landfire.gov/data",
    "AirNow air quality": "https://docs.airnowapi.org/webservices",
}


def safe(s: object) -> str:
    return escape(str(s), quote=True)


def make_panel(snapshot: dict | None, snapshot_path: Path) -> str:
    if not snapshot:
        return ('<section class="tab" id="panel-environment" role="tabpanel">'
                '<article class="card wide"><h2>Fire &amp; Environment</h2>'
                '<p class="small">No environmental snapshot has been collected yet. '
                'Run <code>py scripts/collect_environment.py</code>, then rebuild this dashboard. '
                'Missing data does not mean there are no fires.</p></article></section>')
    feeds = snapshot.get("feeds", {})
    if not isinstance(feeds, dict):
        feeds = {}
    rows = []
    for name, url in SOURCE_URLS.items():
        feed = feeds.get(name) or {}
        if not isinstance(feed, dict):
            continue
        status = feed.get("status", "not_collected")
        detail = feed.get("detail", "No metadata")
        rows.append(f'<tr><td><a href="{safe(url)}" target="_blank" rel="noopener noreferrer">{safe(name)}</a></td>'
                    f'<td>{safe(status)}</td><td style="white-space:normal">{safe(detail)}</td></tr>')
    map_html, groups, notes = build_fire_map(feeds, snapshot_path)
    controls_html = layer_controls(groups)
    notes_html = ''.join('<p class="small">' + safe(n) + '</p>' for n in notes)
    samples = {}
    for k in ("U.S. Drought Monitor", "USGS 3DEP elevation"):
        v = (feeds.get(k) or {}).get("values", {})
        samples[k] = v if isinstance(v, dict) else {}
    all_sites = sorted(set().union(*(x.keys() for x in samples.values())))
    sample_rows = ''.join('<tr><td>'+safe(site)+'</td><td>'+safe(samples["U.S. Drought Monitor"].get(site, "Unavailable"))
                          +'</td><td>'+safe(samples["USGS 3DEP elevation"].get(site, "Unavailable"))+'</td></tr>' for site in all_sites)
    if not sample_rows:
        sample_rows = '<tr><td colspan="3">No reference-location samples available</td></tr>'
    return (f'<section class="tab" id="panel-environment" role="tabpanel">'
            f'<article class="card wide"><h2>Fire &amp; Environmental Intelligence</h2>'
            f'<p class="small">Snapshot retrieved {safe(snapshot.get("retrieved_utc", "unknown"))} UTC; '
            f'not a continuous live feed. NASA satellite detections are not confirmed wildfires. '
            f'Polygon outlines use bounded, display-generalized source geometries, not exact fire boundaries. '
            f'Only a limited subset of results is requested. This is not an emergency alert system.</p>'
            f'<p class="small">Offline California geographic map: pan and zoom, or use layer switches. '
            f'California outline uses locally cached U.S. Census data; no map tiles are requested. '
            f'Weather stations are locations only, not current observations.</p>'
            f'{controls_html}{notes_html}{map_html}</article>'
            f'<article class="card wide"><h2>Source availability</h2><div class="scroll"><table><thead>'
            f'<tr><th>Provider</th><th>Collection status</th><th>Details</th></tr></thead><tbody>{"".join(rows)}</tbody></table></div></article>'
            f'<article class="card wide"><h2>Reference locations · drought &amp; elevation</h2>'
            f'<p class="small">USDM categories are weekly, USGS elevation is geographic reference data; '
            f'neither is a current wildfire detection. Missing data stays unavailable.</p>'
            f'<div class="scroll"><table><thead><tr><th>Location</th><th>USDM category</th><th>Elevation (m)</th>'
            f'</tr></thead><tbody>{sample_rows}</tbody></table></div></article>'
            f'{airnow_panel(feeds)}</section>')


def add_environment_tab(html: str, snapshot_path: Path) -> str:
    if 'id="panel-environment"' in html:
        return html
    tab_anchor = '<button type="button" role="tab" aria-selected="false" data-panel="sources">'
    panel_anchor = '<section class="tab" id="panel-sources" role="tabpanel">'
    if html.count(tab_anchor) != 1 or html.count(panel_anchor) != 1:
        raise ValueError("Unsupported dashboard tab structure; no output modified")
    snapshot = None
    if snapshot_path.is_file():
        snapshot = json.loads(snapshot_path.read_text(encoding="utf-8"))
        if snapshot.get("schema_version") != 1:
            raise ValueError("Unsupported environment snapshot schema")
    html = html.replace(tab_anchor, '<button type="button" role="tab" aria-selected="false" data-panel="environment">Fire &amp; Environment</button>\n'+tab_anchor, 1)
    html = html.replace(panel_anchor, make_panel(snapshot, snapshot_path) + '\n' + panel_anchor, 1)
    # Keep the Sources & Roadmap tab truthful as the integration evolves.
    html = html.replace('<span class="pill">Additional APIs: planned</span>',
                        '<span class="pill">Fire/environment: optional saved snapshot</span>', 1)
    html = html.replace(panel_anchor,
                        panel_anchor + '<p class="small">Fire and environmental providers have an optional, '
                        'time-stamped snapshot viewer in the Fire &amp; Environment tab. '
                        'Collection status and unavailable sources are listed there.</p>', 1)
    # Existing tab switcher automatically discovers data-panel buttons and panel IDs.
    return html
