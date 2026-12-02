"""Tile-free, browser-compatible California fire and environment display.

Uses Plotly's regular 2-D SVG/Canvas scatter renderer, not MapLibre/WebGL,
so saved EmberScope HTML works from file:// and without external tile services.
Coordinates remain geographic lon/lat (EPSG:4326); outline is locally cached
US Census TIGERweb geometry; fire outlines are source-derived display simplifications.
"""
from __future__ import annotations

import base64
import csv
import json
from html import escape
from pathlib import Path
from typing import Any

import plotly.graph_objects as go
from plotly.io import to_html
from src.environment.landfire_overlay import load_preview  # EmberScope LANDFIRE/AirNow feature patch

COLORS = {
    'NIFC incidents (IRWIN)': '#b63e3e',
    'NIFC current perimeters': '#cb881c',
    'CAL FIRE historical perimeters': '#686da5',
    'NASA FIRMS': '#e16b2f',
    'IEM weather stations': '#237c9b',
}
MAP_DIV_ID = 'emberscope-environment-geographic-map'
LAYERS = (
    'NASA FIRMS', 'NIFC current perimeters', 'NIFC incidents (IRWIN)',
    'CAL FIRE historical perimeters', 'IEM weather stations',
    'LANDFIRE FBFM40 preview',
)
# Approximate study envelope, not California state borders.
WEST, SOUTH, EAST, NORTH = -125.0, 32.0, -113.5, 42.1


def _html(value: Any) -> str:
    return escape(str(value), quote=True)


def _project_root(snapshot_path: Path) -> Path:
    resolved = snapshot_path.resolve()
    return resolved.parents[3] if len(resolved.parents) > 3 else resolved.parent


def read_station_catalog(snapshot_path: Path, max_stations: int = 220) -> list[dict]:
    """Use the existing IEM catalog; no network requests or giant CSV embeds."""
    root = _project_root(snapshot_path)
    candidates = [root / 'data/reference/iem_california_station_catalog.csv',
                  root / 'live/california_sources/iem/iem_california_station_catalog.csv']
    for candidate in candidates:
        if not candidate.is_file():
            continue
        stations = []
        try:
            with candidate.open(encoding='utf-8-sig', newline='') as handle:
                for row in csv.DictReader(handle):
                    if not {'station_id', 'latitude', 'longitude'} <= row.keys():
                        return []
                    try:
                        lat, lon = float(row['latitude']), float(row['longitude'])
                    except (ValueError, TypeError):
                        continue
                    if SOUTH <= lat <= NORTH + .1 and WEST <= lon <= EAST:
                        stations.append({'latitude': lat, 'longitude': lon,
                                         'title': str(row['station_id'])[:50]})
                    if len(stations) >= max_stations:
                        break
            return stations
        except (OSError, UnicodeError, csv.Error):
            return []
    return []


def _geometry_rings(shape: Any) -> list[list[list[float]]]:
    """Validate and extract all Polygon and MultiPolygon rings for display."""
    if not isinstance(shape, dict):
        return []
    kind, coords = shape.get('type'), shape.get('coordinates')
    if kind not in ('Polygon', 'MultiPolygon') or not isinstance(coords, list):
        return []
    polygons = [coords] if kind == 'Polygon' else coords
    rings = []
    for poly in polygons[:15]:
        if not isinstance(poly, list):
            continue
        for ring in poly[:25]:
            if not isinstance(ring, list) or len(ring) < 3:
                continue
            validated = []
            for coord in ring[:1200]:
                if not isinstance(coord, (list, tuple)) or len(coord) < 2:
                    continue
                try:
                    lon, lat = float(coord[0]), float(coord[1])
                except (ValueError, TypeError):
                    continue
                if not (-180 <= lon <= 180 and -90 <= lat <= 90):
                    continue
                validated.append([lon, lat])
            if len(validated) >= 3:
                rings.append(validated)
    return rings


def _add_california_outline(fig: go.Figure, snapshot_path: Path) -> bool:
    """Draw downloaded Census state border, never invent a substitute outline."""
    path = _project_root(snapshot_path) / 'data/reference/california_outline.geojson'
    if not path.is_file():
        return False
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
        features = data.get('features')
        if data.get('type') != 'FeatureCollection' or not isinstance(features, list) or len(features) != 1:
            return False
        item = features[0]
        props = item.get('properties') or {}
        if props.get('STATE') not in ('06', 6) and props.get('NAME') != 'California':
            return False
        rings = _geometry_rings(item.get('geometry'))
        if not rings:
            return False
        lons, lats = [], []
        for ring in rings:
            for lon, lat in ring:
                if not (-125.5 <= lon <= -113.5 and 32 <= lat <= 42.5):
                    return False
                lons.append(lon)
                lats.append(lat)
            lons.append(None)
            lats.append(None)
        if len(lons) > 100_000:
            return False
    except (OSError, UnicodeError, ValueError, json.JSONDecodeError, TypeError, KeyError, IndexError):
        return False
    fig.add_trace(go.Scatter(
        x=lons, y=lats, mode='lines', fill='toself',
        fillcolor='rgba(193,215,185,0.24)',
        line={'color': '#395b67', 'width': 2.2},
        name='California border (U.S. Census)', showlegend=False,
        hoverinfo='skip', visible=True))
    return True


def _add_polygon_trace(fig: go.Figure, name: str, records: list[dict]) -> bool:
    """True generalized source outlines, not polygon bounding-box center markers."""
    xs, ys, titles = [], [], []
    count = 0
    for rec in records[:350]:
        rings = _geometry_rings(rec.get('shape')) if isinstance(rec, dict) else []
        if not rings:
            continue
        count += 1
        title = _html(rec.get('title', 'Unnamed fire'))
        for ring in rings:
            for lon, lat in ring:
                xs.append(lon)
                ys.append(lat)
                titles.append(title)
            # None splits outline rings so distinct fires never become connected.
            xs.append(None)
            ys.append(None)
            titles.append(None)
    if not count:
        return False
    fig.add_trace(go.Scatter(
        x=xs, y=ys, mode='lines',
        line={'color': COLORS[name], 'width': 2.5 if name.startswith('NIFC') else 1.4},
        opacity=.88 if name.startswith('NIFC') else .65,
        text=titles, hovertemplate='%{text}<br>Source perimeter outline<extra></extra>',
        name=f'{name} ({count} shapes)', legendgroup=name, showlegend=True, visible=True))
    return True


def _add_points(fig: go.Figure, name: str, records: list[dict], *,
                visible: Any = True, radius: int = 8) -> bool:
    points = [p for p in records if isinstance(p, dict)
              and isinstance(p.get('longitude'), (int, float))
              and isinstance(p.get('latitude'), (int, float))
              and WEST <= p['longitude'] <= EAST
              and SOUTH <= p['latitude'] <= NORTH + .1]
    if not points:
        return False
    fig.add_trace(go.Scatter(
        x=[p['longitude'] for p in points],
        y=[p['latitude'] for p in points],
        mode='markers',
        marker={'size': radius, 'color': COLORS[name], 'opacity': .83,
                'line': {'color': 'white', 'width': .5}},
        name=f'{name} ({len(points)})', legendgroup=name, showlegend=True,
        visible=visible,
        text=[_html(p.get('title', 'Observation')) for p in points],
        hovertemplate='%{text}<br>Lat %{y:.4f}, lon %{x:.4f}<extra></extra>'))
    return True


def _add_landfire_image(fig: go.Figure, feeds: dict, snapshot_path: Path) -> int | None:
    """Offline styled WMS preview below fire shapes; never treated as numerical fuel values."""
    feed = feeds.get('LANDFIRE vegetation & fuels') or {}
    if feed.get('status') != 'cached_preview':
        return None
    try:
        item = load_preview(snapshot_path.parent / 'landfire')
        if item is None:
            return None
        metadata, png = item
        image_index = len(fig.layout.images)
        fig.add_layout_image(
            source='data:image/png;base64,' + base64.b64encode(png).decode('ascii'),
            xref='x', yref='y', x=WEST, y=NORTH, xanchor='left', yanchor='top',
            sizex=EAST-WEST, sizey=NORTH-SOUTH, sizing='stretch',
            layer='below', opacity=0.65, visible=False)
        return image_index
    except (ValueError, OSError, KeyError, TypeError):
        return None


def build_fire_map(feeds: dict, snapshot_path: Path) -> tuple[str, dict[str, list[int]], list[str]]:
    fig = go.Figure()
    trace_groups: dict[str, list[int]] = {}
    notes = []
    if not _add_california_outline(fig, snapshot_path):
        notes.append('California border not cached: run py .\\scripts\\fetch_california_outline.py. '
                     'The displayed rectangle is the approximate search envelope, not the California state outline.')
        fig.add_shape(type='rect', x0=WEST, x1=EAST, y0=SOUTH, y1=NORTH,
                      line={'color': '#9db5bd', 'width': 1, 'dash': 'dash'},
                      fillcolor='rgba(0,0,0,0)', layer='below')

    image_index = _add_landfire_image(fig, feeds, snapshot_path)
    if image_index is not None:
        # Negative IDs indicate Plotly layout images, not trace indices.
        trace_groups['LANDFIRE FBFM40 preview'] = [-image_index-1]
        notes.append('LANDFIRE FBFM40 is a downsampled WMS illustration, off by default; '
                     'it is not a pixel-value fuel model for prediction or analysis.')

    for name in LAYERS:
        if name == 'LANDFIRE FBFM40 preview':
            continue
        if name == 'IEM weather stations':
            stations = read_station_catalog(snapshot_path)
            points = [{'latitude': p['latitude'], 'longitude': p['longitude'],
                       'title': f'IEM station {p["title"]}'} for p in stations]
            if _add_points(fig, name, points, visible='legendonly', radius=6):
                trace_groups[name] = [len(fig.data) - 1]
            else:
                notes.append('IEM station catalog not found or incompatible; station markers unavailable.')
            continue
        feed = feeds.get(name) or {}
        records = feed.get('features') or []
        if not isinstance(records, list):
            continue
        polygons = name in ('NIFC current perimeters', 'CAL FIRE historical perimeters')
        if polygons and _add_polygon_trace(fig, name, records):
            trace_groups[name] = [len(fig.data) - 1]
        elif _add_points(fig, name, records, radius=8 if polygons else 7):
            trace_groups[name] = [len(fig.data) - 1]
            if polygons:
                notes.append(f'{name}: current snapshot contains approximate centers only. '
                             'recollect using the upgraded source adapter to show outlines.')
    if not trace_groups:
        return ('<p class="small">No mappable observations in this snapshot. '
                'Missing records are not evidence of no fires.</p>', trace_groups, notes)

    # No MapLibre, mapbox, OSM tiles, browser workers, external TopoJSON, or WebGL.
    # Conventional Plotly SVG scatter works directly under file:// in Chrome.
    fig.update_layout(
        height=630, template='none', dragmode='pan', hovermode='closest',
        margin={'l': 52, 'r': 24, 't': 24, 'b': 65},
        plot_bgcolor='#f0f6f8', paper_bgcolor='white',
        xaxis={'title': 'Longitude', 'range': [-125.5, -113.1], 'gridcolor': '#dbe6e9',
               'zeroline': False, 'showline': True, 'linecolor': '#b0c4ca', 'ticks': 'outside'},
        yaxis={'title': 'Latitude', 'range': [31.5, 42.55], 'gridcolor': '#dbe6e9',
               'zeroline': False, 'showline': True, 'linecolor': '#b0c4ca', 'ticks': 'outside'},
        legend={'orientation': 'h', 'x': 0, 'y': -0.18, 'font': {'size': 11}},
        uirevision='EmberScope-fire-env-offline-svg-1',
        annotations=[{'x': -114.1, 'y': 41.6, 'xref': 'x', 'yref': 'y',
                      'text': 'California · WGS84', 'showarrow': False,
                      'font': {'color': '#647f8d', 'size': 11}}],
    )
    html = to_html(fig, full_html=False, include_plotlyjs=False, div_id=MAP_DIV_ID,
                   config={'displaylogo': False, 'responsive': True, 'scrollZoom': True})
    return html, trace_groups, notes


def layer_controls(trace_groups: dict[str, list[int]]) -> str:
    """Independent switches update the standard Plotly scatter traces."""
    if not trace_groups:
        return ''
    controls = []
    for name in LAYERS:
        if name not in trace_groups:
            continue
        checked = '' if name in ('IEM weather stations', 'LANDFIRE FBFM40 preview') else ' checked'
        controls.append('<label style="display:inline-flex;align-items:center;gap:6px;'
                        'margin:5px 14px 5px 0;cursor:pointer;font-size:13px">'
                        '<input type="checkbox" data-fire-layer="' + _html(name) + '"' + checked + '>'
                        '<span>' + _html(name) + '</span></label>')
    bindings = json.dumps(trace_groups, separators=(',', ':'), ensure_ascii=True).replace('<', '\\u003c')
    js = ("<script>(function(){function attach(){"
          "const plot=document.getElementById('"+MAP_DIV_ID+"');"
          "if(!plot||typeof Plotly==='undefined')return;"
          "const groups="+bindings+";"
          "document.querySelectorAll('#environment-layer-controls input[data-fire-layer]')"
          ".forEach(function(c){c.addEventListener('change',function(){"
          "const ids=groups[c.getAttribute('data-fire-layer')]||[];"
          "if(ids.length&&ids[0]<0){const n=-ids[0]-1;"
          "const update={};update['images['+n+'].visible']=c.checked;Plotly.relayout(plot,update);}"
          "else if(ids.length)Plotly.restyle(plot,{visible:c.checked?true:'legendonly'},ids);"
          "});});}"
          "if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',attach);"
          "else attach();})();</script>")
    return ('<div id="environment-layer-controls" role="group" '
            'aria-label="Toggle map data layers" style="padding:8px 0">'
            + ''.join(controls) + '</div>' + js)
