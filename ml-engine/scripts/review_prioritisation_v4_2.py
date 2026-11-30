#!/usr/bin/env python3
"""
Inspection Engine — V4.2 Review Prioritisation Engine

Reads V4.1 audit output and optional V4.0 human decisions.
Writes separate V4.2 JSON, CSV, and integrity reports.
Does not modify the knowledge base, V4.1/V4.0 inputs, or human decisions.

Important:
- Priority is workflow order, NOT safety severity.
- V4.1 heuristic findings are candidates, not confirmed defects.
- Blanket RESEARCH_VERIFICATION_INCOMPLETE is deliberately not treated as
  a high-priority signal because it affects all 260 checkpoints.
"""

from __future__ import annotations

import csv
import hashlib
import json
import re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
REPORTS = ROOT / "ml-engine" / "reports"
HUMAN_REVIEW_PATH = (
    ROOT / "ml-engine" / "data" / "human_reviews"
    / "human_review_decisions_v4_0.json"
)

V41_PATH = REPORTS / "hybrid_automated_review_v4_1.json"
OUT_JSON = REPORTS / "review_prioritisation_v4_2.json"
OUT_CSV = REPORTS / "review_prioritisation_v4_2.csv"
OUT_INTEGRITY = REPORTS / "review_prioritisation_v4_2_integrity.json"

# V4.1 findings that indicate a concrete traceability question.
ACTIONABLE_FINDINGS = {
    "METHOD_NOT_TRACEABLE_BY_CURRENT_RULES",
    "EVIDENCE_NOT_TRACEABLE_BY_CURRENT_RULES",
    "TECHNICAL_CATEGORY_NOT_TRACEABLE",
    "VIDEO_NOT_EXPLICIT_IN_ORIGINAL_EVIDENCE",
    "SOURCE_NOT_TRACEABLE_BY_CURRENT_RULES",
    "DUPLICATE_TECHNICAL_CATEGORY",
}

# These are research/workflow statuses, not proof of a defect.
NON_ESCALATING_FINDINGS = {
    "RESEARCH_VERIFICATION_INCOMPLETE",
    "STRUCTURED_THRESHOLD_PRESENT",
}

REGULATORY_TERMS = re.compile(
    r"\b(regulatory|cmvr|motor vehicles act|morth|ais[- ]?\d+|"
    r"legal standard|statutory|homologation)\b", re.I
)
OEM_TERMS = re.compile(
    r"\b(oem|manufacturer specification|maker specification|"
    r"service manual|owner manual|workshop manual)\b", re.I
)
MEASUREMENT_TERMS = re.compile(
    r"\b(measure|measurement|numeric|numerical|threshold|tolerance|"
    r"thickness|depth|pressure|clearance|free play|voltage|mm\b|psi\b)\b", re.I
)
ROAD_TEST_TERMS = re.compile(
    r"\b(road test|high[- ]speed|acceleration|top speed|stability|"
    r"brake fade|handling|turning radius|u[- ]turn)\b", re.I
)


def load_json(path: Path, required: bool = True) -> dict[str, Any] | None:
    if not path.exists():
        if required:
            raise FileNotFoundError(f"Required input not found: {path}")
        return None
    with path.open("r", encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, dict):
        raise ValueError(f"Expected a JSON object in {path}")
    return data


def norm(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    return str(value).strip()


def first_present(obj: dict[str, Any], *keys: str, default: Any = None) -> Any:
    for key in keys:
        if key in obj and obj[key] is not None:
            return obj[key]
    return default


def extract_rows(data: dict[str, Any]) -> list[dict[str, Any]]:
    """Accept common V4.1 payload layouts without guessing missing content."""
    for key in ("checkpoint_reviews", "checkpoints", "results", "audits", "audit_results", "items"):
        value = data.get(key)
        if isinstance(value, list):
            return [x for x in value if isinstance(x, dict)]
    raise ValueError(
        "Could not locate checkpoint rows in V4.1 JSON. "
        "Expected one of: checkpoints, results, audits, audit_results, items."
    )


def extract_findings(row: dict[str, Any]) -> list[str]:
    raw = first_present(
        row, "automated_findings", "findings", "finding_codes",
        "automated_finding_codes", default=[]
    )
    findings: list[str] = []
    if isinstance(raw, dict):
        for key, value in raw.items():
            if value:
                findings.append(str(key))
    elif isinstance(raw, list):
        for item in raw:
            if isinstance(item, str):
                findings.append(item)
            elif isinstance(item, dict):
                code = first_present(item, "code", "finding_code", "type", "finding")
                if code:
                    findings.append(str(code))
    elif isinstance(raw, str) and raw:
        findings.append(raw)
    return sorted(set(findings))


def extract_human_reviews(data: dict[str, Any] | None) -> dict[str, dict[str, Any]]:
    if not data:
        return {}
    raw = data.get("reviews", {})
    if isinstance(raw, dict):
        return {str(k): v for k, v in raw.items() if isinstance(v, dict)}
    if isinstance(raw, list):
        result = {}
        for item in raw:
            if isinstance(item, dict):
                cp = first_present(item, "checkpoint_no", "checkpoint_number")
                if cp is not None:
                    result[str(cp)] = item
        return result
    return {}


def checkpoint_number(row: dict[str, Any]) -> int | None:
    value = first_present(row, "checkpoint_no", "checkpoint_number", "number", "id")
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def category_text(row: dict[str, Any]) -> str:
    parts = []
    for key in (
        "checkpoint_name", "name", "classification",
        "technical_requirement_category", "technical_categories",
        "technical_requirements", "source_families", "source_family_refs",
        "assessment_method", "original_assessment_method",
    ):
        if key in row:
            parts.append(norm(row[key]))
    # Include nested V3.7 / audit detail if present, but do not dump the whole row.
    for key in ("classification", "technical_requirement_traceability",
                "source_traceability", "checkpoint"):
        value = row.get(key)
        if isinstance(value, dict):
            parts.append(norm(value))
    return " ".join(parts)


def human_status(review: dict[str, Any] | None) -> str:
    if not review:
        return "PENDING"
    return str(first_present(review, "review_status", "status", default="PENDING")).upper()


def build_record(
    row: dict[str, Any],
    review: dict[str, Any] | None,
) -> dict[str, Any]:
    cp_no = checkpoint_number(row)
    name = str(first_present(row, "checkpoint_name", "name", default="Unknown checkpoint"))
    findings = extract_findings(row)
    hstatus = human_status(review)

    text_blob = category_text(row)
    signals: list[str] = []
    score = 0

    # Existing human correction decisions are the strongest workflow signal.
    if hstatus == "CORRECTION_REQUIRED":
        score += 100
        signals.append("EXISTING_HUMAN_CORRECTION_REQUIRED")

    # Only specific technical dimensions are escalation candidates.
    if REGULATORY_TERMS.search(text_blob):
        score += 25
        signals.append("REGULATORY_REFERENCE_CANDIDATE")
    if OEM_TERMS.search(text_blob):
        score += 20
        signals.append("OEM_REFERENCE_CANDIDATE")
    if MEASUREMENT_TERMS.search(text_blob):
        score += 15
        signals.append("MEASUREMENT_OR_THRESHOLD_CANDIDATE")
    if ROAD_TEST_TERMS.search(text_blob):
        score += 10
        signals.append("ROAD_TEST_OR_DYNAMIC_TEST_CANDIDATE")

    actionable = sorted(set(findings) & ACTIONABLE_FINDINGS)
    if "TECHNICAL_CATEGORY_NOT_TRACEABLE" in actionable:
        score += 12
    if "METHOD_NOT_TRACEABLE_BY_CURRENT_RULES" in actionable:
        score += 8
    if "EVIDENCE_NOT_TRACEABLE_BY_CURRENT_RULES" in actionable:
        score += 6
    if "SOURCE_NOT_TRACEABLE_BY_CURRENT_RULES" in actionable:
        score += 5
    if "VIDEO_NOT_EXPLICIT_IN_ORIGINAL_EVIDENCE" in actionable:
        score += 2
    if "DUPLICATE_TECHNICAL_CATEGORY" in actionable:
        score += 5
    if actionable:
        signals.append("ACTIONABLE_TRACEABILITY_FINDINGS")

    # Research incomplete is reported but intentionally not used to elevate
    # all 260 checkpoints into P1/P2.
    non_escalating = sorted(set(findings) & NON_ESCALATING_FINDINGS)
    if "RESEARCH_VERIFICATION_INCOMPLETE" in findings:
        signals.append("RESEARCH_VERIFICATION_PENDING_NON_ESCALATING")
    if "STRUCTURED_THRESHOLD_PRESENT" in findings:
        signals.append("THRESHOLD_REQUIRES_SOURCE_VALIDATION")

    if hstatus == "CORRECTION_REQUIRED":
        priority = "P1"
        route = "HUMAN_CORRECTION_FIRST"
    elif any(s in signals for s in (
        "REGULATORY_REFERENCE_CANDIDATE",
        "OEM_REFERENCE_CANDIDATE",
        "MEASUREMENT_OR_THRESHOLD_CANDIDATE",
    )):
        priority = "P2"
        route = "TECHNICAL_OR_REGULATORY_EXPERT_REVIEW"
    elif actionable:
        priority = "P3"
        route = "METHOD_EVIDENCE_AND_TRACEABILITY_REVIEW"
    else:
        priority = "P4"
        route = "ROUTINE_RESEARCH_AND_SOURCE_VERIFICATION"

    return {
        "checkpoint_no": cp_no,
        "checkpoint_name": name,
        "priority": priority,
        "review_route": route,
        "workflow_score": score,
        "priority_signals": signals,
        "actionable_findings": actionable,
        "non_escalating_findings": non_escalating,
        "all_v41_findings": findings,
        "existing_human_review_status": hstatus,
        "existing_human_review_preserved": bool(review),
        "review_required": True,
        "technical_support_confirmed": False,
        "legal_validity_confirmed": False,
        "oem_applicability_confirmed": False,
        "safety_decision_made": False,
        "technical_requirements_modified": False,
    }


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> None:
    REPORTS.mkdir(parents=True, exist_ok=True)
    v41 = load_json(V41_PATH)
    v40 = load_json(HUMAN_REVIEW_PATH, required=False)

    rows = extract_rows(v41)
    reviews = extract_human_reviews(v40)

    review_by_cp: dict[str, dict[str, Any]] = {}
    for key, value in reviews.items():
        cp = first_present(value, "checkpoint_no", "checkpoint_number", default=key)
        review_by_cp[str(cp)] = value

    output_rows = []
    seen = set()
    duplicate_numbers = []
    missing_numbers = []

    for row in rows:
        cp = checkpoint_number(row)
        if cp is None:
            missing_numbers.append(norm(row))
            continue
        if cp in seen:
            duplicate_numbers.append(cp)
            continue
        seen.add(cp)
        output_rows.append(build_record(row, review_by_cp.get(str(cp))))

    output_rows.sort(key=lambda x: (x["priority"], x["checkpoint_no"] or 0))
    priority_counts = Counter(x["priority"] for x in output_rows)
    route_counts = Counter(x["review_route"] for x in output_rows)
    finding_counts = Counter(
        finding for row in output_rows for finding in row["all_v41_findings"]
    )

    payload = {
        "engine_version": "V4.2",
        "engine_type": "DETERMINISTIC_REVIEW_PRIORITISATION",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "input_v41": str(V41_PATH),
        "input_v40_human_decisions": str(HUMAN_REVIEW_PATH) if v40 else None,
        "input_checkpoint_row_count": len(rows),
        "prioritised_checkpoint_count": len(output_rows),
        "missing_checkpoint_numbers": missing_numbers,
        "duplicate_checkpoint_numbers": sorted(duplicate_numbers),
        "priority_distribution": dict(sorted(priority_counts.items())),
        "review_route_distribution": dict(sorted(route_counts.items())),
        "existing_human_review_distribution": dict(Counter(
            x["existing_human_review_status"] for x in output_rows
        )),
        "finding_distribution": dict(sorted(finding_counts.items())),
        "human_reviews_preserved": sum(
            1 for x in output_rows if x["existing_human_review_preserved"]
        ),
        "technical_support_confirmed_automatically": 0,
        "legal_validity_confirmed_automatically": 0,
        "oem_applicability_confirmed_automatically": 0,
        "safety_decisions_made": 0,
        "technical_requirements_modified": 0,
        "priority_policy": {
            "P1": "Existing human CORRECTION_REQUIRED decision; handle first.",
            "P2": "Potential OEM, regulatory, or measurement-related review signal.",
            "P3": "Actionable method, evidence, source, or category traceability finding.",
            "P4": "Routine research/source verification where no stronger signal was detected.",
            "note": "These are workflow priorities, not safety severity or risk ratings."
        },
        "important_note": (
            "V4.2 is a deterministic workflow prioritisation aid. It does not "
            "validate source content, technical correctness, legal compliance, "
            "OEM applicability, vehicle suitability, or roadworthiness. V4.1 "
            "unmatched findings are review candidates, not confirmed errors. "
            "RESEARCH_VERIFICATION_INCOMPLETE is deliberately non-escalating "
            "because it affects all checkpoints in the current audit. Every "
            "checkpoint remains subject to human review. No safety or Pass/Fail "
            "decision is made. All source files are read-only."
        ),
        "checkpoints": output_rows,
    }

    with OUT_JSON.open("w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, ensure_ascii=False)

    columns = [
        "checkpoint_no", "checkpoint_name", "priority", "review_route",
        "workflow_score", "priority_signals", "actionable_findings",
        "non_escalating_findings", "all_v41_findings",
        "existing_human_review_status", "existing_human_review_preserved",
        "review_required", "technical_support_confirmed",
        "legal_validity_confirmed", "oem_applicability_confirmed",
        "safety_decision_made", "technical_requirements_modified",
    ]
    with OUT_CSV.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=columns)
        writer.writeheader()
        for row in output_rows:
            writer.writerow({
                **row,
                "priority_signals": " | ".join(row["priority_signals"]),
                "actionable_findings": " | ".join(row["actionable_findings"]),
                "non_escalating_findings": " | ".join(row["non_escalating_findings"]),
                "all_v41_findings": " | ".join(row["all_v41_findings"]),
            })

    integrity = {
        "engine_version": "V4.2",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "input_hashes": {
            "v41_json_sha256": sha256(V41_PATH),
            "v40_human_decisions_sha256": (
                sha256(HUMAN_REVIEW_PATH) if HUMAN_REVIEW_PATH.exists() else None
            ),
        },
        "output_hashes": {
            "v42_json_sha256": sha256(OUT_JSON),
            "v42_csv_sha256": sha256(OUT_CSV),
        },
        "read_only_inputs": True,
    }
    with OUT_INTEGRITY.open("w", encoding="utf-8") as f:
        json.dump(integrity, f, indent=2)

    print("========== REVIEW PRIORITISATION V4.2 ==========")
    print(json.dumps({
        "input_checkpoint_row_count": len(rows),
        "prioritised_checkpoint_count": len(output_rows),
        "missing_checkpoint_numbers_count": len(missing_numbers),
        "duplicate_checkpoint_numbers": sorted(duplicate_numbers),
        "priority_distribution": dict(sorted(priority_counts.items())),
        "review_route_distribution": dict(sorted(route_counts.items())),
        "existing_human_review_distribution": dict(Counter(
            x["existing_human_review_status"] for x in output_rows
        )),
        "human_reviews_preserved": payload["human_reviews_preserved"],
        "technical_support_confirmed_automatically": 0,
        "safety_decisions_made": 0,
        "technical_requirements_modified": 0,
    }, indent=2))
    print("\nGenerated reports:")
    print(OUT_JSON)
    print(OUT_CSV)
    print(OUT_INTEGRITY)
    print("\nV4.2 completed. All inputs remained read-only.")


if __name__ == "__main__":
    main()
