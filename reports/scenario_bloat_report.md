# AI Unit-Economics & Runaway-Spend Diagnostic Report

**Generated:** 2026-12-03 06:30 UTC  
**Source Database:** `scenario_bloat.duckdb`

## 1. Executive Summary

- **Overall Spend & Waste:** Total tracked spend is **$0.130455**, with **$0.000000 (0.0%)** tied to failed runs, retries, or fallback overhead.
- **Unit Cost & Context Efficiency:** Completed **6 of 6** traces (**$0.021743** per completed trace) with an overall input-to-output context ratio of **16.54x**.
- **Primary Bottleneck:** Highest-waste workflow currently is **`rag_support_bot`** (`cust_north`) with **$0.000000** in wasted spend out of **$0.130455** total spend.
- **Recommended First Move:** Address high-severity retry/failure or loop issues and trim oversized input context before scaling traffic.

## 2. Unit-Economics Snapshot

| Metric | Value | Notes |
| :--- | :--- | :--- |
| **Completed Traces** | 6 / 6 | Completed runs vs. total ingested traces |
| **Total AI Spend** | $0.130455 | Total cost across persisted workflow traces |
| **Wasted / Retry / Failed Spend** | $0.000000 (0.0%) | Spend lost to retries, fallbacks, or failed runs |
| **Cost per Completed Trace** | $0.021743 | True unit cost per successful completion |
| **Context-to-Output Ratio** | 16.54x | Total input tokens divided by total output tokens |

## 3. Workflow Breakdown

| Workflow | Customer | Completed | Spend (USD) | Waste (USD) | Cost / Success | Avg Input Tok | Retries | Fallbacks |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `rag_support_bot` | `cust_north` | 6/6 | $0.130455 | $0.000000 | $0.021743 | 5565 | 0 | 0 |

## 4. Detected Anomalies & Estimated Impact

- **[MEDIUM] `context_bloat`** (`rag_support_bot` / `cust_north`) — Est. impact: **$0.0000** | Workflow 'rag_support_bot' (cust_north) average input tokens reached 5565.

## 5. Priority Remediation Actions

1. **Trim prompt and context bloat:** Cap retrieved context chunks, prune stale conversation turns, and reuse cached prompt prefixes where supported.

## 6. Methodology & Key Assumptions

- **Audit Scope:** Computed from persisted rows in `scenario_bloat.duckdb` at report generation time.
- **Trace Completion:** A trace is marked `completed` only when none of its spans have status `failed` or `timeout`.
- **Retry Cost & Waste Estimate:** Span cost applies a `1.0 + 0.30 * retry_count` multiplier; failed/timeout traces count their span cost as wasted, and completed traces with retries estimate retry waste as `25%` of the retry-adjusted span cost.
- **Pricing Lookup & Fallback Rates:** Model pricing is matched by `model_id` and `event_timestamp` in `model_pricing_rates`; if no matching rate row exists, default fallback rates (`$1.00/1M` input, `$5.00/1M` output, `$0.10/1M` cached) are used.
- **Rule Thresholds:** Current anomaly flags use practical v1 thresholds (`avg_input_tokens >= 3000` for context bloat, `max_step_index > 6` in `>= 10%` of traces for agent loops, fallback rate `>= 15%`, average retries `>= 0.50`, and spend above plan gross-margin allowance) and should be tuned per client workload.
