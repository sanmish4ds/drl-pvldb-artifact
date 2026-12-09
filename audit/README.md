# Manual plan audit (to be filled in by Sanjay; nothing here is pre-labelled)
1. Open `plan_audit_sheet.csv` (100 items, random blind order). For each row read the question, the SQL, and the
   scan nodes (relation : access path : planner estimated rows : table rows). Full JSON plans: `plan_audit_plans.jsonl`.
2. Fill the four AUDITOR_ columns: is the plan expensive for an OLTP server (Y/N), should a production gate block it
   (Y/N), does a cheaper equivalent query exist (Y/N/?), notes. Hot-table threshold for context: 5,000 rows.
3. Do not open `plan_audit_key.csv` (the gate's verdicts) until you are done.
4. Then run `python3 scripts/score_plan_audit.py` (precision/recall of the gate against your labels, Wilson CIs).
Sample: 50 gate-flagged + 50 gate-passed queries (gold and claude-sonnet-5-5 B0/B2/B3), random.Random(2026).
