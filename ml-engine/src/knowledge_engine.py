#!/usr/bin/env python3
"""Local, read-only retrieval layer for the Inspection Engine knowledge base.

This module retrieves documented checkpoint guidance. It does NOT make inspection
decisions, approve repairs, determine roadworthiness, or override deterministic rules.
Run from the repository root, or import from another Python module.
"""
from __future__ import annotations

import json
import os
import os
import re
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]

DEFAULT_KB = Path(
    os.environ.get(
        "INSPECTION_KNOWLEDGE_BASE_PATH",
        str(
            ROOT
            / "ml-engine"
            / "data"
            / "processed"
            / "inspection_knowledge_base_integrated_v14.json"
        ),
    )
)


class KnowledgeBaseError(RuntimeError):
    """Raised when the local knowledge base is missing or invalid."""


def _normalise(value: str) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip().casefold()


class InspectionKnowledgeEngine:
    """Read-only lookup/search over the integrated inspection knowledge JSON."""

    def __init__(self, knowledge_path: str | Path | None = None):
        configured_path = knowledge_path or os.getenv("INSPECTION_KNOWLEDGE_BASE_PATH") or DEFAULT_KB
        self.path = Path(configured_path).expanduser()
        if not self.path.is_absolute():
            self.path = Path.cwd() / self.path
        if not self.path.exists():
            raise KnowledgeBaseError(
                f"Knowledge base not found: {self.path}. "
                "Create inspection_knowledge_base_integrated_v14.json first."
            )

        try:
            self.data: dict[str, Any] = json.loads(
                self.path.read_text(encoding="utf-8")
            )
        except (OSError, json.JSONDecodeError) as exc:
            raise KnowledgeBaseError(f"Cannot read knowledge base: {exc}") from exc

        checkpoints = self.data.get("checkpoints")
        if not isinstance(checkpoints, list) or len(checkpoints) != 260:
            raise KnowledgeBaseError(
                "Expected a knowledge base containing exactly 260 checkpoints."
            )

        self._by_number: dict[int, dict[str, Any]] = {}
        for checkpoint in checkpoints:
            try:
                number = int(checkpoint["checkpoint_no"])
            except (KeyError, TypeError, ValueError) as exc:
                raise KnowledgeBaseError(
                    "A checkpoint has a missing or invalid checkpoint_no."
                ) from exc
            if number in self._by_number:
                raise KnowledgeBaseError(f"Duplicate checkpoint number: {number}")
            self._by_number[number] = checkpoint

        if set(self._by_number) != set(range(1, 261)):
            raise KnowledgeBaseError("Checkpoint numbers must be exactly 1–260.")

        self.sources = self.data.get("research_metadata", {}).get(
            "source_register", []
        )

    def get_checkpoint(self, checkpoint_no: int) -> dict[str, Any] | None:
        """Return one checkpoint, or None if the number is outside 1–260."""
        try:
            number = int(checkpoint_no)
        except (TypeError, ValueError):
            return None
        return self._by_number.get(number)


    def search(self, query: str, limit: int = 20) -> list[dict[str, Any]]:
        """Rank checkpoints using weighted keyword relevance."""

        needle = _normalise(query)
        if not needle:
            return []

        try:
            number = int(needle)
        except ValueError:
            number = None

        if number is not None and number in self._by_number:
            return [self._by_number[number]]

        terms = list(dict.fromkeys(re.findall(r"[a-z0-9]+", needle)))
        if not terms:
            return []

        matches = []

        for checkpoint in self._by_number.values():
            knowledge = checkpoint.get("knowledge", {})

            fields = [
                (str(checkpoint.get("name", "")), 5),
                (str(knowledge.get("purpose") or ""), 3),
                (str(checkpoint.get("section_name", "")), 2),
                (" ".join(knowledge.get("inspection_steps") or []), 2),
                (" ".join(knowledge.get("defect_conditions") or []), 2),
                (str(knowledge.get("recommendation") or ""), 1),
                (str(checkpoint.get("classification", "")), 1),
            ]

            score = 0
            matched_terms = set()

            for content, weight in fields:
                normalized = _normalise(content)
                field_terms = set(re.findall(r"[a-z0-9]+", normalized))

                for term in terms:
                    if term in field_terms:
                        score += weight
                        matched_terms.add(term)

            if len(matched_terms) == len(terms):
                score += 5

            if needle in _normalise(str(checkpoint.get("name", ""))):
                score += 10

            if score > 0:
                matches.append((score, checkpoint))

        matches.sort(
            key=lambda item: (-item[0], item[1]["checkpoint_no"])
        )

        return [
            checkpoint
            for score, checkpoint in matches[:max(1, int(limit))]
        ]

    def get_guidance(self, checkpoint_no: int) -> dict[str, Any] | None:
        """Return technical guidance plus a clear non-decision disclaimer."""
        checkpoint = self.get_checkpoint(checkpoint_no)
        if checkpoint is None:
            return None

        knowledge = checkpoint.get("knowledge", {})
        provenance = checkpoint.get("provenance", {})
        thresholds = knowledge.get("technical_thresholds") or []

        needs_spec = (
            checkpoint.get("assessment_method") in {
                "Measured vs spec", "Measured", "Age vs threshold"
            }
            and not thresholds
        )

        return {
            "checkpoint_no": checkpoint["checkpoint_no"],
            "name": checkpoint.get("name"),
            "section_name": checkpoint.get("section_name"),
            "classification": checkpoint.get("classification"),
            "assessment_method": checkpoint.get("assessment_method"),
            "evidence_required": checkpoint.get("evidence_required"),
            "purpose": knowledge.get("purpose"),
            "inspection_steps": knowledge.get("inspection_steps") or [],
            "normal_condition": knowledge.get("normal_condition"),
            "defect_conditions": knowledge.get("defect_conditions") or [],
            "pass_criteria": knowledge.get("pass_criteria"),
            "fail_criteria": knowledge.get("fail_criteria"),
            "technical_thresholds": thresholds,
            "recommendation": knowledge.get("recommendation"),
            "assessment_method_explanation": knowledge.get(
                "assessment_method_explanation"
            ),
            "evidence_instructions": knowledge.get("evidence_instructions"),
            "technical_answer_status": provenance.get(
                "technical_answer_status", "unknown"
            ),
            "technical_answer_source": provenance.get(
                "technical_answer_source"
            ),
            "verification_note": provenance.get("verification_note"),
            "specification_warning": (
                "No verified numeric threshold is stored. Obtain the exact "
                "vehicle/model/year/variant OEM specification before comparing "
                "a measured value. Do not guess or use a universal value."
                if needs_spec
                else None
            ),
            "decision_boundary": (
                "Reference guidance only. This module does not determine Pass/Fail, "
                "safety clearance, repair approval, or vehicle roadworthiness. "
                "Use the authorised deterministic inspection workflow."
            ),
        }

    def list_sources(self) -> list[dict[str, Any]]:
        """Return the source register as stored; no source is independently verified here."""
        return list(self.sources)

    def status_summary(self) -> dict[str, Any]:
        """Return coverage status counts without implying expert verification."""
        counts: dict[str, int] = {}
        for checkpoint in self._by_number.values():
            status = checkpoint.get("provenance", {}).get(
                "technical_answer_status", "unknown"
            )
            counts[status] = counts.get(status, 0) + 1

        return {
            "checkpoint_count": len(self._by_number),
            "source_register_count": len(self.sources),
            "research_status_counts": counts,
            "research_metadata": self.data.get("research_metadata", {}),
            "verification_notice": (
                "Research coverage is not equivalent to technical approval. "
                "Entries marked partially_researched require source audit and "
                "qualified technician review."
            ),
        }


if __name__ == "__main__":
    engine = InspectionKnowledgeEngine()
    summary = engine.status_summary()
    print("Inspection Knowledge Engine")
    print("Checkpoints:", summary["checkpoint_count"])
    print("Registered sources:", summary["source_register_count"])
    print("Research statuses:", summary["research_status_counts"])
    print("Read-only retrieval; no inspection decisions are made.")
