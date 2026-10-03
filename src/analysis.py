

from collections import Counter, defaultdict
from typing import List

from models import Case


# ---------------------------------------------------------------------------
# Case volume
# ---------------------------------------------------------------------------

def total_cases(cases: List[Case]) -> int:
    """Definition: count of unique deduplicated cases.
    Source: len(cases) post-dedup (see data_loader.load_cases).
    """
    return len(cases)


def serious_breakdown(cases: List[Case]) -> dict:
    """Definition: cases split by the top-level 'serious' flag.
    Source field: Case.serious (derived from CSV 'serious' column).
    Validation: serious + non_serious must equal total_cases exactly.
    """
    serious = sum(1 for c in cases if c.serious)
    non_serious = len(cases) - serious
    result = {
        "total": len(cases),
        "serious": serious,
        "non_serious": non_serious,
        "serious_pct": round(100 * serious / len(cases), 1) if cases else 0.0,
    }
    assert result["serious"] + result["non_serious"] == result["total"], \
        "serious + non_serious must equal total_cases"
    return result


def seriousness_reason_breakdown(cases: List[Case]) -> dict:
    """Definition: count of cases meeting EACH seriousness sub-criterion.
    Source field: Case.seriousness_flags (death/lifethreatening/etc).
    Note: NOT mutually exclusive — one case can trip multiple flags,
    so these counts will not sum to total serious cases. Documented
    here so nobody downstream treats this as a partition by mistake.
    """
    counts = Counter()
    for c in cases:
        for reason, flag in c.seriousness_flags.items():
            if flag:
                counts[reason] += 1
    return dict(counts)


def expedited_breakdown(cases: List[Case]) -> dict:
    """Definition: cases flagged as meeting expedited (15-day alert) criteria.
    Source field: Case.expedited (CSV 'fulfillexpeditecriteria').
    """
    expedited = sum(1 for c in cases if c.expedited)
    return {"total": len(cases), "expedited": expedited,
            "expedited_pct": round(100 * expedited / len(cases), 1) if cases else 0.0}


# ---------------------------------------------------------------------------
# Demographics
# ---------------------------------------------------------------------------

def age_group_breakdown(cases: List[Case]) -> dict:
    """Definition: case count per age bucket (see data_loader.AGE_BUCKETS).
    Source field: Case.age_group (derived from patient_patientonsetage).
    Validation: bucket counts must sum to total_cases (Unknown included).
    """
    counts = Counter(c.age_group for c in cases)
    assert sum(counts.values()) == len(cases)
    return dict(counts)


def sex_breakdown(cases: List[Case]) -> dict:
    """Source field: Case.sex (CSV patient_patientsex). None -> 'unknown'."""
    counts = Counter(c.sex or "unknown" for c in cases)
    assert sum(counts.values()) == len(cases)
    return dict(counts)


def country_breakdown(cases: List[Case], top_n: int = 10) -> dict:
    """Source field: Case.country (CSV occurcountry — see data_loader note
    on the two-country-fields decision). Returns top_n + an 'other' bucket
    so the total is always traceable to total_cases.
    """
    counts = Counter(c.country or "unknown" for c in cases)
    top = counts.most_common(top_n)
    other_total = sum(counts.values()) - sum(v for _, v in top)
    result = dict(top)
    if other_total:
        result["other"] = other_total
    return result


# ---------------------------------------------------------------------------
# Reactions
# ---------------------------------------------------------------------------

def top_reactions(cases: List[Case], top_n: int = 15, serious_only: bool = False) -> list:
    """Definition: most frequently reported reaction Preferred Terms.
    Unit of analysis: CASE-level, not reaction-row-level — a case
    reporting 'Bradycardia' three times in its own reaction list counts
    ONCE for that case. This matches how the challenge's worked example
    phrases counts ('X cases reported reaction Y'), not raw row tallies.
    Source field: Case.reactions[].pt.
    """
    counts = Counter()
    for c in cases:
        if serious_only and not c.serious:
            continue
        pts_in_case = {r.pt for r in c.reactions}  # dedupe within-case
        for pt in pts_in_case:
            counts[pt] += 1
    return counts.most_common(top_n)


def outcome_distribution(cases: List[Case]) -> dict:
    """Definition: distribution of reported outcomes, at the REACTION
    level (a case with 3 reactions can have 3 different outcomes, so
    this is not a per-case count). Documented explicitly because
    'Outcomes' could be read either way — this is the deliberate choice.
    Source field: Reaction.outcome.
    """
    counts = Counter()
    for c in cases:
        for r in c.reactions:
            counts[r.outcome] += 1
    return dict(counts)


# ---------------------------------------------------------------------------
# Time trend
# ---------------------------------------------------------------------------

def monthly_trend(cases: List[Case]) -> list:
    """Definition: case volume and serious-case volume per calendar month
    of receivedate, across the reporting period. Sorted chronologically.
    Source field: Case.receivedate.
    """
    monthly = defaultdict(lambda: {"total": 0, "serious": 0})
    for c in cases:
        key = c.receivedate.strftime("%Y-%m")
        monthly[key]["total"] += 1
        if c.serious:
            monthly[key]["serious"] += 1
    return [{"month": k, **v} for k, v in sorted(monthly.items())]


# ---------------------------------------------------------------------------
# Orchestrator
# ---------------------------------------------------------------------------

def compute_all_metrics(cases: List[Case]) -> dict:
    return {
        "total_cases": total_cases(cases),
        "serious_breakdown": serious_breakdown(cases),
        "seriousness_reasons": seriousness_reason_breakdown(cases),
        "expedited_breakdown": expedited_breakdown(cases),
        "age_group_breakdown": age_group_breakdown(cases),
        "sex_breakdown": sex_breakdown(cases),
        "country_breakdown": country_breakdown(cases),
        "top_reactions": top_reactions(cases),
        "top_reactions_serious": top_reactions(cases, serious_only=True),
        "outcome_distribution": outcome_distribution(cases),
        "monthly_trend": monthly_trend(cases),
    }


if __name__ == "__main__":
    from data_loader import load_cases

    cases = load_cases()
    metrics = compute_all_metrics(cases)

    print("\n=== Sanity check against challenge's worked example ===")
    print("total_cases:", metrics["total_cases"], "(expected ~1024)")
    print("serious_breakdown:", metrics["serious_breakdown"], "(expected ~1023 serious, 1 non-serious)")
    print("top_reactions[:5]:", metrics["top_reactions"][:5])
    print("\nmonthly_trend:")
    for row in metrics["monthly_trend"]:
        print(" ", row)