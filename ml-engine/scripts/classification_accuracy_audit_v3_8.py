
import csv
import json
import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = ROOT / "ml-engine" / "data"
REPORT_DIR = ROOT / "ml-engine" / "reports"

KB_FILE = (
    DATA_DIR / "processed" /
    "inspection_knowledge_base_integrated_v14.json"
)
V37_FILE = REPORT_DIR / "multi_dimensional_classification_v3_7.json"

OUTPUT_JSON = REPORT_DIR / "classification_accuracy_audit_v3_8.json"
OUTPUT_CSV = REPORT_DIR / "classification_accuracy_audit_v3_8.csv"


# ---------------------------------------------------------
# Utilities
# ---------------------------------------------------------

def load_json(path):
    if not path.exists():
        raise FileNotFoundError(f"Required file not found: {path}")

    with path.open(encoding="utf-8") as file:
        return json.load(file)


def normalize(value):
    if value is None:
        return ""

    if isinstance(value, bool):
        return str(value).lower()

    if isinstance(value, (int, float)):
        return str(value)

    if isinstance(value, dict):
        return " ".join(
            normalize(v) for v in value.values()
        )

    if isinstance(value, (list, tuple, set)):
        return " ".join(normalize(v) for v in value)

    return re.sub(r"\s+", " ", str(value)).strip().lower()


def flatten_strings(value):
    """Extract text values without treating keys as evidence."""
    result = []

    if isinstance(value, str):
        if value.strip():
            result.append(value.strip())

    elif isinstance(value, dict):
        for child in value.values():
            result.extend(flatten_strings(child))

    elif isinstance(value, (list, tuple)):
        for child in value:
            result.extend(flatten_strings(child))

    return result


def contains_any(text, terms):
    return any(term in text for term in terms)


def unique(values):
    return sorted(set(values))


def get_checkpoint_number(row):
    return int(row["checkpoint_no"])


# ---------------------------------------------------------
# Evidence audit
# ---------------------------------------------------------

EVIDENCE_PATTERNS = {
    "PHOTO": [
        "photo", "photograph", "image", "picture"
    ],
    "VIDEO": [
        "video", "video recording", "recorded video"
    ],
    "MEASUREMENT_RECORD": [
        "measurement", "measured value", "reading",
        "gauge reading", "measurement record"
    ],
    "DOCUMENT": [
        "document", "registration certificate",
        "rc copy", "certificate", "manual copy",
        "invoice", "document record"
    ],
    "TEST_RESULT": [
        "test result", "test report", "test recording",
        "functional test result"
    ],
}


MANDATORY_TERMS = [
    "required",
    "mandatory",
    "must provide",
    "must attach",
    "must capture",
    "shall provide",
    "shall attach",
    "shall capture",
    "upload required",
    "evidence required",
    "attach evidence",
    "capture evidence",
]


OPTIONAL_TERMS = [
    "optional",
    "if available",
    "where available",
    "may attach",
    "may provide",
    "recommended",
]


def audit_evidence(checkpoint, v37_row):
    raw_evidence = checkpoint.get("evidence_required")
    knowledge = checkpoint.get("knowledge", {})

    explicit_text = normalize(raw_evidence)

    supporting_text = normalize([
        knowledge.get("evidence_instructions"),
        knowledge.get("inspection_steps"),
    ])

    v37_categories = v37_row.get("evidence_categories", [])

    explicit_categories = []
    mentioned_categories = []
    optional_categories = []

    for category, terms in EVIDENCE_PATTERNS.items():
        if contains_any(explicit_text, terms):
            explicit_categories.append(category)

        if contains_any(supporting_text, terms):
            mentioned_categories.append(category)

        if (
            contains_any(explicit_text, terms)
            and contains_any(explicit_text, OPTIONAL_TERMS)
        ):
            optional_categories.append(category)

    explicit_categories = unique(explicit_categories)
    mentioned_categories = unique(mentioned_categories)
    optional_categories = unique(optional_categories)

    mandatory_context = contains_any(
        explicit_text, MANDATORY_TERMS
    )

    # A category explicitly named in evidence_required is
    # recorded separately from whether it is mandatory.
    if explicit_categories and mandatory_context:
        evidence_status = "EXPLICIT_MANDATORY_CANDIDATE"
    elif explicit_categories and optional_categories:
        evidence_status = "EXPLICIT_OPTIONAL_CANDIDATE"
    elif explicit_categories:
        evidence_status = "EXPLICITLY_LISTED_MANDATORY_STATUS_UNCLEAR"
    elif mentioned_categories:
        evidence_status = "MENTIONED_NOT_CONFIRMED"
    else:
        evidence_status = "NOT_SPECIFIED"

    v37_video = "VIDEO" in v37_categories
    video_explicit = "VIDEO" in explicit_categories
    video_mentioned = "VIDEO" in mentioned_categories

    flags = []

    if v37_video and not video_explicit:
        flags.append("V37_VIDEO_NOT_EXPLICIT_IN_EVIDENCE_REQUIRED")

    if video_mentioned and not video_explicit:
        flags.append("VIDEO_ONLY_MENTIONED_IN_SUPPORTING_TEXT")

    if not explicit_text:
        flags.append("ORIGINAL_EVIDENCE_FIELD_EMPTY")

    if (
        explicit_categories
        and not mandatory_context
        and not optional_categories
    ):
        flags.append("EVIDENCE_MANDATORY_STATUS_UNCLEAR")

    return {
        "original_evidence_required": raw_evidence,
        "v37_evidence_categories": v37_categories,
        "explicitly_listed_evidence_categories": explicit_categories,
        "supporting_text_mentions": mentioned_categories,
        "optional_evidence_candidates": optional_categories,
        "evidence_status": evidence_status,
        "mandatory_language_found": mandatory_context,
        "video_explicitly_listed": video_explicit,
        "video_only_mentioned": video_mentioned and not video_explicit,
        "audit_flags": unique(flags),
        "human_review_required": bool(flags) or evidence_status !=
            "EXPLICIT_MANDATORY_CANDIDATE",
    }


# ---------------------------------------------------------
# Inspection method audit
# ---------------------------------------------------------

METHOD_PATTERNS = {
    "VISUAL_INSPECTION": [
        "visual inspection", "visually inspect",
        "visual check", "inspect visually",
        "observe", "look for visible",
    ],
    "MEASUREMENT": [
        "measure", "measurement", "measuring",
        "gauge", "micrometer", "vernier",
        "measure the", "record the measured",
    ],
    "FUNCTIONAL_TEST": [
        "operate", "operation test", "functional test",
        "check operation", "test the function",
        "switch on", "switch off", "verify operation",
    ],
    "DOCUMENT_COMPARISON": [
        "compare with rc", "compare against rc",
        "verify against registration",
        "compare document", "document verification",
        "cross-check with document",
    ],
    "ROAD_TEST": [
        "road test", "test ride", "test drive",
        "ride the vehicle", "during road test",
    ],
}


def audit_inspection_method(checkpoint, v37_row):
    assessment_method = checkpoint.get("assessment_method")
    knowledge = checkpoint.get("knowledge", {})

    steps = knowledge.get("inspection_steps", [])

    primary_text = normalize(assessment_method)
    supporting_text = normalize(steps)

    primary_candidates = []
    supporting_candidates = []

    for category, terms in METHOD_PATTERNS.items():
        if contains_any(primary_text, terms):
            primary_candidates.append(category)

        if contains_any(supporting_text, terms):
            supporting_candidates.append(category)

    primary_candidates = unique(primary_candidates)
    supporting_candidates = unique(supporting_candidates)

    v37_categories = v37_row.get(
        "inspection_method_categories", []
    )

    flags = []

    if not primary_text:
        flags.append("ASSESSMENT_METHOD_FIELD_EMPTY")

    if not primary_candidates:
        flags.append("PRIMARY_METHOD_NOT_IDENTIFIED_FROM_EXPLICIT_FIELD")

    if (
        "VISUAL_INSPECTION" in v37_categories
        and "VISUAL_INSPECTION" not in primary_candidates
        and "VISUAL_INSPECTION" not in supporting_candidates
    ):
        flags.append("V37_VISUAL_METHOD_NOT_FOUND_IN_METHOD_FIELDS")

    if (
        "ROAD_TEST" in v37_categories
        and "ROAD_TEST" not in primary_candidates
        and "ROAD_TEST" not in supporting_candidates
    ):
        flags.append("V37_ROAD_TEST_NOT_FOUND_IN_METHOD_FIELDS")

    if (
        "FUNCTIONAL_TEST" in v37_categories
        and "FUNCTIONAL_TEST" not in primary_candidates
        and "FUNCTIONAL_TEST" not in supporting_candidates
    ):
        flags.append("V37_FUNCTIONAL_METHOD_NOT_FOUND_IN_METHOD_FIELDS")

    if (
        "MEASUREMENT" in v37_categories
        and "MEASUREMENT" not in primary_candidates
        and "MEASUREMENT" not in supporting_candidates
    ):
        flags.append("V37_MEASUREMENT_NOT_FOUND_IN_METHOD_FIELDS")

    return {
        "original_assessment_method": assessment_method,
        "original_inspection_steps": steps,
        "v37_method_categories": v37_categories,
        "primary_method_candidates": primary_candidates,
        "supporting_method_candidates": supporting_candidates,
        "method_status": (
            "EXPLICIT_METHOD_CANDIDATE"
            if primary_candidates
            else "REQUIRES_REVIEW"
        ),
        "audit_flags": unique(flags),
        "human_review_required": bool(flags),
    }


# ---------------------------------------------------------
# Source reference audit
# ---------------------------------------------------------

def audit_sources(v37_row):
    source_info = v37_row.get("source_requirements", {})

    source_ids = source_info.get("declared_source_ids", [])
    v37_families = source_info.get(
        "source_families_indicated_by_references", []
    )

    source_text = normalize(source_ids)

    families = []

    # Only inspect declared source identifiers/titles.
    # Do not inspect general checkpoint knowledge text here.
    if contains_any(source_text, [
        "cmvr", "morth", "motor vehicles rules",
        "india code", "parivahan",
    ]):
        families.append("REGULATORY_REFERENCE_CANDIDATE")

    if contains_any(source_text, [
        "honda", "manufacturer", "oem",
        "owner manual", "service manual",
    ]):
        families.append("OEM_REFERENCE_CANDIDATE")

    if contains_any(source_text, [
        "ais-", "arai", "automotive industry standard",
    ]):
        families.append("TECHNICAL_STANDARD_REFERENCE_CANDIDATE")

    if contains_any(source_text, [
        "client checklist", "master checklist",
        "inspection checklist",
    ]):
        families.append("CLIENT_OR_CHECKLIST_REFERENCE_CANDIDATE")

    if not source_ids:
        families.append("NO_DECLARED_SOURCE_REFERENCE")

    flags = []

    if source_info.get("source_support_confirmed") is not False:
        flags.append("SOURCE_SUPPORT_STATUS_NEEDS_CONFIRMATION")

    if not source_ids:
        flags.append("SOURCE_REFERENCE_MISSING")

    if v37_families and not families:
        flags.append("V37_SOURCE_FAMILY_NOT_REPRODUCED_FROM_DECLARED_IDS")

    return {
        "declared_source_ids": source_ids,
        "v37_source_families": v37_families,
        "source_family_candidates_from_ids": unique(families),
        "source_support_confirmed": False,
        "source_relevance_verified": False,
        "legal_validity_verified": False,
        "vehicle_applicability_verified": False,
        "audit_flags": unique(flags),
        "human_review_required": True,
    }


# ---------------------------------------------------------
# Technical requirement audit
# ---------------------------------------------------------

def audit_technical_requirements(checkpoint, v37_row):
    knowledge = checkpoint.get("knowledge", {})

    thresholds = knowledge.get("technical_thresholds", [])
    if not isinstance(thresholds, list):
        thresholds = [thresholds] if thresholds else []

    v37_categories = v37_row.get(
        "technical_requirement_categories", []
    )

    flags = []

    if (
        "RECORDED_NUMERICAL_THRESHOLD" in v37_categories
        and not thresholds
    ):
        flags.append("V37_THRESHOLD_CATEGORY_WITHOUT_STRUCTURED_THRESHOLD")

    if thresholds:
        threshold_status = "STRUCTURED_THRESHOLD_PRESENT"
    else:
        threshold_status = "NO_STRUCTURED_THRESHOLD_RECORDED"

    # This does not prove whether a threshold is legally or
    # technically correct. It only checks whether one is recorded.
    return {
        "structured_thresholds_recorded": thresholds,
        "v37_technical_categories": v37_categories,
        "threshold_record_status": threshold_status,
        "technical_validity_confirmed": False,
        "legal_validity_confirmed": False,
        "audit_flags": unique(flags),
        "human_review_required": True,
    }


# ---------------------------------------------------------
# Checkpoint audit
# ---------------------------------------------------------

def audit_checkpoint(checkpoint, v37_row):
    evidence = audit_evidence(checkpoint, v37_row)
    methods = audit_inspection_method(checkpoint, v37_row)
    sources = audit_sources(v37_row)
    technical = audit_technical_requirements(checkpoint, v37_row)

    all_flags = unique(
        evidence["audit_flags"]
        + methods["audit_flags"]
        + sources["audit_flags"]
        + technical["audit_flags"]
    )

    return {
        "checkpoint_no": int(checkpoint["checkpoint_no"]),
        "checkpoint_name": checkpoint.get("name"),
        "section_no": checkpoint.get("section_no"),
        "section_name": checkpoint.get("section_name"),
        "classification": checkpoint.get("classification"),
        "active_for": checkpoint.get("active_for"),
        "is_active": checkpoint.get("is_active"),
        "is_conditional": checkpoint.get("is_conditional"),

        "evidence_audit": evidence,
        "inspection_method_audit": methods,
        "source_reference_audit": sources,
        "technical_requirement_audit": technical,

        "audit_flags": all_flags,
        "human_review_required": True,
        "audit_decision": (
            "REVIEW_REQUIRED" if all_flags else
            "NO_AUTOMATIC_ISSUE_DETECTED"
        ),

        "technical_support_confirmed": False,
        "safety_decision_made": False,
    }


# ---------------------------------------------------------
# Main
# ---------------------------------------------------------

def main():
    kb = load_json(KB_FILE)
    v37 = load_json(V37_FILE)

    checkpoints = kb.get("checkpoints", [])
    v37_rows = v37.get("checkpoint_matrix", [])

    kb_lookup = {
        int(row["checkpoint_no"]): row
        for row in checkpoints
    }

    v37_lookup = {
        get_checkpoint_number(row): row
        for row in v37_rows
    }

    results = []

    missing_v37 = []
    missing_kb = []

    for number, checkpoint in kb_lookup.items():
        v37_row = v37_lookup.get(number)

        if v37_row is None:
            missing_v37.append(number)
            continue

        results.append(
            audit_checkpoint(checkpoint, v37_row)
        )

    for number in v37_lookup:
        if number not in kb_lookup:
            missing_kb.append(number)

    flag_counts = Counter()
    evidence_status_counts = Counter()
    method_status_counts = Counter()
    decision_counts = Counter()

    for row in results:
        flag_counts.update(row["audit_flags"])

        evidence_status_counts.update([
            row["evidence_audit"]["evidence_status"]
        ])

        method_status_counts.update([
            row["inspection_method_audit"]["method_status"]
        ])

        decision_counts.update([row["audit_decision"]])

    summary = {
        "audit_version": "V3.8",
        "audit_type": "RULE_BASED_CLASSIFICATION_QUALITY_AUDIT",

        "knowledge_base_checkpoint_count": len(checkpoints),
        "v37_checkpoint_count": len(v37_rows),
        "audited_checkpoint_count": len(results),

        "missing_v37_checkpoint_numbers": sorted(missing_v37),
        "missing_kb_checkpoint_numbers": sorted(missing_kb),

        "evidence_status_distribution": dict(evidence_status_counts),
        "method_status_distribution": dict(method_status_counts),
        "audit_decision_distribution": dict(decision_counts),

        "audit_flag_distribution": dict(flag_counts),

        "checkpoints_with_audit_flags": sum(
            bool(row["audit_flags"]) for row in results
        ),

        "video_not_explicit_candidates": sum(
            "V37_VIDEO_NOT_EXPLICIT_IN_EVIDENCE_REQUIRED"
            in row["evidence_audit"]["audit_flags"]
            for row in results
        ),

        "source_support_confirmed_automatically": 0,
        "technical_validity_confirmed_automatically": 0,
        "legal_validity_confirmed_automatically": 0,
        "safety_decisions_made": 0,

        "important_note": (
            "V3.8 is a rule-based quality audit of V3.7 classifications. "
            "It checks whether labels can be traced to structured source "
            "fields or supporting text. Explicitly listed evidence is not "
            "automatically mandatory unless mandatory wording is present. "
            "Mentioned evidence is not treated as a confirmed requirement. "
            "Method candidates are heuristic text matches, not validated "
            "inspection procedures. Source identifiers do not prove source "
            "relevance, legal validity, or vehicle applicability. "
            "All results require human review. No safety or Pass/Fail "
            "decision is made. Original knowledge base and V3.7 reports "
            "are read-only inputs."
        ),
    }

    output = {
        "summary": summary,
        "checkpoint_audits": results,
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
        "evidence_status",
        "v37_evidence_categories",
        "explicit_evidence_categories",
        "mentioned_evidence_categories",
        "method_status",
        "v37_method_categories",
        "primary_method_candidates",
        "supporting_method_candidates",
        "source_family_candidates",
        "source_support_confirmed",
        "threshold_record_status",
        "audit_flags",
        "audit_decision",
        "human_review_required",
        "technical_support_confirmed",
        "safety_decision_made",
    ]

    with OUTPUT_CSV.open(
        "w", newline="", encoding="utf-8-sig"
    ) as file:
        writer = csv.DictWriter(file, fieldnames=columns)
        writer.writeheader()

        for row in results:
            evidence = row["evidence_audit"]
            methods = row["inspection_method_audit"]
            sources = row["source_reference_audit"]
            technical = row["technical_requirement_audit"]

            flat = {
                "checkpoint_no": row["checkpoint_no"],
                "checkpoint_name": row["checkpoint_name"],
                "section_no": row["section_no"],
                "section_name": row["section_name"],
                "classification": row["classification"],

                "evidence_status": evidence["evidence_status"],
                "v37_evidence_categories":
                    evidence["v37_evidence_categories"],
                "explicit_evidence_categories":
                    evidence["explicitly_listed_evidence_categories"],
                "mentioned_evidence_categories":
                    evidence["supporting_text_mentions"],

                "method_status": methods["method_status"],
                "v37_method_categories":
                    methods["v37_method_categories"],
                "primary_method_candidates":
                    methods["primary_method_candidates"],
                "supporting_method_candidates":
                    methods["supporting_method_candidates"],

                "source_family_candidates":
                    sources["source_family_candidates_from_ids"],
                "source_support_confirmed":
                    sources["source_support_confirmed"],

                "threshold_record_status":
                    technical["threshold_record_status"],

                "audit_flags": row["audit_flags"],
                "audit_decision": row["audit_decision"],
                "human_review_required": row["human_review_required"],
                "technical_support_confirmed":
                    row["technical_support_confirmed"],
                "safety_decision_made": row["safety_decision_made"],
            }

            for key in columns:
                if isinstance(flat.get(key), (list, dict)):
                    flat[key] = json.dumps(
                        flat[key], ensure_ascii=False
                    )

            writer.writerow(flat)

    print("\n========== CLASSIFICATION ACCURACY AUDIT V3.8 ==========")
    print(json.dumps(summary, indent=2, ensure_ascii=False))

    print("\nGenerated reports:")
    print(OUTPUT_JSON)
    print(OUTPUT_CSV)

    print("\nV3.8 completed. Original files unchanged.")


if __name__ == "__main__":
    main()
