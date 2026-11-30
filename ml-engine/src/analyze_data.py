
import json
from pathlib import Path
from collections import Counter

DATA_DIR = Path("ml-engine/data/raw")

tables = [
    "vehicles",
    "inspections",
    "inspection_sections",
    "inspection_checkpoints",
    "checkpoint_results",
    "repair_jobs",
    "repair_updates",
    "quality_reviews",
    "vehicle_ratings",
]

print("=" * 60)
print("INSPECTION ENGINE - DATA QUALITY ANALYSIS")
print("=" * 60)

for table in tables:
    file_path = DATA_DIR / f"{table}.json"

    if not file_path.exists():
        print(f"\n{table}: FILE NOT FOUND")
        continue

    with open(file_path, "r", encoding="utf-8") as file:
        records = json.load(file)

    print(f"\n{'-' * 45}")
    print(f"TABLE: {table}")
    print(f"TOTAL RECORDS: {len(records)}")

    if not records:
        print("No records available.")
        continue

    fields = list(records[0].keys())

    print("\nFIELDS:")
    print(", ".join(fields))

    print("\nMISSING VALUES:")

    for field in fields:
        missing = sum(
            record.get(field) is None or record.get(field) == ""
            for record in records
        )

        if missing:
            percentage = (missing / len(records)) * 100
            print(f"{field}: {missing} ({percentage:.2f}%)")

    ids = [
        record.get("id")
        for record in records
        if record.get("id") is not None
    ]

    duplicates = len(ids) - len(set(ids))

    print(f"\nDUPLICATE IDs: {duplicates}")

    if table == "checkpoint_results":
        print("\nRESULT STATUS DISTRIBUTION:")
        distribution = Counter(
            record.get("result_status") or "null"
            for record in records
        )

        for status, count in distribution.items():
            print(f"{status}: {count}")

        print("\nMATCH STATUS DISTRIBUTION:")
        distribution = Counter(
            record.get("match_status") or "null"
            for record in records
        )

        for status, count in distribution.items():
            print(f"{status}: {count}")

print("\n" + "=" * 60)
print("DATA QUALITY ANALYSIS COMPLETED")
print("=" * 60)


# Inspection-level completeness analysis

print("\n" + "=" * 60)
print("INSPECTION COMPLETENESS ANALYSIS")
print("=" * 60)

with open(DATA_DIR / "inspections.json", "r", encoding="utf-8") as f:
    inspections = json.load(f)

with open(DATA_DIR / "checkpoint_results.json", "r", encoding="utf-8") as f:
    results = json.load(f)

for inspection in inspections:
    inspection_id = inspection["id"]

    related = [
        row for row in results
        if row["inspection_id"] == inspection_id
    ]

    assessed = [
        row for row in related
        if row.get("assessed_at") is not None
    ]

    completed_results = [
        row for row in related
        if row.get("result_status") in ("pass", "fail", "recorded")
        or row.get("match_status") in ("match", "mismatch")
        or row.get("cosmetic_score") is not None
    ]

    print(f"\nInspection ID: {inspection_id}")
    print(f"Status: {inspection.get('status')}")
    print(f"Total checkpoint rows: {len(related)}")
    print(f"Assessed timestamps: {len(assessed)}")
    print(f"Completed assessment values: {len(completed_results)}")
    print(f"Submitted at: {inspection.get('submitted_at')}")


    # Checkpoint assessment coverage

    print("\n" + "=" * 60)
    print("CHECKPOINT ASSESSMENT COVERAGE")
    print("=" * 60)

    with open(DATA_DIR / "inspection_checkpoints.json", "r", encoding="utf-8") as f:
        checkpoints = json.load(f)

    with open(DATA_DIR / "checkpoint_results.json", "r", encoding="utf-8") as f:
        results = json.load(f)

    checkpoint_map = {
        item["checkpoint_no"]: item
        for item in checkpoints
    }

    for result in results:
        number = result["checkpoint_no"]
        checkpoint = checkpoint_map.get(number, {})

        print(
            f"CP {number:03} | "
            f"{checkpoint.get('name', 'Unknown')} | "
            f"{checkpoint.get('classification')} | "
            f"{checkpoint.get('assessment_method')} | "
            f"Status: {result.get('result_status')} | "
            f"Assessed: {bool(result.get('assessed_at'))}"
        )
