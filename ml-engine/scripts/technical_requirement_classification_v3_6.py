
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

OUTPUT_JSON = REPORT_DIR / "technical_requirement_classification_v3_6.json"
OUTPUT_CSV = REPORT_DIR / "technical_requirement_classification_v3_6.csv"


ADMINISTRATIVE_NAMES = {
    "inspection date",
    "inspection location",
    "gps coordinates",
    "mechanic id",
    "inspector id",
    "inspection duration",
    "number of owners",
    "owner name",
    "customer name",
    "colour",
    "color",
    "tyre brand",
    "tire brand",
    "odometer",
    "odometer reading",
}

IDENTITY_NAMES = {
    "registration number",
    "make",
    "model",
    "variant",
    "fuel type",
    "engine capacity",
    "registration year",
    "manufacturing year",
    "manufacturing date",
    "chassis number",
    "engine number",
    "vehicle category",
    "registration number match",
    "engine number match",
    "chassis number match",
    "vin condition",
    "owner match",
    "rc original",
    "insurance",
    "pollution certificate (if applicable)",
    "finance/hypothecation",
    "tax status",
    "service records",
    "spare key",
}

# Explicitly identified model-dependent specifications.
OEM_RULES = {
    "tyre size": "MODEL_SPECIFIC_TYRE_DIMENSION",
    "tire size": "MODEL_SPECIFIC_TYRE_DIMENSION",
    "tread depth": "TYRE_TREAD_LIMIT_AND_OEM_RECOMMENDATION",
    "air pressure": "MODEL_AND_LOAD_SPECIFIC_TYRE_PRESSURE",
    "brake lever free play": "MODEL_SPECIFIC_BRAKE_ADJUSTMENT",
    "brake disc thickness": "MODEL_SPECIFIC_BRAKE_DISC_SERVICE_LIMIT",
    "brake pad thickness": "BRAKE_COMPONENT_SERVICE_LIMIT",
    "brake shoe thickness": "BRAKE_COMPONENT_SERVICE_LIMIT",
    "chain slack": "MODEL_SPECIFIC_DRIVE_CHAIN_ADJUSTMENT",
    "valve clearance": "MODEL_SPECIFIC_ENGINE_ADJUSTMENT",
    "spark plug gap": "MODEL_SPECIFIC_ENGINE_SPECIFICATION",
    "idle speed": "MODEL_SPECIFIC_ENGINE_SPECIFICATION",
    "throttle free play": "MODEL_SPECIFIC_CONTROL_ADJUSTMENT",
}

# Checkpoints where statutory or notified standards may apply.
REGULATORY_TERMS = [
    "tread depth",
    "horn",
    "speedometer",
    "pollution certificate",
    "pucc",
    "emission",
    "number plate",
    "registration plate",
    "headlamp",
    "high beam",
    "low beam",
    "indicator",
    "brake lamp",
    "tail lamp",
    "reflector",
    "vehicle lighting",
    "noise level",
    "sound level",
    "insurance",
    "tax status",
    "hypothecation",
    "registration",
]

# Road-test and subjective assessments need defined methodology
# and appropriate human interpretation.
EXPERT_REVIEW_TERMS = [
    "top speed",
    "acceleration",
    "ride quality",
    "suspension comfort",
    "handle wobble",
    "high-speed stability",
    "turning radius",
    "u-turn performance",
    "straight line stability",
    "brake fade",
    "engine response",
    "braking performance",
    "pulling left/right",
]


def load_json(path):
    if not path.exists():
        raise FileNotFoundError(f"Required file not found: {path}")

    with path.open(encoding="utf-8") as file:
        return json.load(file)


def normalize(value):
    return re.sub(
        r"\s+",
        " ",
        str(value or "").strip().lower()
    )


def get_checkpoint_text(checkpoint):
    knowledge = checkpoint.get("knowledge", {})

    fields = [
        checkpoint.get("name"),
        checkpoint.get("section_name"),
        checkpoint.get("assessment_method"),
        checkpoint.get("evidence_required"),
        knowledge.get("purpose"),
        knowledge.get("inspection_steps"),
        knowledge.get("normal_condition"),
        knowledge.get("defect_conditions"),
        knowledge.get("pass_criteria"),
        knowledge.get("fail_criteria"),
        knowledge.get("assessment_method_explanation"),
    ]

    return normalize(fields)


def classify_checkpoint(checkpoint):
    name = normalize(checkpoint.get("name"))
    text = get_checkpoint_text(checkpoint)

    # 1. Administrative information
    if name in ADMINISTRATIVE_NAMES:
        return {
            "category": "ADMINISTRATIVE_DATA",
            "reason": "Administrative or inspection-record field.",
            "requirements": ["RECORD_ACCURATE_INFORMATION"],
            "human_review_required": True,
        }

    # 2. Vehicle identity and document verification
    if name in IDENTITY_NAMES:
        return {
            "category": "VEHICLE_IDENTITY_VERIFICATION",
            "reason": (
                "Vehicle identity, ownership or document "
                "verification checkpoint."
            ),
            "requirements": [
                "IDENTIFY_APPLICABLE_DOCUMENT_OR_VEHICLE_IDENTIFIER",
                "DEFINE_COMPARISON_OR_VALIDATION_PROCEDURE",
            ],
            "human_review_required": True,
        }

    # 3. Explicit OEM technical specifications
    oem_matches = {
        term: task
        for term, task in OEM_RULES.items()
        if term in name or term in text
    }

    if oem_matches:
        requirements = sorted(set(oem_matches.values()))

        # Tread depth has a separate legal requirement.
        if "tread depth" in name:
            requirements.extend([
                "VERIFY_CURRENT_APPLICABLE_LEGAL_MINIMUM",
                "KEEP_LEGAL_MINIMUM_SEPARATE_FROM_OEM_REPLACEMENT_ADVICE",
            ])

        return {
            "category": "OEM_TECHNICAL_SPEC_REQUIRED",
            "reason": (
                "A model-dependent technical dimension, adjustment "
                "or component service limit is indicated."
            ),
            "requirements": sorted(set(requirements)),
            "human_review_required": True,
        }

    # 4. Regulatory requirements
    regulatory_matches = [
        term for term in REGULATORY_TERMS
        if term in name
    ]

    if regulatory_matches:
        return {
            "category": "REGULATORY_STANDARD_REQUIRED",
            "reason": (
                "The checkpoint may be governed by statutory, "
                "regulatory or notified technical requirements."
            ),
            "requirements": [
                "IDENTIFY_APPLICABLE_CURRENT_STANDARD",
                "VERIFY_JURISDICTION_AND_VEHICLE_APPLICABILITY",
                "DOCUMENT_AUTHENTIC_SOURCE",
            ],
            "matched_terms": regulatory_matches,
            "human_review_required": True,
        }

    # 5. Subjective and road-test assessments
    expert_matches = [
        term for term in EXPERT_REVIEW_TERMS
        if term in name
    ]

    if expert_matches:
        return {
            "category": "EXPERT_REVIEW_REQUIRED",
            "reason": (
                "Subjective or dynamic assessment requires a "
                "defined methodology and qualified interpretation."
            ),
            "requirements": [
                "DEFINE_REPEATABLE_ASSESSMENT_METHOD",
                "DEFINE_ACCEPTANCE_CRITERIA",
                "REQUIRE_QUALIFIED_HUMAN_REVIEW",
            ],
            "matched_terms": expert_matches,
            "human_review_required": True,
        }

    # 6. General visual or functional inspection
    method = normalize(checkpoint.get("assessment_method"))

    if any(term in text for term in [
        "visual",
        "visually",
        "operate",
        "operation",
        "functional",
        "check for",
        "inspect for",
        "observe",
        "listen",
    ]) or method:
        return {
            "category": "GENERAL_INSPECTION_METHOD",
            "reason": (
                "Checkpoint appears to use a visual, functional "
                "or observational inspection method."
            ),
            "requirements": [
                "DEFINE_INSPECTION_PROCEDURE",
                "DEFINE_NORMAL_AND_DEFECT_CONDITIONS",
                "DEFINE_REQUIRED_EVIDENCE",
            ],
            "human_review_required": True,
        }

    return {
        "category": "EXPERT_REVIEW_REQUIRED",
        "reason": (
            "Available checkpoint metadata is insufficient "
            "for a confident requirement classification."
        ),
        "requirements": [
            "REVIEW_CHECKPOINT_PURPOSE",
            "DEFINE_TECHNICAL_REQUIREMENTS",
            "OBTAIN_EXPERT_CONFIRMATION",
        ],
        "human_review_required": True,
    }


def create_research_task_key(item):
    requirements = sorted(item["technical_requirements"])

    return (
        item["technical_requirement_category"],
        item["checkpoint_name"].lower(),
        tuple(requirements),
    )


def main():
    kb = load_json(KB_FILE)
    v34 = load_json(V34_FILE)
    v35 = load_json(V35_FILE)

    checkpoints = kb.get("checkpoints", [])
    v34_lookup = {
        int(row["checkpoint_no"]): row
        for row in v34.get("coverage_matrix", [])
    }
    v35_lookup = {
        int(row["checkpoint_no"]): row
        for row in v35.get("checkpoint_assessments", [])
    }

    results = []

    for checkpoint in checkpoints:
        number = int(checkpoint["checkpoint_no"])

        classification = classify_checkpoint(checkpoint)

        old_coverage = v34_lookup.get(number, {})
        old_oem = v35_lookup.get(number, {})

        provenance = checkpoint.get("provenance", {})
        knowledge = checkpoint.get("knowledge", {})

        results.append({
            "checkpoint_no": number,
            "checkpoint_name": checkpoint.get("name"),
            "section_name": checkpoint.get("section_name"),
            "classification": checkpoint.get("classification"),
            "active_for": checkpoint.get("active_for"),
            "is_active": checkpoint.get("is_active"),
            "is_conditional": checkpoint.get("is_conditional"),

            "technical_requirement_category":
                classification["category"],

            "classification_reason":
                classification["reason"],

            "technical_requirements":
                classification["requirements"],

            "matched_terms":
                classification.get("matched_terms", []),

            "previous_v3_4_oem_flag":
                old_coverage.get("oem_requirement"),

            "previous_v3_5_oem_assessment":
                old_oem.get("new_oem_assessment"),

            "research_status":
                provenance.get("technical_answer_status", "NOT_RECORDED"),

            "technical_answer_sources":
                provenance.get("technical_answer_source", []),

            "technical_thresholds":
                knowledge.get("technical_thresholds", []),

            "verification_note_present":
                bool(provenance.get("verification_note")),

            "human_review_status": "PENDING",
            "human_review_required": True,
            "technical_support_confirmed": False,
        })

    # Consolidate identical research tasks without deleting
    # or merging the original checkpoint records.
    task_groups = defaultdict(list)

    for item in results:
        key = create_research_task_key(item)
        task_groups[key].append(item)

    consolidated_tasks = []

    for key, items in task_groups.items():
        category, checkpoint_name, requirements = key

        consolidated_tasks.append({
            "task_id": f"TASK-{len(consolidated_tasks) + 1:03d}",
            "checkpoint_name": items[0]["checkpoint_name"],
            "technical_requirement_category": category,
            "related_checkpoint_numbers": sorted(
                item["checkpoint_no"] for item in items
            ),
            "related_checkpoint_count": len(items),
            "requirements": list(requirements),
            "research_status": "PENDING",
            "human_review_required": True,
            "technical_support_confirmed": False,
        })

    category_counts = Counter(
        item["technical_requirement_category"]
        for item in results
    )

    research_status_counts = Counter(
        item["research_status"] for item in results
    )

    summary = {
        "audit_version": "V3.6",
        "knowledge_base_checkpoint_count": len(checkpoints),
        "classified_checkpoint_count": len(results),
        "unclassified_checkpoint_count": len(checkpoints) - len(results),
        "technical_requirement_distribution": dict(category_counts),
        "research_status_distribution": dict(research_status_counts),
        "consolidated_research_task_count": len(consolidated_tasks),
        "duplicate_checkpoint_groups": sum(
            task["related_checkpoint_count"] > 1
            for task in consolidated_tasks
        ),
        "technical_support_confirmed_automatically": 0,
        "important_note": (
            "This is a rule-based preliminary classification, not "
            "technical verification. Regulatory and OEM requirements "
            "must be checked against current authoritative sources and "
            "the exact vehicle model, year and variant where applicable. "
            "A visual inspection classification does not establish "
            "safety or roadworthiness. Consolidated tasks preserve all "
            "individual checkpoint records. All records require human "
            "review. Previous reports and the original knowledge base "
            "are unchanged."
        ),
    }

    output = {
        "summary": summary,
        "checkpoint_classifications": results,
        "consolidated_research_tasks": consolidated_tasks,
    }

    with OUTPUT_JSON.open("w", encoding="utf-8") as file:
        json.dump(output, file, indent=2, ensure_ascii=False)

    columns = [
        "checkpoint_no",
        "checkpoint_name",
        "section_name",
        "classification",
        "active_for",
        "is_active",
        "is_conditional",
        "technical_requirement_category",
        "classification_reason",
        "technical_requirements",
        "matched_terms",
        "previous_v3_4_oem_flag",
        "previous_v3_5_oem_assessment",
        "research_status",
        "technical_answer_sources",
        "technical_thresholds",
        "verification_note_present",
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

            for column in [
                "technical_requirements",
                "matched_terms",
                "technical_answer_sources",
                "technical_thresholds",
            ]:
                row[column] = json.dumps(
                    row[column], ensure_ascii=False
                )

            writer.writerow({
                column: row.get(column, "")
                for column in columns
            })

    print("\n========== TECHNICAL REQUIREMENT CLASSIFICATION V3.6 ==========")
    print(json.dumps(summary, indent=2, ensure_ascii=False))

    print("\nGenerated reports:")
    print(OUTPUT_JSON)
    print(OUTPUT_CSV)

    print("\nV3.6 completed. Original knowledge base unchanged.")


if __name__ == "__main__":
    main()
