import argparse
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import random


def build_trace_events(
    run_tag: str,
    workflow_name: str,
    customer_id: str,
    num_traces: int,
    bloat_factor: float,
    retry_rate: float,
    fallback_rate: float,
    fail_rate: float,
    base_time: datetime,
) -> list[dict]:
    events: list[dict] = []
    rng = random.Random(f"{run_tag}:{workflow_name}:{customer_id}")

    for t_idx in range(1, num_traces + 1):
        trace_id = f"tr_{run_tag}_{workflow_name}_{t_idx:03d}"
        t_start = base_time + timedelta(minutes=t_idx)

        has_retry = rng.random() < retry_rate
        has_fallback = rng.random() < fallback_rate
        step1_failed = rng.random() < fail_rate

        retries_s1 = rng.randint(1, 2) if has_retry else 0
        input_tok_s1 = int(rng.randint(1400, 2200) * bloat_factor)
        output_tok_s1 = rng.randint(220, 420)
        cached_tok_s1 = 0 if bloat_factor > 1.3 else rng.randint(150, 400)

        events.append({
            "event_id": f"evt_{trace_id}_s1",
            "trace_id": trace_id,
            "span_id": "sp_01",
            "workflow_name": workflow_name,
            "customer_id": customer_id,
            "step_index": 1,
            "span_type": "llm_call",
            "model_id": "claude-sonnet-4",
            "input_tokens": input_tok_s1,
            "output_tokens": output_tok_s1,
            "cached_tokens": cached_tok_s1,
            "latency_ms": rng.randint(850, 1800) + retries_s1 * 500,
            "retry_count": retries_s1,
            "fallback_triggered": False,
            "status": "failed" if (step1_failed and not has_fallback) else "success",
            "error_code": "UPSTREAM_TIMEOUT" if (step1_failed and not has_fallback) else None,
            "event_timestamp": t_start.strftime("%Y-%m-%d %H:%M:%S"),
        })

        if has_fallback:
            fallback_failed = rng.random() < (fail_rate * 0.5)
            retries_s2 = 1 if has_retry else 0
            events.append({
                "event_id": f"evt_{trace_id}_s2",
                "trace_id": trace_id,
                "parent_span_id": "sp_01",
                "span_id": "sp_02",
                "workflow_name": workflow_name,
                "customer_id": customer_id,
                "step_index": 2,
                "span_type": "llm_fallback",
                "model_id": "claude-haiku-4-5",
                "input_tokens": int(input_tok_s1 * 0.85),
                "output_tokens": rng.randint(160, 300),
                "cached_tokens": 0,
                "latency_ms": rng.randint(900, 1600),
                "retry_count": retries_s2,
                "fallback_triggered": True,
                "status": "failed" if fallback_failed else "success",
                "error_code": "SCHEMA_PARSE_ERROR" if fallback_failed else None,
                "event_timestamp": (t_start + timedelta(seconds=3)).strftime("%Y-%m-%d %H:%M:%S"),
            })

    return events


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate realistic sample LLM trace JSON files.")
    parser.add_argument("--workflow", default="contract_reviewer", help="Target workflow name")
    parser.add_argument("--customer", default="cust_north", help="Target customer ID")
    parser.add_argument("--traces", type=int, default=5, help="Number of traces to generate")
    parser.add_argument("--bloat", type=float, default=1.8, help="Input token multiplier (e.g., 1.0 = normal, 1.8 = bloated)")
    parser.add_argument("--retry-rate", type=float, default=0.6, help="Probability of retries (0.0 to 1.0)")
    parser.add_argument("--fallback-rate", type=float, default=0.4, help="Probability of fallback span (0.0 to 1.0)")
    parser.add_argument("--fail-rate", type=float, default=0.2, help="Probability of failed span (0.0 to 1.0)")
    parser.add_argument("--out", type=Path, default=Path("data/generated_traces.json"), help="Output JSON file path")
    args = parser.parse_args()

    run_tag = datetime.now(timezone.utc).strftime("%H%M%S")
    base_time = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(hours=1)

    records = build_trace_events(
        run_tag=run_tag,
        workflow_name=args.workflow,
        customer_id=args.customer,
        num_traces=args.traces,
        bloat_factor=args.bloat,
        retry_rate=args.retry_rate,
        fallback_rate=args.fallback_rate,
        fail_rate=args.fail_rate,
        base_time=base_time,
    )

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(records, indent=2), encoding="utf-8")
    print(f"Generated {len(records)} span events across {args.traces} traces -> {args.out}")


if __name__ == "__main__":
    main()