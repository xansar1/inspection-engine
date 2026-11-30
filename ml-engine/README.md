# Inspection Engine - Python ML

## Purpose
Build a Python-based machine learning system using inspection and repair data.

## Data Sources
- Existing Inspection Engine records
- Verified public datasets
- Verified workshop records
- Clearly labelled synthetic records

## Dataset Files
- inspection_records.csv
- repair_records.csv
- vehicle_records.csv

## Data Integrity
- Never mix synthetic and real records without source labels.
- Preserve original inspection results.
- ML predictions must not change safety decisions, inspection results, repairs or QC approvals.
- Existing rule-based analysis remains authoritative.
