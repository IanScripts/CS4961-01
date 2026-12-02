"""Cache a California state outline from the US Census Bureau's TIGERweb service.

The small GeoJSON output is used only as a locally embedded geographic reference
in the EmberScope dashboard. It is *not* a wildfire polygon or a fire label.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'data' / 'reference' / 'california_outline.geojson'
BASE = ('https://tigerweb.geo.census.gov/arcgis/rest/services/'
        'TIGERweb/State_County/MapServer/0/query')
PARAMS = {'where': "STATE='06'", 'outFields': 'NAME,STATE', 'outSR': '4326',
          'f': 'geojson', 'geometryPrecision': '5', 'maxAllowableOffset': '0.01'}


def validate(obj):
    if not isinstance(obj, dict) or obj.get('type') != 'FeatureCollection':
        raise ValueError('Census response is not GeoJSON FeatureCollection')
    items = obj.get('features')
    if not isinstance(items, list) or len(items) != 1:
        raise ValueError('Expected exactly one state feature (California)')
    feature = items[0]
    props = feature.get('properties', {})
    if props.get('STATE') not in ('06', 6) and props.get('NAME') != 'California':
        raise ValueError('Returned feature is not California')
    geo = feature.get('geometry') or {}
    if geo.get('type') not in ('Polygon', 'MultiPolygon'):
        raise ValueError('Unexpected state boundary geometry')
    coords = geo.get('coordinates')
    if not isinstance(coords, list) or not coords:
        raise ValueError('No boundary coordinates')
    # Validate every geographic coordinate before embedding in dashboard HTML.
    shapes = coords if geo['type'] == 'MultiPolygon' else [coords]
    count = 0
    for polygon in shapes:
        for ring in polygon:
            if len(ring) < 4:
                raise ValueError('Invalid ring in state boundary')
            for pair in ring:
                if (not isinstance(pair, list) or len(pair) < 2 or
                        not all(isinstance(v, (int, float)) for v in pair[:2]) or
                        not (-125.5 <= pair[0] <= -113.5 and 32 <= pair[1] <= 42.5)):
                    raise ValueError('Unexpected coordinate in California boundary')
                count += 1
                if count > 100_000:
                    raise ValueError('State geometry exceeds safe point limit')
    return {'type': 'FeatureCollection', 'features': [feature],
            'source': 'US Census Bureau TIGERweb States 2026',
            'service_url': BASE}


def main():
    if OUT.exists():
        try:
            validate(json.loads(OUT.read_text(encoding='utf-8')))
            print('Existing California outline validated:', OUT)
            return 0
        except (OSError, UnicodeError, json.JSONDecodeError, ValueError):
            print('Existing California outline invalid; retrieving a fresh copy.')
    url = BASE + '?' + urlencode(PARAMS)
    request = Request(url, headers={'User-Agent':'EmberScope/0.3 educational project (California outline reference)',
                                    'Accept':'application/geo+json,application/json'})
    with urlopen(request, timeout=30) as response:
        data = response.read(5_000_001)
    if len(data) > 5_000_000:
        raise ValueError('Unexpectedly large Census GeoJSON response')
    obj = validate(json.loads(data.decode('utf-8-sig')))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    tmp = OUT.with_suffix('.geojson.tmp')
    tmp.write_text(json.dumps(obj, separators=(',', ':')), encoding='utf-8')
    tmp.replace(OUT)
    print('Saved locally cached California outline:', OUT)
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except Exception as e:
        print(f'California outline unavailable: {type(e).__name__}: {e}', file=sys.stderr)
        print('The tile-free map can still display wildfire data; retry this command later.', file=sys.stderr)
        sys.exit(1)
