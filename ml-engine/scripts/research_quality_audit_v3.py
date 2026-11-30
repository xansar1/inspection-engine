
import csv
import re
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "ml-engine" / "src"))

from knowledge_engine import InspectionKnowledgeEngine


DATA_DIR = ROOT / "ml-engine" / "data"
REPORT_DIR = ROOT / "ml-engine" / "reports"

ALIAS_FILE = DATA_DIR / "source_aliases.json"
METADATA_OVERRIDE_FILE = DATA_DIR / "source_metadata_overrides.json"


def load_json(path):
    with path.open(encoding="utf-8") as file:
        return json.load(file)


def as_list(value):
    if not value:
        return []
    if isinstance(value, str):
        return [value]
    return value if isinstance(value, list) else []


def main():
    engine = InspectionKnowledgeEngine()
    sources = engine.list_sources()
    aliases = load_json(ALIAS_FILE)
    metadata_overrides = load_json(METADATA_OVERRIDE_FILE)
    source_overrides = metadata_overrides.get("source_overrides", {})

    source_lookup = {}
    duplicate_ids = []

    for source in sources:
        source_id = source.get("source_id")

        if not source_id:
            continue

        if source_id in source_lookup:
            duplicate_ids.append(source_id)
        else:
            source_lookup[source_id] = source

    # Validate alias definitions against the actual source register.
    alias_issues = []
    verified_aliases = aliases.get("verified_aliases", {})
    research_requirements = aliases.get("research_requirements", {})

    for reference, definition in verified_aliases.items():
        primary = as_list(definition.get("source_ids"))
        related = as_list(definition.get("related_source_ids"))

        invalid = [
            source_id
            for source_id in primary + related
            if source_id not in source_lookup
        ]

        if invalid:
            alias_issues.append({
                "reference": reference,
                "invalid_source_ids": invalid,
            })

    for reference, definition in research_requirements.items():
        candidates = as_list(definition.get("candidate_source_ids"))

        invalid = [
            source_id
            for source_id in candidates
            if source_id not in source_lookup
        ]

        if invalid:
            alias_issues.append({
                "reference": reference,
                "invalid_candidate_source_ids": invalid,
            })


    # Non-destructive source metadata audit.
    # Original source records are never modified.

    source_issues = []
    documented_url_absences = []
    applied_override_count = 0

    for source in sources:
        source_id = source.get("source_id")
        override = source_overrides.get(source_id, {})

        effective = {**source, **override}

        if override:
            applied_override_count += 1

        missing = []

        if not effective.get("source_id"):
            missing.append("source_id")

        if not effective.get("title"):
            missing.append("title")

        if not effective.get("publisher"):
            missing.append("publisher")

        if not effective.get("url"):
            if effective.get("url_status"):
                documented_url_absences.append({
                    "source_id": source_id,
                    "url_status": effective["url_status"]
                })
            else:
                missing.append("url")

        if not effective.get("source_status"):
            missing.append("source_status")

        coverage = (
            effective.get("relevant_content")
            or effective.get("used_for")
            or effective.get("supports")
        )

        if not coverage:
            missing.append("source_coverage_description")

        if not effective.get("limitations"):
            missing.append("limitations")

        if missing:
            source_issues.append({
                "source_id": source_id,
                "title": effective.get("title"),
                "missing_fields": missing
            })


    checkpoint_reports = []
    reference_counts = Counter()
    unmatched_references = []
    research_requirement_hits = []
    alias_match_details = []

    status_counts = Counter()

    for number in range(1, 261):
        checkpoint = engine.get_checkpoint(number)

        if not checkpoint:
            checkpoint_reports.append({
                "checkpoint_no": number,
                "classification": "checkpoint_not_found",
            })
            continue

        provenance = checkpoint.get("provenance", {})
        knowledge = checkpoint.get("knowledge", {})

        status = provenance.get(
            "technical_answer_status", "missing"
        )
        status_counts[status] += 1

        raw_references = as_list(
            provenance.get("technical_answer_source")
        )

        exact_matches = []
        alias_matches = []
        research_refs = []
        unresolved_refs = []
        invalid_source_ids = []

        for reference in raw_references:
            reference = str(reference).strip()

            if reference in source_lookup:
                exact_matches.append(reference)
                reference_counts["exact_source_id"] += 1
                continue

            alias = verified_aliases.get(reference)

            if alias:
                primary = as_list(alias.get("source_ids"))
                related = as_list(alias.get("related_source_ids"))

                valid_primary = [
                    item for item in primary if item in source_lookup
                ]
                valid_related = [
                    item for item in related if item in source_lookup
                ]

                if valid_primary and len(valid_primary) == len(primary):
                    alias_matches.append({
                        "reference": reference,
                        "source_ids": valid_primary,
                        "related_source_ids": valid_related,
                        "mapping_status": alias.get("mapping_status"),
                    })
                    reference_counts["verified_alias"] += 1

                    alias_match_details.append({
                        "checkpoint_no": number,
                        "reference": reference,
                        "source_ids": valid_primary,
                        "related_source_ids": valid_related,
                    })
                else:
                    invalid_source_ids.extend(
                        item for item in primary if item not in source_lookup
                    )
                    unresolved_refs.append(reference)
                    reference_counts["unresolved"] += 1

                continue

            requirement = research_requirements.get(reference)

            if requirement:
                research_refs.append({
                    "reference": reference,
                    "status": requirement.get("status"),
                    "candidate_source_ids": as_list(
                        requirement.get("candidate_source_ids")
                    ),
                })
                reference_counts["research_requirement"] += 1

                research_requirement_hits.append({
                    "checkpoint_no": number,
                    "reference": reference,
                    "status": requirement.get("status"),
                })
                continue

            unresolved_refs.append(reference)
            reference_counts["unresolved"] += 1

            unmatched_references.append({
                "checkpoint_no": number,
                "reference": reference,
            })


        # V3: Source-to-checkpoint relevance audit.
        # This is a keyword heuristic, NOT proof of technical support.

        checkpoint_text = " ".join(
            str(knowledge.get(field, ""))
            for field in [
                "purpose",
                "inspection_steps",
                "normal_condition",
                "defect_conditions",
                "pass_criteria",
                "fail_criteria",
            ]
        )

        checkpoint_name = str(checkpoint.get("checkpoint_name", ""))
        checkpoint_text = f"{checkpoint_name} {checkpoint_text}".lower()

        stop_words = {
            "the", "and", "for", "with", "from", "that", "this",
            "are", "is", "to", "of", "in", "on", "or", "by",
            "as", "be", "a", "an", "it", "its", "check", "inspect"
        }

        checkpoint_terms = {
            word for word in re.findall(r"[a-z0-9]+", checkpoint_text)
            if len(word) > 2 and word not in stop_words
        }

        relevance_sources = []

        resolved_source_ids = set(exact_matches)

        for alias_match in alias_matches:
            resolved_source_ids.update(alias_match["source_ids"])

        for source_id in sorted(resolved_source_ids):
            source = source_lookup[source_id]
            effective_source = {
                **source,
                **source_overrides.get(source_id, {})
            }

            source_description = " ".join(
                str(effective_source.get(field, ""))
                for field in [
                    "title",
                    "publisher",
                    "relevant_content",
                    "used_for",
                    "supports",
                ]
            ).lower()

            source_terms = {
                word for word in re.findall(r"[a-z0-9]+", source_description)
                if len(word) > 2 and word not in stop_words
            }

            matched_terms = sorted(checkpoint_terms & source_terms)
            relevance_ratio = (
                len(matched_terms) / len(checkpoint_terms)
                if checkpoint_terms else 0
            )

            relevance_sources.append({
                "source_id": source_id,
                "source_title": effective_source.get("title"),
                "publisher": effective_source.get("publisher"),
                "source_status": effective_source.get("source_status"),
                "limitations": effective_source.get("limitations"),
                "matched_terms": matched_terms,
                "matched_term_count": len(matched_terms),
                "relevance_ratio": round(relevance_ratio, 3),
                "relevance_classification": (
                    "keyword_overlap_high"
                    if relevance_ratio >= 0.20
                    else "keyword_overlap_partial"
                    if relevance_ratio > 0
                    else "no_keyword_overlap"
                ),
                "manual_review_required": True,
            })

        if not relevance_sources:
            relevance_flag = "no_resolved_source_for_relevance_check"
        elif any(
            item["relevance_classification"] == "no_keyword_overlap"
            for item in relevance_sources
        ):
            relevance_flag = "source_relevance_manual_review"
        else:
            relevance_flag = "keyword_overlap_found_manual_review_required"


        missing_guidance = [
            field
            for field in [
                "purpose",
                "inspection_steps",
                "normal_condition",
                "defect_conditions",
                "pass_criteria",
                "fail_criteria",
            ]
            if not knowledge.get(field)
        ]

        flags = []

        if not raw_references:
            flags.append("missing_source_reference")

        if unresolved_refs:
            flags.append("unresolved_source_reference")

        if research_refs:
            flags.append("additional_research_required")

        if invalid_source_ids:
            flags.append("invalid_alias_source_id")

        if not provenance.get("verification_note"):
            flags.append("missing_verification_note")

        if status != "fully_verified":
            flags.append("technical_verification_incomplete")

        if missing_guidance:
            flags.append("missing_guidance_fields")

        checkpoint_reports.append({
            "checkpoint_no": number,
            "checkpoint_name": checkpoint.get("checkpoint_name"),
            "research_status": status,
            "source_reference_count": len(raw_references),
            "exact_source_ids": sorted(set(exact_matches)),
            "verified_alias_matches": alias_matches,
            "research_requirements": research_refs,
            "unresolved_references": unresolved_refs,
            "invalid_alias_source_ids": invalid_source_ids,
            "verification_note_present": bool(
                provenance.get("verification_note")
            ),
            "missing_guidance_fields": missing_guidance,
            "source_relevance_audit": relevance_sources,
            "source_relevance_flag": relevance_flag,
            "research_flags": flags,
        })


    # V3 source relevance summary metrics.

    relevance_classification_counts = Counter(
        source.get("relevance_classification")
        for checkpoint in checkpoint_reports
        for source in checkpoint.get("source_relevance_audit", [])
    )

    checkpoints_with_relevance_sources = sum(
        bool(item.get("source_relevance_audit"))
        for item in checkpoint_reports
    )

    checkpoints_without_resolved_sources = sum(
        item.get("source_relevance_flag")
        == "no_resolved_source_for_relevance_check"
        for item in checkpoint_reports
    )

    manual_review_source_checks = sum(
        source.get("manual_review_required", False)
        for checkpoint in checkpoint_reports
        for source in checkpoint.get("source_relevance_audit", [])
    )


    summary = {
        "total_checkpoints_expected": 260,
        "total_checkpoints_audited": len(checkpoint_reports),
        "source_register_entries": len(sources),
        "source_relevance_classification_counts": dict(
            relevance_classification_counts
        ),
        "checkpoints_with_relevance_sources": checkpoints_with_relevance_sources,
        "checkpoints_without_resolved_sources": checkpoints_without_resolved_sources,
        "manual_review_source_checks": manual_review_source_checks,
        "metadata_overrides_applied": applied_override_count,
        "documented_url_absences": documented_url_absences,
        "source_metadata_overrides_file": str(METADATA_OVERRIDE_FILE),
        "unique_source_ids": len(source_lookup),
        "duplicate_source_ids": sorted(set(duplicate_ids)),
        "reference_classification_counts": dict(reference_counts),
        "unresolved_reference_occurrences": len(unmatched_references),
        "unique_unresolved_references": len({
            item["reference"] for item in unmatched_references
        }),
        "research_requirement_occurrences": len(
            research_requirement_hits
        ),
        "verified_alias_occurrences": reference_counts["verified_alias"],
        "exact_source_id_occurrences": reference_counts["exact_source_id"],
        "research_status_distribution": dict(status_counts),
        "source_register_entries_with_issues": len(source_issues),
        "invalid_alias_definitions": len(alias_issues),
        "checkpoints_missing_verification_notes": sum(
            not item.get("verification_note_present", False)
            for item in checkpoint_reports
        ),
        "checkpoints_with_missing_guidance_fields": sum(
            bool(item.get("missing_guidance_fields"))
            for item in checkpoint_reports
        ),
        "important_note": (
            "This audit checks structure, source references and declared "
            "provenance mappings. Alias matches do not prove that a source "
            "supports every checkpoint claim. Candidate sources are not "
            "counted as verified evidence. URLs, current legal validity, "
            "technical accuracy and vehicle-specific applicability have "
            "not been independently verified."
        ),
    }

    report = {
        "summary": summary,
        "source_register_issues": source_issues,
        "duplicate_source_ids": sorted(set(duplicate_ids)),
        "alias_definition_issues": alias_issues,
        "verified_alias_matches": alias_match_details,
        "research_requirement_hits": research_requirement_hits,
        "unresolved_source_references": unmatched_references,
        "checkpoints": checkpoint_reports,
    }

    REPORT_DIR.mkdir(parents=True, exist_ok=True)

    json_path = REPORT_DIR / "research_quality_audit_v3.json"
    csv_path = REPORT_DIR / "research_quality_audit_v3.csv"

    with json_path.open("w", encoding="utf-8") as file:
        json.dump(report, file, indent=2, ensure_ascii=False)

    columns = [
        "checkpoint_no",
        "checkpoint_name",
        "research_status",
        "source_reference_count",
        "exact_source_ids",
        "verified_alias_matches",
        "research_requirements",
        "unresolved_references",
        "invalid_alias_source_ids",
        "verification_note_present",
        "missing_guidance_fields",
        "source_relevance_audit",
        "source_relevance_flag",
        "research_flags",
    ]

    with csv_path.open(
        "w", newline="", encoding="utf-8"
    ) as file:
        writer = csv.DictWriter(file, fieldnames=columns)
        writer.writeheader()

        for item in checkpoint_reports:
            row = item.copy()

            for field in [
                "exact_source_ids",
                "verified_alias_matches",
                "research_requirements",
                "unresolved_references",
                "invalid_alias_source_ids",
                "missing_guidance_fields",
                "source_relevance_audit",
                "research_flags",
            ]:
                row[field] = json.dumps(
                    row.get(field, []), ensure_ascii=False
                )

            writer.writerow({
                key: row.get(key, "")
                for key in columns
            })

    print("\n========== RESEARCH QUALITY AUDIT V3 ==========")
    print(json.dumps(summary, indent=2, ensure_ascii=False))

    print("\nDetailed reports:")
    print(json_path)
    print(csv_path)
    print("\nAudit V3 completed. Original knowledge base unchanged.")


if __name__ == "__main__":
    main()
