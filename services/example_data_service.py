"""Load an explicit demo record from the bundled public WDBC dataset."""

from __future__ import annotations

import csv
import math
from pathlib import Path

from services.prediction_service import DIAGNOSTIC_FEATURES


def load_wdbc_example(data_path: str | Path | None = None) -> dict[str, str]:
    """Return the first dataset row's 30 measurements, excluding ID and label."""
    path = Path(data_path) if data_path is not None else Path(__file__).resolve().parents[1] / "data" / "wdbc.data"
    with path.open("r", newline="", encoding="utf-8") as source:
        row = next(csv.reader(source), None)
    if row is None or len(row) != 32 or row[1] not in {"B", "M"}:
        raise ValueError("The bundled WDBC example row is missing or malformed.")
    values = row[2:]
    parsed = []
    for value in values:
        number = float(value)
        if not math.isfinite(number) or number < 0:
            raise ValueError("The bundled WDBC example contains an invalid measurement.")
        parsed.append(value)
    return dict(zip(DIAGNOSTIC_FEATURES, parsed, strict=True))
