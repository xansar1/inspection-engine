
import csv
import json
import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REPORT_DIR = ROOT / "ml-engine" / "reports"

INPUT_FILE = REPORT_DIR / "research_coverage_matrix_v3_4.json"

OUTPUT_JSON = REPORT_DIR / "oem_requirement_audit_v3_5.json"
OUTPUT_CSV = REPORT_DIR / "oem_requirement_audit_v3_5.csv"


# Administrative and identification checkpoints.
# These do not automatically require OEM technical specifications.
NON_OEM_PATTERNS = {
    "ADMINISTRATIVE_OR_IDENTITY": [
        "make",
        "model",
        "variant",
        "fuel type",
        "engine capacity",
        "registration year",
        "registration date",
        "registration number",
        "colour",
        "color",
        "odometer",
        "number of owners",
        "vehicle category",
        "inspection date",
        "inspection location",
        "gps coordinates",
        "mechanic id",
        "inspector id",
        "inspection duration",
        "tyre brand",
        "tire brand",
        "manufacturer name",
        "owner name",
        "customer name",
        "vehicle identification",
        "chassis number",
        "engine number",
    ],
}


# Technical characteristics where exact model specifications
# may be relevant to inspection or assessment.
OEM_REQUIRED_PATTERNS = {
    "MODEL_SPECIFIC_DIMENSION_OR_SIZE": [
        "tyre size",
        "tire size",
        "rim size",
        "wheel size",
        "belt size",
        "chain size",
        "component dimension",
    ],
    "MODEL_SPECIFIC_ADJUSTMENT": [
        "air pressure",
        "tyre pressure",
        "tire pressure",
        "chain slack",
        "valve clearance",
        "idle speed",
        "spark plug gap",
        "drive belt deflection",
        "cable free play",
        "lever free play",
    ],
    "MODEL_SPECIFIC_SERVICE_SPECIFICATION": [
        "torque",
        "tightening torque",
        "engine oil grade",
        "oil capacity",
        "coolant capacity",
        "fluid specification",
        "lubricant specification",
        "battery specification",
        "spark plug specification",
    ],
    "MODEL_SPECIFIC_COMPONENT_LIMIT": [
        "tread depth",
        "brake pad thickness",
        "brake shoe thickness",
        "disc thickness",
        "minimum thickness",
        "maximum wear",
        "wear limit",
        "minimum clearance",
        "maximum clearance",
        "service limit",
    ],
}


EXPERT_REVIEW_PATTERNS = [
    "damage",
    "crack",
    "corrosion",
    "leak",
    "noise",
    "vibration",
    "alignment",
    "structural",
    "weld",
    "deformation",
    "performance",
    "condition",
    "function",
    "operation",
    "efficiency",
]


def load_json(path):
    if not path.exists():
        raise FileNotFoundError(f"Input file not found: {path}")

    with path.open(encoding="utf-8") as file:
        return json.load(file)


def normalize_text(value):
    if isinstance(value, list):
        value = " ".join(str(item) for item in value)

    return re.sub(r"\s+", " ", str(value or "")).strip().lower()


def find_matches(text, pattern_groups):
    matches = []

    for group, patterns in pattern_groups.items():
        for pattern in patterns:
            if pattern in text:
                matches.append({
                    "group": group,
                    "matched_term": pattern,
                })

    return matches


def classify_checkpoint(checkpoint):
    # Deliberately exclude source title, publisher, source ID,
    # source limitations and OEM portal references.
    knowledge = checkpoint.get("knowledge", {})

    fields = [
        checkpoint.get("checkpoint_name"),
        checkpoint.get("section_name"),
        knowledge.get("purpose"),
        knowledge.get("inspection_steps"),
        knowledge.get("normal_condition"),
        knowledge.get("defect_conditions"),
        knowledge.get("pass_criteria"),
        knowledge.get("fail_criteria"),
        knowledge.get("assessment_method_explanation"),
    ]

    text = normalize_text(fields)

    admin_matches = find_matches(
        normalize_text(checkpoint.get("checkpoint_name")),
        NON_OEM_PATTERNS,
    )

    technical_matches = find_matches(
        text,
        OEM_REQUIRED_PATTERNS,
    )

    expert_matches = [
        term for term in EXPERT_REVIEW_PATTERNS
        if term in text
    ]

    # Exact administrative checkpoint names take priority.
    # For example, "Model" records the vehicle model;
    # it does not automatically require an OEM specification.
    if admin_matches and not technical_matches:
        return {
            "classification": "OEM_NOT_REQUIRED_CANDIDATE",
            "reason": "Administrative or identification checkpoint.",
            "matched_terms": admin_matches,
            "expert_review_indicators": expert_matches,
            "manual_review_required": True,
        }

    if technical_matches:
        return {
            "classification": "OEM_REQUIRED_CANDIDATE",
            "reason": (
                "Checkpoint contains a technical dimension, "
                "adjustment, service specification or component limit "
                "that may require model-specific documentation."
            ),
            "matched_terms": technical_matches,
            "expert_review_indicators": expert_matches,
            "manual_review_required": True,
        }

    return {
        "classification": "EXPERT_REVIEW_REQUIRED",
        "reason": (
            "No sufficiently specific OEM requirement rule matched. "
            "A qualified reviewer must determine whether generic "
            "criteria are adequate or OEM specifications are needed."
        ),
        "matched_terms": [],
        "expert_review_indicators": expert_matches,
        "manual_review_required": True,
    }


def main():
    data = load_json(INPUT_FILE)
    matrix = data.get("coverage_matrix", [])

    if not matrix:
        raise ValueError("No coverage_matrix records found.")

    results = []

    for original in matrix:
        checkpoint = dict(original)

        classification = classify_checkpoint(checkpoint)

        results.append({
            "checkpoint_no": checkpoint.get("checkpoint_no"),
            "checkpoint_name": checkpoint.get("checkpoint_name"),
            "section_name": checkpoint.get("section_name"),
            "classification": checkpoint.get("classification"),

            # Preserve the old heuristic result for comparison.
            "previous_v3_4_oem_flag": checkpoint.get(
                "oem_requirement"
            ),
            "previous_v3_4_indicators": checkpoint.get(
                "oem_requirement_indicators", []
            ),

            "new_oem_assessment": classification["classification"],
            "assessment_reason": classification["reason"],
            "matched_terms": classification["matched_terms"],
            "expert_review_indicators":
                classification["expert_review_indicators"],

            "research_status": checkpoint.get("research_status"),
            "technical_answer_status":
                checkpoint.get("technical_answer_status"),

            "human_review_status": "PENDING",
            "human_review_required": True,
            "technical_support_confirmed": False,
        })

    distribution = Counter(
        item["new_oem_assessment"] for item in results
    )

    previous_distribution = Counter(
        item["previous_v3_4_oem_flag"] for item in results
    )

    summary = {
        "audit_version": "V3.5",
        "input_checkpoint_count": len(matrix),
        "audited_checkpoint_count": len(results),

        "previous_v3_4_distribution": dict(previous_distribution),
        "new_oem_assessment_distribution": dict(distribution),

        "administrative_checkpoint_count": distribution[
            "OEM_NOT_REQUIRED_CANDIDATE"
        ],
        "oem_required_candidate_count": distribution[
            "OEM_REQUIRED_CANDIDATE"
        ],
        "expert_review_required_count": distribution[
            "EXPERT_REVIEW_REQUIRED"
        ],

        "technical_support_confirmed_automatically": 0,

        "important_note": (
            "This is a conservative keyword-based triage audit. "
            "Source titles, publishers, source IDs and OEM portal names "
            "are deliberately excluded from classification. "
            "OEM_REQUIRED_CANDIDATE does not prove that an OEM manual "
            "is mandatory. OEM_NOT_REQUIRED_CANDIDATE does not mean "
            "the checkpoint is technically verified. Expert review "
            "is required for every checkpoint. No safety decision, "
            "Pass/Fail decision or technical approval is made. "
            "V3.4 and the original knowledge base remain unchanged."
        ),
    }

    output = {
        "summary": summary,
        "checkpoint_assessments": results,
    }

    with OUTPUT_JSON.open("w", encoding="utf-8") as file:
        json.dump(output, file, indent=2, ensure_ascii=False)

    columns = [
        "checkpoint_no",
        "checkpoint_name",
        "section_name",
        "classification",
        "previous_v3_4_oem_flag",
        "previous_v3_4_indicators",
        "new_oem_assessment",
        "assessment_reason",
        "matched_terms",
        "expert_review_indicators",
        "research_status",
        "technical_answer_status",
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
                "previous_v3_4_indicators",
                "matched_terms",
                "expert_review_indicators",
            ]:
                row[key] = json.dumps(
                    row[key], ensure_ascii=False
                )

            writer.writerow({
                key: row.get(key, "")
                for key in columns
            })

    print("\n========== OEM REQUIREMENT AUDIT V3.5 ==========")
    print(json.dumps(summary, indent=2, ensure_ascii=False))

    print("\nGenerated reports:")
    print(OUTPUT_JSON)
    print(OUTPUT_CSV)

    print("\nV3.5 completed. Original data unchanged.")


if __name__ == "__main__":
    main()
