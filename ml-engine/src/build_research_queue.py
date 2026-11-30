#!/usr/bin/env python3
"""Create a complete, non-destructive research queue for all inspection checkpoints.

Run from the inspection-engine repository root:
  python ml-engine/src/build_research_queue.py

Reads ml-engine/data/processed/inspection_knowledge_base.json and writes:
  ml-engine/data/processed/technical_research_queue.csv
  ml-engine/data/processed/research_progress.json
It does not alter the knowledge base, database, migrations, or safety rules.
"""
from __future__ import annotations
import csv, json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
KB = ROOT / 'ml-engine/data/processed/inspection_knowledge_base.json'
OUT = ROOT / 'ml-engine/data/processed'

# Research priority is a workflow hint only; it does not change the checkpoint's
# classification or determine safety clearance.
CRITICAL_TERMS = (
    'brake', 'tyre', 'tire', 'wheel', 'steering', 'handlebar', 'suspension',
    'chassis', 'frame', 'fork', 'shock', 'engine', 'fuel', 'throttle',
    'headlight', 'tail light', 'indicator', 'horn', 'battery', 'electrical',
    'exhaust', 'road test', 'speedometer', 'vin', 'chassis number',
)

FIELDS = [
    'checkpoint_no', 'section_no', 'section_name', 'name', 'classification',
    'assessment_method', 'evidence_required', 'active_for', 'is_conditional',
    'is_active', 'research_priority', 'research_topics', 'required_source_types',
    'technical_answer_status', 'research_notes', 'reviewed_by', 'reviewed_at',
]


def topics_for(item):
    name = (item.get('name') or '').lower()
    method = (item.get('assessment_method') or '').lower()
    classification = (item.get('classification') or '').lower()
    topics = [
        'component purpose and function',
        'inspection procedure and required tools',
        'normal condition and observable defects',
        'evidence capture guidance',
        'checkpoint-specific pass/fail criteria',
        'recommendation and escalation guidance',
    ]
    if any(term in name for term in ('tyre', 'tire', 'brake', 'wheel', 'suspension', 'steering', 'chassis', 'frame')):
        topics.append('applicable Indian regulatory and safety requirements')
    if any(term in name for term in ('registration', 'rc', 'chassis number', 'engine number', 'vin', 'insurance', 'permit', 'pollution', ' puc')):
        topics.append('current Indian vehicle-document and identity requirements')
    if 'measured' in method or 'threshold' in method or 'age vs' in method:
        topics.append('exact measurement limits with unit, test conditions and vehicle applicability')
    if classification in ('critical', 'mixed'):
        topics.append('safety/fraud significance and mandatory escalation conditions')
    return topics


def main():
    if not KB.exists():
        raise SystemExit(f'Missing knowledge base: {KB}')
    data = json.loads(KB.read_text(encoding='utf-8'))
    records = data.get('checkpoints') if isinstance(data, dict) else data
    if not isinstance(records, list) or len(records) != 260:
        raise SystemExit(f'Expected exactly 260 checkpoint records; found {len(records) if isinstance(records, list) else "invalid structure"}')

    OUT.mkdir(parents=True, exist_ok=True)
    rows = []
    for item in sorted(records, key=lambda x: int(x['checkpoint_no'])):
        knowledge = item.get('knowledge') or {}
        provenance = item.get('provenance') or {}
        name = item.get('name', '')
        critical = (item.get('classification') in ('Critical', 'Mixed')) or any(t in name.lower() for t in CRITICAL_TERMS)
        rows.append({
            'checkpoint_no': item.get('checkpoint_no'),
            'section_no': item.get('section_no'),
            'section_name': item.get('section_name'),
            'name': name,
            'classification': item.get('classification'),
            'assessment_method': item.get('assessment_method'),
            'evidence_required': item.get('evidence_required'),
            'active_for': item.get('active_for'),
            'is_conditional': item.get('is_conditional'),
            'is_active': item.get('is_active'),
            'research_priority': 'P1' if critical else 'P2',
            'research_topics': ' | '.join(topics_for(item)),
            'required_source_types': 'OEM service/owner manual | applicable MoRTH/CMVR | applicable AIS/BIS/ARAI standard | other corroborating technical source',
            'technical_answer_status': provenance.get('technical_answer_status', 'needs_research'),
            'research_notes': '',
            'reviewed_by': '',
            'reviewed_at': '',
        })

    queue_path = OUT / 'technical_research_queue.csv'
    with queue_path.open('w', newline='', encoding='utf-8-sig') as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)

    progress = {
        'schema_version': '1.0.0',
        'checkpoint_count': len(rows),
        'completed': 0,
        'in_progress': 0,
        'needs_research': len(rows),
        'verified': 0,
        'priority_counts': {
            'P1': sum(r['research_priority'] == 'P1' for r in rows),
            'P2': sum(r['research_priority'] == 'P2' for r in rows),
        },
        'policy': 'Do not invent thresholds. Record source title, publisher, URL/document identifier, publication/version date, applicable vehicle scope, exact supported claim, and reviewer. Keep client-source facts separate from external research. A source does not verify a claim unless it directly supports it.',
    }
    progress_path = OUT / 'research_progress.json'
    progress_path.write_text(json.dumps(progress, ensure_ascii=False, indent=2), encoding='utf-8')

    print(f'Checkpoints queued: {len(rows)}')
    print(f"P1 priority: {progress['priority_counts']['P1']}")
    print(f"P2 priority: {progress['priority_counts']['P2']}")
    print(f'Research queue: {queue_path}')
    print(f'Progress tracker: {progress_path}')
    print('Knowledge base unchanged; no database or safety-rule changes made.')

if __name__ == '__main__':
    main()
