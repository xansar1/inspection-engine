
import csv
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "ml-engine" / "src"))

from knowledge_engine import InspectionKnowledgeEngine


REPORT_DIR = ROOT / "ml-engine" / "reports"


def normalize(value):
    return " ".join(str(value).lower().replace("_", " ").replace("-", " ").split())


def main():
    engine = InspectionKnowledgeEngine()
    sources = engine.list_sources()

    source_lookup = {}
    duplicate_source_ids = []

    for source in sources:
        source_id = source.get("source_id")
        if not source_id:
            continue

        if source_id in source_lookup:
            duplicate_source_ids.append(source_id)
        else:
            source_lookup[source_id] = source

    source_titles = {
        normalize(source.get("title", "")): source.get("source_id")
        for source in sources
        if source.get("title")
    }

    source_register_issues = []

    required_source_fields = [
        "source_id",
        "title",
        "publisher",
        "url",
        "source_status",
        "limitations",
        "relevant_content",
    ]

    for source in sources:
        missing = [
            field for field in required_source_fields
            if not source.get(field)
        ]

        if missing:
            source_register_issues.append({
                "source_id": source.get("source_id"),
                "title": source.get("title"),
                "missing_fields": missing,
            })

    checkpoint_reports = []
    status_counts = Counter()
    unregistered_references = []
    missing_guidance_fields = Counter()

    for number in range(1, 261):
        checkpoint = engine.get_checkpoint(number)

        if not checkpoint:
            checkpoint_reports.append({
                "checkpoint_no": number,
                "research_flags": ["checkpoint_not_found"],
            })
            continue

        provenance = checkpoint.get("provenance", {})
        knowledge = checkpoint.get("knowledge", {})

        status = provenance.get(
            "technical_answer_status", "missing"
        )
        status_counts[status] += 1

        raw_references = provenance.get(
            "technical_answer_source", []
        )

        if isinstance(raw_references, str):
            raw_references = [raw_references]

        matched_ids = []
        unmatched_references = []

        for reference in raw_references or []:
            reference_text = str(reference).strip()

            if reference_text in source_lookup:
                matched_ids.append(reference_text)
                continue

            normalized_reference = normalize(reference_text)
            matched_title_id = source_titles.get(normalized_reference)

            if matched_title_id:
                matched_ids.append(matched_title_id)
            else:
                unmatched_references.append(reference_text)
                unregistered_references.append({
                    "checkpoint_no": number,
                    "reference": reference_text,
                })

        missing_fields = []

        for field in [
            "purpose",
            "inspection_steps",
            "normal_condition",
            "defect_conditions",
            "pass_criteria",
            "fail_criteria",
        ]:
            if not knowledge.get(field):
                missing_fields.append(field)
                missing_guidance_fields[field] += 1

        verification_note = provenance.get("verification_note")

        flags = []

        if not raw_references:
            flags.append("missing_technical_source_reference")

        if unmatched_references:
            flags.append("unregistered_or_unmatched_source_reference")

        if not verification_note:
            flags.append("missing_verification_note")

        if status != "fully_verified":
            flags.append("technical_verification_incomplete")

        if missing_fields:
            flags.append("missing_guidance_fields")

        checkpoint_reports.append({
            "checkpoint_no": number,
            "checkpoint_name": checkpoint.get("checkpoint_name"),
            "research_status": status,
            "source_reference_count": len(raw_references or []),
            "matched_source_ids": sorted(set(matched_ids)),
            "unmatched_source_references": unmatched_references,
            "verification_note_present": bool(verification_note),
            "technical_threshold_count": len(
                knowledge.get("technical_thresholds") or []
            ),
            "missing_guidance_fields": missing_fields,
            "research_flags": flags,
        })

    summary = {
        "total_checkpoints_expected": 260,
        "total_checkpoints_audited": len(checkpoint_reports),
        "source_register_entries": len(sources),
        "unique_source_ids": len(source_lookup),
        "duplicate_source_ids": sorted(set(duplicate_source_ids)),
        "research_status_distribution": dict(status_counts),
        "checkpoints_with_unmatched_source_references": sum(
            bool(item.get("unmatched_source_references"))
            for item in checkpoint_reports
        ),
        "total_unmatched_source_references": len(unregistered_references),
        "checkpoints_missing_verification_notes": sum(
            not item.get("verification_note_present", False)
            for item in checkpoint_reports
        ),
        "checkpoints_with_missing_guidance_fields": sum(
            bool(item.get("missing_guidance_fields"))
            for item in checkpoint_reports
        ),
        "source_register_entries_with_missing_fields": len(
            source_register_issues
        ),
        "guidance_missing_field_counts": dict(missing_guidance_fields),
        "important_note": (
            "This is a structural and provenance-reference audit only. "
            "It does not independently verify source URLs, legal currency, "
            "technical accuracy, or vehicle-specific applicability. "
            "Source register status is recorded metadata, not proof of "
            "independent checkpoint-level verification."
        ),
    }

    report = {
        "summary": summary,
        "duplicate_source_ids": sorted(set(duplicate_source_ids)),
        "source_register_issues": source_register_issues,
        "unmatched_source_references": unregistered_references,
        "checkpoints": checkpoint_reports,
    }

    REPORT_DIR.mkdir(parents=True, exist_ok=True)

    json_path = REPORT_DIR / "research_quality_audit.json"
    csv_path = REPORT_DIR / "research_quality_audit.csv"

    with json_path.open("w", encoding="utf-8") as file:
        json.dump(report, file, indent=2, ensure_ascii=False)

    with csv_path.open("w", newline="", encoding="utf-8") as file:
        columns = [
            "checkpoint_no",
            "checkpoint_name",
            "research_status",
            "source_reference_count",
            "matched_source_ids",
            "unmatched_source_references",
            "verification_note_present",
            "technical_threshold_count",
            "missing_guidance_fields",
            "research_flags",
        ]

        writer = csv.DictWriter(file, fieldnames=columns)
        writer.writeheader()

        for item in checkpoint_reports:
            row = item.copy()

            for field in [
                "matched_source_ids",
                "unmatched_source_references",
                "missing_guidance_fields",
                "research_flags",
            ]:
                row[field] = " | ".join(
                    str(value) for value in row.get(field, [])
                )

            writer.writerow({
                key: row.get(key, "")
                for key in columns
            })

    print("\n========== RESEARCH QUALITY AUDIT ==========")
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    print("\nReports generated:")
    print(json_path)
    print(csv_path)
    print("\nAudit completed. No knowledge-base data was modified.")


if __name__ == "__main__":
    main()
