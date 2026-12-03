# AI Unit-Economics & Runaway-Spend Diagnostic Report

**Generated:** 2026-12-01 12:35 UTC  
**Source Database:** `llm_guardrail_dev.duckdb`

## 1. Executive Summary

- **Overall Spend & Waste:** Total tracked spend is **$0.212245**, with **$0.057799 (27.2%)** tied to failed runs, retries, or fallback overhead.
- **Unit Cost & Context Efficiency:** Completed **7 of 11** traces (**$0.030321** per completed trace) with an overall input-to-output context ratio of **11.26x**.
- **Primary Bottleneck:** Highest-waste workflow currently is **`contract_reviewer`** (`cust_north`) with **$0.037688** in wasted spend out of **$0.129344** total spend.
- **Recommended First Move:** Fix retry/failure triggers and trim oversized input context before scaling traffic.

## 2. Unit-Economics Snapshot

| Metric | Value | Notes |
| :--- | :--- | :--- |
| **Completed Traces** | 7 / 11 | Completed runs vs. total ingested traces |
| **Total AI Spend** | $0.212245 | Total cost across persisted workflow traces |
| **Wasted / Retry / Failed Spend** | $0.057799 (27.2%) | Spend lost to retries, fallbacks, or failed runs |
| **Cost per Completed Trace** | $0.030321 | True unit cost per successful completion |
| **Context-to-Output Ratio** | 11.26x | Total input tokens divided by total output tokens |

## 3. Workflow Breakdown

| Workflow | Customer | Completed | Spend (USD) | Waste (USD) | Cost / Success | Avg Input Tok | Retries | Fallbacks |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `contract_reviewer` | `cust_north` | 4/6 | $0.129344 | $0.037688 | $0.032336 | 5486 | 6 | 3 |
| `support_rag_agent` | `cust_north` | 1/2 | $0.052260 | $0.016575 | $0.052260 | 5550 | 4 | 2 |
| `invoice_extractor` | `cust_acme` | 2/3 | $0.030641 | $0.003536 | $0.015321 | 2383 | 1 | 1 |

## 4. Detected Anomalies & Estimated Impact

- **[HIGH] `retry_storm`** (`contract_reviewer` / `cust_north`) — Est. impact: **$0.0377** | Workflow 'contract_reviewer' (cust_north) average retries per trace is 1.00.
- **[HIGH] `retry_storm`** (`support_rag_agent` / `cust_north`) — Est. impact: **$0.0166** | Workflow 'support_rag_agent' (cust_north) average retries per trace is 2.00.
- **[HIGH] `retry_storm`** (`invoice_extractor` / `cust_acme`) — Est. impact: **$0.0035** | Workflow 'invoice_extractor' (cust_acme) average retries per trace at 1.00.
- **[MEDIUM] `context_bloat`** (`contract_reviewer` / `cust_north`) — Est. impact: **$0.0377** | Workflow 'contract_reviewer' (cust_north) average input tokens reached 5486.
- **[MEDIUM] `fallback_surge`** (`contract_reviewer` / `cust_north`) — Est. impact: **$0.0377** | Workflow 'contract_reviewer' (cust_north) fallback rate is 50.0%.
- **[MEDIUM] `context_bloat`** (`support_rag_agent` / `cust_north`) — Est. impact: **$0.0166** | Workflow 'support_rag_agent' (cust_north) average input tokens reached 5550.
- **[MEDIUM] `fallback_surge`** (`support_rag_agent` / `cust_north`) — Est. impact: **$0.0166** | Workflow 'support_rag_agent' (cust_north) fallback rate is 100.0%.
- **[MEDIUM] `fallback_surge`** (`invoice_extractor` / `cust_acme`) — Est. impact: **$0.0035** | Workflow 'invoice_extractor' (cust_acme) fallback rate at 100.0%.
- **[MEDIUM] `fallback_surge`** (`invoice_extractor` / `cust_acme`) — Est. impact: **$0.0035** | Workflow 'invoice_extractor' (cust_acme) fallback rate is 33.3%.

## 5. Priority Remediation Actions

1. **Eliminate retry and failure waste:** Validate inputs/schemas before calling models or expensive fallbacks, cap retries, and inspect failed span error codes.
2. **Trim prompt and context bloat:** Cap retrieved context size, prune stale conversation turns, and reuse cached prompt prefixes where supported.
3. **Enforce customer margin guardrails:** Map every workflow to a `customer_plans` tier and monitor spend against gross-margin budget caps.

## 6. Methodology & Key Assumptions

- **Trace Completion:** A trace is marked `completed` only when none of its spans have status `failed` or `timeout`.
- **Retry Cost & Waste Estimate:** Span cost applies a `1.0 + 0.30 * retry_count` multiplier; failed/timeout traces count their span cost as wasted, and completed traces with retries estimate retry waste as `25%` of the retry-adjusted span cost.
- **Pricing Lookup & Fallback Rates:** Model pricing is matched by `model_id` and `event_timestamp` in `model_pricing_rates`; if no matching rate row exists, default fallback rates (`$1.00/1M` input, `$5.00/1M` output, `$0.10/1M` cached) are used.
- **Rule Thresholds:** Current anomaly flags use practical v1 thresholds (`avg_input_tokens >= 3000` for context bloat, `max_step_index > 6` in `>= 10%` of traces for agent loops, fallback rate `>= 15%`, average retries `>= 0.50`, and spend above plan gross-margin allowance) and should be tuned per client workload.
