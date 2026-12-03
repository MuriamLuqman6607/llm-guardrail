from datetime import datetime, timedelta
import duckdb

con = duckdb.connect("llm_guardrail_dev.duckdb")

# Seed pricing and customer plans (idempotent)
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


def build_simulated_batch(prefix, count, start_dt, buggy=False):
    spans = []
    traces = []

    for i in range(count):
        trace_id = f"{prefix}_{i + 1:03d}"
        customer_id = "cust_north" if buggy else "cust_acme"
        workflow_name = "rag_support_agent"
        started_at = start_dt + timedelta(minutes=i * 2)

        if not buggy:
            steps = 3 + (i % 2)  # 3 or 4 steps
            retries = 0
            fallback = False
            status = "completed"
            base_in = 1300 + (i % 5) * 100
            base_out = 280 + (i % 4) * 30
            cached_per_span = 200
        else:
            steps = 8 if i % 2 == 0 else 4
            retries = 2 if i % 3 == 0 else 1
            fallback = (i % 2 == 0)
            status = "failed" if i % 4 == 0 else "completed"
            base_in = 3200 + (i % 5) * 200
            base_out = 300 + (i % 4) * 40
            cached_per_span = 0

        trace_in = 0
        trace_out = 0
        trace_cached = 0
        trace_cost = 0.0
        trace_retry_waste = 0.0
        trace_latency = 0
        current_time = started_at

        for s in range(1, steps + 1):
            span_id = f"{trace_id}_sp_{s:02d}"
            event_id = f"ev_{span_id}"
            model_id = "claude-haiku-4-5" if (fallback and s == steps) else "claude-sonnet-4"
            in_rate, out_rate, cache_rate = (
                (0.80, 4.00, 0.08) if model_id == "claude-haiku-4-5" else (3.00, 15.00, 0.30)
            )

            in_tok = base_in // steps + (s * 40 if buggy else 0)
            out_tok = base_out // steps
            cached_tok = cached_per_span if s == 1 else 0
            span_retries = retries if s == steps else 0
            span_fallback = fallback and s == steps
            span_status = status if s == steps else "success"
            latency_ms = 650 + s * 180 + (span_retries * 400)

            raw_cost = calc_span_cost(in_tok, out_tok, cached_tok, in_rate, out_rate, cache_rate)
            retry_extra = raw_cost * (0.30 * span_retries)
            span_cost = raw_cost + retry_extra
            span_retry_waste = raw_cost * (0.25 * span_retries) + (span_cost if span_status in ("failed", "timeout") else 0.0)

            current_time = current_time + timedelta(seconds=latency_ms / 1000.0)

            spans.append((
                event_id,
                trace_id,
                None if s == 1 else f"{trace_id}_sp_{s - 1:02d}",
                span_id,
                workflow_name,
                customer_id,
                s,
                "llm_call",
                model_id,
                in_tok,
                out_tok,
                cached_tok,
                latency_ms,
                span_retries,
                span_fallback,
                span_status,
                "TIMEOUT_OR_THROTTLE" if span_status == "failed" else None,
                span_cost,
                current_time,
            ))

            trace_in += in_tok
            trace_out += out_tok
            trace_cached += cached_tok
            trace_cost += span_cost
            trace_retry_waste += span_retry_waste
            trace_latency += latency_ms

        traces.append((
            trace_id,
            workflow_name,
            customer_id,
            status,
            steps,
            steps,
            trace_in,
            trace_out,
            trace_cached,
            retries,
            fallback,
            trace_latency,
            trace_cost,
            trace_retry_waste,
            started_at,
            current_time,
        ))

    return spans, traces


def persist_events_and_traces(spans, traces):
    con.executemany("""
        INSERT OR IGNORE INTO llm_span_events (
            event_id, trace_id, parent_span_id, span_id, workflow_name, customer_id,
            step_index, span_type, model_id, input_tokens, output_tokens, cached_tokens,
            latency_ms, retry_count, fallback_triggered, status, error_code,
            computed_cost_usd, event_timestamp
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, spans)

    con.executemany("""
        INSERT OR IGNORE INTO workflow_traces (
            trace_id, workflow_name, customer_id, trace_status, span_count, max_step_index,
            total_input_tokens, total_output_tokens, total_cached_tokens, total_retries,
            any_fallback, total_latency_ms, total_cost_usd, wasted_retry_usd, started_at, ended_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, traces)


def compute_unit_economics(traces, customer_monthly_spend=None, plan_price=None):
    total_cost = sum(t[12] for t in traces)
    completed = sum(1 for t in traces if t[3] == "completed")
    failed_cost = sum(t[12] for t in traces if t[3] != "completed")
    retry_waste = sum(t[13] for t in traces)
    total_in = sum(t[6] for t in traces)
    total_out = sum(t[7] for t in traces)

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


def persist_anomalies(base_traces, recent_traces, window_start, window_end, cust_spend_est, plan_price, target_margin_pct):
    b_ue = compute_unit_economics(base_traces)
    r_ue = compute_unit_economics(recent_traces)
    workflow_name = recent_traces[0][1]
    customer_id = recent_traces[0][2]
    sample_trace_id = recent_traces[0][0]

    candidates = []

    if r_ue["cost_per_success"] >= b_ue["cost_per_success"] * 1.5:
        pct = ((r_ue["cost_per_success"] - b_ue["cost_per_success"]) / max(b_ue["cost_per_success"], 1e-9)) * 100
        candidates.append((
            "cost_per_success_spike", "high", b_ue["cost_per_success"], r_ue["cost_per_success"],
            pct, r_ue["wasted_spend"], f"Cost per completed trace rose {pct:.1f}%."
        ))

    b_in = sum(t[6] for t in base_traces) / max(len(base_traces), 1)
    r_in = sum(t[6] for t in recent_traces) / max(len(recent_traces), 1)
    if r_in >= b_in * 1.25:
        pct = ((r_in - b_in) / max(b_in, 1.0)) * 100
        candidates.append((
            "context_bloat", "medium", b_in, r_in, pct, r_ue["wasted_spend"],
            f"Average input tokens per trace rose {pct:.1f}%."
        ))

    b_loop = sum(1 for t in base_traces if t[5] > 6) / max(len(base_traces), 1)
    r_loop = sum(1 for t in recent_traces if t[5] > 6) / max(len(recent_traces), 1)
    if (r_loop - b_loop) >= 0.10:
        candidates.append((
            "agent_loop", "high", b_loop, r_loop, (r_loop - b_loop) * 100, r_ue["wasted_spend"],
            f"Traces exceeding 6 steps jumped from {b_loop:.1%} to {r_loop:.1%}."
        ))

    b_fb = sum(1 for t in base_traces if t[10]) / max(len(base_traces), 1)
    r_fb = sum(1 for t in recent_traces if t[10]) / max(len(recent_traces), 1)
    if (r_fb - b_fb) >= 0.15:
        candidates.append((
            "fallback_surge", "medium", b_fb, r_fb, (r_fb - b_fb) * 100, r_ue["wasted_spend"],
            f"Fallback rate rose from {b_fb:.1%} to {r_fb:.1%}."
        ))

    b_ret = sum(t[9] for t in base_traces) / max(len(base_traces), 1)
    r_ret = sum(t[9] for t in recent_traces) / max(len(recent_traces), 1)
    if (b_ret > 0 and r_ret >= b_ret * 2.0) or (b_ret == 0 and r_ret >= 0.5):
        pct = ((r_ret - b_ret) / max(b_ret, 0.1)) * 100
        candidates.append((
            "retry_storm", "high", b_ret, r_ret, pct, r_ue["wasted_spend"],
            f"Average retries per trace rose from {b_ret:.2f} to {r_ret:.2f}."
        ))

    max_allowed_spend = plan_price * ((100.0 - target_margin_pct) / 100.0)
    if cust_spend_est > max_allowed_spend:
        pct = ((cust_spend_est - max_allowed_spend) / max(max_allowed_spend, 0.01)) * 100
        candidates.append((
            "margin_breach", "critical", max_allowed_spend, cust_spend_est, pct,
            max(cust_spend_est - max_allowed_spend, 0.0),
            f"Customer spend (${cust_spend_est:.2f}) exceeded margin cap (${max_allowed_spend:.2f})."
        ))

    inserted_count = 0
    for anom_type, sev, base_val, obs_val, pct_chg, est_waste, msg in candidates:
        exists = con.execute("""
            SELECT 1 FROM spend_anomalies
            WHERE window_start = ? AND window_end = ?
              AND workflow_name = ? AND anomaly_type = ?
            LIMIT 1
        """, [window_start, window_end, workflow_name, anom_type]).fetchone()

        if not exists:
            next_id = con.execute("SELECT COALESCE(MAX(anomaly_id), 0) + 1 FROM spend_anomalies").fetchone()[0]
            con.execute("""
                INSERT INTO spend_anomalies (
                    anomaly_id, window_start, window_end, workflow_name, customer_id,
                    anomaly_type, severity, baseline_value, observed_value, pct_change,
                    estimated_waste_usd, sample_trace_id, summary_message
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, [
                next_id, window_start, window_end, workflow_name, customer_id,
                anom_type, sev, base_val, obs_val, pct_chg, est_waste, sample_trace_id, msg
            ])
            inserted_count += 1

    return inserted_count


base_start = datetime(2026, 11, 20, 10, 0, 0)
recent_start = datetime(2026, 11, 20, 12, 0, 0)
recent_end = datetime(2026, 11, 20, 12, 30, 0)

base_spans, base_traces = build_simulated_batch("tr_base", 30, base_start, buggy=False)
recent_spans, recent_traces = build_simulated_batch("tr_recent", 15, recent_start, buggy=True)

persist_events_and_traces(base_spans + recent_spans, base_traces + recent_traces)
new_alerts = persist_anomalies(
    base_traces, recent_traces, recent_start, recent_end,
    cust_spend_est=75.0, plan_price=49.0, target_margin_pct=70.0
)

counts = con.execute("""
    SELECT
        (SELECT COUNT(*) FROM llm_span_events) AS spans_cnt,
        (SELECT COUNT(*) FROM workflow_traces) AS traces_cnt,
        (SELECT COUNT(*) FROM spend_anomalies) AS anomalies_cnt
""").fetchone()

print(f"Table counts -> llm_span_events: {counts[0]}, workflow_traces: {counts[1]}, spend_anomalies: {counts[2]}")
print(f"Newly inserted anomalies on this run: {new_alerts}")
con.close()