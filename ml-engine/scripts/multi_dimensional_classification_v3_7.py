
import csv
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = ROOT / "ml-engine" / "data"
REPORT_DIR = ROOT / "ml-engine" / "reports"

KB_FILE = (
    DATA_DIR / "processed" /
    "inspection_knowledge_base_integrated_v14.json"
)

V34_FILE = REPORT_DIR / "research_coverage_matrix_v3_4.json"
V35_FILE = REPORT_DIR / "oem_requirement_audit_v3_5.json"
V36_FILE = REPORT_DIR / "technical_requirement_classification_v3_6.json"

OUTPUT_JSON = REPORT_DIR / "multi_dimensional_classification_v3_7.json"
OUTPUT_CSV = REPORT_DIR / "multi_dimensional_classification_v3_7.csv"


def load_json(path):
    if not path.exists():
        raise FileNotFoundError(f"Required file missing: {path}")

    with path.open(encoding="utf-8") as file:
        return json.load(file)


def normalize(value):
    if isinstance(value, list):
        value = " ".join(str(x) for x in value)

    return re.sub(r"\s+", " ", str(value or "")).strip().lower()


def unique(items):
    return sorted(set(items))


def classify_inspection_method(checkpoint):
    method = normalize(checkpoint.get("assessment_method"))
    knowledge = checkpoint.get("knowledge", {})

    text = normalize([
        method,
        knowledge.get("purpose"),
        knowledge.get("inspection_steps"),
        knowledge.get("assessment_method_explanation"),
    ])

    categories = []

    document_terms = [
        "match vs rc", "compare with rc", "document",
        "registration certificate", "verify record",
        "compare record", "document verification",
    ]

    measurement_terms = [
        "measure", "measurement", "measured value",
        "gauge", "micrometer", "vernier",
        "voltage reading", "pressure reading",
        "thickness", "depth", "free play",
    ]

    road_test_terms = [
        "road test", "test ride", "test drive",
        "high-speed", "u-turn", "acceleration",
        "top speed", "ride quality", "road performance",
    ]

    functional_terms = [
        "operate", "operation", "function",
        "switch", "start", "return action",
        "engagement", "rotation", "working condition",
        "test function",
    ]

    visual_terms = [
        "visual", "visually", "observe",
        "inspect for", "look for", "appearance",
        "crack", "rust", "leak", "damage",
        "wear", "condition",
    ]

    if any(term in text for term in document_terms):
        categories.append("DOCUMENT_COMPARISON")

    if any(term in text for term in measurement_terms):
        categories.append("MEASUREMENT")

    if any(term in text for term in road_test_terms):
        categories.append("ROAD_TEST")

    if any(term in text for term in functional_terms):
        categories.append("FUNCTIONAL_TEST")

    if any(term in text for term in visual_terms):
        categories.append("VISUAL_INSPECTION")

    if not categories:
        return ["UNDETERMINED_REQUIRES_REVIEW"]

    return unique(categories)


def classify_evidence(checkpoint):
    evidence = normalize(checkpoint.get("evidence_required"))
    knowledge = checkpoint.get("knowledge", {})

    text = normalize([
        evidence,
        knowledge.get("evidence_instructions"),
        knowledge.get("inspection_steps"),
    ])

    result = []

    if any(term in text for term in [
        "photo", "photograph", "image", "picture"
    ]):
        result.append("PHOTO")

    if any(term in text for term in [
        "measurement", "measured", "reading",
        "gauge", "voltage", "pressure",
        "thickness", "depth", "value"
    ]):
        result.append("MEASUREMENT_RECORD")

    if any(term in text for term in [
        "document", "rc", "certificate",
        "record", "invoice", "registration"
    ]):
        result.append("DOCUMENT")

    if any(term in text for term in [
        "video", "recording"
    ]):
        result.append("VIDEO")

    if any(term in text for term in [
        "test result", "functional test",
        "road test", "test report"
    ]):
        result.append("TEST_RESULT")

    if not result:
        result.append("EVIDENCE_REQUIREMENT_REQUIRES_REVIEW")

    return unique(result)


def classify_technical_requirement(checkpoint):
    knowledge = checkpoint.get("knowledge", {})

    thresholds = knowledge.get("technical_thresholds", [])
    if not isinstance(thresholds, list):
        thresholds = [thresholds] if thresholds else []

    text = normalize([
        checkpoint.get("name"),
        knowledge.get("purpose"),
        knowledge.get("inspection_steps"),
        knowledge.get("pass_criteria"),
        knowledge.get("fail_criteria"),
    ])

    result = []

    if thresholds:
        result.append("RECORDED_NUMERICAL_THRESHOLD")

    if any(term in text for term in [
        "minimum", "maximum", "limit",
        "tolerance", "thickness", "depth",
        "clearance", "pressure", "voltage",
        "free play", "measurement",
    ]):
        result.append("NUMERICAL_OR_MEASUREMENT_CRITERIA")

    if any(term in text for term in [
        "visible", "visually", "crack",
        "rust", "leak", "dent", "scratch",
        "corrosion", "bulge", "damage",
    ]):
        result.append("VISUAL_DEFECT_CRITERIA")

    if any(term in text for term in [
        "operate", "function", "working",
        "start", "return", "engagement",
        "switch", "rotation",
    ]):
        result.append("FUNCTIONAL_CRITERIA")

    if any(term in text for term in [
        "match", "compare", "registration certificate",
        "document", "recorded value",
    ]):
        result.append("DOCUMENT_COMPARISON_CRITERIA")

    if not result:
        result.append("TECHNICAL_CRITERIA_REQUIRES_REVIEW")

    return unique(result)


def classify_source_requirements(checkpoint, coverage, old_classification):
    provenance = checkpoint.get("provenance", {})

    declared_sources = provenance.get(
        "technical_answer_source", []
    )

    if not isinstance(declared_sources, list):
        declared_sources = [declared_sources] if declared_sources else []

    source_rows = coverage.get("source_records", [])

    source_text = normalize([
        declared_sources,
        [
            item.get("source_id", "")
            for item in source_rows
        ],
        [
            item.get("reference", "")
            for item in source_rows
        ],
        [
            item.get("source_title", "")
            for item in source_rows
        ],
    ])

    families = []

    if any(term in source_text for term in [
        "honda", "oem", "owner manual",
        "manufacturer", "model-specific",
    ]):
        families.append("OEM_SOURCE_REFERENCE_PRESENT")

    if any(term in source_text for term in [
        "cmvr", "morth", "motor vehicles rules",
        "india code", "parivahan",
    ]):
        families.append("REGULATORY_SOURCE_REFERENCE_PRESENT")

    if any(term in source_text for term in [
        "ais-", "arai", "automotive industry standard",
    ]):
        families.append("TECHNICAL_STANDARD_REFERENCE_PRESENT")

    if any(term in source_text for term in [
        "client-checklist", "master-checklist",
        "src-", "oem-inspection-general",
    ]):
        families.append("GENERAL_OR_CLIENT_SOURCE_REFERENCE_PRESENT")

    if not families:
        families.append("SOURCE_FAMILY_NOT_ESTABLISHED")

    # V3.5/V3.6 results are supporting triage signals,
    # not proof of a source requirement.
    previous_oem = old_classification.get(
        "previous_v3_5_oem_assessment"
    )

    previous_v36 = old_classification.get(
        "technical_requirement_category"
    )

    return {
        "declared_source_ids": unique(declared_sources),
        "source_families_indicated_by_references": unique(families),
        "previous_oem_triage": previous_oem,
        "previous_v36_category": previous_v36,
        "source_support_confirmed": False,
    }


def classify_research_status(checkpoint, coverage):
    provenance = checkpoint.get("provenance", {})

    status = provenance.get(
        "technical_answer_status",
        coverage.get("research_status", "NOT_RECORDED")
    )

    requirements = []

    if status != "fully_researched":
        requirements.append("TECHNICAL_VERIFICATION_INCOMPLETE")

    if coverage.get("research_requirement_count", 0) > 0:
        requirements.append("CANDIDATE_RESEARCH_REQUIREMENTS_EXIST")

    if coverage.get("unresolved_reference_count", 0) > 0:
        requirements.append("UNRESOLVED_SOURCE_REFERENCES_EXIST")

    if coverage.get("missing_guidance_fields"):
        requirements.append("GUIDANCE_FIELDS_MISSING")

    if not coverage.get("verification_note_present", False):
        requirements.append("VERIFICATION_NOTE_MISSING")

    return {
        "current_status": status,
        "research_gaps": unique(requirements),
        "verification_note_present": bool(
            provenance.get("verification_note")
        ),
    }


def main():
    kb = load_json(KB_FILE)
    v34 = load_json(V34_FILE)
    v36 = load_json(V36_FILE)

    # V3.5 is optional for compatibility, but expected.
    v35 = load_json(V35_FILE)

    checkpoints = kb.get("checkpoints", [])

    coverage_lookup = {
        int(row["checkpoint_no"]): row
        for row in v34.get("coverage_matrix", [])
    }

    v35_lookup = {
        int(row["checkpoint_no"]): row
        for row in v35.get("checkpoint_assessments", [])
    }

    v36_lookup = {
        int(row["checkpoint_no"]): row
        for row in v36.get("checkpoint_classifications", [])
    }

    results = []

    for checkpoint in checkpoints:
        number = int(checkpoint["checkpoint_no"])

        coverage = coverage_lookup.get(number, {})
        old_classification = v36_lookup.get(number, {})
        old_oem = v35_lookup.get(number, {})

        # Preserve previous classifications as comparison signals.
        old_classification = {
            **old_classification,
            "previous_v3_5_oem_assessment":
                old_oem.get("new_oem_assessment"),
        }

        method = classify_inspection_method(checkpoint)
        evidence = classify_evidence(checkpoint)
        technical = classify_technical_requirement(checkpoint)

        sources = classify_source_requirements(
            checkpoint, coverage, old_classification
        )

        research = classify_research_status(
            checkpoint, coverage
        )

        results.append({
            "checkpoint_no": number,
            "checkpoint_name": checkpoint.get("name"),
            "section_no": checkpoint.get("section_no"),
            "section_name": checkpoint.get("section_name"),
            "classification": checkpoint.get("classification"),
            "active_for": checkpoint.get("active_for"),
            "is_active": checkpoint.get("is_active"),
            "is_conditional": checkpoint.get("is_conditional"),

            "inspection_method_categories": method,
            "evidence_categories": evidence,
            "technical_requirement_categories": technical,

            "source_requirements": sources,
            "research_assessment": research,

            "previous_v3_5_oem_assessment":
                old_oem.get("new_oem_assessment"),

            "previous_v3_6_category":
                old_classification.get(
                    "technical_requirement_category"
                ),

            "human_review_status": "PENDING",
            "human_review_required": True,
            "technical_support_confirmed": False,
        })

    method_counts = Counter()
    evidence_counts = Counter()
    technical_counts = Counter()
    source_counts = Counter()
    research_counts = Counter()

    for item in results:
        method_counts.update(item["inspection_method_categories"])
        evidence_counts.update(item["evidence_categories"])
        technical_counts.update(
            item["technical_requirement_categories"]
        )
        source_counts.update(
            item["source_requirements"][
                "source_families_indicated_by_references"
            ]
        )
        research_counts.update(
            item["research_assessment"]["research_gaps"]
        )

    # Research task groups are suggestions only.
    # Preserve individual checkpoint records.
    task_groups = defaultdict(list)

    for item in results:
        signature = (
            tuple(item["inspection_method_categories"]),
            tuple(item["technical_requirement_categories"]),
            tuple(item["evidence_categories"]),
        )

        task_groups[signature].append(item["checkpoint_no"])

    consolidated_tasks = []

    for index, (signature, numbers) in enumerate(
        sorted(task_groups.items(), key=lambda x: str(x[0])),
        start=1,
    ):
        consolidated_tasks.append({
            "task_id": f"V37-TASK-{index:03d}",
            "inspection_methods": list(signature[0]),
            "technical_requirements": list(signature[1]),
            "evidence_requirements": list(signature[2]),
            "related_checkpoint_numbers": sorted(numbers),
            "related_checkpoint_count": len(numbers),
            "research_status": "PENDING",
            "human_review_required": True,
            "technical_support_confirmed": False,
        })

    summary = {
        "audit_version": "V3.7",
        "knowledge_base_checkpoint_count": len(checkpoints),
        "classified_checkpoint_count": len(results),

        "inspection_method_distribution": dict(method_counts),
        "evidence_requirement_distribution": dict(evidence_counts),
        "technical_requirement_distribution": dict(technical_counts),
        "source_family_reference_distribution": dict(source_counts),
        "research_gap_distribution": dict(research_counts),

        "checkpoints_with_multiple_inspection_methods": sum(
            len(row["inspection_method_categories"]) > 1
            for row in results
        ),

        "checkpoints_with_multiple_technical_requirements": sum(
            len(row["technical_requirement_categories"]) > 1
            for row in results
        ),

        "consolidated_research_task_groups": len(consolidated_tasks),

        "technical_support_confirmed_automatically": 0,

        "important_note": (
            "This is a multi-dimensional rule-based classification. "
            "Inspection methods, evidence types, technical criteria and "
            "source families are heuristic labels derived from existing "
            "knowledge-base fields and declared provenance. A source "
            "reference does not prove technical support. Source family "
            "labels do not establish legal validity or OEM applicability. "
            "Research task groups are similarity suggestions, not proof "
            "that checkpoints can share one acceptance criterion. "
            "All technical, regulatory and vehicle-specific requirements "
            "need human expert verification. No safety decision or "
            "Pass/Fail determination is made. Original files remain unchanged."
        ),
    }

    output = {
        "summary": summary,
        "checkpoint_matrix": results,
        "consolidated_research_tasks": consolidated_tasks,
    }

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
        "inspection_method_categories",
        "evidence_categories",
        "technical_requirement_categories",
        "source_requirements",
        "research_assessment",
        "previous_v3_5_oem_assessment",
        "previous_v3_6_category",
        "human_review_status",
        "human_review_required",
        "technical_support_confirmed",
    ]

    with OUTPUT_CSV.open(
        "w", newline="", encoding="utf-8-sig"
    ) as file:
        writer = csv.DictWriter(file, fieldnames=columns)
        writer.writeheader()

        for item in results:
            row = item.copy()

            for key in [
                "inspection_method_categories",
                "evidence_categories",
                "technical_requirement_categories",
                "source_requirements",
                "research_assessment",
            ]:
                row[key] = json.dumps(
                    row[key], ensure_ascii=False
                )

            writer.writerow({
                key: row.get(key, "")
                for key in columns
            })

    print("\n========== MULTI-DIMENSIONAL CLASSIFICATION V3.7 ==========")
    print(json.dumps(summary, indent=2, ensure_ascii=False))

    print("\nGenerated reports:")
    print(OUTPUT_JSON)
    print(OUTPUT_CSV)

    print("\nV3.7 completed. Original knowledge base unchanged.")


if __name__ == "__main__":
    main()
