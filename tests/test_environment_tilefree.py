"""Regression tests for self-contained fire map after tile blocking."""
import json
import tempfile
import unittest
from pathlib import Path

from src.environment.map_view import build_fire_map, _add_california_outline
import plotly.graph_objects as go


class TileFreeMapTests(unittest.TestCase):
    def test_map_style_makes_no_tile_requests(self):
        with tempfile.TemporaryDirectory() as tmp:
            html, groups, notes = build_fire_map({'NASA FIRMS': {'features': [
                {'longitude':-118.2,'latitude':34.1,'title':'thermal anomaly'}]}},
                Path(tmp) / 'live/california_sources/environment/snapshot.json')
            self.assertIn('EmberScope-fire-env-offline-svg', html)
            self.assertNotIn('open-street-map', html)
            self.assertIn('NASA FIRMS', groups)

    def test_local_boundary_does_not_change_switch_indices(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root/'data/reference/california_outline.geojson'
            path.parent.mkdir(parents=True)
            coords = [[[-124.0,40.0], [-120.0,40.0], [-120.0,34.0],[-124.0,40.0]]]
            path.write_text(json.dumps({'type':'FeatureCollection','features':[{'properties':{'STATE':'06','NAME':'California'},'geometry':{'type':'Polygon','coordinates':coords}}]}))
            snap=root/'live/california_sources/environment/snapshot.json'
            fig=go.Figure()
            self.assertTrue(_add_california_outline(fig, snap))
            html, groups, notes=build_fire_map({'NASA FIRMS': {'features': [
                {'longitude':-119.0,'latitude':37.0,'title':'detection'}]}},snap)
            self.assertEqual(groups['NASA FIRMS'], [1])
            self.assertIn('California border (U.S. Census)', html)

if __name__ == '__main__':
    unittest.main()
