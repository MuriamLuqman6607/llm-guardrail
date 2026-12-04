# LLM Guardrail — AI Unit-Economics & Runaway-Spend Diagnostic Pipeline

**Author:** Muriam Luqman  
**Role:** AI Data & Backend Engineer (FinOps & Observability)  
**Project Type:** AI Unit-Economics & Runaway-Spend Diagnostic CLI  
**Status:** Completed ✅  
**Tech Stack:** Python, DuckDB, SQL, JSON Telemetry, CLI Tooling  
**Deployment:** Local-First CLI / Embedded DuckDB Analytics (Zero Infrastructure Overhead)

---
## Executive Summary

A lightweight, local-first CLI diagnostic pipeline that audits LLM span telemetry, isolates hidden token and retry leaks, calculates true cost per completed workflow, and generates actionable Markdown reports with before/after spend comparisons.

[GitHub Repository](https://github.com/MuriamLuqman6607/llm-guardrail)
![Architecture Diagram](docs/LLM_Guardrail.jpg)


---

## Why This Exists

Production LLM applications rarely fail all at once. More often, unit margins erode quietly through:
- **Silent context bloat:** Conversation history or RAG chunks grow 3x while completion rates stay at 100%.
- **Retry loops:** Intermittent JSON/schema validation failures trigger repeated retries on specific steps.
- **Fallback surges:** Rate limits or timeouts silently route routine traffic from a fast model (e.g., Haiku) to an expensive model (e.g., Sonnet).
- **Runaway agent loops:** Multi-step tool-calling traces exceed normal step bounds without hitting hard errors.
- **Customer margin breaches:** Per-customer inference spend exceeds the gross-margin budget defined by their subscription tier.

`llm_guardrail` ingests raw span logs into DuckDB, applies deterministic cost and anomaly rules, pinpoints the exact `trace_id`s driving waste, and outputs clean Markdown reports ready for engineering reviews or client audits.

---

## Key Features

- **Defensive Ingestion & Validation:** Validates required span fields and safely handles missing or `null` optional telemetry (`cached_tokens`, `retry_count`, `fallback_triggered`, `step_index`, `latency_ms`).
- **Time-Matched Model Pricing:** Computes span-level cost from `model_pricing_rates` (with cached token discounts and retry multipliers) and falls back gracefully when unknown model IDs appear.
- **Isolated Multi-Database Audits (`--db`):** Run separate DuckDB databases per client, environment, or experiment without cross-contaminating baseline metrics.
- **Trace-Level Root-Cause Debugging:** Surfaces a **Top Problematic Traces** table alongside workflow-level rollups so engineers can jump straight to failing, retried, or bloated `trace_id`s.
- **Before / After Remediation Diff (`compare_reports.py`):** Compares two Markdown diagnostic reports side-by-side to quantify spend reduction, waste elimination, and unit-cost improvement.

---

## Project Structure

```text
llm_guardrail/
├── docs/
│   └── architecture.png          # End-to-end pipeline diagram
├── data/                         # Sample & scenario JSON trace batches
├── reports/                      # Generated Markdown diagnostic reports
├── audits/                       # Local isolated DuckDB audit files (gitignored)
├── schema.sql                    # DuckDB tables (pricing, plans, spans, traces, anomalies)
├── run_audit.py                  # Main CLI: schema init, ingestion, checks, Markdown report
├── compare_reports.py            # Before/after report comparison CLI
├── generate_sample_traces.py     # Synthetic workload generator (clean & single-leak scenarios)
├── init_db.py                    # Standalone DB initializer
├── inspect_db.py                 # Quick table inspection helper
├── reset_test_data.py            # Reset helper for local dev database
└── requirements.txt              # Python dependencies (duckdb)
```

---

## Quickstart

### 1. Setup Environment
```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### 2. Run an Audit on a Trace File
```powershell
python run_audit.py --db audits\clean_test.duckdb --input data\clean_batch.json --output reports\clean_test_report.md
```

### 3. Simulate Single-Leak Production Scenarios
Test isolated failure modes using `generate_sample_traces.py`:

```powershell
# Scenario A: Silent context bloat (100% completion, 0 retries, oversized input context)
python generate_sample_traces.py --workflow rag_support_bot --customer cust_north --traces 6 --bloat 3.0 --retry-rate 0.0 --fallback-rate 0.0 --fail-rate 0.0 --out data\scenario_context_bloat.json
python run_audit.py --db audits\scenario_bloat.duckdb --input data\scenario_context_bloat.json --output reports\scenario_bloat_report.md

# Scenario B: Flaky JSON parser / retry loop (short prompts, frequent retries)
python generate_sample_traces.py --workflow json_extractor --customer cust_acme --traces 6 --bloat 0.8 --retry-rate 0.65 --fallback-rate 0.0 --fail-rate 0.0 --out data\scenario_retry_loop.json
python run_audit.py --db audits\scenario_retry.duckdb --input data\scenario_retry_loop.json --output reports\scenario_retry_report.md
```

### 4. Compare Before vs. After Reports
```powershell
python compare_reports.py reports\leaky_test_report.md reports\clean_test_report.md
```

---

## Sample Before / After Comparison Output

Comparing a high-waste workflow batch against an optimized baseline using `compare_reports.py`:

```text
============================================================
BEFORE vs. AFTER AI SPEND COMPARISON
============================================================
Before: reports\leaky_test_report.md
After:  reports\clean_test_report.md

Completed Traces:   4/6  ->  5/5
Total AI Spend:     $0.174825  ->  $0.051425  | Delta: -$0.123400 (-70.6%)
Wasted Spend:       $0.067771  ->  $0.000000  | Delta: -$0.067771 (-100.0%)
Cost / Success:     $0.043706  ->  $0.010285  | Delta: -$0.033421 (-76.5%)
Context Ratio:      16.02x  ->  6.46x  | Delta: -9.56x (-59.7%)
```

---

## Diagnostic Rules & Technical Assumptions (v1)

| Anomaly Trigger | Default v1 Threshold | Operational Meaning |
| :--- | :--- | :--- |
| `context_bloat` | `avg_input_tokens >= 3000` | Prompt/RAG context is growing disproportionately relative to completion size |
| `retry_storm` | `avg_retries >= 0.50` per trace | Frequent validation, rate-limit, or transient errors compounding inference cost |
| `fallback_surge` | `fallback_rate >= 15%` | Secondary/fallback model triggering routinely instead of handling rare edge cases |
| `agent_loop` | `max_step_index > 6` in `>= 10%` of traces | Multi-step agent workflows looping excessively without reaching an exit state |
| `margin_breach` | `spend > plan_price * (1 - target_margin)` | Customer AI spend exceeds the gross-margin budget cap in `customer_plans` |

**Key Modeling Assumptions:**
- **Trace Completion:** A trace counts as `completed` only when none of its child spans record `failed` or `timeout`.
- **Retry Waste Estimation:** Span cost applies a `1.0 + 0.30 * retry_count` multiplier; failed/timeout traces count 100% of their span cost as waste, while completed traces with retries estimate retry overhead as `25%` of the retry-adjusted span cost.
- **Threshold Tuning:** Default thresholds serve as general v1 baselines and are designed to be calibrated per client workload.