
from dataclasses import dataclass
from typing import Any, List, Optional

from models import Case


@dataclass(frozen=True)
class EvidenceItem:
    metric: str
    value: Any
    denominator: Optional[int]
    source_field: str
    calculation: str
    supporting_case_ids: tuple = ()
    limitations: Optional[str] = None


@dataclass(frozen=True)
class EvidencePacket:
    section: str
    reporting_period: dict
    items: tuple
    instructions: str


SECTION_METRIC_MAP = {
    "reporting_period": [],
    "narrative_summary": ["total_cases", "serious_breakdown", "expedited_breakdown",
                           "top_reactions", "monthly_trend"],
    "summary_analysis_of_cases": ["total_cases", "serious_breakdown", "age_group_breakdown",
                                   "sex_breakdown", "country_breakdown"],
    "reaction_analysis": ["top_reactions", "top_reactions_serious", "outcome_distribution"],
    "serious_cases_alerts": ["expedited_breakdown", "seriousness_reasons", "top_reactions_serious"],
    "trends": ["monthly_trend"],
    "history_of_actions": [],  # deliberately empty — no data supplied, see EMPTY_EVIDENCE_TEXT
    "case_index": ["total_cases"],  # the listing itself is built in report.py, not narrated
}

# Per-section grounding rules. Short and concrete on purpose — a long
# generic "don't hallucinate" preamble is easy for a model to skim past;
# naming exactly what's off-limits per section is easier to check too.
SECTION_INSTRUCTIONS = {
    "narrative_summary": (
        "Summarize ONLY the figures in the evidence items below. Do not "
        "state or imply a causal relationship, a safety signal, or a "
        "conclusion about product safety. Neutral, regulatory tone. "
        "If a figure is not present in the evidence, do not mention it."
    ),
    "summary_analysis_of_cases": (
        "Describe case volume and demographic distribution using only the "
        "evidence below. Do not interpret demographic patterns as "
        "clinically significant — present counts and percentages only."
    ),
    "reaction_analysis": (
        "Report reactions at the Preferred Term level only — no System "
        "Organ Class grouping exists in this data, so do not invent one. "
        "State frequencies as observed counts, not as safety conclusions. "
        "Do not state a total reaction count — none is provided in this "
        "evidence. Any denominator shown next to a reaction count is the "
        "total case population, not a reaction total; do not conflate them."
    ),
    "serious_cases_alerts": (
        "Describe expedited/15-day-alert case volume using only the "
        "evidence below. Do not state or estimate expectedness (labelled/ "
        "unlabelled) — no product label was supplied for this exercise."
    ),
    "trends": (
        "Describe month-by-month case counts as observations only (e.g. "
        "'reports increased from X in month A to Y in month B'). A "
        "numerical pattern is not automatically a safety signal — do not "
        "characterize any trend as confirmed, concerning, or requiring action."
    ),
}

# Fixed text for sections with no evidence at all. Lives here as config
# (not as a hardcoded branch in llm.py) so a new report type's
# no-evidence sections are a dict entry, not a code change.
EMPTY_EVIDENCE_TEXT = {
    "history_of_actions": (
        "No safety-related actions (e.g. labeling changes, regulatory "
        "communications, or studies) were reported for this period; no "
        "such data was supplied for this exercise."
    ),
}


def _reaction_case_ids(cases: List[Case], pt: str, limit: int = 5) -> tuple:
    """Sample of case IDs backing a reaction count — click-through
    traceability for the highest-visibility evidence items."""
    ids = [c.safetyreportid for c in cases if any(r.pt == pt for r in c.reactions)]
    return tuple(ids[:limit])


_SOURCE_FIELDS = {
    "serious_breakdown": "serious",
    "seriousness_reasons": "seriousnessdeath/lifethreatening/hospitalization/disabling/congenitalanomali/other",
    "expedited_breakdown": "fulfillexpeditecriteria",
    "age_group_breakdown": "patient_patientonsetage (bucketed)",
    "sex_breakdown": "patient_patientsex",
    "country_breakdown": "occurcountry",
    "outcome_distribution": "patient_reaction_reactionoutcome",
    "monthly_trend": "receivedate",
    "total_cases": "safetyreportid (deduplicated)",
}

_CALCULATIONS = {
    "serious_breakdown": "Count of deduplicated cases where serious == 'serious', vs. not",
    "seriousness_reasons": "Count of cases with each independent seriousness sub-flag set to yes",
    "expedited_breakdown": "Count of cases where fulfillexpeditecriteria == 'yes'",
    "age_group_breakdown": "Cases bucketed into age bands from numeric onset age",
    "sex_breakdown": "Cases grouped by reported patient sex",
    "country_breakdown": "Cases grouped by occurcountry, top 10 + other",
    "outcome_distribution": "Reaction-level count of reported outcome values",
    "monthly_trend": "Case counts grouped by receivedate month, chronological",
    "total_cases": "Count of unique safetyreportid after version-based deduplication",
}

_LIMITATIONS = {
    "seriousness_reasons": "Sub-flags are independent, not mutually exclusive; do not sum to total serious cases.",
    "outcome_distribution": "Counted per reaction, not per case; a case may contribute multiple outcomes.",
    "age_group_breakdown": "Ages with non-year units (month/week/day) or unparseable values are grouped as Unknown.",
}


def build_packet(section: str, metrics: dict, cases: List[Case], reporting_period: dict) -> EvidencePacket:
    """Assemble the evidence packet for one section — pulls only the
    metric keys declared in SECTION_METRIC_MAP[section]; everything
    else in `metrics` stays invisible to this section's prompt."""
    items = []
    for key in SECTION_METRIC_MAP.get(section, []):
        value = metrics[key]

        if key in ("top_reactions", "top_reactions_serious"):
            is_serious_scope = key == "top_reactions_serious"
            scope_label = "among serious cases only" if is_serious_scope else "among all cases"
            scope_denominator = (metrics["serious_breakdown"]["serious"]
                                  if is_serious_scope else metrics["total_cases"])
            for pt, count in value[:10]:
                items.append(EvidenceItem(
                    metric=f"reaction_count_{'serious_only' if is_serious_scope else 'all_cases'}[{pt}]",
                    value=count,
                    denominator=scope_denominator,
                    source_field="patient_reaction_reactionmeddrapt",
                    calculation=f"Count of distinct cases ({scope_label}) reporting this Preferred Term at least once",
                    supporting_case_ids=_reaction_case_ids(cases, pt),
                ))
        else:
            items.append(EvidenceItem(
                metric=key,
                value=value,
                denominator=metrics.get("total_cases"),
                source_field=_SOURCE_FIELDS.get(key, "unknown"),
                calculation=_CALCULATIONS.get(key, "unknown"),
                limitations=_LIMITATIONS.get(key),
            ))

    return EvidencePacket(
        section=section,
        reporting_period=reporting_period,
        items=tuple(items),
        instructions=SECTION_INSTRUCTIONS.get(section, "Summarize only the evidence provided."),
    )


if __name__ == "__main__":
    from data_loader import load_cases
    from analysis import compute_all_metrics

    cases = load_cases()
    metrics = compute_all_metrics(cases)
    period = {"start": min(c.receivedate for c in cases).isoformat(),
              "end": max(c.receivedate for c in cases).isoformat()}

    for section in SECTION_METRIC_MAP:
        packet = build_packet(section, metrics, cases, period)
        print(f"\n=== {section} ({len(packet.items)} items) ===")
        print("Instructions:", packet.instructions)
        for item in packet.items[:3]:
            print(f"  - {item.metric} = {item.value} (source={item.source_field})")