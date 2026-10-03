

import json

from report import SECTION_ORDER, SECTION_TITLES, render_markdown

REVIEW_PATH = "review.json"
FINAL_REPORT_PATH = "report_final.md"


def load_manifest(path: str = REVIEW_PATH) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def save_manifest(manifest: dict, path: str = REVIEW_PATH) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)


def run_interactive_review(manifest: dict) -> dict:
    print("=== Human Review ===")
    print("For each section: [a]pprove, [f]lag, [s]kip for now, [q]uit\n")

    for section in SECTION_ORDER:
        data = manifest["sections"][section]
        if data["review_status"] == "approved":
            print(f"--- {data['title']} [already approved, skipping] ---\n")
            print(f"Validation: {data['validation_status']}")
            if data["review_status"] == "flagged":
                print(f"⚠️  This section was previously FLAGGED. Reviewer note: \"{data['reviewer_note']}\"")
            if data["issues"]:
                print("Issues:")
            for issue in data["issues"]:
                print(f"  [{issue['level'].upper()}] {issue['message']}")
        print(f"\n{data['text']}\n")

        choice = input("Decision [a/f/s/q]: ").strip().lower()
        if choice == "q":
            print("Stopping review — progress saved.")
            break
        elif choice == "a":
            data["review_status"] = "approved"
            data["reviewer_note"] = ""
        elif choice == "f":
            note = input("Reason for flagging: ").strip()
            data["review_status"] = "flagged"
            data["reviewer_note"] = note
        else:
            print("Skipped — will ask again next run.\n")
        print()

    return manifest


def finalize_report(manifest: dict) -> str:
    """Re-renders the report. Flagged sections get a visible warning
    banner instead of their generated text standing unmarked — a
    reader should never mistake a flagged section for a cleared one."""
    results = {}
    for section in SECTION_ORDER:
        data = manifest["sections"][section]
        if data["review_status"] == "flagged":
            text = (f"> ⚠️ **FLAGGED FOR REVIEW — not approved for release**\n"
                    f"> Reviewer note: {data['reviewer_note']}\n\n"
                    f"{data['text']}")
        elif data["review_status"] != "approved":
            text = (f"> ⚠️ **PENDING — not yet reviewed**\n\n{data['text']}")
        else:
            text = data["text"]
        results[section] = {"text": text}

    return render_markdown(results)


def all_approved(manifest: dict) -> bool:
    return all(s["review_status"] == "approved" for s in manifest["sections"].values())


if __name__ == "__main__":
    manifest = load_manifest()
    manifest = run_interactive_review(manifest)
    save_manifest(manifest)

    final_md = finalize_report(manifest)
    with open(FINAL_REPORT_PATH, "w", encoding="utf-8") as f:
        f.write(final_md)

    if all_approved(manifest):
        print(f"All sections approved. Wrote {FINAL_REPORT_PATH} — ready for release.")
    else:
        pending = [s for s, d in manifest["sections"].items() if d["review_status"] != "approved"]
        print(f"Wrote {FINAL_REPORT_PATH}, but these sections are NOT yet approved: {pending}")
        print("Re-run this script to continue review.")