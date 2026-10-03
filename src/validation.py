

import re
from dataclasses import dataclass, field
from typing import List

from evidence import EvidencePacket


@dataclass
class ValidationIssue:
    level: str      # "error" | "warning"
    message: str


@dataclass
class ValidationResult:
    section: str
    issues: List[ValidationIssue] = field(default_factory=list)

    @property
    def status(self) -> str:
        if any(i.level == "error" for i in self.issues):
            return "NEEDS_REVIEW"
        if self.issues:
            return "REVIEW_SUGGESTED"
        return "CLEAN"


# Phrases that assert something beyond what raw counts support. Kept
# short and literal on purpose — see the module docstring on why this
# doesn't try to be a full NLP claim-detector, just a tripwire.
FORBIDDEN_PHRASES = [
    "causal relationship", "caused by", "confirmed signal", "safety signal",
    "proves", "demonstrates that", "linked to", "results from",
    "unlabelled", "labelled", "expectedness", "labeling change",
]





def _allowed_numbers(packet: EvidencePacket) -> set:
    """Numbers the model was actually shown. Reuses the exact prompt text
    (llm.build_user_message) rather than re-walking the evidence tree
    separately — that reconstruction is what caused the original bug:
    age-bucket labels like 'Adult (18-44)' only exist as dict KEYS inside
    an EvidenceItem.value, which a values-only walker silently missed,
    flagging correct grounded output as a hallucination.
    """
    from llm import build_user_message
    return _numbers_in_text(build_user_message(packet))


def _numbers_in_text(text: str) -> set:
    cleaned = text.replace(",", "")  # "1,024" -> "1024"
    return {round(float(m), 1) for m in re.findall(r"\d+\.?\d*", cleaned)}


def validate_section(text: str, packet: EvidencePacket) -> ValidationResult:
    result = ValidationResult(section=packet.section)

    if not text or not text.strip():
        result.issues.append(ValidationIssue("error", "Generated text is empty."))
        return result

    # Sections with no evidence should never have been sent through the
    # LLM at all (see llm.generate_section) — if this ever fires, the
    # short-circuit broke, which is itself worth knowing about.
    if not packet.items:
        return result

    allowed = _allowed_numbers(packet)
    found = _numbers_in_text(text)
    unexplained = found - allowed
    # Small integers (0-12) are common as generic phrasing ("one of the
    # cases", list positions) rather than fabricated statistics — only
    # flag numbers large/specific enough to plausibly BE a statistic.
    unexplained = {n for n in unexplained if n >= 13 or n != int(n)}

    for n in sorted(unexplained):
        result.issues.append(ValidationIssue(
            "error",
            f"Number {n} appears in generated text but is not present in "
            f"the '{packet.section}' evidence packet — possible hallucination."
        ))

    lowered = text.lower()
    for phrase in FORBIDDEN_PHRASES:
        if phrase in lowered:
            result.issues.append(ValidationIssue(
                "warning",
                f"Text contains disallowed phrase '{phrase}' — this dataset "
                f"cannot support this kind of claim (see PADER_Starter_Guide "
                f"Appendix B). Flag for human review."
            ))

    return result


def validate_report(sections: dict, packets: dict) -> dict:
    """sections: {section_name: generated_text}, packets: {section_name: EvidencePacket}"""
    return {name: validate_section(sections[name], packets[name]) for name in sections}


if __name__ == "__main__":
    from data_loader import load_cases
    from analysis import compute_all_metrics
    from evidence import build_packet, SECTION_METRIC_MAP
    from llm import generate_section

    cases = load_cases()
    metrics = compute_all_metrics(cases)
    period = {"start": min(c.receivedate for c in cases).isoformat(),
              "end": max(c.receivedate for c in cases).isoformat()}

    for section in SECTION_METRIC_MAP:
        packet = build_packet(section, metrics, cases, period)
        text = generate_section(packet)
        result = validate_section(text, packet)

        print(f"\n=== {section}: {result.status} ===")
        print(text)
        for issue in result.issues:
            print(f"  [{issue.level.upper()}] {issue.message}")