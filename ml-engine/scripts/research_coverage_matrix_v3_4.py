
import csv
import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = ROOT / "ml-engine" / "data"
REPORT_DIR = ROOT / "ml-engine" / "reports"

KB_FILE = (
    DATA_DIR / "processed" /
    "inspection_knowledge_base_integrated_v14.json"
)
AUDIT_FILE = REPORT_DIR / "research_quality_audit_v3.json"
ALIAS_FILE = DATA_DIR / "source_aliases.json"
OVERRIDE_FILE = DATA_DIR / "source_metadata_overrides.json"

OUTPUT_JSON = REPORT_DIR / "research_coverage_matrix_v3_4.json"
OUTPUT_CSV = REPORT_DIR / "research_coverage_matrix_v3_4.csv"


def load_json(path):
    if not path.exists():
        raise FileNotFoundError(f"Required file missing: {path}")

    with path.open(encoding="utf-8") as file:
        return json.load(file)


def normalize_list(value):
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


def get_source_metadata(source_id, source_lookup, overrides):
    source = source_lookup.get(source_id, {})
    override = overrides.get(source_id, {})

    return {**source, **override}


def classify_source_verification(source):
    status = str(source.get("source_status", "")).lower()

    if not status:
        return "STATUS_NOT_RECORDED"

    if "not_independently_verified" in status:
        return "REGISTERED_NOT_INDEPENDENTLY_VERIFIED"

    if "reviewed" in status:
        return "RECORDED_AS_REVIEWED_SUPPORT_NOT_PROVEN"

    if "verified" in status:
        return "STATUS_SAYS_VERIFIED_MANUAL_CONFIRMATION_REQUIRED"

    return "REGISTERED_STATUS_REQUIRES_REVIEW"


def get_checkpoint_sources(audit_record, source_lookup, overrides):
    source_rows = []

    for source_id in audit_record.get("exact_source_ids", []):
        source = get_source_metadata(
            source_id, source_lookup, overrides
        )

        source_rows.append({
            "reference_type": "EXACT_SOURCE_ID",
            "reference": source_id,
            "source_ids": [source_id],
            "mapping_status": "exact_source_id_match",
            "source_title": source.get("title"),
            "publisher": source.get("publisher"),
            "source_status": source.get("source_status"),
            "verification_classification":
                classify_source_verification(source),
            "url": source.get("url"),
            "limitations": source.get("limitations"),
            "technical_support_confirmed": False,
        })

    for match in audit_record.get("verified_alias_matches", []):
        if isinstance(match, dict):
            source_ids = match.get("source_ids", [])
            alias_name = match.get("alias", match.get("reference", ""))
            mapping_status = match.get("mapping_status", "matched")
            note = match.get("note", "")
        else:
            source_ids = []
            alias_name = str(match)
            mapping_status = "mapping_details_unavailable"
            note = ""

        for source_id in source_ids:
            source = get_source_metadata(
                source_id, source_lookup, overrides
            )

            source_rows.append({
                "reference_type": "VERIFIED_ALIAS_MAPPING",
                "reference": alias_name,
                "source_ids": [source_id],
                "mapping_status": mapping_status,
                "mapping_note": note,
                "source_title": source.get("title"),
                "publisher": source.get("publisher"),
                "source_status": source.get("source_status"),
                "verification_classification":
                    classify_source_verification(source),
                "url": source.get("url"),
                "limitations": source.get("limitations"),
                "technical_support_confirmed": False,
            })

    for requirement in audit_record.get("research_requirements", []):
        if isinstance(requirement, dict):
            source_ids = requirement.get("candidate_source_ids", [])
            requirement_name = requirement.get(
                "requirement", requirement.get("name", "")
            )
            note = requirement.get("note", "")
            status = requirement.get("status", "")
        else:
            source_ids = []
            requirement_name = str(requirement)
            note = ""
            status = "candidate_requirement"

        source_rows.append({
            "reference_type": "RESEARCH_REQUIREMENT",
            "reference": requirement_name,
            "source_ids": source_ids,
            "mapping_status": status,
            "mapping_note": note,
            "technical_support_confirmed": False,
        })

    for unresolved in audit_record.get("unresolved_references", []):
        source_rows.append({
            "reference_type": "UNRESOLVED_REFERENCE",
            "reference": unresolved,
            "source_ids": [],
            "mapping_status": "unresolved",
            "technical_support_confirmed": False,
        })

    return source_rows


def determine_oem_requirement(checkpoint, source_rows):
    text_parts = [
        str(checkpoint.get("name", "")),
        str(checkpoint.get("section_name", "")),
        str(checkpoint.get("knowledge", {}).get("purpose", "")),
        str(checkpoint.get("knowledge", {}).get("verification_note", "")),
    ]

    for source in source_rows:
        text_parts.extend([
            str(source.get("reference", "")),
            str(source.get("limitations", "")),
            str(source.get("mapping_note", "")),
        ])

    text = " ".join(text_parts).lower()

    indicators = [
        "model-specific",
        "vehicle-specific",
        "exact model",
        "model/year",
        "model year",
        "variant",
        "owner manual",
        "oem",
        "manufacturer specification",
    ]

    matched = [term for term in indicators if term in text]

    if matched:
        return {
            "oem_requirement": "INDICATED_REQUIRES_REVIEW",
            "indicators": matched,
        }

    return {
        "oem_requirement": "NOT_ESTABLISHED_BY_AVAILABLE_METADATA",
        "indicators": [],
    }


def determine_coverage_action(checkpoint, audit_record, source_rows):
    actions = []

    if audit_record.get("research_status") != "fully_researched":
        actions.append(
            "Complete technical research and expert verification."
        )

    if audit_record.get("research_requirements"):
        actions.append(
            "Resolve candidate research requirements using authoritative sources."
        )

    if audit_record.get("unresolved_references"):
        actions.append(
            "Resolve unmatched source references."
        )

    if audit_record.get("missing_guidance_fields"):
        actions.append(
            "Complete missing knowledge guidance fields."
        )

    if not audit_record.get("verification_note_present", False):
        actions.append(
            "Add a traceable verification note."
        )

    if not source_rows:
        actions.append(
            "Identify and register suitable authoritative sources."
        )

    if any(
        item.get("reference_type") == "RESEARCH_REQUIREMENT"
        for item in source_rows
    ):
        actions.append(
            "Distinguish candidate sources from sources actually supporting claims."
        )

    if not actions:
        actions.append(
            "Conduct final independent technical and applicability review."
        )

    return actions


def main():
    kb = load_json(KB_FILE)
    audit = load_json(AUDIT_FILE)
    aliases = load_json(ALIAS_FILE)
    metadata = load_json(OVERRIDE_FILE)

    checkpoints = kb.get("checkpoints", [])
    audit_records = audit.get("checkpoints", [])

    source_register = (
        kb.get("research_metadata", {}).get("source_register", [])
    )

    source_lookup = {
        item["source_id"]: item
        for item in source_register
        if item.get("source_id")
    }

    overrides = metadata.get("source_overrides", {})

    checkpoint_lookup = {
        int(item["checkpoint_no"]): item
        for item in checkpoints
    }

    audit_lookup = {
        int(item["checkpoint_no"]): item
        for item in audit_records
    }

    matrix = []
    unmatched_audit_records = []

    for checkpoint_no in sorted(checkpoint_lookup):
        checkpoint = checkpoint_lookup[checkpoint_no]
        audit_record = audit_lookup.get(checkpoint_no)

        if audit_record is None:
            unmatched_audit_records.append(checkpoint_no)
            audit_record = {}

        knowledge = checkpoint.get("knowledge", {})
        provenance = checkpoint.get("provenance", {})

        source_rows = get_checkpoint_sources(
            audit_record, source_lookup, overrides
        )

        exact_count = len(audit_record.get("exact_source_ids", []))
        alias_count = len(audit_record.get("verified_alias_matches", []))
        requirement_count = len(audit_record.get("research_requirements", []))

        technical_thresholds = normalize_list(
            knowledge.get("technical_thresholds")
        )

        oem = determine_oem_requirement(
            checkpoint, source_rows
        )

        actions = determine_coverage_action(
            checkpoint, audit_record, source_rows
        )

        source_verification_classes = sorted({
            item.get("verification_classification")
            for item in source_rows
            if item.get("verification_classification")
        })

        row = {
            "checkpoint_no": checkpoint_no,
            "checkpoint_name": checkpoint.get("name"),
            "section_no": checkpoint.get("section_no"),
            "section_name": checkpoint.get("section_name"),
            "classification": checkpoint.get("classification"),
            "active_for": checkpoint.get("active_for"),
            "is_active": checkpoint.get("is_active"),
            "is_conditional": checkpoint.get("is_conditional"),

            "research_status": audit_record.get(
                "research_status",
                provenance.get("technical_answer_status", "NOT_AUDITED")
            ),

            "technical_answer_status": provenance.get(
                "technical_answer_status", "NOT_RECORDED"
            ),

            "checkpoint_definition_source": provenance.get(
                "checkpoint_definition_source"
            ),

            "technical_answer_sources": normalize_list(
                provenance.get("technical_answer_source")
            ),

            "exact_source_count": exact_count,
            "verified_alias_mapping_count": alias_count,
            "research_requirement_count": requirement_count,

            "unresolved_reference_count": len(
                audit_record.get("unresolved_references", [])
            ),

            "source_verification_classifications":
                source_verification_classes,

            "verification_note_present": audit_record.get(
                "verification_note_present", False
            ),

            "verification_note": provenance.get(
                "verification_note", ""
            ),

            "technical_threshold_count": len(technical_thresholds),

            "technical_threshold_status": (
                "THRESHOLDS_RECORDED"
                if technical_thresholds
                else "NO_THRESHOLD_RECORDED_NOT_AUTOMATICALLY_A_GAP"
            ),

            "oem_requirement": oem["oem_requirement"],
            "oem_requirement_indicators": oem["indicators"],

            "missing_guidance_fields": audit_record.get(
                "missing_guidance_fields", []
            ),

            "research_flags": audit_record.get(
                "research_flags", []
            ),

            "source_relevance_flag": audit_record.get(
                "source_relevance_flag", "NOT_AVAILABLE"
            ),

            "source_records": source_rows,

            "recommended_next_actions": actions,

            "human_verification_status": "PENDING",

            "technical_support_confirmed": False,
        }

        matrix.append(row)

    research_status_counts = Counter(
        row["research_status"] for row in matrix
    )

    oem_counts = Counter(
        row["oem_requirement"] for row in matrix
    )

    summary = {
        "audit_version": "V3.4",
        "knowledge_base_checkpoint_count": len(checkpoints),
        "audit_checkpoint_count": len(audit_records),
        "coverage_matrix_rows": len(matrix),
        "unmatched_audit_checkpoint_numbers": unmatched_audit_records,

        "research_status_distribution": dict(
            research_status_counts
        ),

        "oem_requirement_distribution": dict(oem_counts),

        "checkpoints_with_exact_sources": sum(
            row["exact_source_count"] > 0 for row in matrix
        ),

        "checkpoints_with_alias_mappings": sum(
            row["verified_alias_mapping_count"] > 0 for row in matrix
        ),

        "checkpoints_with_research_requirements": sum(
            row["research_requirement_count"] > 0 for row in matrix
        ),

        "checkpoints_with_unresolved_references": sum(
            row["unresolved_reference_count"] > 0 for row in matrix
        ),

        "checkpoints_with_technical_thresholds": sum(
            row["technical_threshold_count"] > 0 for row in matrix
        ),

        "checkpoints_missing_verification_notes": sum(
            not row["verification_note_present"] for row in matrix
        ),

        "checkpoints_with_missing_guidance_fields": sum(
            bool(row["missing_guidance_fields"]) for row in matrix
        ),

        "technical_support_confirmed_automatically": 0,

        "important_note": (
            "This matrix covers every checkpoint in the supplied knowledge "
            "base. Exact source IDs and alias mappings describe provenance "
            "references, not proof that a source supports every technical "
            "claim. Research requirements are candidate research tasks, "
            "not verified evidence. Source status labels are transcribed "
            "from the source register and metadata overrides; they are not "
            "independent verification. Absence of a numerical threshold is "
            "not automatically a research gap. OEM indicators are heuristic. "
            "All technical claims, legal validity, source applicability and "
            "vehicle-specific requirements require human expert verification. "
            "No original knowledge base or earlier report is modified."
        ),
    }

    output = {
        "summary": summary,
        "coverage_matrix": matrix,
    }

    REPORT_DIR.mkdir(parents=True, exist_ok=True)

    with OUTPUT_JSON.open("w", encoding="utf-8") as file:
        json.dump(output, file, indent=2, ensure_ascii=False)

    columns = [
        "checkpoint_no",
        "checkpoint_name",
        "section_no",
        "section_name",
        "classification",
        "active_for",
        "is_active",
        "is_conditional",
        "research_status",
        "technical_answer_status",
        "checkpoint_definition_source",
        "technical_answer_sources",
        "exact_source_count",
        "verified_alias_mapping_count",
        "research_requirement_count",
        "unresolved_reference_count",
        "source_verification_classifications",
        "verification_note_present",
        "verification_note",
        "technical_threshold_count",
        "technical_threshold_status",
        "oem_requirement",
        "oem_requirement_indicators",
        "missing_guidance_fields",
        "research_flags",
        "source_relevance_flag",
        "source_records",
        "recommended_next_actions",
        "human_verification_status",
        "technical_support_confirmed",
    ]

    with OUTPUT_CSV.open(
        "w", newline="", encoding="utf-8-sig"
    ) as file:
        writer = csv.DictWriter(file, fieldnames=columns)
        writer.writeheader()

        for row in matrix:
            csv_row = {}

            for column in columns:
                value = row.get(column, "")

                if isinstance(value, (list, dict)):
                    value = json.dumps(
                        value, ensure_ascii=False
                    )

                csv_row[column] = value

            writer.writerow(csv_row)

    print("\n========== RESEARCH COVERAGE MATRIX V3.4 ==========")
    print(json.dumps(summary, indent=2, ensure_ascii=False))

    print("\nGenerated reports:")
    print(OUTPUT_JSON)
    print(OUTPUT_CSV)

    print("\nV3.4 completed. Original data unchanged.")


if __name__ == "__main__":
    main()
