import argparse
from pathlib import Path
import re


def parse_money(raw: str) -> float | None:
    match = re.search(r"\$([0-9]+(?:\.[0-9]+)?)", raw)
    return float(match.group(1)) if match else None


def parse_ratio(raw: str) -> float | None:
    match = re.search(r"([0-9]+(?:\.[0-9]+)?)x", raw, re.IGNORECASE)
    return float(match.group(1)) if match else None


def parse_completed_ratio(raw: str) -> tuple[int, int] | None:
    match = re.search(r"(\d+)\s*/\s*(\d+)", raw)
    return (int(match.group(1)), int(match.group(2))) if match else None


def parse_report_metrics(md_path: Path) -> dict:
    if not md_path.exists():
        raise FileNotFoundError(f"Report not found: {md_path}")

    text = md_path.read_text(encoding="utf-8")
    metrics: dict[str, str] = {}

    for line in text.splitlines():
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        if len(cells) >= 2:
            key = re.sub(r"\*+", "", cells[0]).strip().lower()
            metrics[key] = cells[1].strip()

    comp_pair = parse_completed_ratio(metrics.get("completed traces", ""))
    return {
        "completed": comp_pair[0] if comp_pair else None,
        "total_traces": comp_pair[1] if comp_pair else None,
        "total_spend": parse_money(metrics.get("total ai spend", "")),
        "waste_spend": parse_money(metrics.get("wasted / retry / failed spend", "")),
        "cost_per_success": parse_money(metrics.get("cost per completed trace", "")),
        "ctx_ratio": parse_ratio(metrics.get("context-to-output ratio", "")),
    }


def fmt_delta_money(before: float | None, after: float | None) -> str:
    if before is None or after is None:
        return "N/A"
    diff = after - before
    sign = "+" if diff > 0 else ""
    if before > 0:
        pct = (diff / before) * 100.0
        return f"{sign}${diff:.6f} ({sign}{pct:.1f}%)"
    return f"{sign}${diff:.6f}"


def fmt_delta_float(before: float | None, after: float | None, suffix: str = "") -> str:
    if before is None or after is None:
        return "N/A"
    diff = after - before
    sign = "+" if diff > 0 else ""
    if before != 0:
        pct = (diff / before) * 100.0
        return f"{sign}{diff:.2f}{suffix} ({sign}{pct:.1f}%)"
    return f"{sign}{diff:.2f}{suffix}"


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Compare two AI spend diagnostic Markdown reports (before vs. after)."
    )
    parser.add_argument("before_report", type=Path, help="Path to baseline/before Markdown report")
    parser.add_argument("after_report", type=Path, help="Path to post-fix/after Markdown report")
    args = parser.parse_args()

    b = parse_report_metrics(args.before_report)
    a = parse_report_metrics(args.after_report)

    b_comp = f"{b['completed']}/{b['total_traces']}" if b["completed"] is not None else "N/A"
    a_comp = f"{a['completed']}/{a['total_traces']}" if a["completed"] is not None else "N/A"

    print("============================================================")
    print("BEFORE vs. AFTER AI SPEND COMPARISON")
    print("============================================================")
    print(f"Before: {args.before_report}")
    print(f"After:  {args.after_report}\n")

    print(f"Completed Traces:   {b_comp}  ->  {a_comp}")
    print(
        f"Total AI Spend:     ${(b['total_spend'] or 0):.6f}  ->  ${(a['total_spend'] or 0):.6f}  "
        f"| Delta: {fmt_delta_money(b['total_spend'], a['total_spend'])}"
    )
    print(
        f"Wasted Spend:       ${(b['waste_spend'] or 0):.6f}  ->  ${(a['waste_spend'] or 0):.6f}  "
        f"| Delta: {fmt_delta_money(b['waste_spend'], a['waste_spend'])}"
    )
    print(
        f"Cost / Success:     ${(b['cost_per_success'] or 0):.6f}  ->  ${(a['cost_per_success'] or 0):.6f}  "
        f"| Delta: {fmt_delta_money(b['cost_per_success'], a['cost_per_success'])}"
    )
    print(
        f"Context Ratio:      {(b['ctx_ratio'] or 0):.2f}x  ->  {(a['ctx_ratio'] or 0):.2f}x  "
        f"| Delta: {fmt_delta_float(b['ctx_ratio'], a['ctx_ratio'], 'x')}"
    )


if __name__ == "__main__":
    main()