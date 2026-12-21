"""The two transaction datasets and where their processed files live.

* ``ibm``: IBM AML HI-Small, ``settings.data_dir / "processed"`` (the benchmark).
* ``india``: the synthetic Indian dataset (P13), ``settings.india_data_dir / "processed"``.

Both use the same file names and the same transaction schema, and their account keys never
collide (Indian bank ids are 9001-9900, which IBM does not use in this data; dates differ too).
"""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from fraudlens.config import Settings

Dataset = Literal["ibm", "india"]
DATASETS: tuple[Dataset, ...] = ("ibm", "india")


def processed_dir(settings: Settings, dataset: Dataset = "ibm") -> Path:
    """The ``processed`` folder of ``dataset``; raises if the Indian dataset is not configured."""
    if dataset == "ibm":
        return Path(settings.data_dir) / "processed"
    if dataset == "india":
        if settings.india_data_dir is None:
            raise ValueError("FRAUDLENS_INDIA_DATA_DIR is not set")
        return Path(settings.india_data_dir) / "processed"
    raise ValueError(f"unknown dataset {dataset!r}")


def processed_dirs(settings: Settings) -> list[Path]:
    """Every configured dataset's ``processed`` folder: IBM first, then India when it exists."""
    out = [processed_dir(settings, "ibm")]
    if settings.india_data_dir is not None:
        india = processed_dir(settings, "india")
        if (india / "transactions.parquet").is_file():
            out.append(india)
    return out
