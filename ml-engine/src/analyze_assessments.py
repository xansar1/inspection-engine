
import json
import csv
from pathlib import Path
from collections import Counter, defaultdict

# ==================================================
# PATHS
# ==================================================

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data" / "raw"
REPORT_DIR = BASE_DIR / "reports"

REPORT_DIR.mkdir(parents=True, exist_ok=True)


def load_json(filename):
    path = DATA_DIR / filename

    if not path.exists():
        raise FileNotFoundError(f"Missing file: {path}")

    with open(path, "r", encoding="utf-8") as file:
        data = json.load(file)

    if not isinstance(data, list):
        raise ValueError(f"{filename} must contain a JSON array")

    return data


def has_value(value):
    return value is not None and str(value).strip() != ""


def valid_number(value):
    if not has_value(value):
        return False

    try:
        number = float(value)
        return number == number and abs(number) != float("inf")
    except (ValueError, TypeError):
        return False


def pass_or_fail(status):
    return status in ("pass", "fail")


def get_measured_value(result):
    # Mirrors the frontend nullish-coalescing fallback.
    value = result.get("measured_value_input")

    if value is None:
        value = result.get("measured_value")

    return value


# ==================================================
# FRONTEND-COMPATIBLE ASSESSMENT RULES
# ==================================================

def assessment_started(checkpoint, result, auto_value):
    method = checkpoint.get("assessment_method", "")

    applicable = result.get("applicable")
    status = result.get("result_status")

    if checkpoint.get("is_conditional") and applicable is not True:
        return False

    measured = get_measured_value(result)

    if method.startswith("Auto-"):
        return has_value(auto_value)

    if method.startswith("1–5 scale"):
        return (
            result.get("cosmetic_score") is not None
            or (
                "Pass/Fail" in method
                and pass_or_fail(status)
            )
        )

    if method == "Measured":
        return (
            has_value(measured)
            or has_value(result.get("measured_unit"))
        )

    if method in (
        "Measured vs spec",
        "Age vs threshold",
        "Pass/Fail (wear threshold)",
    ):
        return (
            has_value(measured)
            or has_value(result.get("measured_unit"))
            or has_value(result.get("expected_value"))
            or pass_or_fail(status)
        )

    if method == "Recorded":
        return has_value(result.get("recorded_value"))

    if method == "Disclosed / Undisclosed":
        return result.get("is_disclosed") is not None

    if method == "Present/Absent":
        return result.get("recorded_value") in ("Present", "Absent")

    if method == "Match + tamper check":
        return (
            result.get("match_status") is not None
            or pass_or_fail(status)
        )

    if "Match" in method:
        return result.get("match_status") is not None

    if "count logged" in method:
        return (
            has_value(result.get("count_value"))
            or pass_or_fail(status)
        )

    if "Pass/Fail" in method or method == "Tamper check":
        return pass_or_fail(status)

    return False


def assessment_completed(checkpoint, result, auto_value):
    method = checkpoint.get("assessment_method", "")

    applicable = result.get("applicable")
    status = result.get("result_status")

    if checkpoint.get("is_conditional"):
        if applicable is False:
            return status == "not_applicable"

        if applicable is not True:
            return False

    measured = get_measured_value(result)

    if method.startswith("1–5 scale +"):
        return (
            result.get("cosmetic_score") is not None
            and pass_or_fail(status)
        )

    if method.startswith("1–5 scale"):
        return result.get("cosmetic_score") is not None

    if method in (
        "Measured vs spec",
        "Age vs threshold",
        "Pass/Fail (wear threshold)",
    ):
        return (
            valid_number(measured)
            and has_value(result.get("measured_unit"))
            and has_value(result.get("expected_value"))
            and pass_or_fail(status)
        )

    if method == "Measured":
        return (
            valid_number(measured)
            and has_value(result.get("measured_unit"))
        )

    if method == "Recorded":
        return has_value(result.get("recorded_value"))

    if method == "Disclosed / Undisclosed":
        return result.get("is_disclosed") is not None

    if method == "Present/Absent":
        return result.get("recorded_value") in ("Present", "Absent")

    if method == "Match + tamper check":
        return (
            result.get("match_status") is not None
            and pass_or_fail(status)
        )

    if "Match" in method:
        return result.get("match_status") is not None

    if "count logged" in method:
        count = result.get("count_value")

        return (
            pass_or_fail(status)
            and valid_number(count)
            and float(count) >= 0
        )

    if "Pass/Fail" in method or method == "Tamper check":
        return pass_or_fail(status)

    if method.startswith("Auto-"):
        return has_value(auto_value)

    return has_value(result.get("recorded_value"))


# ==================================================
# EVIDENCE VALIDATION
# ==================================================

def evidence_status(requirement, evidence_items):
    if requirement == "Not required":
        return True

    has_photo = any(
        item.get("media_type") == "photo"
        for item in evidence_items
    )

    has_video = any(
        item.get("media_type") == "video"
        for item in evidence_items
    )

    if requirement == "Photo":
        return has_photo

    if requirement == "Video":
        return has_video

    return has_photo and has_video


# ==================================================
# LOAD DATA
# ==================================================

print("=" * 65)
print("INSPECTION ENGINE - VALIDATED ASSESSMENT ANALYSIS")
print("=" * 65)

vehicles = load_json("vehicles.json")
inspections = load_json("inspections.json")
checkpoints = load_json("inspection_checkpoints.json")
results = load_json("checkpoint_results.json")
evidence = load_json("evidence.json")

checkpoint_map = {
    item["checkpoint_no"]: item
    for item in checkpoints
}

inspection_map = {
    item["id"]: item
    for item in inspections
}

vehicle_map = {
    item["id"]: item
    for item in vehicles
}

result_map = {
    item["id"]: item
    for item in results
}

evidence_map = defaultdict(list)

for item in evidence:
    evidence_map[item.get("checkpoint_result_id")].append(item)


print(f"\nVehicles: {len(vehicles)}")
print(f"Inspections: {len(inspections)}")
print(f"Master checkpoints: {len(checkpoints)}")
print(f"Checkpoint results: {len(results)}")
print(f"Evidence records: {len(evidence)}")


# ==================================================
# ANALYSE
# ==================================================

method_stats = defaultdict(Counter)
inspection_stats = defaultdict(Counter)
vehicle_stats = defaultdict(Counter)
checkpoint_stats = defaultdict(Counter)

classification_counts = Counter()
applicability_counts = Counter()
status_counts = Counter()

completed_rows = []
started_rows = []
not_started_rows = []
evidence_gap_rows = []
not_applicable_rows = []
unknown_rows = []

for result in results:

    checkpoint_no = result.get("checkpoint_no")
    checkpoint = checkpoint_map.get(checkpoint_no)

    if checkpoint is None:
        unknown_rows.append(result)
        continue

    inspection = inspection_map.get(
        result.get("inspection_id"), {}
    )

    vehicle = vehicle_map.get(
        inspection.get("vehicle_id"), {}
    )

    method = checkpoint.get("assessment_method", "Unknown")
    classification = checkpoint.get("classification", "Unknown")
    vehicle_type = vehicle.get("vehicle_type", "Unknown")

    applicable = result.get("applicable")
    conditional = checkpoint.get("is_conditional", False)

    auto_value = result.get("auto_value") or ""
    result_evidence = evidence_map.get(result.get("id"), [])

    started = assessment_started(
        checkpoint, result, auto_value
    )

    complete = assessment_completed(
        checkpoint, result, auto_value
    )

    has_evidence = evidence_status(
        checkpoint.get("evidence_required", ""),
        result_evidence
    )

    is_na = (
        conditional
        and applicable is False
        and result.get("result_status") == "not_applicable"
    )

    # Applicability breakdown
    if is_na:
        applicability = "not_applicable"
    elif applicable is False:
        applicability = "not_applicable_incomplete"
    elif applicable is None and conditional:
        applicability = "undetermined"
    else:
        applicability = "applicable"

    applicability_counts[applicability] += 1

    # Full completion status
    if is_na:
        # Frontend additionally requires applicabilityAuthorized.
        # That authorization is not present in the exported dataset.
        full_status = "authorization_unverified"

    elif not complete:
        full_status = "assessment_incomplete"

    elif has_evidence:
        full_status = "fully_complete"

    else:
        full_status = "evidence_missing"

    # Assessment coverage denominator:
    # Explicitly N/A checkpoints are reported separately.
    assessable = not is_na

    if assessable:
        method_stats[method]["total"] += 1
        method_stats[method]["completed"] += int(complete)
        method_stats[method]["incomplete"] += int(not complete)

        vehicle_stats[vehicle_type]["total"] += 1
        vehicle_stats[vehicle_type]["completed"] += int(complete)
        vehicle_stats[vehicle_type]["incomplete"] += int(not complete)

        inspection_stats[result.get("inspection_id")]["total"] += 1
        inspection_stats[result.get("inspection_id")]["completed"] += int(complete)
        inspection_stats[result.get("inspection_id")]["incomplete"] += int(not complete)

        checkpoint_stats[checkpoint_no]["total"] += 1
        checkpoint_stats[checkpoint_no]["completed"] += int(complete)
        checkpoint_stats[checkpoint_no]["incomplete"] += int(not complete)

        classification_counts[classification] += 1

    if result.get("result_status"):
        status_counts[result["result_status"]] += 1

    row = {
        "inspection_id": result.get("inspection_id"),
        "vehicle_type": vehicle_type,
        "checkpoint_no": checkpoint_no,
        "checkpoint_name": checkpoint.get("name"),
        "classification": classification,
        "assessment_method": method,
        "applicability": applicability,
        "assessment_started": started,
        "assessment_completed": complete,
        "evidence_required": checkpoint.get("evidence_required"),
        "evidence_count": len(result_evidence),
        "evidence_complete": has_evidence,
        "full_checkpoint_status": full_status,
        "result_status": result.get("result_status"),
        "cosmetic_score": result.get("cosmetic_score"),
        "measured_value": get_measured_value(result),
        "measured_unit": result.get("measured_unit"),
        "expected_value": result.get("expected_value"),
        "recorded_value": result.get("recorded_value"),
        "match_status": result.get("match_status"),
        "count_value": result.get("count_value"),
        "assessed_at": result.get("assessed_at"),
    }

    if is_na:
        not_applicable_rows.append(row)

    elif complete:
        completed_rows.append(row)

    elif started:
        started_rows.append(row)

    else:
        not_started_rows.append(row)

    if assessable and complete and not has_evidence:
        evidence_gap_rows.append(row)


# ==================================================
# SUMMARY
# ==================================================

total_assessable = sum(
    stats["total"] for stats in method_stats.values()
)

total_completed = sum(
    stats["completed"] for stats in method_stats.values()
)

total_incomplete = sum(
    stats["incomplete"] for stats in method_stats.values()
)

fully_complete = sum(
    1 for row in completed_rows
    if row["full_checkpoint_status"] == "fully_complete"
)

evidence_missing = sum(
    1 for row in completed_rows
    if row["full_checkpoint_status"] == "evidence_missing"
)

authorization_unverified = len(not_applicable_rows)

coverage = (
    total_completed / total_assessable * 100
    if total_assessable else 0
)

print("\n" + "=" * 65)
print("ASSESSMENT COVERAGE")
print("=" * 65)

print(f"Assessable checkpoints: {total_assessable}")
print(f"Assessment completed: {total_completed}")
print(f"Assessment incomplete: {total_incomplete}")
print(f"Assessment coverage: {coverage:.2f}%")

print("\n" + "=" * 65)
print("ASSESSMENT PROGRESS")
print("=" * 65)

print(f"Completed: {total_completed}")
print(f"Started but incomplete: {len(started_rows)}")
print(f"Not started: {len(not_started_rows)}")
print(f"Not applicable: {authorization_unverified}")

print("\n" + "=" * 65)
print("FULL CHECKPOINT COMPLETION")
print("=" * 65)

print(f"Fully complete: {fully_complete}")
print(f"Assessment complete, evidence missing: {evidence_missing}")
print(f"N/A authorization unverified: {authorization_unverified}")

print("\n" + "=" * 65)
print("APPLICABILITY")
print("=" * 65)

for key, value in applicability_counts.items():
    print(f"{key}: {value}")

print("\n" + "=" * 65)
print("ASSESSMENT METHOD BREAKDOWN")
print("=" * 65)

for method, stats in sorted(method_stats.items()):
    print(f"\n{method}")
    print(f"  Total: {stats['total']}")
    print(f"  Completed: {stats['completed']}")
    print(f"  Incomplete: {stats['incomplete']}")

print("\n" + "=" * 65)
print("CLASSIFICATION DISTRIBUTION")
print("=" * 65)

for name, count in classification_counts.items():
    print(f"{name}: {count}")

print("\n" + "=" * 65)
print("RESULT STATUS DISTRIBUTION")
print("=" * 65)

for name, count in status_counts.items():
    print(f"{name}: {count}")


# ==================================================
# CSV EXPORT
# ==================================================

def export_csv(filename, rows):
    if not rows:
        print(f"No records for {filename}")
        return

    filepath = REPORT_DIR / filename

    with open(filepath, "w", newline="", encoding="utf-8-sig") as file:
        writer = csv.DictWriter(
            file,
            fieldnames=list(rows[0].keys())
        )
        writer.writeheader()
        writer.writerows(rows)

    print(f"Exported: reports/{filename}")


def export_counter_csv(filename, stats, key_name):
    rows = []

    for key, values in stats.items():
        total = values.get("total", 0)
        completed = values.get("completed", 0)

        rows.append({
            key_name: key,
            "total": total,
            "completed": completed,
            "incomplete": values.get("incomplete", 0),
            "completion_percentage": round(
                completed / total * 100, 2
            ) if total else 0,
        })

    export_csv(filename, rows)


export_counter_csv(
    "assessment_method_summary.csv",
    method_stats,
    "assessment_method"
)

export_counter_csv(
    "checkpoint_coverage.csv",
    checkpoint_stats,
    "checkpoint_no"
)

export_counter_csv(
    "vehicle_type_coverage.csv",
    vehicle_stats,
    "vehicle_type"
)

export_counter_csv(
    "inspection_coverage.csv",
    inspection_stats,
    "inspection_id"
)

export_csv("completed_assessments.csv", completed_rows)
export_csv("started_incomplete_assessments.csv", started_rows)
export_csv("not_started_assessments.csv", not_started_rows)
export_csv("evidence_gaps.csv", evidence_gap_rows)
export_csv("not_applicable_assessments.csv", not_applicable_rows)

export_csv(
    "unknown_checkpoint_results.csv",
    unknown_rows
)

print("\n" + "=" * 65)
print("VALIDATED ASSESSMENT ANALYSIS COMPLETED")
print("=" * 65)
