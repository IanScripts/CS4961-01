"""Regression tests: standard browser scatter, no MapLibre blank screens or tile calls."""
import json
from pathlib import Path
import tempfile
import unittest

from src.environment.map_view import build_fire_map, layer_controls

POLYGON = {'type': 'Polygon', 'coordinates': [[
    [-118.4, 34.1], [-118.0, 34.1], [-118.0, 34.5], [-118.4, 34.1]
]]}


class BrowserCompatibleOfflineMapTests(unittest.TestCase):
    def test_standard_scatter_and_no_remote_basemap(self):
        feeds = {
            'NASA FIRMS': {'features': [{'longitude': -118.2, 'latitude': 34.2, 'title': 'hotspot'}]},
            'NIFC current perimeters': {'features': [{'title': 'Test fire', 'shape': POLYGON}]},
        }
        with tempfile.TemporaryDirectory() as tmp:
            html, groups, notes = build_fire_map(feeds, Path(tmp) / 'live/california_sources/environment/snapshot.json')
            self.assertIn('"type":"scatter"', html)
            for invalid in ('"type":"scattermap"', 'choroplethmap', 'open-street-map', 'maplibre', 'https://'):
                self.assertNotIn(invalid, html.lower())
            self.assertIn('Source perimeter outline', html)
            self.assertEqual(len(groups['NASA FIRMS']), 1)
            self.assertEqual(len(groups['NIFC current perimeters']), 1)
            self.assertNotEqual(groups['NASA FIRMS'], groups['NIFC current perimeters'])
            self.assertIn('Plotly.restyle', layer_controls(groups))

    def test_outline_is_drawn_from_cached_census_geometry(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / 'data/reference/california_outline.geojson'
            path.parent.mkdir(parents=True)
            path.write_text(json.dumps({'type': 'FeatureCollection', 'features': [{
                'properties': {'STATE': '06', 'NAME': 'California'},
                'geometry': {'type': 'Polygon', 'coordinates': [[
                    [-124., 40.], [-120., 40.], [-120., 34.], [-124., 40.]
                ]]}}]}), encoding='utf-8')
            snap = root / 'live/california_sources/environment/snapshot.json'
            html, groups, notes = build_fire_map({'NASA FIRMS': {'features': [
                {'longitude': -119, 'latitude': 37}]}}, snap)
            self.assertIn('California border (U.S. Census)', html)
            self.assertNotIn('California border not cached', str(notes))
            self.assertEqual(groups['NASA FIRMS'], [1])

    def test_missing_outline_is_clearly_labeled_and_does_not_hide_points(self):
        with tempfile.TemporaryDirectory() as tmp:
            html, groups, notes = build_fire_map({'NASA FIRMS': {'features': [
                {'longitude': -119, 'latitude': 37}]}}, Path(tmp)/'live/california_sources/environment/snapshot.json')
            self.assertTrue(any('search envelope' in n for n in notes))
            self.assertIn('NASA FIRMS', groups)
            self.assertIn('"type":"scatter"', html)

if __name__ == '__main__':
    unittest.main()
