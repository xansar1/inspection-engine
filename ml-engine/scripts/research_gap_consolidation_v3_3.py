
import csv
import json
import re
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = ROOT / "ml-engine" / "data"
REPORT_DIR = ROOT / "ml-engine" / "reports"

KB_FILE = (
    DATA_DIR / "processed" /
    "inspection_knowledge_base_integrated_v14.json"
)

QUEUE_FILE = REPORT_DIR / "research_quality_review_queue_v3_1.json"

OUTPUT_JSON = REPORT_DIR / "research_gap_consolidation_v3_3.json"
OUTPUT_CSV = REPORT_DIR / "research_gap_consolidation_v3_3.csv"


TOPIC_RULES = {
    "BRAKES": [
        "brake", "braking", "disc", "drum", "brake pad",
        "brake shoe", "brake fluid", "brake lever"
    ],
    "TYRES_AND_WHEELS": [
        "tyre", "tire", "wheel", "tread", "rim",
        "puncture", "inflation"
    ],
    "FRAME_AND_STRUCTURE": [
        "frame", "chassis", "structural", "weld",
        "crack", "bent", "corrosion"
    ],
    "STEERING_AND_SUSPENSION": [
        "steering", "handlebar", "fork", "suspension",
        "shock absorber", "bearing"
    ],
    "ELECTRICAL_AND_LIGHTING": [
        "electrical", "wiring", "battery", "headlamp",
        "indicator", "lighting", "tell-tale", "horn"
    ],
    "ENGINE_AND_POWERTRAIN": [
        "engine", "clutch", "gear", "transmission",
        "exhaust", "fuel", "motor"
    ],
    "IDENTIFICATION_AND_DOCUMENTS": [
        "registration", "rc", "vin", "chassis number",
        "engine number", "identity", "document"
    ],
    "LEGAL_AND_REGULATORY": [
        "cmvr", "morth", "legal", "regulatory",
        "gazette", "rule", "compliance", "standard"
    ],
    "VEHICLE_SPECIFIC_OEM": [
        "honda", "oem", "model", "variant",
        "manufacturer", "owner manual"
    ],
}


def load_json(path):
    if not path.exists():
        raise FileNotFoundError(f"File not found: {path}")

    with path.open(encoding="utf-8") as file:
        return json.load(file)


def get_topic(checkpoint, source_record):
    checkpoint_text = " ".join([
        str(checkpoint.get("name", "")),
        str(checkpoint.get("section_name", "")),
        str(checkpoint.get("knowledge", {}).get("purpose", "")),
        str(checkpoint.get("knowledge", {}).get("inspection_steps", "")),
        str(checkpoint.get("knowledge", {}).get("defect_conditions", "")),
        str(source_record.get("source_title", "")),
        str(source_record.get("limitations", "")),
    ]).lower()

    matched_topics = []

    for topic, keywords in TOPIC_RULES.items():
        if any(keyword in checkpoint_text for keyword in keywords):
            matched_topics.append(topic)

    if not matched_topics:
        return ["UNCLASSIFIED_REQUIRES_REVIEW"]

    return matched_topics


def determine_evidence_gap(source_record, checkpoint):
    text = " ".join([
        str(source_record.get("source_title", "")),
        str(source_record.get("limitations", "")),
        str(checkpoint.get("knowledge", {}).get("verification_note", "")),
    ]).lower()

    gaps = []

    if any(term in text for term in [
        "model", "variant", "year", "vehicle-specific",
        "model-specific", "exact"
    ]):
        gaps.append("OEM_MODEL_VARIANT_YEAR_SPECIFICATION")

    if any(term in text for term in [
        "threshold", "numerical", "measurement", "tolerance",
        "limit", "value"
    ]):
        gaps.append("NUMERICAL_THRESHOLD_OR_TOLERANCE")

    if any(term in text for term in [
        "procedure", "inspection method", "workshop",
        "repair", "acceptance"
    ]):
        gaps.append("DETAILED_INSPECTION_OR_REPAIR_PROCEDURE")

    if any(term in text for term in [
        "cmvr", "rule", "legal", "gazette",
        "current", "amendment"
    ]):
        gaps.append("CURRENT_LEGAL_OR_REGULATORY_VERIFICATION")

    if any(term in text for term in [
        "standard", "ais", "arai", "notified"
    ]):
        gaps.append("APPLICABLE_TECHNICAL_STANDARD")

    if not gaps:
        gaps.append("SOURCE_CONTENT_AND_TECHNICAL_SUPPORT_REVIEW")

    return gaps


def main():
    knowledge_base = load_json(KB_FILE)
    queue_data = load_json(QUEUE_FILE)

    checkpoints = knowledge_base.get("checkpoints", [])
    review_records = queue_data.get("review_queue", [])

    checkpoint_lookup = {
        int(item["checkpoint_no"]): item
        for item in checkpoints
    }

    topic_groups = defaultdict(list)
    unmatched_records = []

    for record in review_records:
        checkpoint_no = record.get("checkpoint_no")

        try:
            checkpoint_no = int(checkpoint_no)
        except (TypeError, ValueError):
            unmatched_records.append({
                "record": record,
                "reason": "Invalid checkpoint number"
            })
            continue

        checkpoint = checkpoint_lookup.get(checkpoint_no)

        if checkpoint is None:
            unmatched_records.append({
                "record": record,
                "reason": "Checkpoint not found in knowledge base"
            })
            continue

        topics = get_topic(checkpoint, record)
        gaps = determine_evidence_gap(record, checkpoint)

        for topic in topics:
            topic_groups[topic].append({
                "checkpoint_no": checkpoint_no,
                "checkpoint_name": checkpoint.get("name"),
                "section_name": checkpoint.get("section_name"),
                "classification": checkpoint.get("classification"),
                "source_id": record.get("source_id"),
                "source_title": record.get("source_title"),
                "source_category": record.get("suggested_category"),
                "evidence_gaps": gaps,
                "research_status": "PENDING",
                "technical_support_confirmed": False,
                "human_review_required": True,
            })

    consolidated = []

    for topic, records in sorted(topic_groups.items()):
        unique_checkpoints = sorted({
            item["checkpoint_no"] for item in records
        })

        unique_sources = sorted({
            item["source_id"]
            for item in records
            if item.get("source_id")
        })

        gap_counts = defaultdict(int)

        for item in records:
            for gap in item["evidence_gaps"]:
                gap_counts[gap] += 1

        consolidated.append({
            "topic": topic,
            "record_count": len(records),
            "unique_checkpoint_count": len(unique_checkpoints),
            "affected_checkpoints": unique_checkpoints,
            "unique_source_count": len(unique_sources),
            "source_ids": unique_sources,
            "evidence_gap_distribution": dict(sorted(gap_counts.items())),
            "research_records": records,
            "research_status": "PENDING",
            "technical_support_confirmed": False,
            "human_review_required": True,
        })

    all_reviewed_checkpoints = {
        item["checkpoint_no"]
        for group in consolidated
        for item in group["research_records"]
    }

    summary = {
        "audit_version": "V3.3",
        "knowledge_base_checkpoint_count": len(checkpoints),
        "input_review_records": len(review_records),
        "matched_review_records": (
            len(review_records) - len(unmatched_records)
        ),
        "unmatched_review_records": len(unmatched_records),
        "unique_affected_checkpoints": len(all_reviewed_checkpoints),
        "topic_group_count": len(consolidated),
        "topic_distribution": {
            group["topic"]: group["unique_checkpoint_count"]
            for group in consolidated
        },
        "technical_support_confirmed_automatically": 0,
        "important_note": (
            "Topic groups use keyword heuristics over checkpoint names, "
            "sections, guidance and source limitations. A checkpoint may "
            "appear in multiple topics. Evidence-gap labels are preliminary "
            "research suggestions, not proof that a specification is missing. "
            "No source support, technical accuracy, legal validity or vehicle "
            "applicability is confirmed. Human review is mandatory. "
            "Original knowledge base and earlier reports are unchanged."
        ),
    }

    output = {
        "summary": summary,
        "topic_groups": consolidated,
        "unmatched_records": unmatched_records,
    }

    REPORT_DIR.mkdir(parents=True, exist_ok=True)

    with OUTPUT_JSON.open("w", encoding="utf-8") as file:
        json.dump(output, file, indent=2, ensure_ascii=False)

    columns = [
        "topic",
        "checkpoint_no",
        "checkpoint_name",
        "section_name",
        "classification",
        "source_id",
        "source_title",
        "source_category",
        "evidence_gaps",
        "research_status",
        "technical_support_confirmed",
        "human_review_required",
    ]

    with OUTPUT_CSV.open(
        "w", newline="", encoding="utf-8"
    ) as file:
        writer = csv.DictWriter(file, fieldnames=columns)
        writer.writeheader()

        for group in consolidated:
            for record in group["research_records"]:
                row = record.copy()
                row["topic"] = group["topic"]
                row["evidence_gaps"] = json.dumps(
                    row["evidence_gaps"],
                    ensure_ascii=False
                )
                writer.writerow({
                    column: row.get(column, "")
                    for column in columns
                })

    print("\n========== RESEARCH GAP CONSOLIDATION V3.3 ==========")
    print(json.dumps(summary, indent=2, ensure_ascii=False))

    print("\nGenerated reports:")
    print(OUTPUT_JSON)
    print(OUTPUT_CSV)

    print("\nV3.3 completed. Original knowledge base unchanged.")


if __name__ == "__main__":
    main()
