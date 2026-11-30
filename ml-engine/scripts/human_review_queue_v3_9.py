
import csv
import json
from collections import Counter
from pathlib import Path


# =========================================================
# CONFIGURATION
# =========================================================

ROOT = Path(__file__).resolve().parents[2]

DATA_DIR = ROOT / "ml-engine" / "data"
REPORT_DIR = ROOT / "ml-engine" / "reports"

KB_FILE = (
    DATA_DIR / "processed" /
    "inspection_knowledge_base_integrated_v14.json"
)

V37_FILE = REPORT_DIR / "multi_dimensional_classification_v3_7.json"
V38_FILE = REPORT_DIR / "classification_accuracy_audit_v3_8.json"

OUTPUT_JSON = REPORT_DIR / "human_review_queue_v3_9.json"
OUTPUT_CSV = REPORT_DIR / "human_review_queue_v3_9.csv"


REVIEW_STATUSES = [
    "PENDING",
    "CONFIRMED",
    "CORRECTION_REQUIRED",
    "NOT_APPLICABLE",
]


# =========================================================
# UTILITIES
# =========================================================

def load_json(path):
    if not path.exists():
        raise FileNotFoundError(f"Required file missing: {path}")

    with path.open(encoding="utf-8") as file:
        return json.load(file)


def normalize(value):
    if value is None:
        return ""

    if isinstance(value, dict):
        return " ".join(normalize(v) for v in value.values())

    if isinstance(value, (list, tuple)):
        return " ".join(normalize(v) for v in value)

    return str(value).strip().lower()


def unique(values):
    return sorted(set(values))


def get_lookup(rows):
    return {
        int(row["checkpoint_no"]): row
        for row in rows
    }


def has_value(value):
    if value is None:
        return False

    if isinstance(value, str):
        return bool(value.strip())

    if isinstance(value, (list, dict, tuple)):
        return bool(value)

    return True


# =========================================================
# REVIEW REASON CLASSIFICATION
# =========================================================

def identify_content_gaps(checkpoint, v37, v38):
    """
    Detect missing or incomplete source fields.

    These are data-quality observations, not proof that
    the checkpoint is technically incorrect.
    """

    gaps = []

    evidence = checkpoint.get("evidence_required")
    assessment = checkpoint.get("assessment_method")

    knowledge = checkpoint.get("knowledge", {})
    provenance = checkpoint.get("provenance", {})

    if not has_value(assessment):
        gaps.append({
            "reason_code": "ORIGINAL_ASSESSMENT_METHOD_MISSING",
            "description": (
                "Original assessment_method field is empty."
            ),
            "basis": "DIRECT_SOURCE_FIELD_CHECK",
            "severity": "DATA_COMPLETENESS",
        })

    if not has_value(evidence):
        gaps.append({
            "reason_code": "ORIGINAL_EVIDENCE_REQUIREMENT_MISSING",
            "description": (
                "Original evidence_required field is empty."
            ),
            "basis": "DIRECT_SOURCE_FIELD_CHECK",
            "severity": "DATA_COMPLETENESS",
        })

    if not has_value(knowledge):
        gaps.append({
            "reason_code": "KNOWLEDGE_OBJECT_MISSING",
            "description": (
                "Checkpoint knowledge object is missing or empty."
            ),
            "basis": "DIRECT_SOURCE_FIELD_CHECK",
            "severity": "DATA_COMPLETENESS",
        })

    source_ids = (
        v37.get("source_requirements", {})
        .get("declared_source_ids", [])
    )

    if not source_ids:
        gaps.append({
            "reason_code": "DECLARED_SOURCE_REFERENCE_MISSING",
            "description": (
                "No declared source identifiers are recorded "
                "in the V3.7 checkpoint record."
            ),
            "basis": "V37_SOURCE_REFERENCE_CHECK",
            "severity": "SOURCE_TRACEABILITY",
        })

    if not has_value(provenance):
        gaps.append({
            "reason_code": "PROVENANCE_OBJECT_MISSING",
            "description": (
                "Original checkpoint provenance object is empty."
            ),
            "basis": "DIRECT_SOURCE_FIELD_CHECK",
            "severity": "SOURCE_TRACEABILITY",
        })

    research = v37.get("research_assessment", {})

    if research.get("current_status") == "NOT_RECORDED":
        gaps.append({
            "reason_code": "RESEARCH_STATUS_NOT_RECORDED",
            "description": (
                "Research status is not recorded."
            ),
            "basis": "V37_RESEARCH_STATUS_CHECK",
            "severity": "RESEARCH_COMPLETENESS",
        })

    return gaps


# =========================================================
# CLASSIFICATION MISMATCH CANDIDATES
# =========================================================

def identify_classification_candidates(v37, v38):
    """
    Identify discrepancies between V3.7 labels and
    traceability checks from V3.8.

    These are review candidates, not confirmed errors.
    """

    candidates = []

    evidence_audit = v38.get("evidence_audit", {})
    method_audit = v38.get("inspection_method_audit", {})
    source_audit = v38.get("source_reference_audit", {})
    technical_audit = v38.get(
        "technical_requirement_audit", {}
    )

    evidence_flags = evidence_audit.get("audit_flags", [])
    method_flags = method_audit.get("audit_flags", [])
    source_flags = source_audit.get("audit_flags", [])
    technical_flags = technical_audit.get("audit_flags", [])

    if (
        "V37_VIDEO_NOT_EXPLICIT_IN_EVIDENCE_REQUIRED"
        in evidence_flags
    ):
        candidates.append({
            "reason_code": "VIDEO_REQUIREMENT_TRACEABILITY",
            "description": (
                "V3.7 assigned VIDEO, but the original "
                "evidence_required field does not explicitly "
                "list video."
            ),
            "basis": "V37_VS_V38_COMPARISON",
            "review_question": (
                "Is video actually required, optional, or "
                "unnecessary for this checkpoint?"
            ),
        })

    if (
        "PRIMARY_METHOD_NOT_IDENTIFIED_FROM_EXPLICIT_FIELD"
        in method_flags
    ):
        candidates.append({
            "reason_code": "PRIMARY_METHOD_TRACEABILITY",
            "description": (
                "V3.8 could not identify a primary method "
                "using its current keyword rules."
            ),
            "basis": "LIMITED_KEYWORD_MATCHER",
            "review_question": (
                "Does the original assessment method clearly "
                "define how this checkpoint should be inspected?"
            ),
        })

    method_mappings = [
        (
            "V37_VISUAL_METHOD_NOT_FOUND_IN_METHOD_FIELDS",
            "VISUAL_METHOD_TRACEABILITY",
            "Is visual inspection actually required?",
        ),
        (
            "V37_FUNCTIONAL_METHOD_NOT_FOUND_IN_METHOD_FIELDS",
            "FUNCTIONAL_METHOD_TRACEABILITY",
            "Is a functional test actually required?",
        ),
        (
            "V37_MEASUREMENT_NOT_FOUND_IN_METHOD_FIELDS",
            "MEASUREMENT_METHOD_TRACEABILITY",
            "Is measurement actually required?",
        ),
        (
            "V37_ROAD_TEST_NOT_FOUND_IN_METHOD_FIELDS",
            "ROAD_TEST_METHOD_TRACEABILITY",
            "Does this checkpoint genuinely require a road test?",
        ),
    ]

    for flag, code, question in method_mappings:
        if flag in method_flags:
            candidates.append({
                "reason_code": code,
                "description": (
                    f"V3.7 method category could not be traced "
                    f"using V3.8's current keyword rules: {flag}."
                ),
                "basis": "LIMITED_KEYWORD_MATCHER",
                "review_question": question,
            })

    if (
        "V37_SOURCE_FAMILY_NOT_REPRODUCED_FROM_DECLARED_IDS"
        in source_flags
    ):
        candidates.append({
            "reason_code": "SOURCE_FAMILY_CLASSIFICATION_REVIEW",
            "description": (
                "V3.7 source family was not reproduced by "
                "V3.8's source identifier matching rules."
            ),
            "basis": "SOURCE_NAME_MATCHING_LIMITATION",
            "review_question": (
                "Does the declared source actually belong "
                "to the assigned source family?"
            ),
        })

    if (
        "V37_THRESHOLD_CATEGORY_WITHOUT_STRUCTURED_THRESHOLD"
        in technical_flags
    ):
        candidates.append({
            "reason_code": "NUMERICAL_THRESHOLD_TRACEABILITY",
            "description": (
                "V3.7 recorded a numerical-threshold category "
                "but V3.8 did not find a structured threshold."
            ),
            "basis": "V37_VS_V38_COMPARISON",
            "review_question": (
                "Is there a documented numerical limit, "
                "and where is its authoritative source?"
            ),
        })

    return candidates


# =========================================================
# AUDIT TOOL LIMITATIONS
# =========================================================

def identify_tool_limitations(v38):
    """
    Explain limitations of the audit rules.
    These must not be converted into confirmed content gaps.
    """

    limitations = []

    evidence = v38.get("evidence_audit", {})
    methods = v38.get("inspection_method_audit", {})

    if (
        "EVIDENCE_MANDATORY_STATUS_UNCLEAR"
        in evidence.get("audit_flags", [])
    ):
        limitations.append({
            "limitation_code": "EVIDENCE_MANDATORY_WORDING_LIMITATION",
            "description": (
                "V3.8 expects explicit mandatory wording. "
                "The original evidence_required field may "
                "already represent requirements without "
                "using words such as mandatory or required."
            ),
            "interpretation": (
                "Do not automatically classify this as "
                "a missing evidence requirement."
            ),
        })

    if (
        "PRIMARY_METHOD_NOT_IDENTIFIED_FROM_EXPLICIT_FIELD"
        in methods.get("audit_flags", [])
    ):
        limitations.append({
            "limitation_code": "INSPECTION_METHOD_VOCABULARY_LIMITATION",
            "description": (
                "V3.8 recognizes a limited list of inspection "
                "method phrases. Other valid descriptions "
                "may not match its patterns."
            ),
            "interpretation": (
                "A missing keyword match does not prove "
                "that the inspection method is missing."
            ),
        })

    if evidence.get("supporting_text_mentions"):
        limitations.append({
            "limitation_code": "SUPPORTING_TEXT_NOT_NECESSARILY_MANDATORY",
            "description": (
                "Evidence terms may appear in supporting "
                "knowledge text without defining mandatory "
                "evidence requirements."
            ),
            "interpretation": (
                "Review original evidence_required separately "
                "from supporting text."
            ),
        })

    return limitations


# =========================================================
# PRIORITY ASSIGNMENT
# =========================================================

def assign_priority(checkpoint, gaps, candidates):
    """
    Review scheduling priority only.

    This is not a safety rating or technical severity.
    """

    classification = normalize(
        checkpoint.get("classification")
    )

    reason_codes = {
        item["reason_code"] for item in gaps + candidates
    }

    direct_gap_codes = {
        "ORIGINAL_ASSESSMENT_METHOD_MISSING",
        "ORIGINAL_EVIDENCE_REQUIREMENT_MISSING",
        "KNOWLEDGE_OBJECT_MISSING",
        "DECLARED_SOURCE_REFERENCE_MISSING",
        "PROVENANCE_OBJECT_MISSING",
    }

    has_direct_gap = bool(reason_codes & direct_gap_codes)

    high_impact_candidates = {
        "NUMERICAL_THRESHOLD_TRACEABILITY",
        "SOURCE_FAMILY_CLASSIFICATION_REVIEW",
        "VIDEO_REQUIREMENT_TRACEABILITY",
    }

    has_high_impact_candidate = bool(
        reason_codes & high_impact_candidates
    )

    if classification == "critical" and (
        has_direct_gap or has_high_impact_candidate
    ):
        return "P1"

    if has_direct_gap or has_high_impact_candidate:
        return "P2"

    if classification == "critical" or candidates:
        return "P2"

    return "P3"


def priority_description(priority):
    return {
        "P1": (
            "Review first: critical checkpoint with a direct "
            "data gap or significant technical traceability candidate."
        ),
        "P2": (
            "Review next: direct source-field gap or "
            "classification traceability candidate."
        ),
        "P3": (
            "Routine review: no direct gap identified, "
            "but human verification remains pending."
        ),
    }[priority]


# =========================================================
# QUEUE ITEM
# =========================================================

def create_queue_item(checkpoint, v37, v38):
    gaps = identify_content_gaps(checkpoint, v37, v38)

    candidates = identify_classification_candidates(
        v37, v38
    )

    limitations = identify_tool_limitations(v38)

    priority = assign_priority(
        checkpoint, gaps, candidates
    )

    all_reasons = unique(
        [item["reason_code"] for item in gaps]
        + [item["reason_code"] for item in candidates]
    )

    return {
        "checkpoint_no": int(checkpoint["checkpoint_no"]),
        "checkpoint_name": checkpoint.get("name"),
        "section_no": checkpoint.get("section_no"),
        "section_name": checkpoint.get("section_name"),

        "checkpoint_classification": checkpoint.get(
            "classification"
        ),

        "vehicle_applicability": checkpoint.get("active_for"),
        "is_active": checkpoint.get("is_active"),
        "is_conditional": checkpoint.get("is_conditional"),

        "review_priority": priority,
        "priority_explanation": priority_description(priority),

        "original_assessment_method":
            checkpoint.get("assessment_method"),

        "original_evidence_required":
            checkpoint.get("evidence_required"),

        "v37_inspection_methods":
            v37.get("inspection_method_categories", []),

        "v37_evidence_categories":
            v37.get("evidence_categories", []),

        "v37_technical_requirements":
            v37.get("technical_requirement_categories", []),

        "v37_source_requirements":
            v37.get("source_requirements", {}),

        "content_gaps": gaps,
        "classification_review_candidates": candidates,
        "audit_tool_limitations": limitations,

        "review_reason_codes": all_reasons,

        "review_status": "PENDING",
        "allowed_review_statuses": REVIEW_STATUSES,

        "reviewer": None,
        "reviewed_at": None,
        "review_notes": None,

        "technical_requirement_changed": False,
        "technical_support_confirmed": False,
        "safety_decision_made": False,
    }


# =========================================================
# MAIN
# =========================================================

def main():
    kb = load_json(KB_FILE)
    v37 = load_json(V37_FILE)
    v38 = load_json(V38_FILE)

    checkpoints = kb.get("checkpoints", [])
    v37_rows = v37.get("checkpoint_matrix", [])
    v38_rows = v38.get("checkpoint_audits", [])

    v37_lookup = get_lookup(v37_rows)
    v38_lookup = get_lookup(v38_rows)

    results = []

    missing_v37 = []
    missing_v38 = []

    for checkpoint in checkpoints:
        number = int(checkpoint["checkpoint_no"])

        v37_row = v37_lookup.get(number)
        v38_row = v38_lookup.get(number)

        if v37_row is None:
            missing_v37.append(number)
            continue

        if v38_row is None:
            missing_v38.append(number)
            continue

        results.append(
            create_queue_item(
                checkpoint,
                v37_row,
                v38_row,
            )
        )

    priority_counts = Counter(
        row["review_priority"] for row in results
    )

    status_counts = Counter(
        row["review_status"] for row in results
    )

    classification_counts = Counter(
        normalize(row["checkpoint_classification"])
        for row in results
    )

    content_gap_counts = Counter()
    candidate_counts = Counter()
    limitation_counts = Counter()

    for row in results:
        content_gap_counts.update(
            item["reason_code"]
            for item in row["content_gaps"]
        )

        candidate_counts.update(
            item["reason_code"]
            for item in row["classification_review_candidates"]
        )

        limitation_counts.update(
            item["limitation_code"]
            for item in row["audit_tool_limitations"]
        )

    p1_items = [
        row for row in results
        if row["review_priority"] == "P1"
    ]

    p2_items = [
        row for row in results
        if row["review_priority"] == "P2"
    ]

    p3_items = [
        row for row in results
        if row["review_priority"] == "P3"
    ]

    summary = {
        "audit_version": "V3.9",
        "audit_type": "HUMAN_REVIEW_QUEUE",

        "knowledge_base_checkpoint_count": len(checkpoints),
        "v37_checkpoint_count": len(v37_rows),
        "v38_checkpoint_count": len(v38_rows),
        "queue_checkpoint_count": len(results),

        "missing_v37_checkpoint_numbers": sorted(missing_v37),
        "missing_v38_checkpoint_numbers": sorted(missing_v38),

        "review_priority_distribution": dict(priority_counts),
        "review_status_distribution": dict(status_counts),

        "checkpoint_classification_distribution":
            dict(classification_counts),

        "direct_content_gap_distribution":
            dict(content_gap_counts),

        "classification_review_candidate_distribution":
            dict(candidate_counts),

        "audit_tool_limitation_distribution":
            dict(limitation_counts),

        "p1_checkpoint_numbers": [
            row["checkpoint_no"] for row in p1_items
        ],

        "p2_checkpoint_numbers": [
            row["checkpoint_no"] for row in p2_items
        ],

        "p3_checkpoint_numbers": [
            row["checkpoint_no"] for row in p3_items
        ],

        "pending_human_reviews": len(results),

        "technical_support_confirmed_automatically": 0,
        "technical_requirements_modified": 0,
        "safety_decisions_made": 0,

        "important_note": (
            "V3.9 creates a human review queue from the original "
            "knowledge base and V3.7/V3.8 reports. Direct content "
            "gaps, classification traceability candidates and "
            "audit-tool limitations are separated. Priority labels "
            "schedule review only; they are not safety severity "
            "ratings. A keyword mismatch is not proof of an error. "
            "All records remain pending until human review. "
            "No technical requirement, source validity, legal "
            "interpretation or safety decision is automatically "
            "confirmed or changed. All input files are read-only."
        ),
    }

    output = {
        "summary": summary,
        "human_review_queue": results,
        "review_status_options": REVIEW_STATUSES,
    }

    REPORT_DIR.mkdir(parents=True, exist_ok=True)

    with OUTPUT_JSON.open("w", encoding="utf-8") as file:
        json.dump(output, file, indent=2, ensure_ascii=False)

    columns = [
        "checkpoint_no",
        "checkpoint_name",
        "section_no",
        "section_name",
        "checkpoint_classification",
        "vehicle_applicability",
        "review_priority",
        "priority_explanation",
        "original_assessment_method",
        "original_evidence_required",
        "v37_inspection_methods",
        "v37_evidence_categories",
        "v37_technical_requirements",
        "content_gaps",
        "classification_review_candidates",
        "audit_tool_limitations",
        "review_reason_codes",
        "review_status",
        "reviewer",
        "reviewed_at",
        "review_notes",
    ]

    with OUTPUT_CSV.open(
        "w",
        newline="",
        encoding="utf-8-sig",
    ) as file:
        writer = csv.DictWriter(
            file,
            fieldnames=columns,
        )
        writer.writeheader()

        for row in results:
            flat = {
                "checkpoint_no": row["checkpoint_no"],
                "checkpoint_name": row["checkpoint_name"],
                "section_no": row["section_no"],
                "section_name": row["section_name"],
                "checkpoint_classification":
                    row["checkpoint_classification"],
                "vehicle_applicability":
                    row["vehicle_applicability"],
                "review_priority": row["review_priority"],
                "priority_explanation":
                    row["priority_explanation"],
                "original_assessment_method":
                    row["original_assessment_method"],
                "original_evidence_required":
                    row["original_evidence_required"],
                "v37_inspection_methods":
                    row["v37_inspection_methods"],
                "v37_evidence_categories":
                    row["v37_evidence_categories"],
                "v37_technical_requirements":
                    row["v37_technical_requirements"],
                "content_gaps": row["content_gaps"],
                "classification_review_candidates":
                    row["classification_review_candidates"],
                "audit_tool_limitations":
                    row["audit_tool_limitations"],
                "review_reason_codes":
                    row["review_reason_codes"],
                "review_status": row["review_status"],
                "reviewer": row["reviewer"],
                "reviewed_at": row["reviewed_at"],
                "review_notes": row["review_notes"],
            }

            for key, value in flat.items():
                if isinstance(value, (list, dict)):
                    flat[key] = json.dumps(
                        value, ensure_ascii=False
                    )

            writer.writerow(flat)

    print("\n========== HUMAN REVIEW QUEUE V3.9 ==========")
    print(json.dumps(summary, indent=2, ensure_ascii=False))

    print("\nGenerated reports:")
    print(OUTPUT_JSON)
    print(OUTPUT_CSV)

    print("\nV3.9 completed. All original inputs unchanged.")


if __name__ == "__main__":
    main()
