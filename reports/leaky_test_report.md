# AI Unit-Economics & Runaway-Spend Diagnostic Report

**Generated:** 2026-12-03 05:22 UTC  
**Source Database:** `leaky_test.duckdb`

## 1. Executive Summary

- **Overall Spend & Waste:** Total tracked spend is **$0.174825**, with **$0.067771 (38.8%)** tied to failed runs, retries, or fallback overhead.
- **Unit Cost & Context Efficiency:** Completed **4 of 6** traces (**$0.043706** per completed trace) with an overall input-to-output context ratio of **16.02x**.
- **Primary Bottleneck:** Highest-waste workflow currently is **`contract_reviewer`** (`cust_north`) with **$0.067771** in wasted spend out of **$0.174825** total spend.
- **Recommended First Move:** Address high-severity retry/failure or loop issues and trim oversized input context before scaling traffic.

## 2. Unit-Economics Snapshot

| Metric | Value | Notes |
| :--- | :--- | :--- |
| **Completed Traces** | 4 / 6 | Completed runs vs. total ingested traces |
| **Total AI Spend** | $0.174825 | Total cost across persisted workflow traces |
| **Wasted / Retry / Failed Spend** | $0.067771 (38.8%) | Spend lost to retries, fallbacks, or failed runs |
| **Cost per Completed Trace** | $0.043706 | True unit cost per successful completion |
| **Context-to-Output Ratio** | 16.02x | Total input tokens divided by total output tokens |

## 3. Workflow Breakdown

| Workflow | Customer | Completed | Spend (USD) | Waste (USD) | Cost / Success | Avg Input Tok | Retries | Fallbacks |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `contract_reviewer` | `cust_north` | 4/6 | $0.174825 | $0.067771 | $0.043706 | 7170 | 11 | 4 |

## 4. Detected Anomalies & Estimated Impact

- **[HIGH] `retry_storm`** (`contract_reviewer` / `cust_north`) — Est. impact: **$0.0678** | Workflow 'contract_reviewer' (cust_north) average retries per trace is 1.83.
- **[MEDIUM] `context_bloat`** (`contract_reviewer` / `cust_north`) — Est. impact: **$0.0678** | Workflow 'contract_reviewer' (cust_north) average input tokens reached 7170.
- **[MEDIUM] `fallback_surge`** (`contract_reviewer` / `cust_north`) — Est. impact: **$0.0678** | Workflow 'contract_reviewer' (cust_north) fallback rate is 66.7%.

## 5. Priority Remediation Actions

1. **Eliminate retry and failure waste:** Validate inputs/schemas before calling models, cap retry attempts, and inspect failed span error codes so retries do not compound spend.
2. **Tighten fallback triggers:** Ensure secondary/fallback models only run on genuine failures or verified edge cases rather than routine traffic.
3. **Trim prompt and context bloat:** Cap retrieved context chunks, prune stale conversation turns, and reuse cached prompt prefixes where supported.

## 6. Methodology & Key Assumptions

- **Audit Scope:** Computed from persisted rows in `leaky_test.duckdb` at report generation time.
- **Trace Completion:** A trace is marked `completed` only when none of its spans have status `failed` or `timeout`.
- **Retry Cost & Waste Estimate:** Span cost applies a `1.0 + 0.30 * retry_count` multiplier; failed/timeout traces count their span cost as wasted, and completed traces with retries estimate retry waste as `25%` of the retry-adjusted span cost.
- **Pricing Lookup & Fallback Rates:** Model pricing is matched by `model_id` and `event_timestamp` in `model_pricing_rates`; if no matching rate row exists, default fallback rates (`$1.00/1M` input, `$5.00/1M` output, `$0.10/1M` cached) are used.
- **Rule Thresholds:** Current anomaly flags use practical v1 thresholds (`avg_input_tokens >= 3000` for context bloat, `max_step_index > 6` in `>= 10%` of traces for agent loops, fallback rate `>= 15%`, average retries `>= 0.50`, and spend above plan gross-margin allowance) and should be tuned per client workload.
