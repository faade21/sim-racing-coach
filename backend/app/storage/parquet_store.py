from __future__ import annotations

from pathlib import Path
from typing import Optional

import pandas as pd

from app.config import settings


def save_lap_trace(session_id: int, lap_number: int, df: pd.DataFrame, laps_dir: Optional[Path] = None) -> Path:
    target_dir = laps_dir or settings.laps_dir
    target_dir.mkdir(parents=True, exist_ok=True)
    path = target_dir / f"session_{session_id}_lap_{lap_number:03d}.parquet"
    if path.exists():
        suffix = 2
        while True:
            candidate = target_dir / f"session_{session_id}_lap_{lap_number:03d}_{suffix}.parquet"
            if not candidate.exists():
                path = candidate
                break
            suffix += 1
    df.to_parquet(path, index=False, engine="pyarrow")
    return path


def resolve_lap_trace_path(parquet_path: str | Path, laps_dir: Optional[Path] = None) -> Path:
    """
    Resolves a stored parquet_path portably across Windows <-> Linux/Docker migrations.
    If the stored absolute path does not exist on the current host, falls back to
    `settings.laps_dir / basename` handling both Windows backslashes and POSIX slashes.
    """
    raw = str(parquet_path or "").strip()
    p = Path(raw)
    if p.exists():
        return p
    fname = raw.replace("\\", "/").rsplit("/", 1)[-1]
    if fname:
        candidate = (laps_dir or settings.laps_dir) / fname
        if candidate.exists():
            return candidate
    return p


def load_lap_trace(parquet_path: str | Path, laps_dir: Optional[Path] = None) -> pd.DataFrame:
    resolved = resolve_lap_trace_path(parquet_path, laps_dir=laps_dir)
    return pd.read_parquet(resolved, engine="pyarrow")
