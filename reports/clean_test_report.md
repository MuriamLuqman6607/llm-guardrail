# AI Unit-Economics & Runaway-Spend Diagnostic Report

**Generated:** 2026-12-03 04:56 UTC  
**Source Database:** `clean_test.duckdb`

## 1. Executive Summary

- **Overall Spend & Waste:** Total tracked spend is **$0.051425**, with **$0.000000 (0.0%)** tied to failed runs, retries, or fallback overhead.
- **Unit Cost & Context Efficiency:** Completed **5 of 5** traces (**$0.010285** per completed trace) with an overall input-to-output context ratio of **6.46x**.
- **Primary Bottleneck:** Highest-waste workflow currently is **`ticket_router`** (`cust_acme`) with **$0.000000** in wasted spend out of **$0.051425** total spend.
- **Recommended First Move:** No active anomaly alerts triggered in this batch; maintain baseline tracking as traffic grows.

## 2. Unit-Economics Snapshot

| Metric | Value | Notes |
| :--- | :--- | :--- |
| **Completed Traces** | 5 / 5 | Completed runs vs. total ingested traces |
| **Total AI Spend** | $0.051425 | Total cost across persisted workflow traces |
| **Wasted / Retry / Failed Spend** | $0.000000 (0.0%) | Spend lost to retries, fallbacks, or failed runs |
| **Cost per Completed Trace** | $0.010285 | True unit cost per successful completion |
| **Context-to-Output Ratio** | 6.46x | Total input tokens divided by total output tokens |

## 3. Workflow Breakdown

| Workflow | Customer | Completed | Spend (USD) | Waste (USD) | Cost / Success | Avg Input Tok | Retries | Fallbacks |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `ticket_router` | `cust_acme` | 5/5 | $0.051425 | $0.000000 | $0.010285 | 2086 | 0 | 0 |

## 4. Detected Anomalies & Estimated Impact

- No anomaly alerts recorded yet.

## 5. Priority Remediation Actions

1. **Maintain baseline guardrails:** No spend or waste leaks were detected in this trace set; keep logging spans and reviewing unit cost as volume increases.

## 6. Methodology & Key Assumptions

- **Audit Scope:** Computed from persisted rows in `clean_test.duckdb` at report generation time.
- **Trace Completion:** A trace is marked `completed` only when none of its spans have status `failed` or `timeout`.
- **Retry Cost & Waste Estimate:** Span cost applies a `1.0 + 0.30 * retry_count` multiplier; failed/timeout traces count their span cost as wasted, and completed traces with retries estimate retry waste as `25%` of the retry-adjusted span cost.
- **Pricing Lookup & Fallback Rates:** Model pricing is matched by `model_id` and `event_timestamp` in `model_pricing_rates`; if no matching rate row exists, default fallback rates (`$1.00/1M` input, `$5.00/1M` output, `$0.10/1M` cached) are used.
- **Rule Thresholds:** Current anomaly flags use practical v1 thresholds (`avg_input_tokens >= 3000` for context bloat, `max_step_index > 6` in `>= 10%` of traces for agent loops, fallback rate `>= 15%`, average retries `>= 0.50`, and spend above plan gross-margin allowance) and should be tuned per client workload.
