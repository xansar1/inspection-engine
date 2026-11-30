
import csv
import io
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import streamlit as st


# =========================================================
# CONFIGURATION
# =========================================================

ROOT = Path(__file__).resolve().parents[2]

REPORT_DIR = ROOT / "ml-engine" / "reports"

V37_FILE = REPORT_DIR / "multi_dimensional_classification_v3_7.json"
V38_FILE = REPORT_DIR / "classification_accuracy_audit_v3_8.json"
V39_FILE = REPORT_DIR / "human_review_queue_v3_9.json"

# Separate persistent review database.
REVIEW_DIR = ROOT / "ml-engine" / "data" / "human_reviews"
REVIEW_FILE = REVIEW_DIR / "human_review_decisions_v4_0.json"

REVIEW_STATUSES = [
    "PENDING",
    "CONFIRMED",
    "CORRECTION_REQUIRED",
    "NOT_APPLICABLE",
]


# =========================================================
# FILE UTILITIES
# =========================================================

def load_json(path):
    if not path.exists():
        raise FileNotFoundError(f"Required file not found: {path}")

    with path.open("r", encoding="utf-8") as file:
        return json.load(file)


def load_review_database():
    if not REVIEW_FILE.exists():
        return {
            "schema_version": "4.0",
            "database_name": "Human Review Decisions",
            "created_at": datetime.now(timezone.utc).isoformat(),
            "last_updated": None,
            "reviews": {},
        }

    data = load_json(REVIEW_FILE)

    if not isinstance(data.get("reviews"), dict):
        raise ValueError(
            "Review database format is invalid. "
            "Existing file was not modified."
        )

    return data


def save_review_database(database):
    REVIEW_DIR.mkdir(parents=True, exist_ok=True)

    database["last_updated"] = datetime.now(
        timezone.utc
    ).isoformat()

    # Write to a temporary file in the same directory.
    # Replace the target only after the write succeeds.
    fd, temporary_path = tempfile.mkstemp(
        prefix="human_reviews_",
        suffix=".tmp",
        dir=REVIEW_DIR,
    )

    try:
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            json.dump(
                database,
                file,
                indent=2,
                ensure_ascii=False,
            )
            file.flush()
            os.fsync(file.fileno())

        os.replace(temporary_path, REVIEW_FILE)

    except Exception:
        if os.path.exists(temporary_path):
            os.remove(temporary_path)
        raise


# =========================================================
# DATA LOADING
# =========================================================

@st.cache_data
def load_workbench_data():
    v37 = load_json(V37_FILE)
    v38 = load_json(V38_FILE)
    v39 = load_json(V39_FILE)

    v37_rows = {
        int(row["checkpoint_no"]): row
        for row in v37.get("checkpoint_matrix", [])
    }

    v38_rows = {
        int(row["checkpoint_no"]): row
        for row in v38.get("checkpoint_audits", [])
    }

    v39_rows = {
        int(row["checkpoint_no"]): row
        for row in v39.get("human_review_queue", [])
    }

    all_numbers = sorted(
        set(v37_rows) | set(v38_rows) | set(v39_rows)
    )

    checkpoints = []

    for number in all_numbers:
        checkpoints.append({
            "checkpoint_no": number,
            "v37": v37_rows.get(number),
            "v38": v38_rows.get(number),
            "v39": v39_rows.get(number),
        })

    return checkpoints


# =========================================================
# DISPLAY HELPERS
# =========================================================

def safe_text(value):
    if value is None:
        return "Not recorded"

    if value == "":
        return "Not recorded"

    return value


def review_status_badge(status):
    styles = {
        "PENDING": "🟡",
        "CONFIRMED": "🟢",
        "CORRECTION_REQUIRED": "🔴",
        "NOT_APPLICABLE": "⚪",
    }

    return f"{styles.get(status, '⚪')} {status}"


def get_review(database, checkpoint_no):
    return database["reviews"].get(str(checkpoint_no), {})


def flatten_for_export(checkpoint, database):
    number = checkpoint["checkpoint_no"]
    review = get_review(database, number)

    return {
        "checkpoint_no": number,
        "checkpoint_name": (
            checkpoint["v39"] or {}
        ).get("checkpoint_name"),

        "section_name": (
            checkpoint["v39"] or {}
        ).get("section_name"),

        "checkpoint_classification": (
            checkpoint["v39"] or {}
        ).get("checkpoint_classification"),

        "review_priority": (
            checkpoint["v39"] or {}
        ).get("review_priority"),

        "review_status": review.get("review_status", "PENDING"),
        "reviewer": review.get("reviewer"),
        "reviewed_at": review.get("reviewed_at"),
        "review_notes": review.get("review_notes"),

        "technical_requirement_changed":
            review.get("technical_requirement_changed", False),

        "technical_support_confirmed":
            review.get("technical_support_confirmed", False),

        "safety_decision_made":
            review.get("safety_decision_made", False),
    }


def build_csv(checkpoints, database):
    output = io.StringIO()

    columns = [
        "checkpoint_no",
        "checkpoint_name",
        "section_name",
        "checkpoint_classification",
        "review_priority",
        "review_status",
        "reviewer",
        "reviewed_at",
        "review_notes",
        "technical_requirement_changed",
        "technical_support_confirmed",
        "safety_decision_made",
    ]

    writer = csv.DictWriter(output, fieldnames=columns)
    writer.writeheader()

    for checkpoint in checkpoints:
        writer.writerow(
            flatten_for_export(checkpoint, database)
        )

    return output.getvalue().encode("utf-8-sig")


# =========================================================
# PAGE CONFIGURATION
# =========================================================

st.set_page_config(
    page_title="Inspection Engine | Human Review",
    page_icon="🔍",
    layout="wide",
)

st.title("🔍 Human Review Workbench")
st.caption(
    "Inspection Engine · V4.0 · Independent human review system"
)


# =========================================================
# LOAD APPLICATION DATA
# =========================================================

try:
    checkpoints = load_workbench_data()
    database = load_review_database()

except Exception as error:
    st.error(f"Unable to load workbench: {error}")
    st.stop()


if not checkpoints:
    st.error("No checkpoints found in the review reports.")
    st.stop()


# Verify that all three reports contain matching records.
incomplete_records = [
    item["checkpoint_no"]
    for item in checkpoints
    if not all([
        item["v37"],
        item["v38"],
        item["v39"],
    ])
]

if incomplete_records:
    st.warning(
        f"{len(incomplete_records)} checkpoint(s) are missing "
        "one or more report records. They will remain visible, "
        "but cannot be reviewed until the data is available."
    )


# =========================================================
# DASHBOARD METRICS
# =========================================================

total = len(checkpoints)
reviews = database["reviews"]

status_counts = {
    status: sum(
        get_review(database, item["checkpoint_no"]).get(
            "review_status", "PENDING"
        ) == status
        for item in checkpoints
    )
    for status in REVIEW_STATUSES
}

p1_count = sum(
    (item["v39"] or {}).get("review_priority") == "P1"
    for item in checkpoints
)

p2_count = sum(
    (item["v39"] or {}).get("review_priority") == "P2"
    for item in checkpoints
)

st.subheader("Review Dashboard")

c1, c2, c3, c4, c5 = st.columns(5)

c1.metric("Total Checkpoints", total)
c2.metric("P1 Priority", p1_count)
c3.metric("P2 Priority", p2_count)
c4.metric("Reviewed", total - status_counts["PENDING"])
c5.metric("Pending", status_counts["PENDING"])

progress = (
    (total - status_counts["PENDING"]) / total
    if total else 0
)

st.progress(
    progress,
    text=f"Review completion: {progress * 100:.1f}%"
)

with st.expander("Review status summary"):
    for status in REVIEW_STATUSES:
        st.write(
            f"**{status}:** {status_counts[status]}"
        )


st.divider()


# =========================================================
# FILTERS
# =========================================================

st.subheader("Find Checkpoints")

f1, f2, f3 = st.columns(3)

with f1:
    priority_filter = st.selectbox(
        "Priority",
        ["ALL", "P1", "P2", "P3"],
    )

with f2:
    status_filter = st.selectbox(
        "Review Status",
        ["ALL"] + REVIEW_STATUSES,
    )

with f3:
    search_query = st.text_input(
        "Search checkpoint",
        placeholder="Name or checkpoint number",
    )


filtered = []

for item in checkpoints:
    number = item["checkpoint_no"]
    v39 = item["v39"] or {}

    priority = v39.get("review_priority", "UNASSIGNED")
    review = get_review(database, number)
    status = review.get("review_status", "PENDING")

    if priority_filter != "ALL" and priority != priority_filter:
        continue

    if status_filter != "ALL" and status != status_filter:
        continue

    query = search_query.strip().lower()

    if query:
        name = str(v39.get("checkpoint_name") or "").lower()
        section = str(v39.get("section_name") or "").lower()

        if (
            query not in name
            and query not in section
            and query not in str(number)
        ):
            continue

    filtered.append(item)


st.caption(f"{len(filtered)} checkpoint(s) match your filters.")


if not filtered:
    st.info("No checkpoints match the selected filters.")
    st.stop()


# =========================================================
# CHECKPOINT SELECTOR
# =========================================================

options = {
    item["checkpoint_no"]: (
        f"CP{item['checkpoint_no']:03d} — "
        f"{(item['v39'] or {}).get('checkpoint_name', 'Unknown')} "
        f"[{(item['v39'] or {}).get('review_priority', 'N/A')}]"
    )
    for item in filtered
}

selected_number = st.selectbox(
    "Select checkpoint to review",
    options=list(options.keys()),
    format_func=lambda number: options[number],
)

selected = next(
    item for item in filtered
    if item["checkpoint_no"] == selected_number
)

v37 = selected["v37"] or {}
v38 = selected["v38"] or {}
v39 = selected["v39"] or {}

existing_review = get_review(database, selected_number)


# =========================================================
# CHECKPOINT HEADER
# =========================================================

st.divider()

st.header(
    f"CP{selected_number:03d} — "
    f"{v39.get('checkpoint_name', 'Unknown')}"
)

h1, h2, h3, h4 = st.columns(4)

h1.metric(
    "Priority",
    v39.get("review_priority", "N/A"),
)

h2.metric(
    "Classification",
    v39.get("checkpoint_classification", "N/A"),
)

h3.metric(
    "Section",
    v39.get("section_no", "N/A"),
)

h4.metric(
    "Review Status",
    existing_review.get("review_status", "PENDING"),
)

st.caption(
    f"Section: {safe_text(v39.get('section_name'))} · "
    f"Vehicle applicability: {safe_text(v39.get('vehicle_applicability'))}"
)


# =========================================================
# DETAIL TABS
# =========================================================

tab_original, tab_v37, tab_v38, tab_v39 = st.tabs([
    "Original Checklist",
    "V3.7 Classification",
    "V3.8 Audit",
    "V3.9 Review Reasons",
])


with tab_original:
    st.subheader("Original Checklist Information")

    st.write("**Assessment Method**")
    st.write(
        safe_text(v39.get("original_assessment_method"))
    )

    st.write("**Evidence Required**")
    st.write(
        safe_text(v39.get("original_evidence_required"))
    )

    st.write("**Vehicle Applicability**")
    st.write(
        safe_text(v39.get("vehicle_applicability"))
    )

    st.write("**Checkpoint Classification**")
    st.write(
        safe_text(v39.get("checkpoint_classification"))
    )

    st.write("**Active**")
    st.write(
        safe_text(v39.get("is_active"))
    )

    st.write("**Conditional**")
    st.write(
        safe_text(v39.get("is_conditional"))
    )


with tab_v37:
    st.subheader("V3.7 Multi-Dimensional Classification")

    st.write("**Inspection Methods**")
    st.json(v37.get("inspection_method_categories", []))

    st.write("**Evidence Categories**")
    st.json(v37.get("evidence_categories", []))

    st.write("**Technical Requirements**")
    st.json(
        v37.get("technical_requirement_categories", [])
    )

    st.write("**Source Requirements**")
    st.json(v37.get("source_requirements", {}))

    st.write("**Research Assessment**")
    st.json(v37.get("research_assessment", {}))


with tab_v38:
    st.subheader("V3.8 Classification Quality Audit")

    st.write("**Audit Decision**")
    st.write(
        safe_text(v38.get("audit_decision"))
    )

    st.write("**Audit Flags**")
    st.json(v38.get("audit_flags", []))

    st.write("**Evidence Audit**")
    st.json(v38.get("evidence_audit", {}))

    st.write("**Inspection Method Audit**")
    st.json(v38.get("inspection_method_audit", {}))

    st.write("**Source Reference Audit**")
    st.json(v38.get("source_reference_audit", {}))

    st.write("**Technical Requirement Audit**")
    st.json(v38.get("technical_requirement_audit", {}))


with tab_v39:
    st.subheader("V3.9 Human Review Reasons")

    st.write("**Review Priority Explanation**")
    st.info(
        safe_text(v39.get("priority_explanation"))
    )

    st.write("**Content Gaps**")
    st.json(v39.get("content_gaps", []))

    st.write("**Classification Review Candidates**")
    st.json(
        v39.get("classification_review_candidates", [])
    )

    st.write("**Audit Tool Limitations**")
    st.json(
        v39.get("audit_tool_limitations", [])
    )

    st.write("**Review Reason Codes**")
    st.json(v39.get("review_reason_codes", []))


# =========================================================
# HUMAN REVIEW FORM
# =========================================================

st.divider()
st.subheader("Human Review Decision")

st.warning(
    "Review decisions document a human assessment. "
    "They do not approve vehicle roadworthiness or replace "
    "the deterministic inspection rules."
)

default_reviewer = existing_review.get("reviewer") or ""

default_status = existing_review.get(
    "review_status", "PENDING"
)

default_notes = existing_review.get(
    "review_notes", ""
)

reviewer = st.text_input(
    "Reviewer Name",
    value=default_reviewer,
    placeholder="Enter reviewer name",
)

decision = st.selectbox(
    "Review Decision",
    REVIEW_STATUSES,
    index=REVIEW_STATUSES.index(default_status),
)

notes = st.text_area(
    "Review Notes",
    value=default_notes,
    placeholder=(
        "Explain why this classification is confirmed, "
        "requires correction, or is not applicable..."
    ),
    height=150,
)

if decision == "CORRECTION_REQUIRED":
    st.info(
        "Describe the proposed correction in the notes. "
        "This workbench records the review; it does not "
        "modify the technical knowledge base."
    )

if decision == "NOT_APPLICABLE":
    st.info(
        "Explain why this checkpoint or requirement "
        "does not apply."
    )


save_col, reset_col = st.columns(2)

with save_col:
    save_clicked = st.button(
        "💾 Save Review Decision",
        type="primary",
        use_container_width=True,
    )

with reset_col:
    st.button(
        "↻ Refresh Application",
        use_container_width=True,
        on_click=st.cache_data.clear,
    )


if save_clicked:
    if not reviewer.strip():
        st.error("Please enter the reviewer name.")

    elif (
        decision in ["CORRECTION_REQUIRED", "NOT_APPLICABLE"]
        and not notes.strip()
    ):
        st.error(
            "Review notes are required for this decision."
        )

    else:
        try:
            fresh_database = load_review_database()

            previous = fresh_database["reviews"].get(
                str(selected_number), {}
            )

            fresh_database["reviews"][str(selected_number)] = {
                "checkpoint_no": selected_number,
                "checkpoint_name": v39.get("checkpoint_name"),
                "review_status": decision,
                "reviewer": reviewer.strip(),
                "reviewed_at": datetime.now(
                    timezone.utc
                ).isoformat(),
                "review_notes": notes.strip(),

                "previous_review_status": previous.get(
                    "review_status"
                ),

                "technical_requirement_changed": False,
                "technical_support_confirmed": False,
                "safety_decision_made": False,
            }

            save_review_database(fresh_database)

            st.success(
                f"Review saved successfully for CP{selected_number:03d}."
            )

            st.rerun()

        except Exception as error:
            st.error(f"Unable to save review: {error}")


# =========================================================
# EXPORTS
# =========================================================

st.divider()
st.subheader("Review Data Export")

st.caption(
    "Exports include review status and reviewer notes. "
    "Original knowledge-base files are not modified."
)

export_database = load_review_database()

json_bytes = json.dumps(
    export_database,
    indent=2,
    ensure_ascii=False,
).encode("utf-8")

csv_bytes = build_csv(
    checkpoints,
    export_database,
)

e1, e2 = st.columns(2)

with e1:
    st.download_button(
        "Download Review Database (JSON)",
        data=json_bytes,
        file_name="human_review_decisions_v4_0.json",
        mime="application/json",
        use_container_width=True,
    )

with e2:
    st.download_button(
        "Download Review Summary (CSV)",
        data=csv_bytes,
        file_name="human_review_summary_v4_0.csv",
        mime="text/csv",
        use_container_width=True,
    )


# =========================================================
# FOOTER
# =========================================================

st.divider()

st.caption(
    "Inspection Engine V4.0 · Human Review Workbench · "
    "Local review storage · No automatic safety decisions"
)

st.caption(
    f"Review database: {REVIEW_FILE}"
)
