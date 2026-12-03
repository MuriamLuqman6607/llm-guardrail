from datetime import datetime, timedelta
import time
import duckdb

con = duckdb.connect("llm_guardrail_dev.duckdb")


def calc_span_cost(input_tok, output_tok, cached_tok, in_rate, out_rate, cache_rate):
    billable_input = max(input_tok - cached_tok, 0)
    return (
        (billable_input / 1_000_000) * in_rate
        + (cached_tok / 1_000_000) * cache_rate
        + (output_tok / 1_000_000) * out_rate
    )


def make_single_trace(idx, started_at, buggy=False):
    trace_id = f"tr_live_{idx:04d}"
    customer_id = "cust_north" if buggy else "cust_acme"
    workflow_name = "rag_support_agent"

    steps = 8 if (buggy and idx % 2 == 0) else (3 + (idx % 2))
    retries = 2 if (buggy and idx % 2 == 0) else 0
    fallback = bool(buggy and idx % 2 == 0)
    status = "failed" if (buggy and idx % 3 == 0) else "completed"
    base_in = 3600 if buggy else 1450
    base_out = 320 if buggy else 300
    cached_per_span = 0 if buggy else 200

    spans = []
    trace_in = trace_out = trace_cached = trace_latency = retries_total = 0
    trace_cost = trace_retry_waste = 0.0
    curr_time = started_at

    for s in range(1, steps + 1):
        span_id = f"{trace_id}_sp_{s:02d}"
        event_id = f"ev_{span_id}"
        model_id = "claude-haiku-4-5" if (fallback and s == steps) else "claude-sonnet-4"
        in_rate, out_rate, cache_rate = (
            (0.80, 4.00, 0.08) if model_id == "claude-haiku-4-5" else (3.00, 15.00, 0.30)
        )

        in_tok = base_in // steps + (s * 50 if buggy else 0)
        out_tok = base_out // steps
        cached_tok = cached_per_span if s == 1 else 0
        span_retries = retries if s == steps else 0
        span_fallback = fallback and s == steps
        span_status = status if s == steps else "success"
        latency_ms = 600 + s * 150 + span_retries * 350

        raw_cost = calc_span_cost(in_tok, out_tok, cached_tok, in_rate, out_rate, cache_rate)
        span_cost = raw_cost * (1 + 0.30 * span_retries)
        span_retry_waste = raw_cost * (0.25 * span_retries) + (span_cost if span_status == "failed" else 0.0)
        curr_time = curr_time + timedelta(seconds=latency_ms / 1000.0)

        spans.append((
            event_id, trace_id, None if s == 1 else f"{trace_id}_sp_{s - 1:02d}",
            span_id, workflow_name, customer_id, s, "llm_call", model_id,
            in_tok, out_tok, cached_tok, latency_ms, span_retries,
            span_fallback, span_status, "LIVE_ERR" if span_status == "failed" else None,
            span_cost, curr_time
        ))

        trace_in += in_tok
        trace_out += out_tok
        trace_cached += cached_tok
        trace_cost += span_cost
        trace_retry_waste += span_retry_waste
        trace_latency += latency_ms
        retries_total += span_retries

    trace_row = (
        trace_id, workflow_name, customer_id, status, steps, steps,
        trace_in, trace_out, trace_cached, retries_total, fallback,
        trace_latency, trace_cost, trace_retry_waste, started_at, curr_time
    )
    return spans, trace_row


def check_live_window(window_label, window_start, window_end):
    alerts = []
    base = con.execute("""
        SELECT
            SUM(total_cost_usd) / NULLIF(COUNT(*) FILTER (WHERE trace_status = 'completed'), 0),
            AVG(total_input_tokens),
            AVG(CASE WHEN max_step_index > 6 THEN 1.0 ELSE 0.0 END),
            AVG(CASE WHEN any_fallback THEN 1.0 ELSE 0.0 END),
            AVG(total_retries)
        FROM workflow_traces
        WHERE trace_id LIKE 'tr_base_%'
    """).fetchone()

    recent = con.execute("""
        SELECT
            SUM(total_cost_usd) / NULLIF(COUNT(*) FILTER (WHERE trace_status = 'completed'), 0),
            AVG(total_input_tokens),
            AVG(CASE WHEN max_step_index > 6 THEN 1.0 ELSE 0.0 END),
            AVG(CASE WHEN any_fallback THEN 1.0 ELSE 0.0 END),
            AVG(total_retries),
            SUM(wasted_retry_usd)
        FROM workflow_traces
        WHERE trace_id LIKE 'tr_live_%'
    """).fetchone()

    if not recent or recent[1] is None:
        return alerts

    b_cps, b_in, b_loop, b_fb, b_ret = [x or 0.0 for x in base]
    r_cps, r_in, r_loop, r_fb, r_ret, r_waste = [x or 0.0 for x in recent]

    checks = [
        ("cost_per_success_spike", "high", b_cps, r_cps, r_cps >= b_cps * 1.5),
        ("context_bloat", "medium", b_in, r_in, r_in >= b_in * 1.25),
        ("agent_loop", "high", b_loop, r_loop, (r_loop - b_loop) >= 0.10),
        ("fallback_surge", "medium", b_fb, r_fb, (r_fb - b_fb) >= 0.15),
        ("retry_storm", "high", b_ret, r_ret, (b_ret > 0 and r_ret >= b_ret * 2.0) or (b_ret == 0 and r_ret >= 0.5)),
    ]

    for anom_type, sev, b_val, o_val, triggered in checks:
        if triggered:
            exists = con.execute("""
                SELECT 1 FROM spend_anomalies
                WHERE workflow_name = 'rag_support_agent'
                  AND anomaly_type = ?
                  AND summary_message LIKE ?
                LIMIT 1
            """, [anom_type, f"%[{window_label}]%"]).fetchone()
            if not exists:
                next_id = con.execute("SELECT COALESCE(MAX(anomaly_id), 0) + 1 FROM spend_anomalies").fetchone()[0]
                pct = ((o_val - b_val) / max(b_val, 0.01)) * 100
                msg = f"[{window_label}] Live alert {anom_type}: baseline={b_val:.4f}, observed={o_val:.4f}."
                con.execute("""
                    INSERT INTO spend_anomalies (
                        anomaly_id, window_start, window_end, workflow_name, customer_id,
                        anomaly_type, severity, baseline_value, observed_value, pct_change,
                        estimated_waste_usd, sample_trace_id, summary_message
                    ) VALUES (?, ?, ?, 'rag_support_agent', 'cust_north', ?, ?, ?, ?, ?, ?, 'tr_live_0001', ?)
                """, [next_id, window_start, window_end, anom_type, sev, b_val, o_val, pct, r_waste, msg])
                alerts.append(msg)

    return alerts


print("Starting live guardrail loop... Press Ctrl+C to stop.")
start_clock = datetime(2026, 11, 20, 13, 0, 0)

try:
    for tick in range(1, 13):  # runs 12 ticks (~24s), switch to `while True:` for continuous runs
        buggy = tick > 5
        t_start = start_clock + timedelta(seconds=tick * 2)
        spans, trace_row = make_single_trace(tick, t_start, buggy=buggy)

        con.executemany("""
            INSERT OR IGNORE INTO llm_span_events (
                event_id, trace_id, parent_span_id, span_id, workflow_name, customer_id,
                step_index, span_type, model_id, input_tokens, output_tokens, cached_tokens,
                latency_ms, retry_count, fallback_triggered, status, error_code,
                computed_cost_usd, event_timestamp
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, spans)

        con.execute("""
            INSERT OR IGNORE INTO workflow_traces (
                trace_id, workflow_name, customer_id, trace_status, span_count, max_step_index,
                total_input_tokens, total_output_tokens, total_cached_tokens, total_retries,
                any_fallback, total_latency_ms, total_cost_usd, wasted_retry_usd, started_at, ended_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, trace_row)

        window_label = f"tick_{tick:02d}"
        new_alerts = check_live_window(window_label, t_start, t_start + timedelta(seconds=2))
        print(
            f"[{window_label}] trace={trace_row[0]} buggy={buggy} status={trace_row[3]} "
            f"latency={trace_row[11]}ms cost=${trace_row[12]:.6f} new_alerts={len(new_alerts)}"
        )
        for a in new_alerts:
            print("  ALERT ->", a)

        time.sleep(2)
except KeyboardInterrupt:
    print("\nStopped live loop cleanly.")
finally:
    con.close()