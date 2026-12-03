from datetime import datetime
import random
import duckdb

con = duckdb.connect("llm_guardrail_dev.duckdb")

con.execute("""
INSERT OR REPLACE INTO model_pricing_rates VALUES
(1, 'aws_bedrock', 'claude-sonnet-4', 3.00, 15.00, 0.30, '2026-01-01 00:00:00', NULL),
(2, 'aws_bedrock', 'claude-haiku-4-5', 0.80, 4.00, 0.08, '2026-01-01 00:00:00', NULL);
""")

con.execute("""
INSERT OR REPLACE INTO customer_plans VALUES
('cust_acme', 'pro', 200.00, 70.0),
('cust_north', 'starter', 49.00, 70.0),
('unattributed', 'internal', 100.00, 50.0);
""")


def calc_span_cost(input_tok, output_tok, cached_tok, in_rate, out_rate, cache_rate):
    billable_input = max(input_tok - cached_tok, 0)
    return (
        (billable_input / 1_000_000) * in_rate
        + (cached_tok / 1_000_000) * cache_rate
        + (output_tok / 1_000_000) * out_rate
    )


def compute_unit_economics(traces, customer_monthly_spend=None, plan_price=None):
    total_cost = sum(t["cost"] for t in traces)
    completed = sum(1 for t in traces if t["status"] == "completed")
    failed_cost = sum(t["cost"] for t in traces if t["status"] != "completed")
    retry_waste = sum(t["retry_waste"] for t in traces)
    total_in = sum(t["in_tok"] for t in traces)
    total_out = sum(t["out_tok"] for t in traces)

    cost_per_success = total_cost / max(completed, 1)
    wasted_spend = failed_cost + retry_waste
    context_ratio = total_in / max(total_out, 1)

    gross_margin_pct = None
    if plan_price and customer_monthly_spend is not None:
        gross_margin_pct = ((plan_price - customer_monthly_spend) / max(plan_price, 0.01)) * 100.0

    return {
        "total_cost": total_cost,
        "cost_per_success": cost_per_success,
        "wasted_spend": wasted_spend,
        "context_ratio": context_ratio,
        "gross_margin_pct": gross_margin_pct,
    }


def evaluate_anomalies(base_traces, recent_traces, cust_spend_est, plan_price, target_margin_pct):
    alerts = []
    b_ue = compute_unit_economics(base_traces)
    r_ue = compute_unit_economics(recent_traces)

    if r_ue["cost_per_success"] >= b_ue["cost_per_success"] * 1.5:
        alerts.append(("cost_per_success_spike", b_ue["cost_per_success"], r_ue["cost_per_success"]))

    b_in = sum(t["in_tok"] for t in base_traces) / max(len(base_traces), 1)
    r_in = sum(t["in_tok"] for t in recent_traces) / max(len(recent_traces), 1)
    if r_in >= b_in * 1.25:
        alerts.append(("context_bloat", b_in, r_in))

    b_loop = sum(1 for t in base_traces if t["max_step"] > 6) / max(len(base_traces), 1)
    r_loop = sum(1 for t in recent_traces if t["max_step"] > 6) / max(len(recent_traces), 1)
    if (r_loop - b_loop) >= 0.10:
        alerts.append(("agent_loop", b_loop, r_loop))

    b_fb = sum(1 for t in base_traces if t["fallback"]) / max(len(base_traces), 1)
    r_fb = sum(1 for t in recent_traces if t["fallback"]) / max(len(recent_traces), 1)
    if (r_fb - b_fb) >= 0.15:
        alerts.append(("fallback_surge", b_fb, r_fb))

    b_ret = sum(t["retries"] for t in base_traces) / max(len(base_traces), 1)
    r_ret = sum(t["retries"] for t in recent_traces) / max(len(recent_traces), 1)
    if b_ret > 0 and r_ret >= b_ret * 2.0:
        alerts.append(("retry_storm", b_ret, r_ret))
    elif b_ret == 0 and r_ret >= 0.5:
        alerts.append(("retry_storm", b_ret, r_ret))

    max_allowed_spend = plan_price * ((100.0 - target_margin_pct) / 100.0)
    if cust_spend_est > max_allowed_spend:
        alerts.append(("margin_breach", max_allowed_spend, cust_spend_est))

    return alerts


base_traces = []
for _ in range(30):
    in_t = random.randint(1200, 1800)
    out_t = random.randint(250, 400)
    cost = calc_span_cost(in_t, out_t, 200, 3.00, 15.00, 0.30)
    base_traces.append({
        "status": "completed", "in_tok": in_t, "out_tok": out_t,
        "max_step": random.randint(2, 4), "fallback": False,
        "retries": 0, "retry_waste": 0.0, "cost": cost
    })

recent_traces = []
for i in range(15):
    in_t = random.randint(2800, 4200)
    out_t = random.randint(250, 450)
    retries = random.choice([1, 2])
    fallback = (i % 2 == 0)
    max_step = random.choice([4, 8, 9])
    status = "failed" if i % 4 == 0 else "completed"
    cost = calc_span_cost(in_t, out_t, 0, 3.00, 15.00, 0.30) * (1 + 0.3 * retries)
    recent_traces.append({
        "status": status, "in_tok": in_t, "out_tok": out_t,
        "max_step": max_step, "fallback": fallback,
        "retries": retries, "retry_waste": cost * 0.25, "cost": cost
    })

ue = compute_unit_economics(recent_traces, customer_monthly_spend=75.0, plan_price=49.0)
alerts = evaluate_anomalies(base_traces, recent_traces, cust_spend_est=75.0, plan_price=49.0, target_margin_pct=70.0)

print("Recent Unit Economics:", {k: round(v, 4) if isinstance(v, float) else v for k, v in ue.items()})
print("Triggered Alerts:", [(name, round(b, 4), round(o, 4)) for name, b, o in alerts])
con.close()