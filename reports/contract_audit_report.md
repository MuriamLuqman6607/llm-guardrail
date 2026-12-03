# AI Unit-Economics & Runaway-Spend Diagnostic Report

**Generated:** 2026-11-28 09:49 UTC  
**Source Database:** `llm_guardrail_dev.duckdb`

## 1. Executive Summary

| Metric | Value | Notes |
| :--- | :--- | :--- |
| **Completed Traces** | 7 / 11 | Completed runs vs. total ingested traces |
| **Total AI Spend** | $0.212245 | Total cost across persisted workflow traces |
| **Wasted / Retry / Failed Spend** | $0.057799 (27.2%) | Spend lost to retries, fallbacks, or failed runs |
| **Cost per Completed Trace** | $0.030321 | True unit cost per successful completion |
| **Context-to-Output Ratio** | 11.26x | Total input tokens divided by total output tokens |

## 2. Workflow Breakdown

| Workflow | Customer | Completed | Spend (USD) | Waste (USD) | Cost / Success | Avg Input Tok | Retries | Fallbacks |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `contract_reviewer` | `cust_north` | 4/6 | $0.129344 | $0.037688 | $0.032336 | 5486 | 6 | 3 |
| `support_rag_agent` | `cust_north` | 1/2 | $0.052260 | $0.016575 | $0.052260 | 5550 | 4 | 2 |
| `invoice_extractor` | `cust_acme` | 2/3 | $0.030641 | $0.003536 | $0.015321 | 2383 | 1 | 1 |

## 3. Detected Anomalies & Estimated Impact

- **[HIGH] `retry_storm`** (`contract_reviewer` / `cust_north`) — Est. impact: **$0.0377** | Workflow 'contract_reviewer' (cust_north) average retries per trace is 1.00.
- **[HIGH] `retry_storm`** (`support_rag_agent` / `cust_north`) — Est. impact: **$0.0166** | Workflow 'support_rag_agent' (cust_north) average retries per trace is 2.00.
- **[HIGH] `retry_storm`** (`invoice_extractor` / `cust_acme`) — Est. impact: **$0.0035** | Workflow 'invoice_extractor' (cust_acme) average retries per trace at 1.00.
- **[MEDIUM] `context_bloat`** (`contract_reviewer` / `cust_north`) — Est. impact: **$0.0377** | Workflow 'contract_reviewer' (cust_north) average input tokens reached 5486.
- **[MEDIUM] `fallback_surge`** (`contract_reviewer` / `cust_north`) — Est. impact: **$0.0377** | Workflow 'contract_reviewer' (cust_north) fallback rate is 50.0%.
- **[MEDIUM] `context_bloat`** (`support_rag_agent` / `cust_north`) — Est. impact: **$0.0166** | Workflow 'support_rag_agent' (cust_north) average input tokens reached 5550.
- **[MEDIUM] `fallback_surge`** (`support_rag_agent` / `cust_north`) — Est. impact: **$0.0166** | Workflow 'support_rag_agent' (cust_north) fallback rate is 100.0%.
- **[MEDIUM] `fallback_surge`** (`invoice_extractor` / `cust_acme`) — Est. impact: **$0.0035** | Workflow 'invoice_extractor' (cust_acme) fallback rate at 100.0%.
- **[MEDIUM] `fallback_surge`** (`invoice_extractor` / `cust_acme`) — Est. impact: **$0.0035** | Workflow 'invoice_extractor' (cust_acme) fallback rate is 33.3%.

## 4. Priority Remediation Actions

1. **Eliminate retry and failure waste:** Add strict schema/JSON validation before expensive fallbacks, cap max retries, and inspect failed span error codes.
2. **Trim prompt and context bloat:** Cap retrieved context size, prune stale turns, and enable prompt caching on repeated prefixes.
3. **Enforce customer margin guardrails:** Link every workflow to `customer_plans` and flag spend spikes early.
