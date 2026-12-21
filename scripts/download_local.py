"""Download AEMO dispatch files to a local folder.

Use this when your Databricks workspace can't reach nemweb (for example
Databricks Free Edition, which only allows a short list of outbound sites).
Then upload the folder to the landing volume:

    python scripts/download_local.py --out data/landing/dispatchis --max-files 50
    databricks fs cp -r data/landing/dispatchis dbfs:/Volumes/aemo/landing/nemweb/dispatchis
"""

import argparse
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from aemo_lakehouse import nemweb  # noqa: E402


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--out", default="data/landing/dispatchis")
    p.add_argument("--max-files", type=int, default=50, help="0 = no limit")
    args = p.parse_args()
    written = nemweb.sync_current_dispatchis(args.out, max_files=args.max_files or None)
    print(f"Wrote {len(written)} new CSV files to {args.out}")


if __name__ == "__main__":
    main()
