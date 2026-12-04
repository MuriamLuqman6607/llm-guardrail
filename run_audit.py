import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import duckdb

DB_PATH = Path("llm_guardrail_dev.duckdb")
SCHEMA_PATH = Path("schema.sql")
INPUT_JSON = Path("data/sample_client_traces.json")
REPORT_PATH = Path("reports/ai_spend_diagnostic_report.md")

REQUIRED_FIELDS = (
    "event_id",
    "trace_id",
    "workflow_name",
    "input_tokens",
    "output_tokens",
    "event_timestamp",
)


def ensure_schema(con: duckdb.DuckDBPyConnection, schema_path: Path = SCHEMA_PATH) -> None:
    if not schema_path.exists():
        raise FileNotFoundError(f"Schema file not found: {schema_path}")
    con.execute(schema_path.read_text(encoding="utf-8"))


def seed_reference_data(con: duckdb.DuckDBPyConnection) -> None:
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


def validate_events(records: object, json_path: Path) -> list[dict]:
    if not isinstance(records, list) or len(records) == 0:
        raise ValueError(f"{json_path} must contain a non-empty JSON list of span events.")

    validated: list[dict] = []
    for idx, ev in enumerate(records):
        if not isinstance(ev, dict):
            raise ValueError(f"Record #{idx} in {json_path} must be a JSON object.")

        missing = [k for k in REQUIRED_FIELDS if k not in ev or ev[k] in (None, "")]
        if missing:
            raise ValueError(f"Record #{idx} missing required fields: {', '.join(missing)}")

        for str_field in ("event_id", "trace_id", "workflow_name", "event_timestamp"):
            if not isinstance(ev[str_field], str) or not ev[str_field].strip():
                raise ValueError(f"Record #{idx} field '{str_field}' must be a non-empty string.")

        try:
            datetime.fromisoformat(str(ev["event_timestamp"]).replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValueError(f"Record #{idx} has invalid event_timestamp '{ev['event_timestamp']}'.") from exc

        for num_field in ("input_tokens", "output_tokens"):
            try:
                val = int(ev[num_field])
            except (TypeError, ValueError) as exc:
                raise ValueError(f"Record #{idx} field '{num_field}' must be an integer.") from exc
            if val < 0:
                raise ValueError(f"Record #{idx} field '{num_field}' cannot be negative.")

        for opt_int in ("cached_tokens", "retry_count", "latency_ms", "step_index"):
            if opt_int in ev and ev[opt_int] is not None:
                try:
                    ival = int(ev[opt_int])
                except (TypeError, ValueError) as exc:
                    raise ValueError(f"Record #{idx} field '{opt_int}' must be an integer.") from exc
                if ival < 0:
                    raise ValueError(f"Record #{idx} field '{opt_int}' cannot be negative.")

        validated.append(ev)

    return validated


def get_model_rates(con: duckdb.DuckDBPyConnection, model_id: str, event_timestamp: str) -> tuple:
    row = con.execute("""
        SELECT input_rate_per_1m, output_rate_per_1m, cached_read_per_1m
        FROM model_pricing_rates
        WHERE model_id = ?
          AND effective_from <= CAST(? AS TIMESTAMP)
          AND (effective_to IS NULL OR effective_to > CAST(? AS TIMESTAMP))
        ORDER BY effective_from DESC
        LIMIT 1
    """, [model_id, event_timestamp, event_timestamp]).fetchone()
    return row if row else (1.00, 5.00, 0.10)


def compute_span_cost(ev: dict, rates: tuple) -> float:
    in_rate, out_rate, cache_rate = rates
    in_tok = int(ev.get("input_tokens") or 0)
    out_tok = int(ev.get("output_tokens") or 0)
    cached_tok = int(ev.get("cached_tokens") or 0)
    retries = int(ev.get("retry_count") or 0)

    billable_in = max(in_tok - cached_tok, 0)
    raw_cost = (
        (billable_in / 1_000_000) * in_rate
        + (cached_tok / 1_000_000) * cache_rate
        + (out_tok / 1_000_000) * out_rate
    )
    return raw_cost * (1.0 + 0.30 * retries)

def refresh_traces(con: duckdb.DuckDBPyConnection, trace_ids: list[str]) -> None:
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
                MAX(workflow_name),
                MAX(customer_id),
                CASE
                    WHEN SUM(CASE WHEN status IN ('failed', 'timeout') THEN 1 ELSE 0 END) > 0 THEN 'failed'
                    ELSE 'completed'
                END,
                COUNT(*),
                MAX(step_index),
                SUM(input_tokens),
                SUM(output_tokens),
                SUM(cached_tokens),
                SUM(retry_count),
                BOOL_OR(fallback_triggered),
                SUM(latency_ms),
                SUM(computed_cost_usd),
                SUM(
                    CASE
                        WHEN status IN ('failed', 'timeout') THEN computed_cost_usd
                        ELSE computed_cost_usd * (0.25 * retry_count / NULLIF(1.0 + 0.30 * retry_count, 0))
                    END
                ),
                MIN(event_timestamp),
                MAX(event_timestamp)
            FROM llm_span_events
            WHERE trace_id = ?
            GROUP BY trace_id
        """, [tid])


def ingest_file(con: duckdb.DuckDBPyConnection, json_path: Path) -> tuple[int, int]:
    if not json_path.exists():
        raise FileNotFoundError(f"Trace file not found: {json_path}")

    raw_data = json.loads(json_path.read_text(encoding="utf-8"))
    records = validate_events(raw_data, json_path)
    inserted = 0
    touched_traces = []

    for ev in records:
        span_id = ev.get("span_id") or f"sp_{ev['event_id']}"
        rates = get_model_rates(con, ev.get("model_id", ""), ev["event_timestamp"])
        cost = compute_span_cost(ev, rates)

        before = con.execute(
            "SELECT COUNT(*) FROM llm_span_events WHERE event_id = ?",
            [ev["event_id"]],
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
            span_id,
            ev["workflow_name"],
            ev.get("customer_id", "unattributed"),
            int(ev.get("step_index", 1)),
            ev.get("span_type", "llm_call"),
            ev.get("model_id"),
            int(ev["input_tokens"]),
            int(ev["output_tokens"]),
            int(ev.get("cached_tokens") or 0),
            int(ev.get("latency_ms") or 0),
            int(ev.get("retry_count") or 0),
            bool(ev.get("fallback_triggered", False)),
            ev.get("status", "success"),
            ev.get("error_code"),
            cost,
            ev["event_timestamp"],
        ])

        after = con.execute(
            "SELECT COUNT(*) FROM llm_span_events WHERE event_id = ?",
            [ev["event_id"]],
        ).fetchone()[0]

        if after > before:
            inserted += 1
            touched_traces.append(ev["trace_id"])

    refresh_traces(con, touched_traces)
    return inserted, len(set(touched_traces))


def run_checks(con: duckdb.DuckDBPyConnection) -> int:
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    window_start = now.replace(hour=0, minute=0, second=0, microsecond=0)

    rows = con.execute("""
        SELECT
            t.workflow_name,
            t.customer_id,
            COUNT(*) AS total_traces,
            COUNT(*) FILTER (WHERE t.trace_status = 'completed') AS completed_traces,
            SUM(t.total_cost_usd) AS spend,
            SUM(t.wasted_retry_usd) AS waste,
            AVG(t.total_input_tokens) AS avg_in,
            AVG(CASE WHEN t.max_step_index > 6 THEN 1.0 ELSE 0.0 END) AS loop_rate,
            AVG(CASE WHEN t.any_fallback THEN 1.0 ELSE 0.0 END) AS fb_rate,
            AVG(t.total_retries) AS avg_ret,
            MAX(p.monthly_price_usd) AS plan_price,
            MAX(p.target_gross_margin_pct) AS tgt_margin
        FROM workflow_traces t
        LEFT JOIN customer_plans p ON t.customer_id = p.customer_id
        GROUP BY t.workflow_name, t.customer_id
    """).fetchall()

    inserted_alerts = 0
    for wf, cust, tot_tr, comp_tr, spend, waste, avg_in, loop_r, fb_r, avg_ret, plan_p, tgt_m in rows:
        cap = (plan_p or 49.0) * ((100.0 - (tgt_m or 70.0)) / 100.0)
        findings = []

        if (avg_in or 0.0) >= 3000.0:
            findings.append((
                "context_bloat", "medium", 1500.0, avg_in,
                ((avg_in - 1500.0) / 1500.0) * 100.0, waste or 0.0,
                f"Workflow '{wf}' ({cust}) average input tokens reached {avg_in:.0f}."
            ))
        if (loop_r or 0.0) >= 0.10:
            findings.append((
                "agent_loop", "high", 0.0, loop_r, loop_r * 100.0, waste or 0.0,
                f"Workflow '{wf}' ({cust}) high-step loop rate is {loop_r:.1%}."
            ))
        if (fb_r or 0.0) >= 0.15:
            findings.append((
                "fallback_surge", "medium", 0.0, fb_r, fb_r * 100.0, waste or 0.0,
                f"Workflow '{wf}' ({cust}) fallback rate is {fb_r:.1%}."
            ))
        if (avg_ret or 0.0) >= 0.50:
            findings.append((
                "retry_storm", "high", 0.0, avg_ret, avg_ret * 100.0, waste or 0.0,
                f"Workflow '{wf}' ({cust}) average retries per trace is {avg_ret:.2f}."
            ))
        if (spend or 0.0) > cap:
            findings.append((
                "margin_breach", "critical", cap, spend,
                (((spend or 0.0) - cap) / max(cap, 0.01)) * 100.0, (spend or 0.0) - cap,
                f"Customer '{cust}' spend ${spend:.4f} exceeded AI budget cap ${cap:.4f}."
            ))

        for a_type, sev, b_val, o_val, pct_c, est_w, msg in findings:
            exists = con.execute("""
                SELECT 1 FROM spend_anomalies
                WHERE workflow_name = ?
                  AND COALESCE(customer_id, '') = COALESCE(?, '')
                  AND anomaly_type = ?
                  AND summary_message = ?
                LIMIT 1
            """, [wf, cust, a_type, msg]).fetchone()

            if not exists:
                next_id = con.execute("SELECT COALESCE(MAX(anomaly_id), 0) + 1 FROM spend_anomalies").fetchone()[0]
                con.execute("""
                    INSERT INTO spend_anomalies (
                        anomaly_id, window_start, window_end, workflow_name, customer_id,
                        anomaly_type, severity, baseline_value, observed_value, pct_change,
                        estimated_waste_usd, sample_trace_id, summary_message
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?)
                """, [next_id, window_start, now, wf, cust, a_type, sev, b_val, o_val, pct_c, est_w, msg])
                inserted_alerts += 1

    return inserted_alerts


def write_report(con: duckdb.DuckDBPyConnection, report_path: Path, db_path: Path = DB_PATH) -> None:
    report_path.parent.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    tot_tr, comp_tr, spend, waste, in_tok, out_tok = con.execute("""
        SELECT
            COUNT(*),
            COUNT(*) FILTER (WHERE trace_status = 'completed'),
            COALESCE(SUM(total_cost_usd), 0.0),
            COALESCE(SUM(wasted_retry_usd), 0.0),
            COALESCE(SUM(total_input_tokens), 0),
            COALESCE(SUM(total_output_tokens), 0)
        FROM workflow_traces
    """).fetchone()

    cps_display = f"${spend / comp_tr:.6f}" if comp_tr > 0 else "N/A (0 completed)"
    ctx_ratio = in_tok / max(out_tok, 1)
    waste_pct = (waste / spend * 100.0) if spend > 0 else 0.0

    wf_rows = con.execute("""
        SELECT
            workflow_name, customer_id, COUNT(*),
            COUNT(*) FILTER (WHERE trace_status = 'completed'),
            SUM(total_cost_usd), SUM(wasted_retry_usd),
            AVG(total_input_tokens), SUM(total_retries),
            COUNT(*) FILTER (WHERE any_fallback)
        FROM workflow_traces
        GROUP BY workflow_name, customer_id
        ORDER BY SUM(wasted_retry_usd) DESC, SUM(total_cost_usd) DESC
    """).fetchall()

    anom_rows = con.execute("""
        SELECT severity, workflow_name, customer_id, anomaly_type, estimated_waste_usd, summary_message
        FROM spend_anomalies
        ORDER BY CASE severity WHEN 'critical' THEN 1 WHEN 'high' THEN 2 WHEN 'medium' THEN 3 ELSE 4 END,
                 estimated_waste_usd DESC
    """).fetchall()

    bad_trace_rows = con.execute("""
        SELECT
            trace_id, workflow_name, customer_id, trace_status,
            total_cost_usd, wasted_retry_usd, total_input_tokens,
            total_retries, any_fallback, max_step_index
        FROM workflow_traces
        WHERE trace_status != 'completed'
           OR total_retries > 0
           OR any_fallback = TRUE
           OR total_input_tokens >= 3000
           OR max_step_index > 6
        ORDER BY wasted_retry_usd DESC, total_cost_usd DESC
        LIMIT 10
    """).fetchall()

    top_wf = wf_rows[0] if wf_rows else None
    top_wf_line = (
        f"Highest-waste workflow currently is **`{top_wf[0]}`** (`{top_wf[1] or 'unattributed'}`) "
        f"with **${(top_wf[5] or 0.0):.6f}** in wasted spend out of **${(top_wf[4] or 0.0):.6f}** total spend."
        if top_wf
        else "No workflow trace data is available yet."
    )

    first_move = (
        "Address high-severity retry/failure or loop issues and trim oversized input context before scaling traffic."
        if anom_rows
        else "No active anomaly alerts triggered in this batch; maintain baseline tracking as traffic grows."
    )

    detected_types = {row[3] for row in anom_rows}
    remediation_items: list[str] = []

    if "retry_storm" in detected_types or any((r[7] or 0) > 0 for r in wf_rows):
        remediation_items.append(
            "**Eliminate retry and failure waste:** Validate inputs/schemas before calling models, cap retry attempts, and inspect failed span error codes so retries do not compound spend."
        )
    if "fallback_surge" in detected_types or any((r[8] or 0) > 0 for r in wf_rows):
        remediation_items.append(
            "**Tighten fallback triggers:** Ensure secondary/fallback models only run on genuine failures or verified edge cases rather than routine traffic."
        )
    if "context_bloat" in detected_types or ctx_ratio >= 8.0:
        remediation_items.append(
            "**Trim prompt and context bloat:** Cap retrieved context chunks, prune stale conversation turns, and reuse cached prompt prefixes where supported."
        )
    if "agent_loop" in detected_types:
        remediation_items.append(
            "**Cap multi-step agent loops:** Set explicit max-step limits and exit criteria so workflows cannot spin through repeated tool/LLM steps."
        )
    if "margin_breach" in detected_types:
        remediation_items.append(
            "**Enforce customer margin guardrails:** Review `customer_plans` pricing and gross-margin caps for high-spend customers and route routine tasks to lighter models."
        )
    if not remediation_items:
        remediation_items.append(
            "**Maintain baseline guardrails:** No spend or waste leaks were detected in this trace set; keep logging spans and reviewing unit cost as volume increases."
        )

    lines = [
        "# AI Unit-Economics & Runaway-Spend Diagnostic Report",
        "",
        f"**Generated:** {ts}  ",
        f"**Source Database:** `{db_path.name}`",
        "",
        "## 1. Executive Summary",
        "",
        f"- **Overall Spend & Waste:** Total tracked spend is **${spend:.6f}**, with **${waste:.6f} ({waste_pct:.1f}%)** tied to failed runs, retries, or fallback overhead.",
        f"- **Unit Cost & Context Efficiency:** Completed **{comp_tr} of {tot_tr}** traces (**{cps_display}** per completed trace) with an overall input-to-output context ratio of **{ctx_ratio:.2f}x**.",
        f"- **Primary Bottleneck:** {top_wf_line}",
        f"- **Recommended First Move:** {first_move}",
        "",
        "## 2. Unit-Economics Snapshot",
        "",
        "| Metric | Value | Notes |",
        "| :--- | :--- | :--- |",
        f"| **Completed Traces** | {comp_tr} / {tot_tr} | Completed runs vs. total ingested traces |",
        f"| **Total AI Spend** | ${spend:.6f} | Total cost across persisted workflow traces |",
        f"| **Wasted / Retry / Failed Spend** | ${waste:.6f} ({waste_pct:.1f}%) | Spend lost to retries, fallbacks, or failed runs |",
        f"| **Cost per Completed Trace** | {cps_display} | True unit cost per successful completion |",
        f"| **Context-to-Output Ratio** | {ctx_ratio:.2f}x | Total input tokens divided by total output tokens |",
        "",
        "## 3. Workflow Breakdown",
        "",
        "| Workflow | Customer | Completed | Spend (USD) | Waste (USD) | Cost / Success | Avg Input Tok | Retries | Fallbacks |",
        "| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |",
    ]

    for wf, cust, tr, comp, w_spend, w_waste, avg_in, ret, fb in wf_rows:
        w_cps = f"${(w_spend or 0.0) / comp:.6f}" if comp > 0 else "N/A"
        lines.append(
            f"| `{wf}` | `{cust or 'unattributed'}` | {comp}/{tr} | "
            f"${(w_spend or 0.0):.6f} | ${(w_waste or 0.0):.6f} | {w_cps} | "
            f"{(avg_in or 0.0):.0f} | {ret or 0} | {fb or 0} |"
        )

    if bad_trace_rows:
        lines.extend([
            "",
            "### Top Problematic Traces",
            "",
            "| Trace ID | Workflow | Status | Spend (USD) | Waste (USD) | Input Tok | Retries | Fallback | Max Step |",
            "| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |",
        ])
        for tid, wf, cust, st, t_spend, t_waste, t_in, t_ret, t_fb, t_step in bad_trace_rows:
            lines.append(
                f"| `{tid}` | `{wf}` | `{st}` | ${(t_spend or 0.0):.6f} | "
                f"${(t_waste or 0.0):.6f} | {t_in or 0} | {t_ret or 0} | "
                f"{'Yes' if t_fb else 'No'} | {t_step or 1} |"
            )

    lines.extend(["", "## 4. Detected Anomalies & Estimated Impact", ""])
    if anom_rows:
        for sev, wf, cust, a_type, est_w, msg in anom_rows:
            lines.append(
                f"- **[{sev.upper()}] `{a_type}`** (`{wf}` / `{cust or 'unattributed'}`) — "
                f"Est. impact: **${(est_w or 0.0):.4f}** | {msg}"
            )
    else:
        lines.append("- No anomaly alerts recorded yet.")

    lines.extend(["", "## 5. Priority Remediation Actions", ""])
    for idx, item in enumerate(remediation_items, start=1):
        lines.append(f"{idx}. {item}")

    lines.extend([
        "",
        "## 6. Methodology & Key Assumptions",
        "",
        f"- **Audit Scope:** Computed from persisted rows in `{db_path.name}` at report generation time.",
        "- **Trace Completion:** A trace is marked `completed` only when none of its spans have status `failed` or `timeout`.",
        "- **Retry Cost & Waste Estimate:** Span cost applies a `1.0 + 0.30 * retry_count` multiplier; failed/timeout traces count their span cost as wasted, and completed traces with retries estimate retry waste as `25%` of the retry-adjusted span cost.",
        "- **Pricing Lookup & Fallback Rates:** Model pricing is matched by `model_id` and `event_timestamp` in `model_pricing_rates`; if no matching rate row exists, default fallback rates (`$1.00/1M` input, `$5.00/1M` output, `$0.10/1M` cached) are used.",
        "- **Rule Thresholds:** Current anomaly flags use practical v1 thresholds (`avg_input_tokens >= 3000` for context bloat, `max_step_index > 6` in `>= 10%` of traces for agent loops, fallback rate `>= 15%`, average retries `>= 0.50`, and spend above plan gross-margin allowance) and should be tuned per client workload.",
        "",
    ])

    report_path.write_text("\n".join(lines), encoding="utf-8")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run AI unit-economics & runaway-spend audit on a JSON trace file."
    )
    parser.add_argument(
        "--input",
        type=Path,
        default=INPUT_JSON,
        help=f"Path to input JSON trace file (default: {INPUT_JSON})",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=REPORT_PATH,
        help=f"Path to output Markdown report (default: {REPORT_PATH})",
    )
    parser.add_argument(
        "--db",
        type=Path,
        default=DB_PATH,
        help=f"Path to DuckDB database file (default: {DB_PATH})",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    args.db.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(args.db))
    try:
        ensure_schema(con)
        seed_reference_data(con)
        spans_added, traces_refreshed = ingest_file(con, args.input)
        alerts_added = run_checks(con)
        write_report(con, args.output, args.db)
    finally:
        con.close()

    print(
        f"Audit complete -> db: {args.db}, input: {args.input}, new spans: {spans_added}, "
        f"refreshed traces: {traces_refreshed}, new alerts: {alerts_added}, report: {args.output}"
    )


if __name__ == "__main__":
    main()