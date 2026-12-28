from __future__ import annotations

import argparse
import sys
from pathlib import Path

import uvicorn


def main() -> None:
    parser = argparse.ArgumentParser(description="Silent launcher for AI Racing Sim Coach backend")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()

    project_root = Path(__file__).resolve().parent.parent
    log_path = project_root / "data" / "backend.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)

    # Under pythonw.exe sys.stdout/sys.stderr are None; bind them cleanly to backend.log
    # so uvicorn's formatter (isatty check) never fails and all logs appear in SimHub UI.
    log_file = open(log_path, "w", encoding="utf-8", buffering=1)
    if sys.stdout is None:
        sys.stdout = log_file
    if sys.stderr is None:
        sys.stderr = log_file

    try:
        uvicorn.run(
            "app.main:app",
            host=args.host,
            port=args.port,
            access_log=False,
            log_level="info",
            use_colors=False,
        )
    except Exception:
        import traceback

        traceback.print_exc(file=log_file)
        log_file.flush()
        raise


if __name__ == "__main__":
    main()
