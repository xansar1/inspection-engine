
import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REPORT_DIR = ROOT / "ml-engine" / "reports"

INPUT_FILE = REPORT_DIR / "research_quality_audit_v3.json"

OUTPUT_JSON = REPORT_DIR / "research_quality_review_queue_v3_1.json"
OUTPUT_CSV = REPORT_DIR / "research_quality_review_queue_v3_1.csv"


def load_json(path):
    with path.open(encoding="utf-8") as file:
        return json.load(file)


def classify_review_category(source):
    """
    Preliminary classification only.
    This does not determine whether a source technically supports a claim.
    """

    title = str(source.get("source_title", "")).lower()
    limitations = str(source.get("limitations", "")).lower()
    combined = f"{title} {limitations}"

    model_specific_terms = [
        "model/year",
        "model-specific",
        "specific vehicle",
        "exact model",
        "production vehicle",
        "applicable model",
    ]

    if any(term in combined for term in model_specific_terms):
        return "MODEL_SPECIFIC_GAP"

    generic_limitation_terms = [
        "does not provide",
        "not a workshop inspection procedure",
        "not a manufacturer specification",
        "no numerical limits",
        "no specific",
        "not a technical",
        "not a substitute",
        "does not establish",
        "not automatically a current",
        "no detailed",
    ]

    if any(term in combined for term in generic_limitation_terms):
        return "GENERIC_SOURCE_LIMITATION"

    potential_mismatch_terms = [
        "other jurisdiction",
        "different jurisdiction",
        "unrelated",
        "not applicable",
    ]

    if any(term in combined for term in potential_mismatch_terms):
        return "POTENTIAL_SOURCE_MISMATCH"

    return "TERMINOLOGY_MISMATCH"


def main():
    if not INPUT_FILE.exists():
        raise FileNotFoundError(
            f"V3 audit report not found: {INPUT_FILE}"
        )

    report = load_json(INPUT_FILE)
    checkpoints = report.get("checkpoints", [])

    review_queue = []

    for checkpoint in checkpoints:
        relevance_sources = checkpoint.get(
            "source_relevance_audit", []
        )

        for source in relevance_sources:
            if source.get("relevance_classification") != "no_keyword_overlap":
                continue

            category = classify_review_category(source)

            review_queue.append({
                "checkpoint_no": checkpoint.get("checkpoint_no"),
                "checkpoint_name": checkpoint.get("checkpoint_name"),
                "research_status": checkpoint.get("research_status"),
                "source_id": source.get("source_id"),
                "source_title": source.get("source_title"),
                "publisher": source.get("publisher"),
                "source_status": source.get("source_status"),
                "limitations": source.get("limitations"),
                "matched_terms": source.get("matched_terms", []),
                "relevance_classification": source.get(
                    "relevance_classification"
                ),
                "suggested_category": category,
                "human_review_status": "PENDING",
                "reviewer_decision": "",
                "reviewer_notes": "",
                "technical_support_confirmed": False,
            })

    category_counts = {}

    for item in review_queue:
        category = item["suggested_category"]
        category_counts[category] = category_counts.get(category, 0) + 1

    summary = {
        "audit_version": "V3.1",
        "input_report": str(INPUT_FILE),
        "no_keyword_overlap_records": len(review_queue),
        "category_distribution": category_counts,
        "pending_human_reviews": len(review_queue),
        "technical_support_confirmed_automatically": 0,
        "important_note": (
            "Categories are preliminary heuristic suggestions only. "
            "They do not establish source relevance or technical support. "
            "Every record requires human review. No knowledge base or "
            "previous audit report was modified."
        ),
    }

    output = {
        "summary": summary,
        "review_queue": review_queue,
    }

    REPORT_DIR.mkdir(parents=True, exist_ok=True)

    with OUTPUT_JSON.open("w", encoding="utf-8") as file:
        json.dump(output, file, indent=2, ensure_ascii=False)

    columns = [
        "checkpoint_no",
        "checkpoint_name",
        "research_status",
        "source_id",
        "source_title",
        "publisher",
        "source_status",
        "limitations",
        "matched_terms",
        "relevance_classification",
        "suggested_category",
        "human_review_status",
        "reviewer_decision",
        "reviewer_notes",
        "technical_support_confirmed",
    ]

    with OUTPUT_CSV.open(
        "w", newline="", encoding="utf-8"
    ) as file:
        writer = csv.DictWriter(file, fieldnames=columns)
        writer.writeheader()

        for item in review_queue:
            row = item.copy()
            row["matched_terms"] = json.dumps(
                row["matched_terms"], ensure_ascii=False
            )
            writer.writerow(row)

    print("\n========== RESEARCH REVIEW QUEUE V3.1 ==========")
    print(json.dumps(summary, indent=2, ensure_ascii=False))

    print("\nGenerated reports:")
    print(OUTPUT_JSON)
    print(OUTPUT_CSV)

    print("\nV3.1 review queue completed.")
    print("Original knowledge base and V2/V3 reports unchanged.")


if __name__ == "__main__":
    main()
