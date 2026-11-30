#!/usr/bin/env python3
"""Inspection Engine V4.3 — local human review workbench.

Read-only inputs:
  ml-engine/reports/review_prioritisation_v4_2.json
  ml-engine/reports/hybrid_automated_review_v4_1.json
  ml-engine/data/human_reviews/human_review_decisions_v4_0.json (optional)

New outputs only:
  ml-engine/data/human_reviews_v4_3/review_events_v4_3.jsonl
  ml-engine/data/human_reviews_v4_3/review_current_v4_3.json

Local single-reviewer tool. No technical, legal, OEM, Pass/Fail or safety approval.
"""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import streamlit as st

ROOT = Path(__file__).resolve().parents[2]
REPORTS = ROOT / "ml-engine" / "reports"
DATA = ROOT / "ml-engine" / "data"
V42_PATH = REPORTS / "review_prioritisation_v4_2.json"
V41_PATH = REPORTS / "hybrid_automated_review_v4_1.json"
V40_PATH = DATA / "human_reviews" / "human_review_decisions_v4_0.json"
V43_DIR = DATA / "human_reviews_v4_3"
EVENTS_PATH = V43_DIR / "review_events_v4_3.jsonl"
CURRENT_PATH = V43_DIR / "review_current_v4_3.json"
DECISIONS = ["PENDING", "CONFIRMED", "CORRECTION_REQUIRED", "NOT_APPLICABLE"]


def read_json(path: Path, required: bool = True) -> dict[str, Any]:
    if not path.exists():
        if required:
            raise FileNotFoundError(f"Required file not found: {path}")
        return {}
    with path.open("r", encoding="utf-8") as f:
        obj = json.load(f)
    if not isinstance(obj, dict):
        raise ValueError(f"Expected JSON object: {path}")
    return obj


def digest(path: Path) -> str | None:
    if not path.exists():
        return None
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def load_events() -> list[dict[str, Any]]:
    if not EVENTS_PATH.exists():
        return []
    result = []
    with EVENTS_PATH.open("r", encoding="utf-8") as f:
        for n, line in enumerate(f, 1):
            if line.strip():
                try:
                    item = json.loads(line)
                except json.JSONDecodeError as exc:
                    raise ValueError(f"Invalid V4.3 event log line {n}: {exc}") from exc
                if isinstance(item, dict):
                    result.append(item)
    return result


def latest_by_checkpoint(events: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    latest = {}
    for event in events:
        if event.get("checkpoint_no") is not None:
            latest[str(event["checkpoint_no"])] = event
    return latest


def load_v40() -> dict[str, dict[str, Any]]:
    data = read_json(V40_PATH, required=False)
    raw = data.get("reviews", {})
    if isinstance(raw, dict):
        return {
            str(v.get("checkpoint_no", k)): v
            for k, v in raw.items() if isinstance(v, dict)
        }
    if isinstance(raw, list):
        return {
            str(v["checkpoint_no"]): v
            for v in raw
            if isinstance(v, dict) and v.get("checkpoint_no") is not None
        }
    return {}


def append_event(event: dict[str, Any]) -> None:
    V43_DIR.mkdir(parents=True, exist_ok=True)
    with EVENTS_PATH.open("a", encoding="utf-8") as f:
        f.write(json.dumps(event, ensure_ascii=False, separators=(",", ":")) + "\n")
        f.flush()
        os.fsync(f.fileno())


def rebuild_projection(events: list[dict[str, Any]]) -> None:
    V43_DIR.mkdir(parents=True, exist_ok=True)
    latest = latest_by_checkpoint(events)
    payload = {
        "schema_version": "4.3",
        "database_name": "Human Review Current State",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "source": "Append-only V4.3 JSONL event history",
        "review_count": len(latest),
        "reviews": latest,
        "notice": "Rebuildable projection; JSONL event history is authoritative.",
    }
    fd, tmp = tempfile.mkstemp(prefix="v43_", suffix=".tmp", dir=str(V43_DIR))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, CURRENT_PATH)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def status_for(cp: int, latest: dict, v40: dict, v41_rows: dict):
    key = str(cp)
    if key in latest:
        e = latest[key]
        return e.get("decision", "PENDING"), e.get("reviewer", ""), e.get("notes", ""), "V4.3"
    if key in v40:
        e = v40[key]
        return e.get("review_status", "PENDING"), e.get("reviewer", ""), e.get("review_notes", ""), "V4.0 read-only"
    e = v41_rows.get(key, {}).get("existing_human_review", {})
    if isinstance(e, dict):
        return e.get("review_status", "PENDING"), e.get("reviewer", ""), e.get("review_notes", ""), "V4.1 snapshot"
    return "PENDING", "", "", "Not reviewed"


st.set_page_config(page_title="Inspection Engine V4.3", page_icon="🔎", layout="wide")
st.title("Inspection Engine — V4.3 Human Review Workbench")
st.caption("Human review queue and append-only decision history. Priority is workflow order, not safety severity.")

try:
    v42 = read_json(V42_PATH)
    v41 = read_json(V41_PATH)
except Exception as exc:
    st.error(str(exc))
    st.info("Ensure V4.1 and V4.2 JSON reports exist, then restart the app.")
    st.stop()

rows = v42.get("checkpoints", [])
v41_list = v41.get("checkpoint_reviews", [])
if not isinstance(rows, list) or not isinstance(v41_list, list):
    st.error("Unexpected report format: expected V4.2 checkpoints and V4.1 checkpoint_reviews.")
    st.stop()

v41_rows = {
    str(r["checkpoint_no"]): r for r in v41_list
    if isinstance(r, dict) and r.get("checkpoint_no") is not None
}
v40 = load_v40()
try:
    events = load_events()
except Exception as exc:
    st.error(str(exc))
    st.stop()
latest = latest_by_checkpoint(events)

priority_counts = {p: sum(r.get("priority") == p for r in rows) for p in ("P1", "P2", "P3", "P4")}
reviewed = len(set(latest) | set(v40))
m1, m2, m3, m4 = st.columns(4)
m1.metric("Total checkpoints", len(rows))
m2.metric("V4.3 decisions", len(latest))
m3.metric("V4.0 baseline decisions", len(v40))
m4.metric("No decision recorded", max(0, len(rows) - reviewed))

st.subheader("Priority distribution — workflow only")
cols = st.columns(4)
for col, p in zip(cols, ("P1", "P2", "P3", "P4")):
    col.metric(p, priority_counts[p])

st.warning(
    "CONFIRMED is a workflow acknowledgement only. It does not certify technical correctness, "
    "legal validity, OEM applicability, roadworthiness, or safety. No Pass/Fail decision is made."
)

with st.sidebar:
    st.header("Filters")
    priority_filter = st.selectbox("Priority", ["ALL", "P1", "P2", "P3", "P4"])
    status_filter = st.selectbox("Decision", ["ALL"] + DECISIONS)
    search = st.text_input("Search checkpoint number/name").strip().lower()
    st.caption("V4.1, V4.2 and V4.0 files are read-only.")

queue = []
for r in rows:
    cp = r.get("checkpoint_no")
    if cp is None:
        continue
    status, _, _, origin = status_for(int(cp), latest, v40, v41_rows)
    if priority_filter != "ALL" and r.get("priority") != priority_filter:
        continue
    if status_filter != "ALL" and status != status_filter:
        continue
    if search and search not in f"{cp} {r.get('checkpoint_name', '')}".lower():
        continue
    queue.append({
        "CP": cp, "Checkpoint": r.get("checkpoint_name", ""),
        "Priority": r.get("priority", ""), "Decision": status,
        "Decision source": origin, "Route": r.get("review_route", ""),
    })

st.subheader(f"Checkpoint queue ({len(queue)})")
st.dataframe(queue, use_container_width=True, hide_index=True)

st.divider()
st.subheader("Review checkpoint")
available = sorted(
    [r for r in rows if r.get("checkpoint_no") is not None],
    key=lambda r: ({"P1": 1, "P2": 2, "P3": 3, "P4": 4}.get(r.get("priority"), 9), int(r["checkpoint_no"]))
)
if not available:
    st.error("No checkpoint records found.")
    st.stop()

selected_cp = st.number_input("Checkpoint number", 1, 260, int(available[0]["checkpoint_no"]), 1)
selected = next((r for r in available if int(r["checkpoint_no"]) == int(selected_cp)), None)
if selected is None:
    st.warning("Checkpoint not found in V4.2 report.")
    st.stop()

key = str(int(selected_cp))
v41_row = v41_rows.get(key, {})
current_status, current_reviewer, current_notes, origin = status_for(
    int(selected_cp), latest, v40, v41_rows
)
x, y, z = st.columns(3)
x.metric("Priority", selected.get("priority", "—"))
y.metric("Current decision", current_status)
z.metric("Decision source", origin)

with st.expander("Why this checkpoint is in this queue", expanded=True):
    st.write("**Review route:**", selected.get("review_route", "—"))
    st.write("**Priority signals:**", selected.get("priority_signals", []))
    st.write("**V4.1 findings:**", selected.get("all_v41_findings", []))

with st.expander("Original checklist and V4.1 audit detail"):
    method = v41_row.get("inspection_method_audit", {})
    evidence = v41_row.get("evidence_audit", {})
    technical = v41_row.get("technical_requirement_audit", {})
    source = v41_row.get("source_audit", {})
    research = v41_row.get("research_audit", {})
    st.write("**Original assessment method:**", method.get("original_assessment_method", "Not available"))
    st.write("**V3.7 methods / unmatched:**", method.get("v37_methods", []), "/", method.get("unmatched_methods", []))
    st.write("**Original evidence required:**", evidence.get("original_evidence_required", "Not available"))
    st.write("**V3.7 evidence / unmatched:**", evidence.get("v37_evidence_categories", []), "/", evidence.get("unmatched_categories", []))
    st.write("**V3.7 technical categories / unmatched:**", technical.get("v37_technical_categories", []), "/", technical.get("unmatched_categories", []))
    st.write("**Declared source IDs:**", source.get("declared_source_ids", []))
    st.write("**Research status / gaps:**", research.get("current_status", "Not available"), "/", research.get("research_gaps", []))

with st.expander("Previous review notes"):
    st.write(current_notes or "No previous notes.")

st.markdown("#### Save a new review event")
st.caption("Each save appends a new event; previous V4.3 events are retained.")
with st.form(f"review_form_{int(selected_cp)}"):
    reviewer = st.text_input("Reviewer", value=current_reviewer)
    decision = st.selectbox("Decision", DECISIONS, index=DECISIONS.index(current_status) if current_status in DECISIONS else 0)
    notes = st.text_area("Review notes", value=current_notes, height=150)
    acknowledged = st.checkbox("I understand this is not technical or safety approval.")
    submit = st.form_submit_button("Save review event", type="primary")

if submit:
    if not reviewer.strip():
        st.error("Enter reviewer name.")
    elif not acknowledged:
        st.error("Please acknowledge the review boundary.")
    elif decision == "PENDING" and not notes.strip():
        st.error("Add a note explaining why this remains pending.")
    else:
        event = {
            "event_id": f"CP{int(selected_cp):03d}-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')}",
            "schema_version": "4.3",
            "checkpoint_no": int(selected_cp),
            "checkpoint_name": selected.get("checkpoint_name", ""),
            "priority_at_review": selected.get("priority", ""),
            "previous_decision": current_status,
            "decision": decision,
            "reviewer": reviewer.strip(),
            "notes": notes.strip(),
            "reviewed_at": datetime.now(timezone.utc).isoformat(),
            "source_v42_sha256": digest(V42_PATH),
            "source_v41_sha256": digest(V41_PATH),
            "technical_support_confirmed": False,
            "legal_validity_confirmed": False,
            "oem_applicability_confirmed": False,
            "safety_decision_made": False,
            "technical_requirements_modified": False,
        }
        try:
            append_event(event)
            events = load_events()
            rebuild_projection(events)
            st.success("Review event saved.")
            st.rerun()
        except Exception as exc:
            st.error(f"Could not save review event: {exc}")

st.divider()
st.subheader("Review history for selected checkpoint")
history = [e for e in events if str(e.get("checkpoint_no")) == key]
if history:
    st.dataframe([
        {"Reviewed at": e.get("reviewed_at"), "Reviewer": e.get("reviewer"),
         "Previous": e.get("previous_decision"), "Decision": e.get("decision"),
         "Notes": e.get("notes")}
        for e in reversed(history)
    ], use_container_width=True, hide_index=True)
else:
    st.info("No V4.3 events recorded for this checkpoint.")

st.caption(
    "Local single-reviewer use only. No login, role-based access, multi-user locking, "
    "or tamper-proof audit storage. Do not deploy publicly as-is."
)
