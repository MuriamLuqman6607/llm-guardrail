from datetime import datetime
import duckdb

con = duckdb.connect("llm_guardrail_dev.duckdb")

# Ensure customer_plans exists for any customer present in workflow_traces
con.execute("""
INSERT OR IGNORE INTO customer_plans (customer_id, plan_tier, monthly_price_usd, target_gross_margin_pct)
SELECT DISTINCT
    customer_id,
    'starter',
    49.00,
    70.0
FROM workflow_traces
WHERE customer_id IS NOT NULL;
""")

# 1. Compute workflow + customer unit economics from persisted traces
ue_rows = con.execute("""
    WITH wf_stats AS (
        SELECT
            t.workflow_name,
            t.customer_id,
            COUNT(*) AS total_traces,
            COUNT(*) FILTER (WHERE t.trace_status = 'completed') AS completed_traces,
            SUM(t.total_cost_usd) AS total_spend_usd,
            SUM(t.wasted_retry_usd) AS wasted_spend_usd,
            SUM(t.total_input_tokens) AS total_in_tokens,
            SUM(t.total_output_tokens) AS total_out_tokens,
            AVG(t.total_input_tokens) AS avg_in_tokens,
            AVG(CASE WHEN t.max_step_index > 6 THEN 1.0 ELSE 0.0 END) AS loop_rate,
            AVG(CASE WHEN t.any_fallback THEN 1.0 ELSE 0.0 END) AS fallback_rate,
            AVG(t.total_retries) AS avg_retries
        FROM workflow_traces t
        GROUP BY t.workflow_name, t.customer_id
    )
    SELECT
        s.workflow_name,
        s.customer_id,
        s.total_traces,
        s.completed_traces,
        s.total_spend_usd,
        s.wasted_spend_usd,
        s.total_spend_usd / NULLIF(s.completed_traces, 0) AS cost_per_success,
        s.total_in_tokens / NULLIF(s.total_out_tokens, 0) AS context_ratio,
        s.avg_in_tokens,
        s.loop_rate,
        s.fallback_rate,
        s.avg_retries,
        p.monthly_price_usd,
        p.target_gross_margin_pct
    FROM wf_stats s
    LEFT JOIN customer_plans p ON s.customer_id = p.customer_id
    ORDER BY s.total_spend_usd DESC
""").fetchall()

print("=== PERSISTED UNIT ECONOMICS BY WORKFLOW & CUSTOMER ===")
for r in ue_rows:
    wf, cust, tot_tr, comp_tr, spend, waste, cps, ctx_ratio, avg_in, loop_r, fb_r, avg_ret, plan_usd, tgt_margin = r
    cps_val = cps or spend
    margin_pct = ((plan_usd - spend) / max(plan_usd, 0.01)) * 100.0 if plan_usd else 0.0
    print(
        f"- {wf} | {cust}: traces={comp_tr}/{tot_tr}, spend=${spend:.6f}, "
        f"waste=${waste:.6f}, cost/success=${cps_val:.6f}, ctx_ratio={ctx_ratio:.2f}, "
        f"avg_in={avg_in:.1f}, est_margin={margin_pct:.1f}%"
    )

# 2. Evaluate rules across workflows and record new anomalies in spend_anomalies
now = datetime.utcnow()
window_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
window_end = now

# Use completed/cleanest workflow or lowest cost_per_success as baseline reference when multiple groups exist
valid_cps = [r[6] for r in ue_rows if r[6] is not None and r[6] > 0]
base_cps = min(valid_cps) if valid_cps else 0.01
base_in = min((r[8] for r in ue_rows if r[8] is not None and r[8] > 0), default=1500.0)

inserted = 0
for r in ue_rows:
    wf, cust, tot_tr, comp_tr, spend, waste, cps, ctx_ratio, avg_in, loop_r, fb_r, avg_ret, plan_usd, tgt_margin = r
    cps_val = cps or spend
    max_allowed_ai_spend = (plan_usd or 49.0) * ((100.0 - (tgt_margin or 70.0)) / 100.0)

    candidates = []
    if cps_val >= base_cps * 1.5 and tot_tr >= 1:
        pct = ((cps_val - base_cps) / max(base_cps, 1e-9)) * 100.0
        candidates.append((
            "cost_per_success_spike", "high", base_cps, cps_val, pct, waste,
            f"Workflow '{wf}' ({cust}) cost/success ${cps_val:.6f} vs baseline ${base_cps:.6f} (+{pct:.1f}%)."
        ))
    if avg_in >= base_in * 1.25:
        pct = ((avg_in - base_in) / max(base_in, 1.0)) * 100.0
        candidates.append((
            "context_bloat", "medium", base_in, avg_in, pct, waste,
            f"Workflow '{wf}' ({cust}) avg input tokens {avg_in:.0f} vs baseline {base_in:.0f} (+{pct:.1f}%)."
        ))
    if (loop_r or 0.0) >= 0.10:
        candidates.append((
            "agent_loop", "high", 0.0, loop_r, loop_r * 100.0, waste,
            f"Workflow '{wf}' ({cust}) step-count loop rate at {loop_r:.1%}."
        ))
    if (fb_r or 0.0) >= 0.15:
        candidates.append((
            "fallback_surge", "medium", 0.0, fb_r, fb_r * 100.0, waste,
            f"Workflow '{wf}' ({cust}) fallback rate at {fb_r:.1%}."
        ))
    if (avg_ret or 0.0) >= 0.50:
        candidates.append((
            "retry_storm", "high", 0.0, avg_ret, avg_ret * 100.0, waste,
            f"Workflow '{wf}' ({cust}) average retries per trace at {avg_ret:.2f}."
        ))
    if spend > max_allowed_ai_spend:
        overage = spend - max_allowed_ai_spend
        pct = (overage / max(max_allowed_ai_spend, 0.01)) * 100.0
        candidates.append((
            "margin_breach", "critical", max_allowed_ai_spend, spend, pct, overage,
            f"Customer '{cust}' spend ${spend:.4f} exceeded target AI budget cap ${max_allowed_ai_spend:.4f}."
        ))

    for anom_type, sev, b_val, o_val, pct_chg, est_waste, msg in candidates:
        exists = con.execute("""
            SELECT 1 FROM spend_anomalies
            WHERE workflow_name = ?
              AND COALESCE(customer_id, '') = COALESCE(?, '')
              AND anomaly_type = ?
              AND summary_message = ?
            LIMIT 1
        """, [wf, cust, anom_type, msg]).fetchone()

        if not exists:
            next_id = con.execute("SELECT COALESCE(MAX(anomaly_id), 0) + 1 FROM spend_anomalies").fetchone()[0]
            con.execute("""
                INSERT INTO spend_anomalies (
                    anomaly_id, window_start, window_end, workflow_name, customer_id,
                    anomaly_type, severity, baseline_value, observed_value, pct_change,
                    estimated_waste_usd, sample_trace_id, summary_message
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?)
            """, [next_id, window_start, window_end, wf, cust, anom_type, sev, b_val, o_val, pct_chg, est_waste, msg])
            inserted += 1

print(f"\nGuardrail check complete. New anomalies logged: {inserted}")
con.close()