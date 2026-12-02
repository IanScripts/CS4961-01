"""Offline tests for geographic map geometry, data provenance, and controls."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.environment.sources import feature_points, query_elevation
from src.environment.map_view import build_fire_map, layer_controls, read_station_catalog
from src.environment.dashboard import add_environment_tab


POLYGON = {'type': 'Polygon', 'coordinates': [[
    [-118.5, 34.1], [-118.2, 34.1], [-118.2, 34.5],
    [-118.5, 34.5], [-118.5, 34.1],
]]}


class MapUpgradeTests(unittest.TestCase):
    def test_polygon_retains_source_outline(self):
        input_data = {'type': 'FeatureCollection', 'features': [
            {'type': 'Feature', 'properties': {'poly_IncidentName': 'Example Fire'},
             'geometry': POLYGON}]}
        item = feature_points(input_data, 'NIFC')[0]
        self.assertEqual(item['shape']['type'], 'Polygon')
        self.assertEqual(item['shape']['coordinates'][0][0], [-118.5, 34.1])
        self.assertEqual(item['geometry'], 'approximate polygon center')

    def test_multipolygon_geometry_survives(self):
        obj = {'type': 'FeatureCollection', 'features': [
            {'properties': {}, 'geometry': {'type': 'MultiPolygon',
                'coordinates': [POLYGON['coordinates'], POLYGON['coordinates']]}}]}
        self.assertEqual(len(feature_points(obj, 'CAL')[0]['shape']['coordinates']), 2)

    def test_legacy_features_render_as_points_without_false_shapes(self):
        with tempfile.TemporaryDirectory() as tmp:
            html, groups, notes = build_fire_map({'NIFC current perimeters': {
                'features': [{'latitude': 34.1, 'longitude': -118.5, 'title': 'legacy'}]}},
                Path(tmp) / 'snapshot.json')
            self.assertIn('\"type\":\"scatter\"', html.lower())
            self.assertNotIn('choroplethmap', html.lower())
            self.assertTrue(any('recollect' in item for item in notes))
            self.assertIn('NIFC current perimeters', groups)

    def test_real_polygon_and_firms_have_distinct_layers(self):
        feeds = {'NIFC current perimeters': {'features': [
                     {'title': 'Test polygon', 'shape': POLYGON,
                      'latitude': 34.2, 'longitude': -118.4}]},
                 'NASA FIRMS': {'features': [
                     {'title': 'thermal anomaly', 'latitude': 34.4, 'longitude': -118.3}]}}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'live/california_sources/environment/snapshot.json'
            html, groups, notes = build_fire_map(feeds, path)
            self.assertIn('Source perimeter outline', html)
            self.assertIn('\"type\":\"scatter\"', html.lower())
            self.assertIn('EmberScope-fire-env-offline-svg', html)
            self.assertEqual(len(groups['NIFC current perimeters']), 1)
            self.assertEqual(len(groups['NASA FIRMS']), 1)
            controls = layer_controls(groups)
            self.assertIn('data-fire-layer', controls)
            self.assertIn('Plotly.restyle', controls)

    def test_stations_catalog_read_without_live_api(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            csv_path = root / 'data/reference/iem_california_station_catalog.csv'
            csv_path.parent.mkdir(parents=True)
            csv_path.write_text('station_id,latitude,longitude\\nLAX,33.94,-118.4\\nBUR,34.20,-118.35\\n'.replace('\\n', '\n'))
            snapshot_path = root / 'live/california_sources/environment/snapshot.json'
            records = read_station_catalog(snapshot_path)
            self.assertEqual(len(records), 2)
            html, groups, _ = build_fire_map({}, snapshot_path)
            self.assertIn('IEM weather stations', groups)
            self.assertIn('legendonly', html)

    def test_usgs_string_elevation_retained(self):
        with patch('src.environment.sources.read_json', return_value={'value': '258.81'}):
            self.assertEqual(query_elevation(33.9, -117.4), 258.8)

    def test_environment_tab_idempotent_and_no_secrets(self):
        with tempfile.TemporaryDirectory() as tmp:
            snapshot_path = Path(tmp) / 'live/california_sources/environment/snapshot.json'
            snapshot_path.parent.mkdir(parents=True)
            snapshot_path.write_text(json.dumps({'schema_version': 1,
                'retrieved_utc': '2026-12-02T11:00:00+00:00',
                'feeds': {'NASA FIRMS': {'status': 'ok', 'features': [
                    {'longitude': -119, 'latitude': 36, 'title': 'sample detection'}]}}}))
            original = ('<button type="button" role="tab" aria-selected="false" data-panel="sources">Sources</button>'
                        '<section class="tab" id="panel-sources" role="tabpanel">Sources</section>')
            html = add_environment_tab(original, snapshot_path)
            self.assertIn('panel-environment', html)
            self.assertIn('environment-layer-controls', html)
            self.assertNotIn('NASA_FIRMS_MAP_KEY=', html)
            self.assertEqual(add_environment_tab(html, snapshot_path), html)

    def test_polygon_display_geometry_is_bounded(self):
        # Bound HTML size without substituting fake square buffers for perimeters.
        large = [[-120.0 + i * 0.00001, 36.0 + (i % 9) * 0.0001]
                 for i in range(6000)]
        obj = {'type': 'FeatureCollection', 'features': [
            {'properties': {}, 'geometry': {'type': 'Polygon',
                                           'coordinates': [large]}}]}
        records = feature_points(obj, 'sample')
        self.assertEqual(len(records), 1)
        self.assertLessEqual(len(records[0]['shape']['coordinates'][0]), 601)
        self.assertEqual(records[0]['shape']['coordinates'][0][0],
                         records[0]['shape']['coordinates'][0][-1])

    def test_failed_firms_does_not_leak_key_in_snapshot(self):
        # Even an upstream exception containing an API URL must be redacted.
        from src.environment.sources import collect_snapshot
        secret = 'ABCDEF12345678901234567890ABCDEF'
        with patch.dict('os.environ', {'NASA_FIRMS_MAP_KEY': secret}, clear=True), \
             patch('src.environment.sources.query_arcgis', return_value=[]), \
             patch('src.environment.sources.fetch_calfire_history', return_value={'features': []}), \
             patch('src.environment.sources.fetch_firms', side_effect=RuntimeError('URL includes ' + secret)):
            snap = collect_snapshot(points={})
        self.assertNotIn(secret, json.dumps(snap))
        self.assertIn('[REDACTED]', snap['feeds']['NASA FIRMS']['detail'])


if __name__ == '__main__':
    unittest.main()
