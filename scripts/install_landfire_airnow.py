"""Install the additive LANDFIRE/AirNow snapshot and dashboard integration.

Keeps one existing emberscope.html builder; backs up three existing source files.
Run only after extracting this package into the repository root.
"""
from __future__ import annotations
from datetime import datetime, timezone
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
MARKER = 'EmberScope LANDFIRE/AirNow feature patch'


def replace_one(text: str, old: str, new: str, label: str) -> str:
    if text.count(old) != 1:
        raise ValueError(f'{label}: expected exactly one compatible installation anchor, found {text.count(old)}')
    return text.replace(old, new, 1)


def source_patch(s: str) -> str:
    s = replace_one(s,
        'from src.fire_data.fire_sources import fetch_firms, fetch_calfire_history',
        'from src.fire_data.fire_sources import fetch_firms, fetch_calfire_history\n'
        'from src.environment.landfire_overlay import landfire_feed  # '+MARKER+'\n'
        'from src.environment.airnow_observations import airnow_feed', 'sources imports')
    s = replace_one(s,
        '    feeds["LANDFIRE vegetation & fuels"] = outcome("download_needed", "Raster tiles/products must be selected and clipped by area/version; see official data portal")',
        '    feeds["LANDFIRE vegetation & fuels"] = landfire_feed(Path(__file__).resolve().parents[2] / "live/california_sources/environment/landfire")',
        'LANDFIRE placeholder')
    s = replace_one(s,
        '    feeds["AirNow air quality"] = outcome("configuration_needed", "Register API access and configure a current supported observation endpoint before collecting")',
        '    feeds["AirNow air quality"] = airnow_feed(points)', 'AirNow placeholder')
    return s


def map_patch(s: str) -> str:
    s = replace_one(s,'import csv\nimport json','import base64\nimport csv\nimport json','map imports')
    s = replace_one(s,'from plotly.io import to_html',
        'from plotly.io import to_html\nfrom src.environment.landfire_overlay import load_preview  # '+MARKER,
        'LANDFIRE map import')
    s = replace_one(s,
        "    'CAL FIRE historical perimeters', 'IEM weather stations',\n)",
        "    'CAL FIRE historical perimeters', 'IEM weather stations',\n    'LANDFIRE FBFM40 preview',\n)", 'map layer names')
    function = '''def _add_landfire_image(fig: go.Figure, feeds: dict, snapshot_path: Path) -> int | None:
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


'''
    s = replace_one(s, '\ndef build_fire_map(feeds: dict, snapshot_path: Path)',
                    '\n'+function+'def build_fire_map(feeds: dict, snapshot_path: Path)', 'map image function')
    old = '''    for name in LAYERS:
        if name == 'IEM weather stations':'''
    new = '''    image_index = _add_landfire_image(fig, feeds, snapshot_path)
    if image_index is not None:
        # Negative IDs indicate Plotly layout images, not trace indices.
        trace_groups['LANDFIRE FBFM40 preview'] = [-image_index-1]
        notes.append('LANDFIRE FBFM40 is a downsampled WMS illustration, off by default; '
                     'it is not a pixel-value fuel model for prediction or analysis.')

    for name in LAYERS:
        if name == 'LANDFIRE FBFM40 preview':
            continue
        if name == 'IEM weather stations':'''
    s = replace_one(s, old, new, 'map overlay placement')
    s = replace_one(s,
        "        checked = '' if name == 'IEM weather stations' else ' checked'",
        "        checked = '' if name in ('IEM weather stations', 'LANDFIRE FBFM40 preview') else ' checked'",
        'default layer visibility')
    s = replace_one(s,
        '          "if(ids.length)Plotly.restyle(plot,{visible:c.checked?true:\'legendonly\'},ids);"',
        '          "if(ids.length&&ids[0]<0){const n=-ids[0]-1;"\n'
        '          "const update={};update[\'images[\'+n+\'].visible\']=c.checked;Plotly.relayout(plot,update);}"\n'
        '          "else if(ids.length)Plotly.restyle(plot,{visible:c.checked?true:\'legendonly\'},ids);"',
        'layer switch JS')
    return s


def dashboard_patch(s: str) -> str:
    s = replace_one(s, 'from src.environment.map_view import build_fire_map, layer_controls',
        'from src.environment.map_view import build_fire_map, layer_controls\n'
        'from src.environment.airnow_observations import airnow_panel  # '+MARKER,
        'dashboard imports')
    s = replace_one(s,
        "f'</tr></thead><tbody>{sample_rows}</tbody></table></div></article></section>')",
        "f'</tr></thead><tbody>{sample_rows}</tbody></table></div></article>'\n"
        "            f'{airnow_panel(feeds)}</section>')",
        'dashboard air quality panel')
    return s


def main() -> None:
    new = [ROOT/'src/environment/landfire_overlay.py',
           ROOT/'src/environment/airnow_observations.py']
    if not all(p.is_file() for p in new):
        raise SystemExit('New modules not found: extract the integration ZIP into repository root first.')
    patches = [
        (ROOT/'src/environment/sources.py', source_patch),
        (ROOT/'src/environment/map_view.py', map_patch),
        (ROOT/'src/environment/dashboard.py', dashboard_patch),
    ]
    prepared = []
    for path, patcher in patches:
        text = path.read_text(encoding='utf-8')
        if MARKER in text:
            print('Already installed:',path.relative_to(ROOT))
            continue
        updated = patcher(text)
        compile(updated, str(path), 'exec')
        prepared.append((path,text,updated))
    if not prepared:
        print('LANDFIRE/AirNow integration is already installed.')
        return
    if len(prepared) != 3:
        raise SystemExit('Partial installation detected; existing files left unchanged. Restore backups before retrying.')
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    backup_dir = ROOT/'live/backups'/('landfire_airnow_'+stamp)
    backup_dir.mkdir(parents=True,exist_ok=True)
    for path, before, _ in prepared:
        (backup_dir/path.name).write_text(before,encoding='utf-8')
    for path, _, after in prepared:
        tmp = path.with_suffix(path.suffix+'.tmp')
        tmp.write_text(after,encoding='utf-8')
        tmp.replace(path)
        print('Patched:',path.relative_to(ROOT))
    print('Previous files backed up under:',backup_dir)
    print('Next: run offline tests; download LF WMS preview; recollect environmental snapshot; rebuild dashboard.')

if __name__ == '__main__':
    try:
        main()
    except (OSError,ValueError) as exc:
        raise SystemExit(str(exc))
