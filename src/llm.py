
from dotenv import load_dotenv
load_dotenv()

import os
from evidence import EvidencePacket
import os
from evidence import EvidencePacket

PROVIDER = os.environ.get("GENAR_LLM_PROVIDER", "gemini")  # "gemini" | "groq" | "anthropic"
DRY_RUN = os.environ.get("GENAR_DRY_RUN", "0") == "1"

MODEL_BY_PROVIDER = {
    "gemini": "gemini-3.1-flash-lite",
    "groq": "llama-3.3-70b-versatile",
    "anthropic": "claude-sonnet-4-6",
}
TEMPERATURE = 0.2  # low, not 0 — narration of fixed facts, not creative writing;
                    # near-zero minimizes wording drift across re-runs

SYSTEM_PROMPT = """You are drafting one section of a pharmacovigilance safety report (PADER-style).

Non-negotiable rules, in order of priority:
1. Use ONLY the numbers, labels, and case counts given to you in the evidence
   below. Never calculate, estimate, round differently, or introduce a
   number that is not present verbatim in the evidence.
2. Never state or imply causality, product safety conclusions, a "signal",
   expectedness (labelled/unlabelled), or regulatory action unless the
   evidence explicitly contains that information.
3. If the evidence for this section is empty or a fact is not covered,
   say so plainly rather than omitting the gap or filling it in.
4. Write in a neutral, factual, regulatory register — no marketing language,
   no hedging filler, no speculation dressed as observation.
5. Follow the section-specific instructions below; they narrow rule 1-4
   further for this particular section.

Output plain prose for this section only. No headers, no restating these
instructions, no meta-commentary about the data."""


def build_user_message(packet: EvidencePacket) -> str:
    lines = [f"Section: {packet.section}",
             f"Reporting period: {packet.reporting_period['start']} to {packet.reporting_period['end']}",
             "", "Evidence:"]
    if not packet.items:
        lines.append("  (none provided for this section)")
    for item in packet.items:
        line = f"  - {item.metric}: {item.value}"
        if item.denominator:
            line += f" (out of {item.denominator} total CASES — not a reaction/event count)"
        lines.append(line)
        if item.limitations:
            lines.append(f"    limitation: {item.limitations}")
    lines += ["", f"Section-specific instructions: {packet.instructions}"]
    return "\n".join(lines)


def _call_gemini(system: str, user: str) -> str:
    from google import genai
    from google.genai import types
    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
    response = client.models.generate_content(
        model=MODEL_BY_PROVIDER["gemini"],
        contents=user,
        config=types.GenerateContentConfig(
            system_instruction=system,
            temperature=TEMPERATURE,
            max_output_tokens=500,
        ),
    )
    return response.text.strip()


def _call_groq(system: str, user: str) -> str:
    from groq import Groq
    client = Groq(api_key=os.environ["GROQ_API_KEY"])
    response = client.chat.completions.create(
        model=MODEL_BY_PROVIDER["groq"],
        temperature=TEMPERATURE,
        max_tokens=500,
        messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
    )
    return response.choices[0].message.content.strip()


def _call_anthropic(system: str, user: str) -> str:
    import anthropic
    client = anthropic.Anthropic()  # reads ANTHROPIC_API_KEY from env
    response = client.messages.create(
        model=MODEL_BY_PROVIDER["anthropic"],
        max_tokens=500,
        temperature=TEMPERATURE,
        system=system,
        messages=[{"role": "user", "content": user}],
    )
    return response.content[0].text.strip()


def call_llm(system: str, user: str) -> str:
    if DRY_RUN:
        return f"[DRY RUN — no API call made]\n\n{user}"
    if PROVIDER == "gemini":
        return _call_gemini(system, user)
    if PROVIDER == "groq":
        return _call_groq(system, user)
    if PROVIDER == "anthropic":
        return _call_anthropic(system, user)
    raise ValueError(f"Unknown GENAR_LLM_PROVIDER: {PROVIDER}")


def generate_section(packet: EvidencePacket) -> str:
    if not packet.items:
        from evidence import EMPTY_EVIDENCE_TEXT
        return EMPTY_EVIDENCE_TEXT.get(
            packet.section, "No evidence was available to generate this section."
        )
    return call_llm(SYSTEM_PROMPT, build_user_message(packet))


if __name__ == "__main__":
    from data_loader import load_cases
    from analysis import compute_all_metrics
    from evidence import build_packet

    cases = load_cases()
    metrics = compute_all_metrics(cases)
    period = {"start": min(c.receivedate for c in cases).isoformat(),
              "end": max(c.receivedate for c in cases).isoformat()}

    for section in ["narrative_summary", "history_of_actions"]:
        packet = build_packet(section, metrics, cases, period)
        print(f"\n=== {section} ===")
        print(generate_section(packet))