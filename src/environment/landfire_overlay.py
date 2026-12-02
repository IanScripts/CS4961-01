"""LANDFIRE FBFM40 WMS *visual preview* for the existing offline EmberScope map.

Only a screen-resolution, server-styled image is downloaded. This is not a
per-pixel analytic fuel dataset; use LANDFIRE WCS/LFPS for research-grade rasters.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from xml.etree import ElementTree as ET

CA_BOUNDS = (-125.0, 32.0, -113.5, 42.1)
WMS = 'https://edcintl.cr.usgs.gov/geoserver/landfire/conus_{year}/ows'
PNG_MAGIC = b'\x89PNG\r\n\x1a\n'
PREVIEW_NAME = 'landfire_fbfm40_{year}.png'
META_NAME = 'landfire_fbfm40.json'


def get_bytes(url: str, limit: int = 8_000_000, timeout: int = 35) -> bytes:
    request = Request(url, headers={'User-Agent': 'EmberScope/0.6 (academic LANDFIRE WMS preview)',
                                    'Accept': 'image/png,application/xml,text/xml,*/*'})
    with urlopen(request, timeout=timeout) as response:
        data = response.read(limit + 1)
    if len(data) > limit:
        raise ValueError('LANDFIRE WMS response exceeded preview size limit')
    return data


def choose_fbfm40_layer(capabilities: bytes, year: int) -> str:
    """Discover the actual service layer name; never assume naming conventions."""
    if not capabilities.lstrip().startswith(b'<'):
        raise ValueError('LANDFIRE returned an unexpected capabilities response')
    root = ET.fromstring(capabilities)
    names = []
    for layer in root.iter():
        if layer.tag.rsplit('}', 1)[-1] != 'Layer':
            continue
        for child in layer:
            if child.tag.rsplit('}', 1)[-1] == 'Name' and child.text:
                names.append(child.text.strip())
                break
    if not names:
        raise ValueError('WMS capabilities contain no named layers')
    matches = [name for name in names if 'FBFM40' in name.upper()]
    if not matches:
        raise ValueError(f'No FBFM40 fuel layer found in LANDFIRE {year} WMS capabilities')
    expected = f'LF{year}_FBFM40_CONUS'
    matches.sort(key=lambda n: (expected not in n.upper(), len(n)))
    return matches[0]


def preview_urls(year: int, layer: str, width: int = 960, height: int = 840,
                 bounds: tuple = CA_BOUNDS) -> tuple[str, str]:
    if year not in (2024, 2025):
        raise ValueError('Choose LF 2024 or LF 2025')
    if not (300 <= width <= 1400 and 300 <= height <= 1400):
        raise ValueError('Preview size must be between 300 and 1400 pixels')
    if not layer or len(layer) > 150 or any(x in layer for x in ['&', '?', '\n', '\r']):
        raise ValueError('Invalid WMS layer name')
    service = WMS.format(year=year)
    caps = service + '?' + urlencode({'service': 'WMS', 'request': 'GetCapabilities', 'version': '1.1.1'})
    # WMS 1.1.1 EPSG:4326 uses longitude,latitude BBOX order (unlike WMS 1.3.0).
    params = {'service': 'WMS', 'request': 'GetMap', 'version': '1.1.1',
              'layers': layer, 'styles': '', 'srs': 'EPSG:4326',
              'bbox': ','.join(str(n) for n in bounds), 'width': width, 'height': height,
              'format': 'image/png', 'transparent': 'true'}
    return caps, service + '?' + urlencode(params)


def collect_preview(folder: Path, *, year: int = 2024, width: int = 960,
                    height: int = 840) -> dict:
    """Save a WMS preview + explicit provenance metadata, never a fabricated raster."""
    caps_url, _ = preview_urls(year, 'placeholder', width, height)
    layer = choose_fbfm40_layer(get_bytes(caps_url, limit=20_000_000), year)
    _, image_url = preview_urls(year, layer, width, height)
    png = get_bytes(image_url)
    if not png.startswith(PNG_MAGIC) or len(png) < 100:
        raise ValueError('LANDFIRE GetMap did not return a valid PNG; check WMS service/layer')
    folder.mkdir(parents=True, exist_ok=True)
    image_path = folder / PREVIEW_NAME.format(year=year)
    image_path.with_suffix('.tmp').write_bytes(png)
    image_path.with_suffix('.tmp').replace(image_path)
    record = {'year': year, 'product': 'FBFM40', 'layer': layer,
              'bbox_lonlat': list(CA_BOUNDS), 'width': width, 'height': height,
              'retrieved_utc': datetime.now(timezone.utc).isoformat(timespec='seconds'),
              'filename': image_path.name, 'sha256': hashlib.sha256(png).hexdigest(),
              'source': 'LANDFIRE WMS',
              'disclaimer': 'Styled, downsampled image for display only; NOT analytic per-pixel fuel data.'}
    metafile = folder / META_NAME
    metafile.with_suffix('.tmp').write_text(json.dumps(record, indent=2), encoding='utf-8')
    metafile.with_suffix('.tmp').replace(metafile)
    return record


def load_preview(folder: Path) -> tuple[dict, bytes] | None:
    metadata_path = folder / META_NAME
    if not metadata_path.is_file():
        return None
    metadata = json.loads(metadata_path.read_text(encoding='utf-8'))
    if metadata.get('year') not in (2024, 2025):
        raise ValueError('Unexpected LANDFIRE version')
    expected_name = PREVIEW_NAME.format(year=metadata['year'])
    if metadata.get('filename') != expected_name or metadata.get('bbox_lonlat') != list(CA_BOUNDS):
        raise ValueError('LANDFIRE preview metadata mismatch')
    if metadata.get('product') != 'FBFM40':
        raise ValueError('Unexpected LANDFIRE raster product')
    path = folder / expected_name
    if not path.is_file() or path.stat().st_size > 8_000_000:
        raise ValueError('Missing or oversized LANDFIRE preview PNG')
    png = path.read_bytes()
    if not png.startswith(PNG_MAGIC) or hashlib.sha256(png).hexdigest() != metadata.get('sha256'):
        raise ValueError('LANDFIRE PNG integrity check failed')
    return metadata, png


def landfire_feed(snapshot_folder: Path) -> dict:
    try:
        content = load_preview(snapshot_folder)
        if content is None:
            return {'status': 'download_needed',
                    'detail': 'Run py scripts/collect_landfire_preview.py; LF FBFM40 WMS styled preview not downloaded.',
                    'features': [], 'values': {}}
        meta, _ = content
        return {'status': 'cached_preview',
                'detail': f'LF {meta["year"]} FBFM40 WMS preview cached {meta["retrieved_utc"]}; display-only, not fuel codes.',
                'features': [], 'values': {'year': meta['year'], 'layer': meta['layer'],
                                            'retrieved_utc': meta['retrieved_utc']}}
    except Exception as exc:
        return {'status': 'unavailable', 'detail': f'Cached preview invalid: {type(exc).__name__}',
                'features': [], 'values': {}}
