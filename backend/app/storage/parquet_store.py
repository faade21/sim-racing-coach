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


def load_lap_trace(parquet_path: str | Path) -> pd.DataFrame:
    return pd.read_parquet(Path(parquet_path), engine="pyarrow")
