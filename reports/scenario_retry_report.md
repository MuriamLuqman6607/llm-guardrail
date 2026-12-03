# AI Unit-Economics & Runaway-Spend Diagnostic Report

**Generated:** 2026-12-03 06:32 UTC  
**Source Database:** `scenario_retry.duckdb`

## 1. Executive Summary

- **Overall Spend & Waste:** Total tracked spend is **$0.068914**, with **$0.015247 (22.1%)** tied to failed runs, retries, or fallback overhead.
- **Unit Cost & Context Efficiency:** Completed **6 of 6** traces (**$0.011486** per completed trace) with an overall input-to-output context ratio of **5.23x**.
- **Primary Bottleneck:** Highest-waste workflow currently is **`json_extractor`** (`cust_acme`) with **$0.015247** in wasted spend out of **$0.068914** total spend.
- **Recommended First Move:** Address high-severity retry/failure or loop issues and trim oversized input context before scaling traffic.

## 2. Unit-Economics Snapshot

| Metric | Value | Notes |
| :--- | :--- | :--- |
| **Completed Traces** | 6 / 6 | Completed runs vs. total ingested traces |
| **Total AI Spend** | $0.068914 | Total cost across persisted workflow traces |
| **Wasted / Retry / Failed Spend** | $0.015247 (22.1%) | Spend lost to retries, fallbacks, or failed runs |
| **Cost per Completed Trace** | $0.011486 | True unit cost per successful completion |
| **Context-to-Output Ratio** | 5.23x | Total input tokens divided by total output tokens |

## 3. Workflow Breakdown

| Workflow | Customer | Completed | Spend (USD) | Waste (USD) | Cost / Success | Avg Input Tok | Retries | Fallbacks |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `json_extractor` | `cust_acme` | 6/6 | $0.068914 | $0.015247 | $0.011486 | 1549 | 7 | 0 |

## 4. Detected Anomalies & Estimated Impact

- **[HIGH] `retry_storm`** (`json_extractor` / `cust_acme`) — Est. impact: **$0.0152** | Workflow 'json_extractor' (cust_acme) average retries per trace is 1.17.

## 5. Priority Remediation Actions

1. **Eliminate retry and failure waste:** Validate inputs/schemas before calling models, cap retry attempts, and inspect failed span error codes so retries do not compound spend.

## 6. Methodology & Key Assumptions

- **Audit Scope:** Computed from persisted rows in `scenario_retry.duckdb` at report generation time.
- **Trace Completion:** A trace is marked `completed` only when none of its spans have status `failed` or `timeout`.
- **Retry Cost & Waste Estimate:** Span cost applies a `1.0 + 0.30 * retry_count` multiplier; failed/timeout traces count their span cost as wasted, and completed traces with retries estimate retry waste as `25%` of the retry-adjusted span cost.
- **Pricing Lookup & Fallback Rates:** Model pricing is matched by `model_id` and `event_timestamp` in `model_pricing_rates`; if no matching rate row exists, default fallback rates (`$1.00/1M` input, `$5.00/1M` output, `$0.10/1M` cached) are used.
- **Rule Thresholds:** Current anomaly flags use practical v1 thresholds (`avg_input_tokens >= 3000` for context bloat, `max_step_index > 6` in `>= 10%` of traces for agent loops, fallback rate `>= 15%`, average retries `>= 0.50`, and spend above plan gross-margin allowance) and should be tuned per client workload.
