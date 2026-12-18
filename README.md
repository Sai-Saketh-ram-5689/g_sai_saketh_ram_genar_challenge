# GenAR Challenge — PADER-Style Safety Report Generator

Generates a Periodic Adverse Drug Experience Report (PADER-style, simplified
per the GenAR Engineering Challenge) from a Bisoprolol adverse-event dataset.

Core principle: **numbers come from deterministic Python; the LLM only
narrates from a scoped, pre-validated evidence packet — it never
calculates, and its output is checked for grounding before a human
approves it.**

## Quick start

```bash
pip install -r requirements.txt
cp .env.example .env     # then set GEMINI_API_KEY (or choose groq / anthropic)
python main.py           # runs the full pipeline, writes report_output.md
python src/review.py     # interactive human review -> report_final.md
```

The input dataset, `Bisoprolol_icsr_sample_1068rows (1).csv`, was supplied by the challenge and is not included in
this repository. Place it in the project root before running `main.py`. Set `GENAR_DRY_RUN=1` to run the pipeline
without calling a model. The committed `case_index.csv`, `review.json` and `report_final.md` are the outputs of the
reviewed run.

`main.py` is non-interactive by design (load → analyze → evidence → generate
→ validate → assemble). `review.py` is separate because a human-approval
step is inherently interactive and can't be part of a one-command batch run.

## Architecture

```
Raw CSV (1,068 rows)
   │
   ▼
data_loader.py    Load, parse multi-value fields, deduplicate by
                   safetyreportversion, bucket ages, normalize flags
                   → List[Case]  (1,068 rows → 1,024 cases)
   │
   ▼
analysis.py        Pure deterministic functions (NO LLM). Every metric
                    documents definition, source field, calculation method.
                    → metrics dict, independently reproducible from the CSV
   │
   ▼
evidence.py         SECTION_METRIC_MAP declares which metrics feed which
                     report section. Builds one EvidencePacket per section:
                     metric, value, denominator, source_field, calculation,
                     supporting_case_ids, limitations, grounding instructions.
                     → this is the ONLY thing the LLM ever sees.
   │
   ▼
llm.py               Fixed SYSTEM_PROMPT (grounding rules) + a dynamic user
                      message built ONLY from that section's EvidencePacket.
                      Sections with empty evidence (history_of_actions) never
                      call the LLM at all — fixed text instead.
                      → generated narrative text per section
   │
   ▼
validation.py         Every number in generated text must trace to a number
                       actually present in that section's evidence. Forbidden-
                       phrase tripwire for causal/signal/expectedness language.
                       Flags issues — never silently auto-corrects.
                       → CLEAN / NEEDS_REVIEW per section
   │
   ▼
report.py              reporting_period and case_index are built directly
                        from data — the LLM never touches them. Assembles
                        report_output.md, case_index.csv (full audit trail),
                        review.json (review_status defaulted to "pending").
   │
   ▼
review.py                Interactive CLI: approve / flag (with a note) / skip.
                          Flagged sections render with a visible warning
                          banner in the final report — never silently
                          included as if clean.
                          → report_final.md, only "ready" when every
                          section is explicitly approved.
```

## Deterministic vs. AI-generated

| Deterministic (Python, no LLM) | AI-generated (narration only) |
|---|---|
| Case counts, dedup logic | Narrative Summary |
| Serious/non-serious/expedited counts | Summary Analysis of Cases (prose) |
| Seriousness sub-flag counts | Reaction/Adverse Event Analysis (prose) |
| Age/sex/country breakdowns | Serious Cases/15-Day Alerts (prose) |
| Reaction frequency counts | Trends narrative |
| Outcome distribution | |
| Monthly trend numbers | |
| Reporting Period section (pure metadata) | |
| Case Index/Listing (data dump) | |
| History of Actions (fixed sentence — no LLM call, evidence is empty) | |

The LLM is given numbers and told to describe them; it is never given raw
case data and asked to compute anything.

## The actual prompts

**System prompt (fixed, used for every section):**

```
You are drafting one section of a pharmacovigilance safety report (PADER-style).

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
instructions, no meta-commentary about the data.
```

**Per-section instructions** (narrow the system prompt further; full text in
`src/evidence.py::SECTION_INSTRUCTIONS`), e.g. for Reaction Analysis:

```
Report reactions at the Preferred Term level only — no System Organ Class
grouping exists in this data, so do not invent one. State frequencies as
observed counts, not as safety conclusions. Do not state a total reaction
count — none is provided in this evidence. Any denominator shown next to a
reaction count is the total case population, not a reaction total; do not
conflate them.
```

That last sentence exists because an early version of the pipeline generated
"1024 total reactions" — 1024 is the *case* denominator, not a reaction
count. See Limitations.

**User message shape** (built per-section by `llm.py::build_user_message`):
```
Section: <name>
Reporting period: <start> to <end>

Evidence:
  - <metric>: <value> (out of <denominator> total CASES — not a reaction/event count)
    limitation: <text, if any>
  ...

Section-specific instructions: <text>
```

## Grounding enforcement

`validation.py` checks every generated number against the literal text the
model was shown (reusing `build_user_message` directly, not a separate
reconstruction of the evidence tree — see Limitations for why that matters).
It also scans for a fixed list of forbidden phrases (causal language, safety
signal, labelled/unlabelled). Issues are surfaced, not auto-corrected — a
human reviewer makes the final call via `review.py`.

## Human review

`review.py` walks each section, shows its generated text and validation
status, and requires an explicit `approve` or `flag` (with a reason) before
`report_final.md` is written. A flagged section renders with a visible
warning banner in the final file rather than looking identical to an
approved one. The report is only marked "ready for release" once every
section has been explicitly approved.

## Known limitations (found during development, not theoretical)

- **Numeric grounding checks correctness of presence, not of meaning.**
  Validation confirmed "1024" was in the evidence and let it through even
  when the model attached it to the wrong claim ("1024 total reactions"
  instead of "1024 total cases"). Caught by manual review, not by the
  automated check — this is a real gap in what automated grounding can
  catch, not a solved problem.
- **Reaction counts across different scopes (all-cases vs. serious-only)
  were initially given identical metric names**, causing the model to merge
  two different numbers into one nonsensical phrase ("Drug ineffective (54
  and 53)"). Fixed by giving each scope a distinct metric key and correct
  denominator.
- **41 of 1,024 cases required dedup logic** (multiple `safetyreportid`
  rows with differing `safetyreportversion`). Resolved by keeping the
  highest version. No case in this dataset had the harder ambiguity —
  same version, differing content — but the loader logs a dedicated
  warning path for that case if it occurs, since the data alone can't
  resolve it.
- **`occurcountry` contains a supra-national code ("EU") alongside actual
  country names.** Confirmed as real data, not a bug. Flagged during human
  review for awareness; ultimately approved as-is since the report states
  it plainly rather than obscuring it.
- **Re-running `main.py` overwrites `review.json` from scratch**, discarding
  any in-progress review decisions. There is no merge/resume behavior for a
  review that's partway done when the underlying report is regenerated.
- **A reviewer can silently overturn their own earlier flag** by approving a
  flagged section on a later run without being shown the original flag note
  first (now partially mitigated — the flag note is displayed before
  re-deciding — but nothing stops an inattentive override).
- **No SOC (System Organ Class) grouping, no expectedness/labelled-unlabelled
  analysis, no history-of-actions content** — none of the required source
  data (label, action history) was supplied for this exercise, so these are
  explicitly stated as absent rather than fabricated.
- **7 rows had reaction/outcome count mismatches** (e.g. 17 reactions vs. 16
  outcomes in one row) — resolved by padding missing outcomes as "unknown"
  rather than guessing an alignment.
- **Age arrives in mixed units** (`month`, `week`, `day`, and at least one
  malformed value: `800`) — only `year`-unit ages are converted; everything
  else is bucketed as "Unknown" rather than mis-scaled.

## Evaluating this at scale (1,000+ reports, not 1)

A single report's numbers can be spot-checked by eye; that doesn't scale.
For production volume, I'd add:
- **A golden-value regression suite**: a small set of hand-verified
  datasets with known-correct metric outputs, run against `analysis.py` on
  every change — catches a dedup or parsing regression before it reaches
  generation.
- **Aggregate validation-flag-rate monitoring**: track `NEEDS_REVIEW` rate
  across all generated reports over time; a sudden spike signals a prompt,
  model, or data-format regression, not just one bad report.
- **Sampling-based human audit** rather than full manual review of every
  report — e.g. always fully review flagged sections, spot-check a random
  5-10% of CLEAN sections to catch what automated grounding structurally
  can't (the semantic-misattribution class of bug above).
- **Model/prompt version pinning per report**, logged in the manifest, so a
  later prompt change doesn't silently alter historical reports' provenance.
- **Cost/latency tracking** per section type, since some sections
  (reaction lists with many supporting_case_ids) generate larger prompts
  than others.

## Project structure

```
main.py                  single-command pipeline entrypoint
src/
  models.py               Case/Reaction/DrugEntry data classes
  data_loader.py           load, parse, dedup, bucket
  analysis.py              deterministic metrics
  evidence.py               evidence packets + section config
  llm.py                     prompt assembly + generation (pluggable provider)
  validation.py               grounding + forbidden-phrase checks
  report.py                    assembly, case_index.csv, review.json
  review.py                    interactive human review -> report_final.md
requirements.txt
```

## Version 1 — path to generalization (not implemented; design only)

`SECTION_METRIC_MAP` and `SECTION_INSTRUCTIONS` in `evidence.py` are already
shaped as `section -> config`, not scattered `if/elif` branches — the
concrete next step is externalizing them into a YAML file per report type
(e.g. `report_types/pader.yaml`, `report_types/psur.yaml`), loaded at
runtime. Adding a new report type would then mean writing a new YAML file
(which sections exist, which metrics feed each, what instructions apply)
rather than touching Python. `analysis.py`'s metric functions would stay
report-type-agnostic since they operate on `List[Case]` regardless of which
report ultimately consumes their output. This wasn't implemented for V0 to
prioritize depth (correct grounding, real bug-finding, human review) over
breadth, per the challenge's own stated tradeoff guidance.