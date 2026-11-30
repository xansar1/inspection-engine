
import csv
import json
import re
import hashlib
from collections import Counter
from datetime import datetime, timezone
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
V39_FILE = REPORT_DIR / "human_review_queue_v3_9.json"

V40_REVIEW_FILE = (
    DATA_DIR / "human_reviews" /
    "human_review_decisions_v4_0.json"
)

OUTPUT_JSON = REPORT_DIR / "hybrid_automated_review_v4_1.json"
OUTPUT_CSV = REPORT_DIR / "hybrid_automated_review_v4_1.csv"

VERSION = "4.1"


# =========================================================
# UTILITIES
# =========================================================

def load_json(path, required=True):
    if not path.exists():
        if required:
            raise FileNotFoundError(f"Missing required file: {path}")
        return None

    with path.open(encoding="utf-8") as file:
        return json.load(file)


def normalize(value):
    if value is None:
        return ""

    if isinstance(value, dict):
        return " ".join(normalize(v) for v in value.values())

    if isinstance(value, (list, tuple)):
        return " ".join(normalize(v) for v in value)

    return re.sub(r"\s+", " ", str(value)).strip().lower()


def contains_any(text, terms):
    return any(term in text for term in terms)


def unique(items):
    return sorted(set(items))


def safe_list(value):
    if value is None:
        return []

    if isinstance(value, list):
        return value

    return [value]


def now_utc():
    return datetime.now(timezone.utc).isoformat()


def file_sha256(path):
    digest = hashlib.sha256()

    with path.open("rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(chunk)

    return digest.hexdigest()


# =========================================================
# METHOD TRACEABILITY
# =========================================================

METHOD_RULES = {
    "DOCUMENT_COMPARISON": [
        "match vs rc",
        "compare with rc",
        "compare against rc",
        "registration certificate",
        "document verification",
        "compare document",
        "cross-check with document",
    ],

    "VISUAL_INSPECTION": [
        "visual inspection",
        "visually inspect",
        "visual check",
        "inspect visually",
        "visual examination",
    ],

    "MEASUREMENT": [
        "measure",
        "measurement",
        "measuring",
        "gauge",
        "micrometer",
        "vernier",
    ],

    "FUNCTIONAL_TEST": [
        "functional test",
        "check operation",
        "verify operation",
        "test operation",
        "operate the",
    ],

    "ROAD_TEST": [
        "road test",
        "test ride",
        "test drive",
        "ride the vehicle",
    ],
}


def audit_method_traceability(checkpoint, v37):
    assessment = normalize(
        checkpoint.get("assessment_method")
    )

    steps = normalize(
        checkpoint.get("knowledge", {}).get(
            "inspection_steps", []
        )
    )

    source_text = assessment + " " + steps

    declared_methods = v37.get(
        "inspection_method_categories", []
    )

    supported = []
    unsupported = []

    for category in declared_methods:
        terms = METHOD_RULES.get(category, [])

        if contains_any(source_text, terms):
            supported.append(category)
        else:
            unsupported.append(category)

    findings = []

    if not assessment:
        findings.append({
            "code": "ASSESSMENT_METHOD_EMPTY",
            "type": "SOURCE_DATA_GAP",
            "message": "Original assessment_method is empty.",
        })

    if unsupported:
        findings.append({
            "code": "METHOD_NOT_TRACEABLE_BY_CURRENT_RULES",
            "type": "TRACEABILITY_CANDIDATE",
            "message": (
                "Some V3.7 methods could not be matched "
                "to the current source-field vocabulary."
            ),
            "categories": unsupported,
        })

    if not declared_methods:
        findings.append({
            "code": "NO_METHOD_CLASSIFICATION",
            "type": "CLASSIFICATION_GAP",
            "message": "V3.7 contains no inspection method category.",
        })

    return {
        "original_assessment_method":
            checkpoint.get("assessment_method"),

        "v37_methods": declared_methods,
        "traceable_methods": unique(supported),
        "unmatched_methods": unique(unsupported),

        "method_traceability": (
            "PARTIAL"
            if supported and unsupported
            else "TRACEABLE"
            if supported
            else "NOT_ESTABLISHED"
        ),

        "findings": findings,
    }


# =========================================================
# EVIDENCE TRACEABILITY
# =========================================================

EVIDENCE_RULES = {
    "PHOTO": [
        "photo",
        "photograph",
        "image",
        "picture",
    ],

    "VIDEO": [
        "video",
        "video recording",
    ],

    "DOCUMENT": [
        "document",
        "registration certificate",
        "rc copy",
        "certificate",
        "invoice",
    ],

    "MEASUREMENT_RECORD": [
        "measurement",
        "measured value",
        "reading",
        "gauge reading",
        "measurement record",
    ],

    "TEST_RESULT": [
        "test result",
        "test report",
        "functional test result",
    ],
}


def audit_evidence_traceability(checkpoint, v37):
    original = normalize(
        checkpoint.get("evidence_required")
    )

    knowledge = normalize(
        checkpoint.get("knowledge", {}).get(
            "evidence_instructions", ""
        )
    )

    supporting = original + " " + knowledge

    declared = v37.get("evidence_categories", [])

    supported = []
    unmatched = []

    for category in declared:
        terms = EVIDENCE_RULES.get(category, [])

        if contains_any(supporting, terms):
            supported.append(category)
        else:
            unmatched.append(category)

    original_categories = []

    for category, terms in EVIDENCE_RULES.items():
        if contains_any(original, terms):
            original_categories.append(category)

    findings = []

    if not original:
        findings.append({
            "code": "ORIGINAL_EVIDENCE_FIELD_EMPTY",
            "type": "SOURCE_DATA_GAP",
            "message": "Original evidence_required is empty.",
        })

    if unmatched:
        findings.append({
            "code": "EVIDENCE_NOT_TRACEABLE_BY_CURRENT_RULES",
            "type": "TRACEABILITY_CANDIDATE",
            "message": (
                "V3.7 evidence categories could not be "
                "matched to the current source vocabulary."
            ),
            "categories": unmatched,
        })

    if (
        "VIDEO" in declared
        and "VIDEO" not in original_categories
    ):
        findings.append({
            "code": "VIDEO_NOT_EXPLICIT_IN_ORIGINAL_EVIDENCE",
            "type": "POTENTIAL_OVERCLASSIFICATION",
            "message": (
                "Video is assigned in V3.7 but is not "
                "explicitly listed in evidence_required."
            ),
        })

    return {
        "original_evidence_required":
            checkpoint.get("evidence_required"),

        "v37_evidence_categories": declared,

        "originally_listed_categories":
            unique(original_categories),

        "traceable_categories": unique(supported),
        "unmatched_categories": unique(unmatched),

        "evidence_traceability": (
            "PARTIAL"
            if supported and unmatched
            else "TRACEABLE"
            if supported
            else "NOT_ESTABLISHED"
        ),

        "mandatory_status": (
            "NOT_DETERMINED_BY_THIS_AUDIT"
        ),

        "findings": findings,
    }


# =========================================================
# TECHNICAL REQUIREMENT TRACEABILITY
# =========================================================

TECHNICAL_RULES = {
    "DOCUMENT_COMPARISON_CRITERIA": [
        "match vs rc",
        "compare with rc",
        "registration certificate",
        "document comparison",
        "compare document",
    ],

    "VISUAL_DEFECT_CRITERIA": [
        "visual inspection",
        "visually inspect",
        "crack",
        "rust",
        "leak",
        "damage",
        "corrosion",
        "wear",
    ],

    "NUMERICAL_OR_MEASUREMENT_CRITERIA": [
        "measure",
        "measurement",
        "measured value",
        "minimum",
        "maximum",
        "thickness",
        "depth",
        "pressure",
        "free play",
        "clearance",
        "tolerance",
    ],

    "FUNCTIONAL_CRITERIA": [
        "functional test",
        "operation",
        "operate",
        "working condition",
        "function",
        "test operation",
    ],
}


def audit_technical_traceability(checkpoint, v37):
    knowledge = checkpoint.get("knowledge", {})

    text = normalize([
        checkpoint.get("assessment_method"),
        checkpoint.get("name"),
        knowledge.get("purpose"),
        knowledge.get("inspection_steps"),
        knowledge.get("pass_criteria"),
        knowledge.get("fail_criteria"),
    ])

    declared = v37.get(
        "technical_requirement_categories", []
    )

    thresholds = knowledge.get(
        "technical_thresholds", []
    )

    if not isinstance(thresholds, list):
        thresholds = [thresholds] if thresholds else []

    supported = []
    unmatched = []

    for category in declared:
        terms = TECHNICAL_RULES.get(category, [])

        if category == "RECORDED_NUMERICAL_THRESHOLD":
            if thresholds:
                supported.append(category)
            else:
                unmatched.append(category)

        elif contains_any(text, terms):
            supported.append(category)

        else:
            unmatched.append(category)

    findings = []

    if unmatched:
        findings.append({
            "code": "TECHNICAL_CATEGORY_NOT_TRACEABLE",
            "type": "TRACEABILITY_CANDIDATE",
            "message": (
                "Some technical categories cannot be traced "
                "using the current rule vocabulary."
            ),
            "categories": unmatched,
        })

    if thresholds:
        findings.append({
            "code": "STRUCTURED_THRESHOLD_PRESENT",
            "type": "INFORMATION",
            "message": (
                "A structured threshold is recorded. "
                "Its technical and legal validity is not verified."
            ),
        })

    return {
        "v37_technical_categories": declared,
        "traceable_categories": unique(supported),
        "unmatched_categories": unique(unmatched),

        "structured_thresholds": thresholds,

        "technical_validity": "NOT_VERIFIED",
        "legal_validity": "NOT_VERIFIED",
        "vehicle_applicability": "NOT_VERIFIED",

        "findings": findings,
    }


# =========================================================
# SOURCE TRACEABILITY
# =========================================================

def audit_source_traceability(checkpoint, v37):
    declared = safe_list(
        v37.get("source_requirements", {}).get(
            "declared_source_ids", []
        )
    )

    provenance = checkpoint.get("provenance", {})

    provenance_text = normalize(provenance)

    provenance_matches = []
    provenance_unmatched = []

    for source in declared:
        source_text = normalize(source)

        if source_text and source_text in provenance_text:
            provenance_matches.append(source)
        else:
            provenance_unmatched.append(source)

    findings = []

    if not declared:
        findings.append({
            "code": "NO_DECLARED_SOURCE",
            "type": "SOURCE_TRACEABILITY_GAP",
            "message": "No source identifiers are declared.",
        })

    if provenance_unmatched:
        findings.append({
            "code": "SOURCE_NOT_FOUND_IN_PROVENANCE",
            "type": "TRACEABILITY_CANDIDATE",
            "message": (
                "Some declared source identifiers were not "
                "found in the checkpoint provenance text."
            ),
            "sources": provenance_unmatched,
        })

    return {
        "declared_source_ids": declared,
        "provenance_matches": provenance_matches,
        "provenance_unmatched": provenance_unmatched,

        "source_traceability": (
            "PARTIAL"
            if provenance_matches and provenance_unmatched
            else "TRACEABLE"
            if provenance_matches
            else "NOT_ESTABLISHED"
        ),

        "source_content_verified": False,
        "source_relevance_verified": False,
        "legal_validity_verified": False,
        "oem_applicability_verified": False,

        "findings": findings,
    }


# =========================================================
# RESEARCH STATUS AUDIT
# =========================================================

def audit_research_status(v37):
    research = v37.get("research_assessment", {})

    status = research.get(
        "current_status", "NOT_RECORDED"
    )

    gaps = safe_list(research.get("research_gaps", []))

    findings = []

    if status in [
        "NOT_RECORDED",
        "not_recorded",
        None,
    ]:
        findings.append({
            "code": "RESEARCH_STATUS_MISSING",
            "type": "SOURCE_DATA_GAP",
            "message": "Research status is not recorded.",
        })

    if status == "partially_researched":
        findings.append({
            "code": "RESEARCH_VERIFICATION_INCOMPLETE",
            "type": "EXPERT_RESEARCH_REQUIRED",
            "message": (
                "Checkpoint remains partially researched."
            ),
        })

    return {
        "current_status": status,
        "research_gaps": gaps,
        "verification_note_present":
            research.get("verification_note_present", False),

        "findings": findings,
    }


# =========================================================
# DUPLICATE CLASSIFICATION DETECTION
# =========================================================

def detect_duplicate_categories(v37):
    dimensions = {
        "inspection_methods":
            v37.get("inspection_method_categories", []),

        "evidence_categories":
            v37.get("evidence_categories", []),

        "technical_categories":
            v37.get("technical_requirement_categories", []),
    }

    findings = []

    for dimension, categories in dimensions.items():
        if len(categories) != len(set(categories)):
            findings.append({
                "code": "DUPLICATE_CATEGORY",
                "type": "DATA_CONSISTENCY",
                "dimension": dimension,
                "message": (
                    f"Duplicate categories detected in {dimension}."
                ),
            })

    return findings


# =========================================================
# REVIEW ROUTING
# =========================================================

def route_review(checkpoint, audits):
    classification = normalize(
        checkpoint.get("classification")
    )

    all_findings = []

    for audit in audits.values():
        all_findings.extend(
            audit.get("findings", [])
        )

    finding_types = {
        item.get("type")
        for item in all_findings
    }

    expert_required = (
        classification == "critical"
        or "EXPERT_RESEARCH_REQUIRED" in finding_types
        or "POTENTIAL_OVERCLASSIFICATION" in finding_types
    )

    direct_gaps = [
        item for item in all_findings
        if item.get("type") == "SOURCE_DATA_GAP"
    ]

    if expert_required:
        route = "EXPERT_REVIEW_REQUIRED"

    elif direct_gaps:
        route = "HUMAN_DATA_REVIEW_REQUIRED"

    elif all_findings:
        route = "HUMAN_VERIFICATION_CANDIDATE"

    else:
        route = "ROUTINE_REVIEW_CANDIDATE"

    return {
        "review_route": route,
        "human_review_required": True,
        "expert_review_required": expert_required,
        "finding_count": len(all_findings),
        "finding_codes": unique([
            item.get("code", "UNKNOWN")
            for item in all_findings
        ]),
    }


# =========================================================
# CHECKPOINT AUDIT
# =========================================================

def audit_checkpoint(checkpoint, v37, v38, v39, old_review):
    method = audit_method_traceability(checkpoint, v37)
    evidence = audit_evidence_traceability(checkpoint, v37)
    technical = audit_technical_traceability(checkpoint, v37)
    sources = audit_source_traceability(checkpoint, v37)
    research = audit_research_status(v37)

    duplicate_findings = detect_duplicate_categories(v37)

    audits = {
        "inspection_method": method,
        "evidence": evidence,
        "technical_requirements": technical,
        "sources": sources,
        "research": research,
    }

    routing = route_review(checkpoint, audits)

    all_findings = []

    for audit in audits.values():
        all_findings.extend(audit["findings"])

    all_findings.extend(duplicate_findings)

    existing_status = old_review.get(
        "review_status", "PENDING"
    )

    # Existing human decisions are preserved and never
    # automatically replaced by the automated engine.
    return {
        "checkpoint_no": checkpoint["checkpoint_no"],
        "checkpoint_name": checkpoint.get("name"),
        "section_no": checkpoint.get("section_no"),
        "section_name": checkpoint.get("section_name"),
        "classification": checkpoint.get("classification"),
        "active_for": checkpoint.get("active_for"),

        "inspection_method_audit": method,
        "evidence_audit": evidence,
        "technical_requirement_audit": technical,
        "source_audit": sources,
        "research_audit": research,

        "duplicate_classification_findings":
            duplicate_findings,

        "automated_findings": all_findings,

        "routing": routing,

        "existing_human_review": {
            "review_status": existing_status,
            "reviewer": old_review.get("reviewer"),
            "reviewed_at": old_review.get("reviewed_at"),
            "review_notes": old_review.get("review_notes"),
        },

        "automated_decision": "NO_AUTOMATIC_APPROVAL",
        "technical_support_confirmed": False,
        "safety_decision_made": False,
        "technical_requirements_modified": False,
    }


# =========================================================
# MAIN
# =========================================================

def main():
    kb = load_json(KB_FILE)
    v37 = load_json(V37_FILE)
    v38 = load_json(V38_FILE)
    v39 = load_json(V39_FILE)

    review_database = load_json(
        V40_REVIEW_FILE,
        required=False,
    )

    old_reviews = (
        review_database.get("reviews", {})
        if review_database
        else {}
    )

    checkpoints = kb.get("checkpoints", [])

    v37_lookup = {
        int(row["checkpoint_no"]): row
        for row in v37.get("checkpoint_matrix", [])
    }

    v38_lookup = {
        int(row["checkpoint_no"]): row
        for row in v38.get("checkpoint_audits", [])
    }

    v39_lookup = {
        int(row["checkpoint_no"]): row
        for row in v39.get("human_review_queue", [])
    }

    results = []
    missing_records = []

    for checkpoint in checkpoints:
        number = int(checkpoint["checkpoint_no"])

        if (
            number not in v37_lookup
            or number not in v38_lookup
            or number not in v39_lookup
        ):
            missing_records.append(number)
            continue

        old_review = old_reviews.get(str(number), {})

        results.append(
            audit_checkpoint(
                checkpoint,
                v37_lookup[number],
                v38_lookup[number],
                v39_lookup[number],
                old_review,
            )
        )

    # -----------------------------------------------------
    # SUMMARY
    # -----------------------------------------------------

    route_counts = Counter(
        row["routing"]["review_route"]
        for row in results
    )

    human_status_counts = Counter(
        row["existing_human_review"]["review_status"]
        for row in results
    )

    finding_counts = Counter()

    for row in results:
        finding_counts.update(
            item["code"]
            for item in row["automated_findings"]
        )

    summary = {
        "engine_version": "V4.1",
        "engine_type": "HYBRID_RULE_BASED_AUTOMATED_REVIEW",

        "knowledge_base_checkpoint_count": len(checkpoints),
        "audited_checkpoint_count": len(results),
        "missing_checkpoint_numbers": missing_records,

        "review_routing_distribution": dict(route_counts),
        "existing_human_review_distribution":
            dict(human_status_counts),

        "automated_finding_distribution":
            dict(finding_counts),

        "existing_human_reviews_preserved": len(old_reviews),

        "technical_support_confirmed_automatically": 0,
        "legal_validity_confirmed_automatically": 0,
        "oem_applicability_confirmed_automatically": 0,
        "safety_decisions_made": 0,
        "technical_requirements_modified": 0,

        "important_note": (
            "V4.1 is a deterministic rule-based traceability and "
            "consistency audit. Matching text does not prove technical "
            "correctness. Unmatched text does not prove an error. "
            "Review routing is a workflow recommendation, not a safety "
            "rating. Existing V4.0 human decisions are read-only inputs. "
            "No human decision is automatically created, changed or "
            "confirmed. Source validity, technical correctness, legal "
            "compliance and vehicle applicability remain unverified. "
            "The original knowledge base and all previous reports "
            "are read-only."
        ),
    }

    output = {
        "engine_version": "V4.1",
        "generated_at": now_utc(),
        "summary": summary,
        "checkpoint_reviews": results,
    }

    REPORT_DIR.mkdir(parents=True, exist_ok=True)

    # -----------------------------------------------------
    # JSON OUTPUT
    # -----------------------------------------------------

    with OUTPUT_JSON.open("w", encoding="utf-8") as file:
        json.dump(
            output,
            file,
            indent=2,
            ensure_ascii=False,
        )

    # -----------------------------------------------------
    # CSV OUTPUT
    # -----------------------------------------------------

    columns = [
        "checkpoint_no",
        "checkpoint_name",
        "section_name",
        "classification",
        "review_route",
        "finding_count",
        "finding_codes",
        "method_traceability",
        "evidence_traceability",
        "source_traceability",
        "research_status",
        "existing_human_review_status",
        "human_review_required",
        "expert_review_required",
        "technical_support_confirmed",
        "safety_decision_made",
    ]

    with OUTPUT_CSV.open(
        "w",
        newline="",
        encoding="utf-8-sig",
    ) as file:
        writer = csv.DictWriter(file, fieldnames=columns)
        writer.writeheader()

        for row in results:
            flat = {
                "checkpoint_no": row["checkpoint_no"],
                "checkpoint_name": row["checkpoint_name"],
                "section_name": row["section_name"],
                "classification": row["classification"],

                "review_route":
                    row["routing"]["review_route"],

                "finding_count":
                    row["routing"]["finding_count"],

                "finding_codes":
                    row["routing"]["finding_codes"],

                "method_traceability":
                    row["inspection_method_audit"][
                        "method_traceability"
                    ],

                "evidence_traceability":
                    row["evidence_audit"][
                        "evidence_traceability"
                    ],

                "source_traceability":
                    row["source_audit"][
                        "source_traceability"
                    ],

                "research_status":
                    row["research_audit"]["current_status"],

                "existing_human_review_status":
                    row["existing_human_review"]["review_status"],

                "human_review_required":
                    row["routing"]["human_review_required"],

                "expert_review_required":
                    row["routing"]["expert_review_required"],

                "technical_support_confirmed": False,
                "safety_decision_made": False,
            }

            for key in ["finding_codes"]:
                flat[key] = json.dumps(
                    flat[key], ensure_ascii=False
                )

            writer.writerow(flat)

    # -----------------------------------------------------
    # INPUT INTEGRITY REPORT
    # -----------------------------------------------------

    input_hashes = {
        "knowledge_base_sha256": file_sha256(KB_FILE),
        "v37_sha256": file_sha256(V37_FILE),
        "v38_sha256": file_sha256(V38_FILE),
        "v39_sha256": file_sha256(V39_FILE),
    }

    integrity_file = (
        REPORT_DIR / "hybrid_automated_review_v4_1_integrity.json"
    )

    with integrity_file.open("w", encoding="utf-8") as file:
        json.dump({
            "generated_at": now_utc(),
            "input_sha256": input_hashes,
            "note": (
                "SHA-256 hashes identify the exact input file "
                "contents used during this V4.1 run."
            ),
        }, file, indent=2)

    # -----------------------------------------------------
    # FINAL OUTPUT
    # -----------------------------------------------------

    print("\n========== HYBRID AUTOMATED REVIEW V4.1 ==========")
    print(json.dumps(summary, indent=2, ensure_ascii=False))

    print("\nGenerated reports:")
    print(OUTPUT_JSON)
    print(OUTPUT_CSV)
    print(integrity_file)

    print("\nV4.1 completed.")
    print("Original knowledge base unchanged.")
    print("V4.0 human decisions preserved.")
    print("No automatic technical or safety approval.")


if __name__ == "__main__":
    main()
