# llm_guardrail

An end-to-end **AI Cost, Token Leak & Unit-Economics Guardrail** pipeline backed by **DuckDB**. It ingests LLM/agent span events, calculates cost per completed run and wasted retry/fallback/failure spend, detects runaway patterns (`retry_storm`, `fallback_surge`, `agent_loop`, `context_bloat`, `margin_breach`), generates Markdown diagnostic reports, and compares before-and-after runs.

## Quickstart

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

# Run full audit pipeline on default sample traces
python run_audit.py

# Run an isolated audit for a specific client JSON file
python run_audit.py --input data\contract_audit.json --output reports\contract_audit_report.md --db audits\client_b.duckdb
```

## Generate Test Batches & Compare Reports

```PowerShell
# Generate fresh test trace events
python generate_sample_traces.py --workflow contract_reviewer --customer cust_north --traces 6 --bloat 2.1 --retry-rate 0.7 --fallback-rate 0.5 --out data\contract_audit.json

# Compare two Markdown reports side-by-side
python compare_reports.py reports\ai_spend_diagnostic_report.md reports\contract_audit_report.md
```

## Core Architecture

DuckDB Storage (schema.sql, init_db.py): model_pricing_rates, customer_plans, llm_span_events, workflow_traces, and spend_anomalies.

Validation & Ingestion (ingest_json_events.py, run_audit.py): Schema/timestamp/non-negative token checks, idempotent span inserts, and trace rollups.

Guardrail Engine & Reporting (run_guardrail_check.py, generate_spend_report.py, export_spend_report_md.py, compare_reports.py): Anomaly detection, Markdown client reports, and before/after savings comparisons.
