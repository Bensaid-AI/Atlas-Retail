"""Run or serve the local Prefect refresh. Use --root for isolated verification."""
import argparse
import json
from retail_bi.config import ROOT_DIR, config
from retail_bi.orchestration import retail_flow, serve_daily


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', default=str(ROOT_DIR), help='Output workspace root')
    parser.add_argument('--source', help='Source directory containing clean/ and dirty/')
    parser.add_argument('--api-url', default=config.api_url)
    parser.add_argument('--serve', action='store_true', help='Serve daily at 06:00 Africa/Casablanca')
    args = parser.parse_args()
    kwargs = dict(root=args.root, source=args.source, api_url=args.api_url)
    if args.serve:
        serve_daily(**kwargs)
    else:
        print(json.dumps(retail_flow(**kwargs), indent=2))


if __name__ == '__main__':
    main()
