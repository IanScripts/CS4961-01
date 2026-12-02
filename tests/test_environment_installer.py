import unittest
from scripts.install_environment_tab import patch_text

class InstallerTests(unittest.TestCase):
    def test_additive_patch(self):
        src = ('from src.dashboard.iem_daily_views import statewide_explorer_html\n'
               'def main():\n    html="ok"\n    args.output.parent.mkdir(parents=True,exist_ok=True)\n')
        out = patch_text(src)
        self.assertIn('add_environment_tab(html, ROOT', out)
        self.assertEqual(patch_text(out), out)
    def test_unknown_no_change(self):
        with self.assertRaisesRegex(ValueError, 'Unknown builder structure'):
            patch_text('def main(): pass')
    def test_partial_patch_rejected(self):
        with self.assertRaisesRegex(ValueError, 'Partial'):
            patch_text('from src.environment.dashboard import add_environment_tab\n')

if __name__ == '__main__':
    unittest.main()
