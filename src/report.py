

import csv
import json
from datetime import date

from data_loader import load_cases
from analysis import compute_all_metrics
from evidence import build_packet, SECTION_METRIC_MAP
from llm import generate_section
from validation import validate_section

PRODUCT_NAME = "Bisoprolol"

SECTION_TITLES = {
    "reporting_period": "Reporting Period",
    "narrative_summary": "Narrative Summary and Analysis",
    "summary_analysis_of_cases": "Summary Analysis of Cases",
    "reaction_analysis": "Reaction / Adverse Event Analysis",
    "serious_cases_alerts": "Serious Cases / 15-Day Alerts",
    "trends": "Trends and Important Observations",
    "history_of_actions": "History of Actions",
    "case_index": "Case Index / Listing",
}

# Display order — independent of SECTION_METRIC_MAP's dict order, which
# exists purely for lookup elsewhere, not for sequencing the report.
SECTION_ORDER = [
    "reporting_period", "narrative_summary", "summary_analysis_of_cases",
    "reaction_analysis", "serious_cases_alerts", "trends",
    "history_of_actions", "case_index",
]
DETERMINISTIC_SECTIONS = {"reporting_period", "case_index"}


def build_reporting_period_text(period: dict) -> str:
    """Deterministic — pure metadata, no analysis, no LLM call."""
    return (
        f"**Product:** {PRODUCT_NAME}\n\n"
        f"**NDA / application identifier:** Not supplied for this exercise\n\n"
        f"**Report type:** PADER-style (simplified, per GenAR Engineering Challenge)\n\n"
        f"**Reporting period:** {period['start']} to {period['end']}\n\n"
        f"**Data cut-off:** {period['end']} (latest `receivedate` in supplied dataset)"
    )


def build_case_index_table(cases: list, limit: int = 50) -> str:
    """Deterministic case-by-case listing, truncated for readability in
    the rendered report. The FULL listing is case_index.csv — this table
    is a preview, not the audit artifact itself."""
    rows = sorted(cases, key=lambda c: c.receivedate)[:limit]
    lines = ["| Case ID | Reaction(s) | Serious | Receive Date | Country | Outcome(s) |",
             "|---|---|---|---|---|---|"]
    for c in rows:
        reactions = ", ".join(sorted({r.pt for r in c.reactions})) or "—"
        outcomes = ", ".join(sorted({r.outcome for r in c.reactions})) or "—"
        lines.append(
            f"| {c.safetyreportid} | {reactions} | "
            f"{'Yes' if c.serious else 'No'} | {c.receivedate.isoformat()} | "
            f"{c.country or 'unknown'} | {outcomes} |"
        )
    if len(cases) > limit:
        lines.append(f"\n*Showing {limit} of {len(cases)} cases, sorted by receive date. "
                      f"Full listing: `case_index.csv`.*")
    return "\n".join(lines)


def write_case_index_csv(cases: list, path: str) -> None:
    """The actual traceability artifact — every case, untruncated."""
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["safetyreportid", "reactions", "serious", "receivedate",
                          "country", "outcomes", "dedup_note"])
        for c in sorted(cases, key=lambda c: c.receivedate):
            writer.writerow([
                c.safetyreportid,
                "; ".join(sorted({r.pt for r in c.reactions})),
                c.serious,
                c.receivedate.isoformat(),
                c.country or "unknown",
                "; ".join(sorted({r.outcome for r in c.reactions})),
                c.dedup_note or "",
            ])


def generate_all_sections(cases: list, metrics: dict, period: dict) -> dict:
    results = {}
    for section in SECTION_ORDER:
        packet = build_packet(section, metrics, cases, period)

        if section == "reporting_period":
            text = build_reporting_period_text(period)
        elif section == "case_index":
            text = build_case_index_table(cases, limit=50)
        else:
            text = generate_section(packet)

        if section in DETERMINISTIC_SECTIONS:
            validation = None  # not LLM narration — grounding check doesn't apply
        elif packet.items:
            validation = validate_section(text, packet)
        else:
            validation = None

        results[section] = {"text": text, "packet": packet, "validation": validation}
    return results


def render_markdown(results: dict) -> str:
    lines = [f"# Periodic Adverse Drug Experience Report (PADER-style)\n",
             f"**Product:** {PRODUCT_NAME}\n",
             f"*Generated {date.today().isoformat()} — DRAFT, pending human review*\n",
             "---\n"]
    for section in SECTION_ORDER:
        lines.append(f"## {SECTION_TITLES[section]}\n")
        lines.append(results[section]["text"])
        lines.append("")
    return "\n".join(lines)


def write_review_manifest(results: dict, path: str) -> None:
    manifest = {"generated": date.today().isoformat(), "product": PRODUCT_NAME, "sections": {}}
    for section, data in results.items():
        issues = []
        if data["validation"]:
            issues = [{"level": i.level, "message": i.message} for i in data["validation"].issues]
            status = data["validation"].status
        elif section in DETERMINISTIC_SECTIONS:
            status = "DETERMINISTIC (built directly from data, not LLM-generated)"
        else:
            status = "N/A (no evidence)"
        manifest["sections"][section] = {
            "title": SECTION_TITLES[section],
            "text": data["text"],
            "validation_status": status,
            "issues": issues,
            "review_status": "pending",
            "reviewer_note": "",
        }
    with open(path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)

def main():
    cases = load_cases()
    metrics = compute_all_metrics(cases)
    period = {"start": min(c.receivedate for c in cases).isoformat(),
              "end": max(c.receivedate for c in cases).isoformat()}

    results = generate_all_sections(cases, metrics, period)

    with open("report_output.md", "w", encoding="utf-8") as f:
        f.write(render_markdown(results))
    write_case_index_csv(cases, "case_index.csv")
    write_review_manifest(results, "review.json")

    print("Wrote report_output.md, case_index.csv, review.json")
    print("\nValidation summary:")
    for section, data in results.items():
        if data["validation"]:
            status = data["validation"].status
        elif section in DETERMINISTIC_SECTIONS:
            status = "DETERMINISTIC"
        else:
            status = "N/A (no evidence)"
        print(f"  {section}: {status}")


if __name__ == "__main__":
    main()