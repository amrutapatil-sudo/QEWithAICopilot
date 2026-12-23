from __future__ import annotations

import argparse
from pathlib import Path

from app.sdlc_ai.artifact_builder import create_archive


def main() -> int:
    parser = argparse.ArgumentParser(description="Build a sanitized bookstore project archive.")
    parser.add_argument("--output", required=True, help="Destination under app/sdlc_ai/reports/runs.")
    parser.add_argument("--timeout-seconds", type=float, default=120)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[3]
    relative_output = Path(args.output)
    if relative_output.is_absolute():
        parser.error("--output must be a repository-relative path.")
    path, digest = create_archive(root, root / relative_output, args.timeout_seconds)
    print(f"Built {path} (sha256={digest})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
