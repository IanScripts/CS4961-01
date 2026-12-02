import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.environment.sources import feature_points, query_usdm, collect_snapshot, save_snapshot
from src.environment.dashboard import add_environment_tab


class EnvironmentTests(unittest.TestCase):
    def test_points_and_polygon_centers_distinguished(self):
        obj = {"type": "FeatureCollection", "features": [
            {"geometry": {"type": "Point", "coordinates": [-118.2, 34.1]}, "properties": {"attr_IncidentName": "A"}},
            {"geometry": {"type": "Polygon", "coordinates": [[[-118,34], [-117,34], [-117,35], [-118,34]]]}, "properties": {"poly_IncidentName": "B"}}]}
        data = feature_points(obj, 'test')
        self.assertEqual(len(data), 2)
        self.assertEqual(data[1]['geometry'], 'approximate polygon center')

    def test_unexpected_geojson_rejected(self):
        with self.assertRaises(ValueError):
            feature_points({'features': []}, 'test')

    def test_missing_key_and_failed_feeds_are_explicit(self):
        with patch.dict('os.environ', {}, clear=True), \
             patch('src.environment.sources.query_arcgis', side_effect=TimeoutError('offline')), \
             patch('src.environment.sources.fetch_calfire_history', side_effect=TimeoutError('offline')), \
             patch('src.environment.landfire_overlay.load_preview', return_value=None):
            snap = collect_snapshot(points={})
        self.assertEqual(snap['feeds']['NASA FIRMS']['status'], 'needs_key')
        self.assertEqual(snap['feeds']['NIFC incidents (IRWIN)']['status'], 'unavailable')
        self.assertEqual(snap['feeds']['LANDFIRE vegetation & fuels']['status'], 'download_needed')

    def test_drought_no_polygon_explicit(self):
        with patch('src.environment.sources.read_json', return_value={'features': []}):
            self.assertIn('Outside classified', query_usdm(34, -118))

    def test_snapshot_roundtrip_and_dashboard(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'snapshot.json'
            snapshot = {'schema_version': 1, 'retrieved_utc': '2026-12-02T10:00:00Z',
                        'feeds': {'NASA FIRMS': {'status': 'needs_key', 'detail': 'Missing key', 'features': []}}}
            save_snapshot(path, snapshot)
            self.assertEqual(json.loads(path.read_text())['schema_version'], 1)
            html = ('<button type="button" role="tab" aria-selected="false" data-panel="sources">Sources</button>'
                    '<section class="tab" id="panel-sources" role="tabpanel">Sources</section>')
            added = add_environment_tab(html, path)
            self.assertIn('panel-environment', added)
            self.assertIn('needs_key', added)
            self.assertEqual(add_environment_tab(added, path), added)

    def test_unsupported_builder_rejected(self):
        with self.assertRaises(ValueError):
            add_environment_tab('<html/>', Path('does-not-exist'))

    def test_snapshot_bad_schema_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'snapshot.json'
            path.write_text('{"schema_version": 2}')
            with self.assertRaises(ValueError):
                add_environment_tab('<button type="button" role="tab" aria-selected="false" data-panel="sources">Sources</button><section class="tab" id="panel-sources" role="tabpanel"></section>', path)


if __name__ == '__main__':
    unittest.main()
