import duckdb

con = duckdb.connect("llm_guardrail_dev.duckdb")

print("=== WORKFLOW TRACE SUMMARY ===")
wf_rows = con.execute("""
    SELECT
        t.workflow_name,
        t.customer_id,
        COUNT(*) AS total_traces,
        COUNT(*) FILTER (WHERE t.trace_status = 'completed') AS completed_traces,
        ROUND(SUM(t.total_cost_usd), 6) AS total_cost_usd,
        ROUND(SUM(t.wasted_retry_usd), 6) AS wasted_spend_usd,
        ROUND(
            SUM(t.total_cost_usd) / NULLIF(COUNT(*) FILTER (WHERE t.trace_status = 'completed'), 0),
            6
        ) AS cost_per_success_usd,
        ROUND(AVG(t.total_input_tokens), 1) AS avg_input_tokens,
        ROUND(SUM(t.total_cost_usd) / NULLIF(MAX(p.monthly_price_usd), 0) * 100, 2) AS pct_of_monthly_plan_used
    FROM workflow_traces t
    LEFT JOIN customer_plans p ON t.customer_id = p.customer_id
    GROUP BY t.workflow_name, t.customer_id
    ORDER BY total_cost_usd DESC
""").fetchall()

for r in wf_rows:
    print(r)

print("\n=== TRIGGERED ANOMALIES ===")
anom_rows = con.execute("""
    SELECT
        anomaly_id,
        severity,
        anomaly_type,
        customer_id,
        ROUND(baseline_value, 4) AS baseline,
        ROUND(observed_value, 4) AS observed,
        ROUND(pct_change, 1) AS pct_chg,
        ROUND(estimated_waste_usd, 4) AS est_waste_usd,
        summary_message
    FROM spend_anomalies
    ORDER BY anomaly_id
""").fetchall()

for a in anom_rows:
    print(a)

con.close()