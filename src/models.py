
from dataclasses import dataclass
from datetime import date
from typing import Optional


@dataclass(frozen=True)
class Reaction:
    pt: str        # MedDRA Preferred Term as given — no SOC field exists in this dataset
    outcome: str   # e.g. "recovered/resolved", "unknown"


@dataclass(frozen=True)
class DrugEntry:
    name: str
    role: str      # "suspect" | "concomitant" | "interacting" | "unknown"


@dataclass(frozen=True)
class Case:
    safetyreportid: str
    version: int
    receivedate: date
    country: Optional[str]
    sex: Optional[str]
    age_years: Optional[float]
    age_group: str
    serious: bool
    seriousness_flags: dict
    expedited: bool
    reactions: tuple            # tuple[Reaction, ...]
    drugs: tuple                # tuple[DrugEntry, ...]
    source_row_indices: tuple   # original CSV row indices — traceability back to raw data
    dedup_note: Optional[str]   # non-None if this case needed manual dedup judgment -> human review