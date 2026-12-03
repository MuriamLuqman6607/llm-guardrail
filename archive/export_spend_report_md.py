from datetime import datetime, timezone
from pathlib import Path
import duckdb

DB_PATH = Path("llm_guardrail_dev.duckdb")
OUTPUT_DIR = Path("reports")


def build_markdown_report(con: duckdb.DuckDBPyConnection) -> str:
    generated_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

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

    wf_rows = con.execute("""
        SELECT
            workflow_name,
            customer_id,
            COUNT(*) AS traces,
            COUNT(*) FILTER (WHERE trace_status = 'completed') AS completed,
            SUM(total_cost_usd) AS w_spend,
            SUM(wasted_retry_usd) AS w_waste,
            AVG(total_input_tokens) AS avg_in,
            SUM(total_retries) AS retries,
            COUNT(*) FILTER (WHERE any_fallback) AS fallbacks
        FROM workflow_traces
        GROUP BY workflow_name, customer_id
        ORDER BY w_waste DESC, w_spend DESC
    """).fetchall()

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

    lines = [
        "# AI Unit-Economics & Runaway-Spend Diagnostic Report",
        "",
        f"**Generated:** {generated_at}  ",
        f"**Source Database:** `{DB_PATH.name}`",
        "",
        "## 1. Executive Summary",
        "",
        "| Metric | Value | Notes |",
        "| :--- | :--- | :--- |",
        f"| **Completed Traces** | {comp_tr} / {tot_tr} | Non-completed traces drive direct failure waste |",
        f"| **Total AI Spend** | ${spend:.6f} | Aggregated across persisted workflow traces |",
        f"| **Wasted / Retry / Failed Spend** | ${waste:.6f} ({waste_pct:.1f}%) | Spend lost to retries, fallbacks, or failed runs |",
        f"| **Cost per Completed Trace** | ${cps:.6f} | True unit cost per successful outcome |",
        f"| **Context-to-Output Ratio** | {ctx_ratio:.2f}x | Ratio of total input tokens to output tokens |",
        "",
        "## 2. Workflow Breakdown",
        "",
        "| Workflow | Customer | Completed | Spend (USD) | Waste (USD) | Cost / Success | Avg Input Tok | Retries | Fallbacks |",
        "| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |",
    ]

    if not wf_rows:
        lines.append("| *No traces recorded* | - | 0/0 | $0.000000 | $0.000000 | $0.000000 | 0 | 0 | 0 |")
    else:
        for wf, cust, tr, comp, w_spend, w_waste, avg_in, ret, fb in wf_rows:
            w_cps = (w_spend or 0.0) / max(comp, 1)
            lines.append(
                f"| `{wf}` | `{cust or 'unattributed'}` | {comp}/{tr} | "
                f"${(w_spend or 0.0):.6f} | ${(w_waste or 0.0):.6f} | ${w_cps:.6f} | "
                f"{(avg_in or 0.0):.0f} | {ret or 0} | {fb or 0} |"
            )

    lines.extend(["", "## 3. Detected Anomalies & Estimated Impact", ""])

    if not anom_rows:
        lines.append("- No active anomalies logged in `spend_anomalies`.")
    else:
        for sev, wf, cust, a_type, est_waste, msg in anom_rows:
            lines.append(
                f"- **[{sev.upper()}] `{a_type}`** (`{wf}` / `{cust or 'unattributed'}`) — "
                f"Est. impact: **${(est_waste or 0.0):.4f}** | {msg}"
            )

    lines.extend(["", "## 4. Priority Remediation Actions", ""])

    if waste > 0:
        lines.append(
            "1. **Eliminate retry and failure waste:** Add strict output schema validation before triggering expensive models or fallbacks, cap retry attempts, and log root-cause error codes on failed spans."
        )
    if ctx_ratio > 5.0:
        lines.append(
            "2. **Reduce context bloat:** Cap retrieved context/chunks per step, prune stale conversation history, and reuse cached prompt prefixes where supported."
        )
    lines.append(
        "3. **Enforce plan-level margin guardrails:** Map every workflow to a `customer_id` in `customer_plans` and track spend against target gross margin caps."
    )

    return "\n".join(lines) + "\n"


def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    out_file = OUTPUT_DIR / "ai_spend_diagnostic_report.md"

    con = duckdb.connect(str(DB_PATH))
    try:
        md_text = build_markdown_report(con)
    finally:
        con.close()

    out_file.write_text(md_text, encoding="utf-8")
    print(f"Saved Markdown diagnostic report to: {out_file.resolve()}")


if __name__ == "__main__":
    main()