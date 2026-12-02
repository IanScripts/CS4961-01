"""Download a small offline LANDFIRE FBFM40 *map preview* (not analytical raster)."""
from pathlib import Path
import argparse
import sys
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.environment.landfire_overlay import collect_preview


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--year', type=int, choices=[2024, 2025], default=2024)
    parser.add_argument('--width', type=int, default=960)
    parser.add_argument('--height', type=int, default=840)
    parser.add_argument('--output-dir', type=Path,
                        default=ROOT/'live/california_sources/environment/landfire')
    args=parser.parse_args()
    try:
        result=collect_preview(args.output_dir,year=args.year,width=args.width,height=args.height)
    except Exception as exc:
        raise SystemExit(f'LANDFIRE preview unavailable ({type(exc).__name__}: {exc}). '
                         'No zero-filled or invented raster will be saved.')
    print('LANDFIRE WMS preview saved:',args.output_dir/result['filename'])
    print('Version:',result['year'],'Product:',result['product'],'Layer:',result['layer'])
    print('Styled image only: NOT raw raster values suitable for ML or fuel calculations.')

if __name__=='__main__':
    main()
