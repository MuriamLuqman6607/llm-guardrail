# AI Unit-Economics & Runaway-Spend Diagnostic Report

**Generated:** 2026-12-03 06:33 UTC  
**Source Database:** `scenario_fallback.duckdb`

## 1. Executive Summary

- **Overall Spend & Waste:** Total tracked spend is **$0.069985**, with **$0.000000 (0.0%)** tied to failed runs, retries, or fallback overhead.
- **Unit Cost & Context Efficiency:** Completed **8 of 8** traces (**$0.008748** per completed trace) with an overall input-to-output context ratio of **4.60x**.
- **Primary Bottleneck:** Highest-waste workflow currently is **`fast_classifier`** (`cust_acme`) with **$0.000000** in wasted spend out of **$0.069985** total spend.
- **Recommended First Move:** Address high-severity retry/failure or loop issues and trim oversized input context before scaling traffic.

## 2. Unit-Economics Snapshot

| Metric | Value | Notes |
| :--- | :--- | :--- |
| **Completed Traces** | 8 / 8 | Completed runs vs. total ingested traces |
| **Total AI Spend** | $0.069985 | Total cost across persisted workflow traces |
| **Wasted / Retry / Failed Spend** | $0.000000 (0.0%) | Spend lost to retries, fallbacks, or failed runs |
| **Cost per Completed Trace** | $0.008748 | True unit cost per successful completion |
| **Context-to-Output Ratio** | 4.60x | Total input tokens divided by total output tokens |

## 3. Workflow Breakdown

| Workflow | Customer | Completed | Spend (USD) | Waste (USD) | Cost / Success | Avg Input Tok | Retries | Fallbacks |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `fast_classifier` | `cust_acme` | 8/8 | $0.069985 | $0.000000 | $0.008748 | 1702 | 0 | 2 |

## 4. Detected Anomalies & Estimated Impact

- **[MEDIUM] `fallback_surge`** (`fast_classifier` / `cust_acme`) — Est. impact: **$0.0000** | Workflow 'fast_classifier' (cust_acme) fallback rate is 25.0%.

## 5. Priority Remediation Actions

1. **Tighten fallback triggers:** Ensure secondary/fallback models only run on genuine failures or verified edge cases rather than routine traffic.

## 6. Methodology & Key Assumptions

- **Audit Scope:** Computed from persisted rows in `scenario_fallback.duckdb` at report generation time.
- **Trace Completion:** A trace is marked `completed` only when none of its spans have status `failed` or `timeout`.
- **Retry Cost & Waste Estimate:** Span cost applies a `1.0 + 0.30 * retry_count` multiplier; failed/timeout traces count their span cost as wasted, and completed traces with retries estimate retry waste as `25%` of the retry-adjusted span cost.
- **Pricing Lookup & Fallback Rates:** Model pricing is matched by `model_id` and `event_timestamp` in `model_pricing_rates`; if no matching rate row exists, default fallback rates (`$1.00/1M` input, `$5.00/1M` output, `$0.10/1M` cached) are used.
- **Rule Thresholds:** Current anomaly flags use practical v1 thresholds (`avg_input_tokens >= 3000` for context bloat, `max_step_index > 6` in `>= 10%` of traces for agent loops, fallback rate `>= 15%`, average retries `>= 0.50`, and spend above plan gross-margin allowance) and should be tuned per client workload.
