"""Offline, no-secret contract tests for LANDFIRE & post-2026 AirNow adapters."""
import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.environment import landfire_overlay as lf
from src.environment import airnow_observations as aq
from scripts import install_landfire_airnow as installer

PNG = lf.PNG_MAGIC + b'pngmockbytes' * 20
CAPS = (b'<WMS_Capabilities><Capability><Layer><Title>All</Title><Layer>'
        b'<Name>conus_2024:LF2024_FBFM40_CONUS</Name></Layer>'
        b'<Layer><Name>conus_2024:LF2024_EVT_CONUS</Name></Layer>'
        b'</Layer></Capability></WMS_Capabilities>')

class LandfireIntegrationTests(unittest.TestCase):
    def test_discover_from_capabilities(self):
        self.assertEqual(lf.choose_fbfm40_layer(CAPS, 2024),
                         'conus_2024:LF2024_FBFM40_CONUS')
    def test_discovery_rejects_missing_layer(self):
        with self.assertRaises(ValueError):
            lf.choose_fbfm40_layer(b'<Root><Layer><Name>EVT</Name></Layer></Root>', 2024)
    def test_getmap_version_uses_correct_lonlat_order(self):
        _, url = lf.preview_urls(2024, 'conus_2024:LF2024_FBFM40_CONUS')
        self.assertIn('bbox=-125.0%2C32.0%2C-113.5%2C42.1', url)
        self.assertIn('version=1.1.1', url)
        self.assertIn('srs=EPSG%3A4326', url)
    def test_rejects_unsupported_year_and_invalid_image(self):
        with self.assertRaises(ValueError):
            lf.preview_urls(2031, 'FBFM40')
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(lf, 'get_bytes',side_effect=[CAPS,b'<ServiceException>not png</ServiceException>']):
                with self.assertRaises(ValueError):
                    lf.collect_preview(Path(directory))
    def test_png_metadata_roundtrip_and_corruption_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            folder=Path(directory)
            with patch.object(lf,'get_bytes',side_effect=[CAPS,PNG]):
                meta=lf.collect_preview(folder)
            self.assertEqual(meta['product'],'FBFM40')
            self.assertEqual(lf.load_preview(folder)[1],PNG)
            self.assertEqual(lf.landfire_feed(folder)['status'],'cached_preview')
            (folder/meta['filename']).write_bytes(b'not a png')
            self.assertEqual(lf.landfire_feed(folder)['status'],'unavailable')
    def test_missing_preview_explicit(self):
        with tempfile.TemporaryDirectory() as directory:
            self.assertEqual(lf.landfire_feed(Path(directory))['status'],'download_needed')

class AirnowIntegrationTests(unittest.TestCase):
    def test_new_schema_parses_and_legacy_schema_compatible(self):
        records=[{'parameterName':'PM2.5','nowcastAQI':87,'aqiCategoryName':'Moderate',
                  'dateObserved':'2026-12-02','hourObserved':8,'reportingArea':'Los Angeles'},
                 {'ParameterName':'O3','AQI':50,'Category':{'Name':'Good'}}]
        parsed=aq.parse_observations(records)
        self.assertEqual(len(parsed),2)
        self.assertEqual(parsed[0]['aqi'],87)
        self.assertEqual(parsed[1]['category'],'Good')
    def test_invalid_aqi_not_included(self):
        self.assertEqual(aq.parse_observations([{'parameterName':'PM2.5','AQI':'garbage'},
                                               {'parameterName':'PM2.5','AQI':-1}]),[])
    def test_without_key_status_is_needs_key(self):
        with patch.dict(os.environ,{'AIRNOW_API_KEY':''}):
            self.assertEqual(aq.airnow_feed({'LA': (34,-118)})['status'],'needs_key')
    def test_key_never_persisted_even_if_error_contains_it(self):
        with patch.dict(os.environ,{'AIRNOW_API_KEY':'my-test-secret'}):
            with patch.object(aq,'get_current_response', side_effect=Exception('bad url my-test-secret')):
                result=aq.airnow_feed({'LA': (34,-118)})
        payload=json.dumps(result)
        self.assertEqual(result['status'],'unavailable')
        self.assertNotIn('my-test-secret',payload)
        self.assertIn('[REDACTED]',payload)
    def test_airnow_reporting_area_panel_escapes_data(self):
        html=aq.airnow_panel({'AirNow air quality':{'values':{'LA':[{'pollutant':'<script>',
          'aqi':20,'category':'Good','date':'2026-12-02'}]}}})
        self.assertNotIn('<script>',html)
        self.assertIn('&lt;script&gt;',html)
        self.assertIn('reporting-area',html)

class InstallerTests(unittest.TestCase):
    def test_install_anchor_validation(self):
        with self.assertRaises(ValueError):
            installer.source_patch('unknown file structure')
    def test_import_anchor_patch(self):
        src=('from src.fire_data.fire_sources import fetch_firms, fetch_calfire_history\n'
             '    feeds["LANDFIRE vegetation & fuels"] = outcome("download_needed", "Raster tiles/products must be selected and clipped by area/version; see official data portal")\n'
             '    feeds["AirNow air quality"] = outcome("configuration_needed", "Register API access and configure a current supported observation endpoint before collecting")\n')
        new=installer.source_patch(src)
        self.assertIn('landfire_feed',new)
        self.assertIn('airnow_feed(points)',new)
    def test_map_patch_adds_raster_control_and_preserves_other_layers(self):
        old = ("import csv\nimport json\nfrom plotly.io import to_html\n"
               "LAYERS = (\n"
               "    'NASA FIRMS', 'NIFC current perimeters', 'NIFC incidents (IRWIN)',\n"
               "    'CAL FIRE historical perimeters', 'IEM weather stations',\n)\n"
               "\ndef build_fire_map(feeds: dict, snapshot_path: Path):\n"
               "    for name in LAYERS:\n"
               "        if name == 'IEM weather stations':\n            pass\n"
               "        checked = '' if name == 'IEM weather stations' else ' checked'\n"
               "          \"if(ids.length)Plotly.restyle(plot,{visible:c.checked?true:'legendonly'},ids);\"\n")
        patched = installer.map_patch(old)
        self.assertIn("'LANDFIRE FBFM40 preview'", patched)
        self.assertIn('Plotly.relayout(plot,update)', patched)
        self.assertIn('Plotly.restyle(plot',patched)

    def test_dashboard_patch_preserves_existing_table(self):
        old = ("from src.environment.map_view import build_fire_map, layer_controls\n"
               "            f'</tr></thead><tbody>{sample_rows}</tbody></table></div></article></section>')\n")
        patched=installer.dashboard_patch(old)
        self.assertIn('airnow_panel(feeds)', patched)
        self.assertIn('sample_rows', patched)

    def test_source_integrity_skips_unavailable(self):
        self.assertEqual(aq.airnow_panel({'AirNow air quality':{}}).count('No current AirNow'),1)

if __name__=='__main__': unittest.main()
