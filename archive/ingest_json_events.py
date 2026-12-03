import json
import duckdb

con = duckdb.connect("llm_guardrail_dev.duckdb")

# Seed pricing if table was wiped by --all
con.execute("""
INSERT OR REPLACE INTO model_pricing_rates VALUES
(1, 'aws_bedrock', 'claude-sonnet-4', 3.00, 15.00, 0.30, '2026-01-01 00:00:00', NULL),
(2, 'aws_bedrock', 'claude-haiku-4-5', 0.80, 4.00, 0.08, '2026-01-01 00:00:00', NULL);
""")


def get_model_rates(model_id: str, event_timestamp: str):
    row = con.execute("""
        SELECT input_rate_per_1m, output_rate_per_1m, cached_read_per_1m
        FROM model_pricing_rates
        WHERE model_id = ?
          AND effective_from <= CAST(? AS TIMESTAMP)
          AND (effective_to IS NULL OR effective_to > CAST(? AS TIMESTAMP))
        ORDER BY effective_from DESC
        LIMIT 1
    """, [model_id, event_timestamp, event_timestamp]).fetchone()

    if row:
        return row
    # Fallback default rates if an unknown model appears
    return (1.00, 5.00, 0.10)


def compute_span_cost_and_waste(event: dict, rates: tuple):
    in_rate, out_rate, cache_rate = rates
    in_tok = int(event.get("input_tokens", 0))
    out_tok = int(event.get("output_tokens", 0))
    cached_tok = int(event.get("cached_tokens", 0))
    retries = int(event.get("retry_count", 0))
    status = event.get("status", "success")

    billable_in = max(in_tok - cached_tok, 0)
    raw_cost = (
        (billable_in / 1_000_000) * in_rate
        + (cached_tok / 1_000_000) * cache_rate
        + (out_tok / 1_000_000) * out_rate
    )
    total_span_cost = raw_cost * (1.0 + 0.30 * retries)
    retry_waste = raw_cost * (0.25 * retries) + (total_span_cost if status in ("failed", "timeout") else 0.0)
    return total_span_cost, retry_waste


def refresh_traces(trace_ids: list[str]):
    for tid in sorted(set(trace_ids)):
        con.execute("DELETE FROM workflow_traces WHERE trace_id = ?", [tid])
        con.execute("""
            INSERT INTO workflow_traces (
                trace_id, workflow_name, customer_id, trace_status, span_count,
                max_step_index, total_input_tokens, total_output_tokens, total_cached_tokens,
                total_retries, any_fallback, total_latency_ms, total_cost_usd,
                wasted_retry_usd, started_at, ended_at
            )
            SELECT
                trace_id,
                MAX(workflow_name) AS workflow_name,
                MAX(customer_id) AS customer_id,
                CASE
                    WHEN SUM(CASE WHEN status IN ('failed', 'timeout') THEN 1 ELSE 0 END) > 0 THEN 'failed'
                    ELSE 'completed'
                END AS trace_status,
                COUNT(*) AS span_count,
                MAX(step_index) AS max_step_index,
                SUM(input_tokens) AS total_input_tokens,
                SUM(output_tokens) AS total_output_tokens,
                SUM(cached_tokens) AS total_cached_tokens,
                SUM(retry_count) AS total_retries,
                BOOL_OR(fallback_triggered) AS any_fallback,
                SUM(latency_ms) AS total_latency_ms,
                SUM(computed_cost_usd) AS total_cost_usd,
                SUM(
                    CASE
                        WHEN status IN ('failed', 'timeout') THEN computed_cost_usd
                        ELSE computed_cost_usd * (0.25 * retry_count / NULLIF(1.0 + 0.30 * retry_count, 0))
                    END
                ) AS wasted_retry_usd,
                MIN(event_timestamp) AS started_at,
                MAX(event_timestamp) AS ended_at
            FROM llm_span_events
            WHERE trace_id = ?
            GROUP BY trace_id
        """, [tid])


def ingest_json_events(json_records: list[dict]):
    touched_traces = []
    inserted_spans = 0

    for ev in json_records:
        rates = get_model_rates(ev.get("model_id", ""), ev["event_timestamp"])
        span_cost, _ = compute_span_cost_and_waste(ev, rates)

        before_cnt = con.execute(
            "SELECT COUNT(*) FROM llm_span_events WHERE event_id = ?",
            [ev["event_id"]]
        ).fetchone()[0]

        con.execute("""
            INSERT OR IGNORE INTO llm_span_events (
                event_id, trace_id, parent_span_id, span_id, workflow_name, customer_id,
                step_index, span_type, model_id, input_tokens, output_tokens, cached_tokens,
                latency_ms, retry_count, fallback_triggered, status, error_code,
                computed_cost_usd, event_timestamp
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, [
            ev["event_id"],
            ev["trace_id"],
            ev.get("parent_span_id"),
            ev["span_id"],
            ev["workflow_name"],
            ev.get("customer_id", "unattributed"),
            int(ev.get("step_index", 1)),
            ev.get("span_type", "llm_call"),
            ev.get("model_id"),
            int(ev.get("input_tokens", 0)),
            int(ev.get("output_tokens", 0)),
            int(ev.get("cached_tokens", 0)),
            int(ev.get("latency_ms", 0)),
            int(ev.get("retry_count", 0)),
            bool(ev.get("fallback_triggered", False)),
            ev.get("status", "success"),
            ev.get("error_code"),
            span_cost,
            ev["event_timestamp"],
        ])

        after_cnt = con.execute(
            "SELECT COUNT(*) FROM llm_span_events WHERE event_id = ?",
            [ev["event_id"]]
        ).fetchone()[0]

        if after_cnt > before_cnt:
            inserted_spans += 1
            touched_traces.append(ev["trace_id"])

    refresh_traces(touched_traces)
    return inserted_spans, len(set(touched_traces))


sample_json_payload = """
[
  {
    "event_id": "evt_json_101",
    "trace_id": "tr_json_01",
    "span_id": "sp_01",
    "workflow_name": "invoice_extractor",
    "customer_id": "cust_acme",
    "step_index": 1,
    "model_id": "claude-sonnet-4",
    "input_tokens": 1800,
    "output_tokens": 350,
    "cached_tokens": 300,
    "latency_ms": 920,
    "retry_count": 0,
    "fallback_triggered": false,
    "status": "success",
    "event_timestamp": "2026-11-20 12:00:00"
  },
  {
    "event_id": "evt_json_102",
    "trace_id": "tr_json_01",
    "parent_span_id": "sp_01",
    "span_id": "sp_02",
    "workflow_name": "invoice_extractor",
    "customer_id": "cust_acme",
    "step_index": 2,
    "model_id": "claude-haiku-4-5",
    "input_tokens": 2400,
    "output_tokens": 200,
    "cached_tokens": 0,
    "latency_ms": 1450,
    "retry_count": 1,
    "fallback_triggered": true,
    "status": "failed",
    "error_code": "JSON_PARSE_ERROR",
    "event_timestamp": "2026-11-20 12:00:02"
  }
]
"""

records = json.loads(sample_json_payload)
new_spans, updated_traces = ingest_json_events(records)
print(f"Inserted spans: {new_spans}, Refreshed traces: {updated_traces}")
print("Trace row:", con.execute("SELECT * FROM workflow_traces WHERE trace_id = 'tr_json_01'").fetchall())
con.close()