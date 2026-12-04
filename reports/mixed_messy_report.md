# AI Unit-Economics & Runaway-Spend Diagnostic Report

**Generated:** 2026-12-03 07:02 UTC  
**Source Database:** `mixed_messy.duckdb`

## 1. Executive Summary

- **Overall Spend & Waste:** Total tracked spend is **$0.057606**, with **$0.027990 (48.6%)** tied to failed runs, retries, or fallback overhead.
- **Unit Cost & Context Efficiency:** Completed **3 of 4** traces (**$0.019202** per completed trace) with an overall input-to-output context ratio of **17.70x**.
- **Primary Bottleneck:** Highest-waste workflow currently is **`ticket_router`** (`cust_acme`) with **$0.027990** in wasted spend out of **$0.057606** total spend.
- **Recommended First Move:** Address high-severity retry/failure or loop issues and trim oversized input context before scaling traffic.

## 2. Unit-Economics Snapshot

| Metric | Value | Notes |
| :--- | :--- | :--- |
| **Completed Traces** | 3 / 4 | Completed runs vs. total ingested traces |
| **Total AI Spend** | $0.057606 | Total cost across persisted workflow traces |
| **Wasted / Retry / Failed Spend** | $0.027990 (48.6%) | Spend lost to retries, fallbacks, or failed runs |
| **Cost per Completed Trace** | $0.019202 | True unit cost per successful completion |
| **Context-to-Output Ratio** | 17.70x | Total input tokens divided by total output tokens |

## 3. Workflow Breakdown

| Workflow | Customer | Completed | Spend (USD) | Waste (USD) | Cost / Success | Avg Input Tok | Retries | Fallbacks |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `ticket_router` | `cust_acme` | 3/4 | $0.057606 | $0.027990 | $0.019202 | 3142 | 3 | 2 |

### Top Problematic Traces

| Trace ID | Workflow | Status | Spend (USD) | Waste (USD) | Input Tok | Retries | Fallback | Max Step |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `tr_fail_04` | `ticket_router` | `failed` | $0.015990 | $0.015990 | 4100 | 1 | Yes | 1 |
| `tr_leaky_03` | `ticket_router` | `completed` | $0.038400 | $0.012000 | 6400 | 2 | Yes | 1 |

## 4. Detected Anomalies & Estimated Impact

- **[HIGH] `retry_storm`** (`ticket_router` / `cust_acme`) — Est. impact: **$0.0280** | Workflow 'ticket_router' (cust_acme) average retries per trace is 0.75.
- **[MEDIUM] `context_bloat`** (`ticket_router` / `cust_acme`) — Est. impact: **$0.0280** | Workflow 'ticket_router' (cust_acme) average input tokens reached 3142.
- **[MEDIUM] `fallback_surge`** (`ticket_router` / `cust_acme`) — Est. impact: **$0.0280** | Workflow 'ticket_router' (cust_acme) fallback rate is 50.0%.

## 5. Priority Remediation Actions

1. **Eliminate retry and failure waste:** Validate inputs/schemas before calling models, cap retry attempts, and inspect failed span error codes so retries do not compound spend.
2. **Tighten fallback triggers:** Ensure secondary/fallback models only run on genuine failures or verified edge cases rather than routine traffic.
3. **Trim prompt and context bloat:** Cap retrieved context chunks, prune stale conversation turns, and reuse cached prompt prefixes where supported.

## 6. Methodology & Key Assumptions

- **Audit Scope:** Computed from persisted rows in `mixed_messy.duckdb` at report generation time.
- **Trace Completion:** A trace is marked `completed` only when none of its spans have status `failed` or `timeout`.
- **Retry Cost & Waste Estimate:** Span cost applies a `1.0 + 0.30 * retry_count` multiplier; failed/timeout traces count their span cost as wasted, and completed traces with retries estimate retry waste as `25%` of the retry-adjusted span cost.
- **Pricing Lookup & Fallback Rates:** Model pricing is matched by `model_id` and `event_timestamp` in `model_pricing_rates`; if no matching rate row exists, default fallback rates (`$1.00/1M` input, `$5.00/1M` output, `$0.10/1M` cached) are used.
- **Rule Thresholds:** Current anomaly flags use practical v1 thresholds (`avg_input_tokens >= 3000` for context bloat, `max_step_index > 6` in `>= 10%` of traces for agent loops, fallback rate `>= 15%`, average retries `>= 0.50`, and spend above plan gross-margin allowance) and should be tuned per client workload.
