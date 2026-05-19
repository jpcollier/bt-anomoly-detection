# Bridge & Tunnel Anomaly Detection (First Pass)

This repository contains a lightweight first-pass pipeline to detect unusual hourly crossings in the NY MTA Bridges & Tunnels hourly crossings dataset.

## What this does

- Pulls rows from the NYC open data endpoint.
- Cleans and normalizes required columns.
- Builds a simple baseline: average value for the same hour-of-week over the prior 4 weeks.
- Flags anomalies when both:
  - absolute percent deviation > 40%
  - absolute count difference > 50 crossings
- Adds simple labels:
  - `possible_equipment_or_data_issue` for zero streaks
  - `possible_real_traffic_change` when multiple facilities move together
  - `review_needed` otherwise
- Writes:
  - cleaned dataset CSV
  - anomalies CSV

## Quick start

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python scripts/run_first_pass.py
```

## Outputs

- `outputs/crossings_clean.csv`
- `outputs/anomalies_latest.csv`

## Notes

- This is intentionally simple and is meant for iterative improvement.
- If the source schema changes, update `COLUMN_ALIASES` in `scripts/run_first_pass.py`.
