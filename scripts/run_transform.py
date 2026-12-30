"""Validate an existing raw snapshot without publishing a warehouse."""
import argparse
from pathlib import Path
from retail_bi.config import ROOT_DIR
from retail_bi.locking import exclusive_lock
from retail_bi.pipeline import create_context, transform_stage, validate_stage, record_failure


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', default=str(ROOT_DIR))
    parser.add_argument('--raw-run', type=Path)
    args = parser.parse_args()
    ctx = create_context(args.root)
    with exclusive_lock(ctx.root / 'warehouse/.etl.lock'):
        runs = sorted(p.parent for p in (ctx.root / 'data/raw').glob('*/metadata.json')
                      if not p.parent.name.endswith('_pending'))
        raw = args.raw_run or (runs[-1] if runs else None)
        if raw is None:
            raise SystemExit('No complete raw snapshot. Run scripts/run_extraction.py first.')
        try:
            result, tables = transform_stage(ctx, raw)
            print(validate_stage(ctx, raw, result, tables))
            print('Validation complete; warehouse unchanged. Use run_etl.py for a full refresh.')
        except Exception as exc:
            record_failure(ctx, exc)
            raise


if __name__ == '__main__':
    main()
