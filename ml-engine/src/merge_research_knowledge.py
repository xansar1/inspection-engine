
#!/usr/bin/env python3
"""Safely merge researched checkpoint knowledge into a new output file."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "ml-engine/data/processed"

BASE = DATA / "inspection_knowledge_base.json"
RESEARCH = DATA / "inspection_knowledge_base_research_v14.json"
OUTPUT = DATA / "inspection_knowledge_base_integrated_v14.json"

IDENTITY_FIELDS = (
    "checkpoint_no",
    "section_no",
    "name",
    "classification",
    "assessment_method",
    "evidence_required",
    "active_for",
    "is_conditional",
    "is_active",
    "section_name",
    "client_source",
)


def load(path):
    if not path.exists():
        raise FileNotFoundError(path)
    return json.loads(path.read_text(encoding="utf-8"))


def main():
    base = load(BASE)
    research = load(RESEARCH)

    if len(base["checkpoints"]) != 260:
        raise ValueError("Base must contain exactly 260 checkpoints.")

    if len(research["checkpoints"]) != 260:
        raise ValueError("Research file must contain exactly 260 checkpoints.")

    base_map = {c["checkpoint_no"]: c for c in base["checkpoints"]}
    research_map = {c["checkpoint_no"]: c for c in research["checkpoints"]}

    if set(base_map) != set(research_map):
        raise ValueError("Checkpoint numbers do not match.")

    for no in sorted(base_map):
        original = base_map[no]
        researched = research_map[no]

        for field in IDENTITY_FIELDS:
            if original.get(field) != researched.get(field):
                raise ValueError(
                    f"Checkpoint {no}: mismatch in {field}"
                )

    # Copy only researched knowledge and provenance.
    for no in sorted(base_map):
        base_map[no]["knowledge"] = research_map[no]["knowledge"]
        base_map[no]["provenance"] = research_map[no]["provenance"]

    # Preserve base metadata and add research metadata.
    base["research_metadata"] = research.get("research_metadata", {})

    OUTPUT.write_text(
        json.dumps(base, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    print("Integration successful.")
    print("Checkpoint count:", len(base["checkpoints"]))
    print("Output:", OUTPUT)
    print("Original base file: unchanged")
    print("Research file: unchanged")


if __name__ == "__main__":
    main()
