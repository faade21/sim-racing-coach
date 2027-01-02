from __future__ import annotations

import json
import os

from app.config import PROJECT_ROOT

DEFAULT_APP_VERSION = "1.0.0-alpha.4"


def get_app_version() -> str:
    env_ver = (os.environ.get("APP_VERSION") or "").strip()
    if env_ver:
        return env_ver
    pkg_json = PROJECT_ROOT / "frontend" / "package.json"
    if pkg_json.exists():
        try:
            data = json.loads(pkg_json.read_text(encoding="utf-8"))
            ver = str(data.get("version") or "").strip()
            if ver:
                return ver
        except Exception:
            pass
    return DEFAULT_APP_VERSION


def get_build_info() -> dict[str, str]:
    version = get_app_version()
    build_number = (os.environ.get("APP_BUILD_NUMBER") or "").strip()
    git_sha = (os.environ.get("APP_GIT_SHA") or "").strip()[:7]
    build_time = (os.environ.get("APP_BUILD_TIME") or "").strip()
    display = f"v{version} · #{build_number}" if build_number else f"v{version} · dev"
    return {
        "version": version,
        "build_number": build_number,
        "git_sha": git_sha,
        "build_time": build_time,
        "display": display,
    }
