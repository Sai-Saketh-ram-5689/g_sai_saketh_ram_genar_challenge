

import csv
import itertools
from collections import defaultdict
from datetime import datetime
from typing import Optional

from models import Case, Reaction, DrugEntry

CSV_PATH = "Bisoprolol_icsr_sample_1068rows (1).csv"

AGE_BUCKETS = [
    (0, 17, "Pediatric (0-17)"),
    (18, 44, "Adult (18-44)"),
    (45, 64, "Middle age (45-64)"),
    (65, 74, "Elderly (65-74)"),
    (75, 200, "Elderly (75+)"),
]


def bucket_age(age_years: Optional[float]) -> str:
    if age_years is None:
        return "Unknown"
    for lo, hi, label in AGE_BUCKETS:
        if lo <= age_years <= hi:
            return label
    return "Unknown"


def _split(value: str) -> list:
    """Split a comma-packed CSV cell into stripped parts. Empty -> []."""
    if not value:
        return []
    return [v.strip() for v in value.split(",")]


def _parse_reactions(pt_raw: str, outcome_raw: str, report_id: str) -> tuple:
    pts = _split(pt_raw)
    outcomes = _split(outcome_raw)
    if len(pts) != len(outcomes):
        # ~6/1068 rows have this mismatch. Rather than guess an alignment,
        # pair what we can and mark the rest unknown — explicit beats a
        # silently wrong pairing.
        print(f"  [warn] case {report_id}: reaction/outcome count mismatch "
              f"({len(pts)} vs {len(outcomes)}) — outcomes padded as 'unknown'")
    paired = itertools.zip_longest(pts, outcomes, fillvalue="unknown")
    return tuple(Reaction(pt=pt, outcome=outcome) for pt, outcome in paired if pt)


def _parse_drugs(name_raw: str, role_raw: str) -> tuple:
    names = _split(name_raw)
    roles = _split(role_raw)
    paired = itertools.zip_longest(names, roles, fillvalue="unknown")
    return tuple(DrugEntry(name=n, role=r) for n, r in paired if n)


def _parse_age(age_raw: str, unit_raw: str, report_id: str) -> Optional[float]:
    if not age_raw:
        return None
    if unit_raw and unit_raw.strip().lower() != "year":
        # Only 'year' is converted for now; month/week/day units are flagged
        # rather than silently mis-scaled.
        print(f"  [warn] case {report_id}: age unit '{unit_raw}' != year — treated as unknown")
        return None
    try:
        return float(age_raw)
    except ValueError:
        return None


def _build_case(rows: list, dedup_note: Optional[str]) -> Case:
    """rows: all raw CSV rows for one safetyreportid; rows[-1] is canonical."""
    canonical = rows[-1]
    report_id = canonical["safetyreportid"]

    receivedate = datetime.strptime(canonical["receivedate"], "%Y%m%d").date()
    seriousness_flags = {
        "death": canonical["seriousnessdeath"] == "yes",
        "lifethreatening": canonical["seriousnesslifethreatening"] == "yes",
        "hospitalization": canonical["seriousnesshospitalization"] == "yes",
        "disabling": canonical["seriousnessdisabling"] == "yes",
        "congenitalanomali": canonical["seriousnesscongenitalanomali"] == "yes",
        "other": canonical["seriousnessother"] == "yes",
    }
    age_years = _parse_age(canonical.get("patient_patientonsetage"),
                            canonical.get("patient_patientonsetageunit"), report_id)

    return Case(
        safetyreportid=report_id,
        version=int(canonical.get("safetyreportversion") or 1),
        receivedate=receivedate,
        country=canonical.get("occurcountry") or None,
        sex=canonical.get("patient_patientsex") or None,
        age_years=age_years,
        age_group=bucket_age(age_years),
        serious=canonical["serious"] == "serious",
        seriousness_flags=seriousness_flags,
        expedited=canonical["fulfillexpeditecriteria"] == "yes",
        reactions=_parse_reactions(canonical["patient_reaction_reactionmeddrapt"],
                                    canonical["patient_reaction_reactionoutcome"], report_id),
        drugs=_parse_drugs(canonical["patient_drug_medicinalproduct"],
                            canonical["patient_drug_drugcharacterization"]),
        source_row_indices=tuple(r["_row_index"] for r in rows),
        dedup_note=dedup_note,
    )


def load_cases(csv_path: str = CSV_PATH) -> list:
    with open(csv_path, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    for i, row in enumerate(rows):
        row["_row_index"] = i

    grouped = defaultdict(list)
    for row in rows:
        grouped[row["safetyreportid"]].append(row)

    cases = []
    multi_row_cases = 0
    for report_id, group in grouped.items():
        dedup_note = None
        if len(group) > 1:
            multi_row_cases += 1
            versions = [int(r.get("safetyreportversion") or 1) for r in group]
            if len(set(versions)) > 1:
                # Genuine version history — keep the latest version, drop earlier ones.
                group = sorted(group, key=lambda r: int(r.get("safetyreportversion") or 1))
                dedup_note = f"Multiple versions {versions}; kept v{group[-1].get('safetyreportversion')}"
                print(f"  [dedup] case {report_id}: {dedup_note}")
            else:
                # Same version, differing reaction payloads (e.g. case 24969537) —
                # the data alone can't say which is authoritative. Conservative
                # choice: keep the row with the more complete (longer) reaction
                # list, and flag the case for human review rather than guessing.
                group = sorted(group, key=lambda r: len(_split(r["patient_reaction_reactionmeddrapt"])))
                dedup_note = (f"{len(group)} rows, same version {versions[0]}, "
                              f"differing reaction lists — kept longer list, needs human review")
                print(f"  [dedup] case {report_id}: {dedup_note}")
        cases.append(_build_case(group, dedup_note))

    print(f"\nLoaded {len(rows)} rows -> {len(cases)} cases ({multi_row_cases} needed dedup)")
    return cases


if __name__ == "__main__":
    cases = load_cases()
    flagged = [c for c in cases if c.dedup_note]
    print(f"\n{len(flagged)} cases flagged for human review due to dedup ambiguity.")