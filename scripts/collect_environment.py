"""Create an offline snapshot for EmberScope's Fire & Environment tab."""
from pathlib import Path
import argparse
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.environment.sources import collect_snapshot, save_snapshot


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=ROOT / 'live' / 'california_sources' / 'environment' / 'snapshot.json')
    args = parser.parse_args()
    snapshot = collect_snapshot()
    save_snapshot(args.output, snapshot)
    print('EmberScope fire/environment snapshot:', args.output)
    for name, source in snapshot['feeds'].items():
        print(f"  {name}: {source['status']} — {source['detail']}")
    print('Source errors are recorded; unavailable results are not treated as zero active fires.')


if __name__ == '__main__':
    main()
