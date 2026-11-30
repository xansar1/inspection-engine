
import csv
import json
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REPORT_DIR = ROOT / "ml-engine" / "reports"

INPUT_FILE = REPORT_DIR / "research_quality_review_queue_v3_1.csv"

OUTPUT_JSON = REPORT_DIR / "research_gap_consolidation_v3_2.json"
OUTPUT_CSV = REPORT_DIR / "research_gap_consolidation_v3_2.csv"


def load_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as file:
        return list(csv.DictReader(file))


def determine_research_action(category, title, limitations):
    text = f"{title} {limitations}".lower()

    if category == "MODEL_SPECIFIC_GAP":
        return (
            "Obtain exact vehicle model/year/variant OEM manual "
            "and extract applicable inspection specifications."
        )

    if "cmvr" in text or "rule" in text or "legal" in text:
        return (
            "Check the current official Gazette/CMVR text, "
            "amendments and applicability."
        )

    if "ais" in text or "standard" in text or "arai" in text:
        return (
            "Locate the applicable final notified standard and "
            "confirm its scope and current status."
        )

    if "client" in text or "checklist" in text:
        return (
            "Compare the client checklist requirement with "
            "authoritative technical documentation."
        )

    if category == "GENERIC_SOURCE_LIMITATION":
        return (
            "Find a more specific authoritative technical procedure "
            "or manufacturer specification."
        )

    return (
        "Review terminology and inspect the source content manually "
        "to establish whether it supports the checkpoint."
    )


def determine_priority(category, title, limitations):
    text = f"{title} {limitations}".lower()

    if any(term in text for term in [
        "brake", "frame", "structural", "tyre", "tire",
        "steering", "suspension"
    ]):
        return "HIGH"

    if category == "MODEL_SPECIFIC_GAP":
        return "HIGH"

    if category == "GENERIC_SOURCE_LIMITATION":
        return "MEDIUM"

    return "REVIEW"


def main():
    if not INPUT_FILE.exists():
        raise FileNotFoundError(
            f"V3.1 CSV not found: {INPUT_FILE}"
        )

    rows = load_csv(INPUT_FILE)

    groups = defaultdict(list)

    for row in rows:
        source_id = row.get("source_id", "").strip()

        if not source_id:
            source_id = "UNKNOWN_SOURCE"

        groups[source_id].append(row)

    consolidated = []

    for source_id, records in sorted(groups.items()):
        first = records[0]

        title = first.get("source_title", "")
        limitations = first.get("limitations", "")
        category = first.get("suggested_category", "")

        checkpoints = sorted({
            int(row["checkpoint_no"])
            for row in records
            if row.get("checkpoint_no", "").isdigit()
        })

        categories = sorted({
            row.get("suggested_category", "")
            for row in records
            if row.get("suggested_category")
        })

        action = determine_research_action(
            category, title, limitations
        )

        priority = determine_priority(
            category, title, limitations
        )

        consolidated.append({
            "source_id": source_id,
            "source_title": title,
            "publisher": first.get("publisher", ""),
            "source_status": first.get("source_status", ""),
            "suggested_categories": categories,
            "affected_checkpoint_count": len(checkpoints),
            "affected_checkpoints": checkpoints,
            "record_count": len(records),
            "limitations": limitations,
            "research_priority": priority,
            "recommended_research_action": action,
            "research_status": "PENDING",
            "human_review_required": True,
            "technical_support_confirmed": False,
        })

    priority_counts = defaultdict(int)

    for item in consolidated:
        priority_counts[item["research_priority"]] += 1

    summary = {
        "audit_version": "V3.2",
        "input_file": str(INPUT_FILE),
        "input_records": len(rows),
        "unique_source_groups": len(consolidated),
        "high_priority_groups": priority_counts["HIGH"],
        "medium_priority_groups": priority_counts["MEDIUM"],
        "review_priority_groups": priority_counts["REVIEW"],
        "affected_unique_checkpoints": len({
            checkpoint
            for group in consolidated
            for checkpoint in group["affected_checkpoints"]
        }),
        "technical_support_confirmed_automatically": 0,
        "important_note": (
            "This report consolidates records by source ID. "
            "Priority labels are heuristic triage suggestions, not "
            "technical safety rankings. Grouping does not establish "
            "source relevance or technical support. Human verification "
            "is required. Original knowledge base and previous reports "
            "remain unchanged."
        ),
    }

    output = {
        "summary": summary,
        "consolidated_research_gaps": consolidated,
    }

    REPORT_DIR.mkdir(parents=True, exist_ok=True)

    with OUTPUT_JSON.open("w", encoding="utf-8") as file:
        json.dump(output, file, indent=2, ensure_ascii=False)

    columns = [
        "source_id",
        "source_title",
        "publisher",
        "source_status",
        "suggested_categories",
        "affected_checkpoint_count",
        "affected_checkpoints",
        "record_count",
        "limitations",
        "research_priority",
        "recommended_research_action",
        "research_status",
        "human_review_required",
        "technical_support_confirmed",
    ]

    with OUTPUT_CSV.open(
        "w", newline="", encoding="utf-8"
    ) as file:
        writer = csv.DictWriter(file, fieldnames=columns)
        writer.writeheader()

        for item in consolidated:
            row = item.copy()

            row["suggested_categories"] = json.dumps(
                row["suggested_categories"],
                ensure_ascii=False
            )

            row["affected_checkpoints"] = json.dumps(
                row["affected_checkpoints"]
            )

            writer.writerow(row)

    print("\n========== RESEARCH GAP CONSOLIDATION V3.2 ==========")
    print(json.dumps(summary, indent=2, ensure_ascii=False))

    print("\nGenerated reports:")
    print(OUTPUT_JSON)
    print(OUTPUT_CSV)

    print("\nV3.2 consolidation completed.")
    print("Original knowledge base and V2/V3/V3.1 reports unchanged.")


if __name__ == "__main__":
    main()
