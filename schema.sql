CREATE TABLE IF NOT EXISTS model_pricing_rates (
    pricing_id INTEGER PRIMARY KEY,
    provider VARCHAR NOT NULL,
    model_id VARCHAR NOT NULL,
    input_rate_per_1m DOUBLE NOT NULL,
    output_rate_per_1m DOUBLE NOT NULL,
    cached_read_per_1m DOUBLE NOT NULL DEFAULT 0.0,
    effective_from TIMESTAMP NOT NULL,
    effective_to TIMESTAMP
);

CREATE TABLE IF NOT EXISTS customer_plans (
    customer_id VARCHAR PRIMARY KEY,
    plan_tier VARCHAR NOT NULL,
    monthly_price_usd DOUBLE NOT NULL,
    target_gross_margin_pct DOUBLE NOT NULL DEFAULT 70.0
);

CREATE TABLE IF NOT EXISTS llm_span_events (
    event_id VARCHAR PRIMARY KEY,
    trace_id VARCHAR NOT NULL,
    parent_span_id VARCHAR,
    span_id VARCHAR NOT NULL,
    workflow_name VARCHAR NOT NULL,
    customer_id VARCHAR NOT NULL DEFAULT 'unattributed',
    step_index INTEGER NOT NULL DEFAULT 1,
    span_type VARCHAR NOT NULL DEFAULT 'llm_call',
    model_id VARCHAR,
    input_tokens BIGINT NOT NULL DEFAULT 0,
    output_tokens BIGINT NOT NULL DEFAULT 0,
    cached_tokens BIGINT NOT NULL DEFAULT 0,
    latency_ms INTEGER NOT NULL DEFAULT 0,
    retry_count INTEGER NOT NULL DEFAULT 0,
    fallback_triggered BOOLEAN NOT NULL DEFAULT FALSE,
    status VARCHAR NOT NULL,
    error_code VARCHAR,
    computed_cost_usd DOUBLE NOT NULL DEFAULT 0.0,
    event_timestamp TIMESTAMP NOT NULL,
    ingested_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS workflow_traces (
    trace_id VARCHAR PRIMARY KEY,
    workflow_name VARCHAR NOT NULL,
    customer_id VARCHAR NOT NULL DEFAULT 'unattributed',
    trace_status VARCHAR NOT NULL,
    span_count INTEGER NOT NULL DEFAULT 0,
    max_step_index INTEGER NOT NULL DEFAULT 0,
    total_input_tokens BIGINT NOT NULL DEFAULT 0,
    total_output_tokens BIGINT NOT NULL DEFAULT 0,
    total_cached_tokens BIGINT NOT NULL DEFAULT 0,
    total_retries INTEGER NOT NULL DEFAULT 0,
    any_fallback BOOLEAN NOT NULL DEFAULT FALSE,
    total_latency_ms BIGINT NOT NULL DEFAULT 0,
    total_cost_usd DOUBLE NOT NULL DEFAULT 0.0,
    wasted_retry_usd DOUBLE NOT NULL DEFAULT 0.0,
    started_at TIMESTAMP NOT NULL,
    ended_at TIMESTAMP NOT NULL
);

CREATE TABLE IF NOT EXISTS spend_anomalies (
    anomaly_id INTEGER PRIMARY KEY,
    detected_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    window_start TIMESTAMP NOT NULL,
    window_end TIMESTAMP NOT NULL,
    workflow_name VARCHAR NOT NULL,
    customer_id VARCHAR,
    anomaly_type VARCHAR NOT NULL,
    severity VARCHAR NOT NULL,
    baseline_value DOUBLE NOT NULL,
    observed_value DOUBLE NOT NULL,
    pct_change DOUBLE,
    estimated_waste_usd DOUBLE NOT NULL DEFAULT 0.0,
    sample_trace_id VARCHAR,
    summary_message VARCHAR NOT NULL
);