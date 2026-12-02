"""Guarded, idempotent integration into the existing EmberScope HTML builder.

Run once from project root: py scripts/install_environment_tab.py
"""
from __future__ import annotations

import ast
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / 'scripts' / 'build_unified_dashboard.py'
IMPORT_ANCHOR = 'from src.dashboard.iem_daily_views import statewide_explorer_html'
BUILD_ANCHOR = '    args.output.parent.mkdir(parents=True,exist_ok=True)'
IMPORT_LINE = 'from src.environment.dashboard import add_environment_tab\n'
COLLECT_LINE = ('    html=add_environment_tab(html, ROOT / "live" / "california_sources" '
                '/ "environment" / "snapshot.json")\n')


def patch_text(original: str) -> str:
    if IMPORT_LINE.strip() in original and COLLECT_LINE.strip() in original:
        return original
    if IMPORT_LINE.strip() in original or COLLECT_LINE.strip() in original:
        raise ValueError('Partial environment integration detected; refusing unsafe re-patch')
    if original.count(IMPORT_ANCHOR) != 1 or original.count(BUILD_ANCHOR) != 1:
        raise ValueError('Unknown builder structure; no files modified')
    # Insert before the dashboard builder's write step, after all placeholders are substituted.
    lines = original.splitlines(keepends=True)
    i = next(i for i, l in enumerate(lines) if IMPORT_ANCHOR in l)
    lines.insert(i + 1, IMPORT_LINE)
    original = ''.join(lines)
    original = original.replace(BUILD_ANCHOR, COLLECT_LINE + BUILD_ANCHOR, 1)
    ast.parse(original)
    return original


def main():
    original = TARGET.read_text(encoding='utf-8')
    updated = patch_text(original)
    if updated == original:
        print('EmberScope Fire & Environment integration already installed.')
        return
    backup_dir = ROOT / 'live' / 'backups'
    backup_dir.mkdir(parents=True, exist_ok=True)
    backup = backup_dir / ('build_unified_dashboard.before_environment_'
                           + datetime.now().strftime('%Y%m%d_%H%M%S') + '.py')
    backup.write_text(original, encoding='utf-8')
    TARGET.write_text(updated, encoding='utf-8')
    print('Installed EmberScope Fire & Environment tab into:', TARGET)
    print('Backup:', backup)


if __name__ == '__main__':
    main()
