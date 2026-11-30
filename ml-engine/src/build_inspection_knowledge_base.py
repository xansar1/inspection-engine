#!/usr/bin/env python3
"""Build a source-grounded Inspection Engine knowledge base.

Run from the inspection-engine repository root:
  python3 -m pip install python-docx
  python3 ml-engine/src/build_knowledge_base.py --document '/path/to/Master_Inspection_Checklist VINOD.docx'

Reads the existing exported Supabase checklist JSON and section JSON. It does not
modify Supabase, migrations, existing analysis scripts, or inspection decisions.
"""
from __future__ import annotations
import argparse, csv, json, re, sys
from pathlib import Path
from docx import Document

ROOT = Path(__file__).resolve().parents[2]  # ml-engine/src -> repository root
RAW = ROOT / 'ml-engine' / 'data' / 'raw'
OUT = ROOT / 'ml-engine' / 'data' / 'processed'

METHOD_GUIDANCE = {
    'Photo': 'Capture a clear still image showing the checkpoint and its relevant identifying detail.',
    'Video': 'Capture a continuous clip demonstrating the functional or dynamic check.',
    'Photo+Video': 'Capture both a still image and a continuous clip, as required by the source checklist.',
    'Not required': 'The source checklist does not require evidence for this checkpoint.',
}

# These are method explanations, not vehicle-specific pass/fail specifications.
ASSESSMENT_METHOD_GUIDANCE = {
    'Pass/Fail': 'Record pass or fail based on the defined inspection procedure. The source document does not supply a checkpoint-specific threshold here.',
    'Measured vs spec': 'Record the measured value and unit, then compare it with a verified specification applicable to this exact vehicle. Do not invent a threshold.',
    'Measured': 'Record the measured value and unit. The source does not define an acceptance threshold unless one is separately referenced.',
    '1–5 scale': 'Assign the source-defined 1–5 cosmetic condition score. The numeric meaning of each score must be confirmed from the applicable scoring rubric.',
    'Match vs RC': 'Compare the vehicle detail with the Registration Certificate (RC) and record match or mismatch.',
    'Match/Mismatch': 'Compare the observed vehicle/document detail with the relevant source record and record match or mismatch.',
    'Present/Absent': 'Record whether the required item is present or absent.',
    'Recorded': 'Record the observed value as data; this method alone does not define a pass/fail decision.',
    'Age vs threshold': 'Record the manufacturing date/age and compare it with an approved threshold. The source document does not state the numeric threshold.',
    'Tamper check': 'Inspect for signs of alteration or tampering and document the evidence. The source does not define a detailed checkpoint-specific test procedure.',
}

def norm(s: str) -> str:
    return re.sub(r'\s+', ' ', s or '').strip()

def load_json(path: Path):
    if not path.exists():
        raise FileNotFoundError(f'Missing required file: {path}')
    return json.loads(path.read_text(encoding='utf-8'))

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--document', required=True, help='Path to client Master Inspection Checklist DOCX')
    args = ap.parse_args()
    doc_path = Path(args.document).expanduser().resolve()
    if not doc_path.exists():
        raise FileNotFoundError(doc_path)

    db_checkpoints = load_json(RAW / 'inspection_checkpoints.json')
    db_sections = load_json(RAW / 'inspection_sections.json')
    if len(db_checkpoints) != 260:
        raise ValueError(f'Expected 260 DB checkpoints, found {len(db_checkpoints)}')

    source_doc = Document(doc_path)
    source_rows = {}
    table_section = {}
    for table_index, table in enumerate(source_doc.tables, start=1):
        for row in table.rows[1:]:
            cells = [norm(c.text) for c in row.cells]
            if len(cells) < 5 or not cells[0].isdigit():
                continue
            no = int(cells[0])
            if no in source_rows:
                raise ValueError(f'Duplicate checkpoint {no} in source document')
            source_rows[no] = {
                'checkpoint_no': no,
                'name': cells[1],
                'classification': cells[2],
                'assessment_method': cells[3],
                'evidence_required': cells[4],
                'source_document': doc_path.name,
                'source_table_index': table_index,
            }

    if set(source_rows) != set(range(1, 261)):
        missing = sorted(set(range(1, 261)) - set(source_rows))
        extra = sorted(set(source_rows) - set(range(1, 261)))
        raise ValueError(f'Source DOCX checkpoint numbering mismatch. Missing={missing}; extra={extra}')

    section_map = {s['section_no']: s['name'] for s in db_sections}
    db_map = {c['checkpoint_no']: c for c in db_checkpoints}
    output, discrepancies = [], []

    for no in range(1, 261):
        src, db = source_rows[no], db_map[no]
        for field in ('name', 'classification', 'assessment_method', 'evidence_required'):
            if norm(src[field]) != norm(str(db.get(field, ''))):
                discrepancies.append({
                    'checkpoint_no': no, 'field': field,
                    'client_document_value': src[field],
                    'database_value': db.get(field),
                })
        method = src['assessment_method']
        method_guidance = ASSESSMENT_METHOD_GUIDANCE.get(method)
        if method_guidance is None:
            # Preserve unusual method labels without pretending their semantics are known.
            method_guidance = 'Method-specific instructions need confirmation; preserve the source method label and do not infer acceptance criteria.'
        output.append({
            **db,
            'section_name': section_map.get(db.get('section_no')),
            'client_source': src,
            'knowledge': {
                'purpose': None,
                'inspection_steps': [],
                'normal_condition': None,
                'defect_conditions': [],
                'pass_criteria': None,
                'fail_criteria': None,
                'technical_thresholds': [],
                'recommendation': None,
                'assessment_method_explanation': method_guidance,
                'evidence_instructions': METHOD_GUIDANCE.get(src['evidence_required'], 'Follow the source evidence requirement; detailed capture instructions need confirmation.'),
            },
            'provenance': {
                'checkpoint_definition_source': doc_path.name,
                'checkpoint_definition_status': 'source_defined',
                'technical_answer_source': None,
                'technical_answer_status': 'needs_research',
                'verification_note': 'The client checklist defines checkpoint metadata and assessment/evidence methods, but does not provide a complete technical answer or vehicle-specific acceptance threshold for every checkpoint.',
            },
        })

    OUT.mkdir(parents=True, exist_ok=True)
    kb_path = OUT / 'inspection_knowledge_base.json'
    kb_path.write_text(json.dumps({
        'schema_version': '1.0.0',
        'source_document': doc_path.name,
        'checkpoint_count': len(output),
        'database_section_count': len(db_sections),
        'knowledge_policy': 'Source facts are kept separate from technical guidance. Missing specifications remain unfilled until verified against an authoritative vehicle-specific reference.',
        'checkpoints': output,
    }, ensure_ascii=False, indent=2), encoding='utf-8')

    discrepancy_path = OUT / 'source_database_discrepancies.csv'
    with discrepancy_path.open('w', newline='', encoding='utf-8-sig') as f:
        fields = ['checkpoint_no', 'field', 'client_document_value', 'database_value']
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader(); w.writerows(discrepancies)

    print(f'Knowledge base: {kb_path}')
    print(f'Checkpoints extracted: {len(output)}')
    print(f'Source/database field discrepancies: {len(discrepancies)}')
    print(f'Discrepancy report: {discrepancy_path}')
    print('Technical answers: intentionally marked needs_research where not supplied by the source.')

if __name__ == '__main__':
    try: main()
    except Exception as exc:
        print(f'ERROR: {exc}', file=sys.stderr)
        sys.exit(1)
