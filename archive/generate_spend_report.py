import duckdb

con = duckdb.connect("llm_guardrail_dev.duckdb")

print("============================================================")
print("AI UNIT-ECONOMICS & RUNAWAY-SPEND DIAGNOSTIC REPORT")
print("============================================================\n")

totals = con.execute("""
    SELECT
        COUNT(*) AS total_traces,
        COUNT(*) FILTER (WHERE trace_status = 'completed') AS completed_traces,
        COALESCE(SUM(total_cost_usd), 0.0) AS total_spend,
        COALESCE(SUM(wasted_retry_usd), 0.0) AS total_waste,
        COALESCE(SUM(total_input_tokens), 0) AS total_in_tokens,
        COALESCE(SUM(total_output_tokens), 0) AS total_out_tokens
    FROM workflow_traces
""").fetchone()

tot_tr, comp_tr, spend, waste, in_tok, out_tok = totals
cps = spend / max(comp_tr, 1)
ctx_ratio = in_tok / max(out_tok, 1)
waste_pct = (waste / spend * 100.0) if spend > 0 else 0.0

print("1. OVERALL SYSTEM SNAPSHOT")
print(f"   - Traces (completed/total): {comp_tr}/{tot_tr}")
print(f"   - Total AI spend:           ${spend:.6f}")
print(f"   - Wasted/failed/retry spend:${waste:.6f} ({waste_pct:.1f}% of spend)")
print(f"   - Cost per completed trace: ${cps:.6f}")
print(f"   - Input-to-output ratio:    {ctx_ratio:.2f}x\n")

print("2. SPEND & WASTE BY WORKFLOW")
wf_rows = con.execute("""
    SELECT
        workflow_name,
        customer_id,
        COUNT(*) AS traces,
        COUNT(*) FILTER (WHERE trace_status = 'completed') AS completed,
        SUM(total_cost_usd) AS spend,
        SUM(wasted_retry_usd) AS waste,
        AVG(total_input_tokens) AS avg_in,
        SUM(total_retries) AS retries,
        COUNT(*) FILTER (WHERE any_fallback) AS fallbacks
    FROM workflow_traces
    GROUP BY workflow_name, customer_id
    ORDER BY waste DESC, spend DESC
""").fetchall()

for wf, cust, tr, comp, w_spend, w_waste, avg_in, ret, fb in wf_rows:
    w_cps = w_spend / max(comp, 1)
    print(
        f"   - [{wf}] ({cust}) | completed={comp}/{tr} | spend=${w_spend:.6f} | "
        f"waste=${w_waste:.6f} | cost/success=${w_cps:.6f} | avg_in={avg_in:.0f} | "
        f"retries={ret} | fallbacks={fb}"
    )

print("\n3. ACTIVE ANOMALIES & ESTIMATED DOLLAR IMPACT")
anom_rows = con.execute("""
    SELECT
        severity,
        workflow_name,
        customer_id,
        anomaly_type,
        estimated_waste_usd,
        summary_message
    FROM spend_anomalies
    ORDER BY
        CASE severity
            WHEN 'critical' THEN 1
            WHEN 'high' THEN 2
            WHEN 'medium' THEN 3
            ELSE 4
        END,
        estimated_waste_usd DESC
""").fetchall()

if not anom_rows:
    print("   - No anomalies logged yet.")
else:
    for sev, wf, cust, a_type, est_waste, msg in anom_rows:
        print(f"   - [{sev.upper()}] {a_type} -> est_impact=${est_waste:.4f} | {msg}")

print("\n4. TOP ACTIONABLE FIXES")
if waste > 0:
    print("   - Fix failed/retry steps first: inspect failed spans, add schema/JSON validation before expensive fallbacks, and cap max retries.")
if ctx_ratio > 5.0:
    print("   - Trim prompt/context bloat: reduce retrieved RAG chunks, prune old chat turns, and enable prompt caching where supported.")
if not anom_rows and waste == 0:
    print("   - Baseline looks healthy; keep monitoring cost per completed trace and input token growth.")

con.close()