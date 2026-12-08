# Phase 1 — Observability & Health Monitoring

**Project:** SentinelIOps — Intelligent Observability and Supervised AIOps Remediation Platform  
**Status:** Implemented and tested  
**Scope:** Infrastructure observability, metrics collection, container health inspection and consolidated health evaluation.

---

## 1. Overview

Phase 1 establishes the observability and infrastructure health-monitoring foundation used by the subsequent AIOps components.

The monitored environment is based on the OpenTelemetry Demo, a simulated microservices application. OpenTelemetry Collector receives and processes telemetry. Prometheus stores metrics and exposes a query API. Grafana provides dashboards. The SentinelIOps Python components query Prometheus and inspect Docker containers to produce structured metrics and health snapshots.

The implemented Python components are:

- `PrometheusClient`: asynchronous access to the Prometheus HTTP API.
- `MetricsCollector`: retrieves six metric groups and normalizes them into a `MetricsSnapshot`.
- Metrics models: represent container and service metrics.
- `DockerHealthCollector`: inspects container status and Docker healthcheck information.
- Health models: represent individual checks and consolidated snapshots.
- `HealthEngine`: combines Prometheus target information and Docker health results.

This phase does not implement scheduled background collection, a running API endpoint, anomaly detection, AI diagnosis or remediation. The collectors and engines are reusable Python components invoked by code that is developed in later phases.

## 2. Objectives and scope

### 2.1 Objectives

1. Deploy a reproducible microservices monitoring environment.
2. Collect application and infrastructure telemetry.
3. Centralize metrics in Prometheus.
4. Visualize operational indicators in Grafana.
5. Implement asynchronous communication with Prometheus.
6. Normalize metric responses into typed Python models.
7. Inspect Docker container health and lifecycle states.
8. Monitor Prometheus scrape targets.
9. Combine Docker and Prometheus observations into one `HealthSnapshot`.
10. Establish the input foundation for anomaly detection.

### 2.2 Implemented components

| Component | Responsibility | Status |
|---|---|---|
| OpenTelemetry Demo | Simulated production environment | Deployed and tested locally |
| OpenTelemetry Collector | Telemetry reception and processing | Configured |
| Prometheus | Metrics ingestion, storage and query API | Configured and tested |
| Grafana | Monitoring datasource and dashboard | Configured; dashboard created manually |
| `PrometheusClient` | Asynchronous Prometheus API access | Implemented and unit-tested |
| Metrics models | Typed metric representation | Implemented and unit-tested |
| `MetricsCollector` | Six PromQL queries and normalization | Implemented and unit-tested |
| Health models | Typed health representation | Implemented and unit-tested |
| `DockerHealthCollector` | Docker container inspection | Implemented and unit-tested against simulated clients and real Docker |
| `HealthEngine` | Consolidated health evaluation | Implemented and integration-tested |

## 3. System architecture

### 3.1 High-level architecture

```mermaid
flowchart TB
    subgraph DEMO[OpenTelemetry Demo]
        APP[Microservices]
        DB[Databases and supporting services]
        LOAD[Load generator]
        LOAD --> APP
    end
    APP -->|OTLP telemetry| OTEL[OpenTelemetry Collector]
    DB --> OTEL
    OTEL -->|OTLP HTTP metrics| PROM[Prometheus]
    PROM --> GRAF[Grafana]

    subgraph SENTINEL[SentinelIOps Python components]
        PC[PrometheusClient]
        MC[MetricsCollector]
        MM[MetricsSnapshot models]
        HE[HealthEngine]
        DC[DockerHealthCollector]
    end
    PROM -->|PromQL HTTP API| PC --> MC --> MM
    PROM -->|up instant query| HE
    DOCKER[Docker Engine API] --> DC --> HE
```

### 3.2 Responsibilities

**OpenTelemetry Demo** provides the application workload and supporting infrastructure. Its services generate application traffic and telemetry.

**OpenTelemetry Collector** receives telemetry through OTLP and specialized receivers, applies processors and exports the metrics signal to Prometheus.

**Prometheus** stores time-series metrics and exposes instant and range query endpoints.

**Grafana** queries Prometheus through a provisioned datasource and displays operational metrics.

**SentinelIOps** retrieves selected metrics, validates and normalizes them, inspects Docker health and computes an overall health state.

### 3.3 Separation of responsibilities

Prometheus and Grafana are observation and visualization components. `MetricsCollector` does not detect anomalies; it only retrieves and normalizes measurements. `HealthEngine` evaluates health based on Prometheus targets and Docker inspection data. Remediation is explicitly outside Phase 1.

## 4. Development environment

The environment used during implementation:

| Component | Version or configuration |
|---|---|
| Host OS | Windows 11 |
| Linux environment | WSL2 / Ubuntu |
| Container runtime | Docker Desktop |
| Docker Engine | 29.9.2, observed during integration |
| Python | 3.14.4 |
| HTTP client | HTTPX |
| Validation | Pydantic 2 |
| Settings | Pydantic Settings |
| Docker integration | Docker SDK for Python 7.2.0 |
| Metrics backend | Prometheus |
| Visualization | Grafana |
| Testing | Pytest, pytest-asyncio, pytest-cov |
| Code quality | Ruff |

### 4.1 Repository separation

Two repositories are used:

- `sentinelops-ai`: SentinelIOps source code, deployment overlay, monitoring configuration and tests.
- `opentelemetry-demo`: upstream demonstration services and base Compose configuration.

Custom SentinelIOps configuration is maintained in the SentinelIOps repository. The upstream demo source is kept separate so that project-specific monitoring changes do not become modifications to upstream application code.

## 5. Docker Compose infrastructure

### 5.1 Compose files

The environment combines:

- The upstream `compose.yaml` from `~/opentelemetry-demo`.
- The SentinelIOps overlay at `deploy/docker-compose.otel.yaml`.

Start the environment from the upstream demo directory:

```bash
cd ~/opentelemetry-demo

docker compose \
  -f compose.yaml \
  -f ~/sentinelops-ai/deploy/docker-compose.otel.yaml \
  up -d
```

Inspect the services:

```bash
docker compose \
  -f compose.yaml \
  -f ~/sentinelops-ai/deploy/docker-compose.otel.yaml \
  ps
```

### 5.2 Prometheus service overlay

The overlay configures Prometheus with:

- SentinelIOps Prometheus configuration file.
- Persistent TSDB storage.
- Three-day retention.
- OTLP receiver enabled with `--web.enable-otlp-receiver`.
- Lifecycle endpoint enabled with `--web.enable-lifecycle`.
- A memory limit of 384 MiB.

Important flags:

```text
--config.file=/etc/prometheus/prometheus.yml
--storage.tsdb.path=/prometheus
--storage.tsdb.retention.time=3d
--web.enable-otlp-receiver
--web.enable-lifecycle
```

The host port is provided through `PROMETHEUS_PORT`.

### 5.3 Grafana service overlay

The overlay configures Grafana with persistent storage, datasource provisioning and a 400 MiB memory limit. Public user registration is disabled. The server HTTP port and root URL are configured through environment variables.

### 5.4 OpenTelemetry Collector overlay

The overlay mounts two SentinelIOps configuration files read-only and starts the Collector with both files. It adds a Prometheus OTLP exporter to the metrics pipeline; the base configuration continues to define the receivers, processors and pipeline structure.

### 5.5 Load generator and volumes

Browser-generated traffic is disabled through `LOCUST_BROWSER_TRAFFIC_ENABLED=false`. The overlay limits the load generator to 512 MiB.

Named volumes preserve Prometheus and Grafana data:

- `sentinelops-prometheus-data`
- `sentinelops-grafana-data`

The effective resource and environment configuration is the result of merging the upstream Compose file with the SentinelIOps overlay.

## 6. OpenTelemetry Collector

### 6.1 Purpose and configuration layering

OpenTelemetry Collector is the telemetry ingestion and processing layer between demo services and the monitoring backend.

The configuration is split into:

- `monitoring/otel/otelcol-config-base.yaml`: receivers, processors and pipelines.
- `monitoring/otel/otelcol-config-sentinelops.yaml`: SentinelIOps-specific exporter extension.

The Compose overlay mounts both files and starts the Collector with both `--config` arguments.

### 6.2 OTLP receiver

The OTLP receiver accepts telemetry through gRPC and HTTP. Endpoints are constructed from `OTEL_COLLECTOR_HOST`, `OTEL_COLLECTOR_PORT_GRPC` and `OTEL_COLLECTOR_PORT_HTTP` environment variables. The HTTP receiver includes CORS configuration for the demo's browser instrumentation.

### 6.3 Configured receivers

| Receiver | Purpose and observed configuration |
|---|---|
| `otlp` | Receives application telemetry through gRPC and HTTP. |
| `docker_stats` | Reads Docker statistics through `unix:///var/run/docker.sock`; selected CPU, memory, network, block-I/O and uptime metrics are enabled. |
| `http_check/frontend-proxy` | Performs an HTTP check against the frontend proxy. |
| `nginx` | Collects metrics from the image-provider status endpoint. |
| `redis` | Collects Valkey-compatible Redis metrics from `valkey-cart:6379`; collection interval is 10 seconds. |
| `file_log/valkey` | Reads `/var/log/valkey/valkey.log`, parses timestamps and severity markers and moves the parsed message into the log body. |
| `postgresql` | Collects PostgreSQL performance metrics and query events from the astronomy database. |
| `prometheus/ad` | Scrapes the advertisement service's Prometheus endpoint with a 10-second scrape interval. |
| `host_metrics` | Collects host CPU, memory, disk, filesystem, network, paging, process and system information. |

The Docker Stats Receiver and the Python Docker SDK are separate mechanisms: the former exports telemetry metrics; the latter inspects container state and healthcheck metadata for the HealthEngine.

### 6.4 Processors

**Memory limiter**

The base Collector configuration uses:

```yaml
memory_limiter:
  check_interval: 5s
  limit_mib: 320
  spike_limit_mib: 100
```

These absolute values were selected for the WSL2 and Docker Desktop environment. The configuration comments record that percentage-based memory settings caused a mount-point format issue in this environment. The Compose deployment also configures a Collector memory allocation and `GOMEMLIMIT`; those values should be reviewed together when changing resource limits.

**Resource detection**

The processor uses environment, Docker and system detectors to enrich telemetry with resource attributes. The system detector collects host information such as architecture and CPU model attributes.

**Transformation, filtering and redaction**

The configuration includes processors for span sanitization, log sanitization, browser-event normalization, profile filtering, GenAI telemetry normalization and sensitive attribute redaction. Examples include deleting card CVV values, hashing then removing email attributes, partially masking payment card numbers and blocking sensitive attribute-key patterns.

These transformations are safeguards for the demo telemetry. The preferred security principle remains to avoid collecting sensitive information where possible.

### 6.5 Pipelines and exporters

The base configuration defines four signal pipelines:

| Pipeline | Receivers | Processing | Exporters in effective configuration |
|---|---|---|---|
| Traces | OTLP | Resource detection, memory limiter, span sanitization, GenAI normalization and redaction | Debug and span-metrics connector |
| Metrics | Docker Stats, HTTP check, host metrics, Nginx, OTLP, Redis, PostgreSQL, Prometheus/ad and span metrics | Resource detection and memory limiter | Debug and Prometheus OTLP HTTP (overlay) |
| Logs | Valkey file logs, OTLP and PostgreSQL | Resource detection, memory limiter, log sanitization and browser-event transformation | Debug |
| Profiles | OTLP | Resource detection, profile filtering and memory limiter | Debug |

The SentinelIOps overlay defines:

```yaml
exporters:
  otlp_http/prometheus:
    endpoint: http://prometheus:9090/api/v1/otlp
    tls:
      insecure: true
```

The metrics pipeline exports to both `debug` and `otlp_http/prometheus`. The overlay does not add a corresponding backend exporter for traces, logs or profiles. As configured, the SentinelIOps Prometheus query path is metrics-centric; trace and log diagnosis is not implemented in this phase.

## 7. Prometheus configuration

Configuration file: `monitoring/prometheus/prometheus.yml`.

### 7.1 Global intervals

```yaml
global:
  scrape_interval: 60s
  evaluation_interval: 60s
```

The Prometheus server uses a 60-second global scrape interval and a 60-second rule evaluation interval. The separate `prometheus/ad` receiver inside the Collector uses a 10-second scrape interval for the advertisement service.

### 7.2 OTLP resource attributes

The Prometheus OTLP configuration retains identifying resource attributes and promotes selected attributes to labels. The configured attributes include service instance ID, service name, namespace, version, criticality, deployment environment, host name, container name, server address and server port.

This preserves resource identity for service- and infrastructure-oriented PromQL queries.

### 7.3 TSDB configuration

The Prometheus configuration allows a 30-minute out-of-order time window:

```yaml
storage:
  tsdb:
    out_of_order_time_window: 30m
```

The Compose overlay separately configures three-day retention and a persistent data volume.

### 7.4 Scrape targets and OTLP ingestion

The Prometheus server directly scrapes its own endpoint at `localhost:9090`. Application and infrastructure metrics are also exported by OpenTelemetry Collector through the Prometheus OTLP receiver. The advertisement service is scraped by the Collector's `prometheus/ad` receiver.

Therefore, `up` on the Prometheus server does not enumerate every application service whose metrics arrive through OTLP.

### 7.5 HTTP endpoints

| Endpoint | Use |
|---|---|
| `/api/v1/query` | Instant PromQL queries, used by the backend. |
| `/api/v1/query_range` | Range PromQL queries, supported by the client. |
| `/api/v1/otlp` | OTLP metric ingestion endpoint used by the Collector exporter. |

## 8. Grafana monitoring

### 8.1 Datasource provisioning

File: `monitoring/grafana/provisioning/datasources/prometheus.yaml`.

The provisioned datasource is named `Prometheus`, has UID `webstore-metrics`, uses the Prometheus type, is the default datasource and connects to `http://prometheus:9090` through Grafana's proxy access mode. Its configured time interval is 60 seconds.

Provisioning makes datasource configuration reproducible at Grafana startup.

### 8.2 System Overview dashboard

A dashboard named **SentinelIOps - System Overview** was created manually during development. It contains five panels. A dashboard JSON/provisioning file was not present in the audited repository tree, so the dashboard itself is not yet reproducible solely from a fresh Git checkout.

### 8.3 CPU usage by container

```promql
max by (container_name) (
  container_cpu_utilization_ratio
)
```

Displays the CPU utilization metric grouped by container. The panel was configured with a percentage-oriented Grafana unit. Grafana unit formatting does not change the raw Prometheus value; metric scaling must be verified end-to-end before configuring anomaly thresholds.

### 8.4 Memory usage by container

```promql
max by (container_name) (
  container_memory_usage_total_bytes
) / 1024 / 1024
```

Converts bytes to MiB and displays memory usage by container.

### 8.5 HTTP request rate by service

```promql
sum by (service_name) (
  rate(http_server_request_duration_seconds_count[5m])
)
```

Computes the per-second request rate per service over a five-minute rate window.

### 8.6 HTTP error rate by service

The query calculates the percentage of HTTP 5xx responses:

```promql
(
  sum by (service_name) (
    rate(http_server_request_duration_seconds_count{
      http_response_status_code=~"5.."
    }[5m])
  )
  or on (service_name)
  (
    0 * sum by (service_name) (
      rate(http_server_request_duration_seconds_count[5m])
    )
  )
)
/
clamp_min(
  sum by (service_name) (
    rate(http_server_request_duration_seconds_count[5m])
  ),
  1e-9
)
* 100
```

The query supplies a zero numerator for services without a 5xx series and clamps the denominator to avoid division by zero.

### 8.7 HTTP P95 latency by service

```promql
histogram_quantile(
  0.95,
  sum by (service_name, le) (
    rate(http_server_request_duration_seconds_bucket[15m])
  )
) * 1000
```

The query estimates the 95th percentile latency over a 15-minute rate window and converts seconds to milliseconds.

**Histogram limitation:** the inspected frontend histogram had a highest finite bucket at 10 seconds. When the quantile calculation reaches the `+Inf` bucket, the displayed 10,000 ms must not be interpreted as an exact P95. It indicates that the percentile has reached or exceeded the highest finite bucket boundary; the precise value above that boundary is not observable from the current bucket layout.

## 9. Python project configuration

### 9.1 Packaging

The project uses a `src/` layout and setuptools build backend. The package is named `sentinelops-ai`, version `0.1.0`, and declares Python `>=3.12`.

### 9.2 Core dependencies

| Package | Role |
|---|---|
| `fastapi` | API framework dependency for a later phase; no application endpoint is implemented in Phase 1. |
| `uvicorn[standard]` | ASGI server dependency for a later phase. |
| `httpx` | Asynchronous HTTP requests to Prometheus. |
| `pydantic` | Typed models and data validation. |
| `pydantic-settings` | Environment-driven application settings. |
| `python-dotenv` | `.env` file support. |

### 9.3 Optional dependencies

- `docker`: Docker SDK for Python.
- `ml`: scikit-learn, used by Phase 2 Isolation Forest.
- `dev`: Pytest, pytest-asyncio, pytest-cov and Ruff.

### 9.4 Installation

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev]"
python -m pip install -e ".[docker]"
```

The ML optional dependency is installed for Phase 2:

```bash
python -m pip install -e ".[ml]"
```

## 10. Application configuration

File: `src/sentinelops/core/config.py`.

The `Settings` class extends Pydantic `BaseSettings` and reads `.env` using UTF-8 encoding. Unknown environment keys are ignored by `extra="ignore"`. `get_settings()` is decorated with `lru_cache` so settings are instantiated once per process unless the cache is explicitly cleared.

| Setting | Default | Purpose |
|---|---|---|
| `app_name` | `SentinelIOps` | Application name |
| `environment` | `development` | Runtime environment |
| `log_level` | `INFO` | Logging level setting |
| `prometheus_url` | `http://localhost:9090` | Prometheus base URL |
| `prometheus_timeout_seconds` | `10.0` | HTTP timeout |

The committed `.env.example` should contain safe defaults only. The local `.env` file is ignored by Git and must not contain values intended for publication.

## 11. Prometheus HTTP client

File: `src/sentinelops/collectors/prometheus.py`.

### 11.1 Purpose and interface

`PrometheusClient` wraps the Prometheus HTTP API with an asynchronous `httpx.AsyncClient`.

Constructor parameters:

- `base_url`: optional override for the configured Prometheus URL.
- `timeout_seconds`: optional timeout override.
- `transport`: optional HTTPX transport, primarily useful for tests.

The base URL is normalized by removing a trailing slash. If no explicit value is supplied, settings from `get_settings()` are used.

### 11.2 Instant query

`query(expression)` calls `/api/v1/query` with the expression as the `query` parameter. It is used for point-in-time PromQL evaluations.

Example:

```python
async with PrometheusClient() as client:
    result = await client.query("up")
```

### 11.3 Range query

`query_range(expression, start, end, step)` calls `/api/v1/query_range`. It accepts string or numeric start/end values and a Prometheus step string.

### 11.4 Response validation and errors

The shared `_get_data` method:

1. Rejects an empty or non-string PromQL expression.
2. Sends the HTTP GET request.
3. Raises on HTTP status errors.
4. Parses the JSON response.
5. Requires a dictionary payload with `status == "success"`.
6. Requires the `data` field to be a dictionary.
7. Returns the validated `data` object.

Failures are represented by `PrometheusClientError`, except an empty expression, which raises `ValueError`.

| Failure | Result |
|---|---|
| Empty expression | `ValueError` |
| Timeout | `PrometheusClientError` |
| HTTP status error | `PrometheusClientError` including status code |
| Connection/HTTP error | `PrometheusClientError` |
| Invalid JSON or unsuccessful API response | `PrometheusClientError` |
| Invalid `data` format | `PrometheusClientError` |

### 11.5 Lifecycle and testability

The client implements `close()`, `__aenter__()` and `__aexit__()` so the underlying HTTP connection pool is closed reliably. The optional HTTPX transport enables deterministic tests using `httpx.MockTransport` without a running Prometheus server.

## 12. Metrics data models

File: `src/sentinelops/models/metrics.py`.

All three models use `ConfigDict(extra="forbid")`, rejecting unexpected fields.

### 12.1 `ContainerMetrics`

Represents resource-utilization measurements for one container.

| Field | Type | Unit/meaning |
|---|---|---|
| `cpu_utilization_ratio` | `float | None` | CPU utilization metric as returned by Prometheus |
| `memory_usage_bytes` | `float | None` | Current memory use in bytes |
| `memory_limit_bytes` | `float | None` | Memory limit in bytes |

All measurements are optional because a Prometheus query may not return every measurement for every container.

### 12.2 `ServiceMetrics`

Represents HTTP service-performance measurements.

| Field | Type | Unit/meaning |
|---|---|---|
| `request_rate_per_second` | `float | None` | Requests per second |
| `error_rate_percent` | `float | None` | HTTP 5xx percentage |
| `latency_p95_ms` | `float | None` | P95 latency in milliseconds |

### 12.3 `MetricsSnapshot`

Represents a timestamped collection containing two dictionaries:

- `containers`: container name to `ContainerMetrics`.
- `services`: service name to `ServiceMetrics`.

`collected_at` defaults to the current UTC time. Both dictionaries default to empty mappings.

Conceptual structure:

```text
MetricsSnapshot
├── collected_at
├── containers
│   ├── checkout -> ContainerMetrics
│   └── frontend -> ContainerMetrics
└── services
    ├── checkout -> ServiceMetrics
    └── frontend -> ServiceMetrics
```

## 13. MetricsCollector

File: `src/sentinelops/collectors/metrics.py`.

### 13.1 Responsibilities

`MetricsCollector` retrieves six metric groups and normalizes them into one `MetricsSnapshot`.

It receives a dependency implementing the `PrometheusQueryClient` protocol. This keeps the collector independent of a specific HTTP implementation and allows fake clients in tests.

### 13.2 Concurrent execution

All six instant queries are launched using `asyncio.gather`. This reduces the latency compared with issuing each query sequentially. If the query group raises an exception, the collector wraps it in `MetricsCollectorError`; the current implementation does not return a partial snapshot.

### 13.3 Query catalogue

**CPU by container**

```promql
max by (container_name) (
  container_cpu_utilization_ratio
)
```

**Memory usage by container**

```promql
max by (container_name) (
  container_memory_usage_total_bytes
)
```

**Memory limit by container**

```promql
max by (container_name) (
  container_memory_usage_limit_bytes
)
```

**HTTP request rate by service**

```promql
sum by (service_name) (
  rate(http_server_request_duration_seconds_count[5m])
)
```

**HTTP 5xx error percentage by service**

The collector divides the 5xx request rate by the total request rate and multiplies by 100. It uses a zero fallback for services with no 5xx series and `clamp_min(..., 1e-9)` to avoid division by zero.

**HTTP P95 latency by service**

```promql
histogram_quantile(
  0.95,
  sum by (service_name, le) (
    rate(http_server_request_duration_seconds_bucket[15m])
  )
) * 1000
```

The 15-minute range is used for the histogram rate; the result is converted from seconds to milliseconds.

### 13.4 Vector normalization

`_extract_vector(data, label_name)` converts an instant-vector result to a mapping from the selected identifying label to a floating-point value.

It validates:

- `result` is a list.
- Each series is a dictionary.
- `metric` labels are a dictionary.
- `value` is a two-element list.
- The expected identifying label exists and is a non-empty string.
- The sample value converts to a float.
- The numeric value is finite (`NaN` and infinity are rejected).

Parsing errors raise `MetricsCollectorError` rather than silently inserting malformed measurements.

### 13.5 Snapshot assembly

Container names are built from the union of names returned by CPU, memory and memory-limit queries. Service names are built from the union returned by request-rate, error-rate and P95 queries. Missing individual metrics become `None`. Names are sorted before dictionary construction to keep output ordering predictable.

## 14. Health data models

File: `src/sentinelops/models/health.py`.

### 14.1 `HealthStatus`

Four states are supported:

| State | Meaning |
|---|---|
| `healthy` | A positive health result is available. |
| `degraded` | A component is transitional or degraded. |
| `unhealthy` | A failure has been detected. |
| `unknown` | Available information is insufficient to assert health. |

### 14.2 `HealthCheck`

Represents one component check. Fields:

- `status`: defaults to `UNKNOWN`.
- `message`: optional human-readable explanation.
- `checked_at`: current UTC timestamp by default.
- `details`: optional structured data, defaulting to an empty dictionary.

The details value supports strings, integers, floats, booleans and null values.

### 14.3 `HealthSnapshot`

Represents a complete health evaluation. It contains:

- `collected_at`: UTC collection timestamp.
- `overall_status`: defaults to `UNKNOWN`.
- `components`: mapping of component identifiers to `HealthCheck` objects.

Both models reject unexpected fields.

## 15. DockerHealthCollector

File: `src/sentinelops/health/docker.py`.

### 15.1 Purpose and design

`DockerHealthCollector` retrieves container inspection data from Docker Engine through an injected Docker-compatible client. Protocols (`DockerClient`, `DockerContainerManager` and `DockerContainer`) describe the interface expected by the collector and make it straightforward to supply fake implementations in unit tests.

The collector is read-only: it lists and inspects containers; it does not start, stop, restart or modify them.

### 15.2 Container inspection

The collector calls:

```python
client.containers.list(all=True, sparse=False)
```

It includes stopped containers and requests full inspection attributes. For each container it reads:

- `State.Status`.
- `State.Health.Status`, when present.
- `State.OOMKilled`.
- `Config.Healthcheck.Test`.
- `RestartCount`.

The output key is `container:<container-name>` and the value is a `HealthCheck`.

### 15.3 Status mapping

| Docker observation | SentinelIOps status | Interpretation |
|---|---|---|
| Running and health status `healthy` | HEALTHY | Docker healthcheck passes. |
| Running and health status `unhealthy` | UNHEALTHY | Docker healthcheck is failing. |
| Running and health status `starting` | DEGRADED | Healthcheck has not completed successfully yet. |
| Running without a health result | UNKNOWN | No positive application-health assertion is available. |
| Restarting | DEGRADED | Container is in a restart transition. |
| Paused | DEGRADED | Container is paused. |
| Exited, dead, created or removing | UNHEALTHY | Container is not in a normal running state. |
| `OOMKilled == true` | UNHEALTHY | Docker reports an out-of-memory kill. |
| Any other state | UNKNOWN | The state is not explicitly mapped. |

A running container without a healthcheck is intentionally not declared healthy. Process existence and application readiness are different conditions.

### 15.4 Additional details

Each check includes:

- Docker status.
- Health status, or `None` if absent.
- Whether a healthcheck command is configured.
- Restart count.
- OOM-kill flag.

A healthcheck is considered configured when its `Test` is a non-empty list whose first element is not `NONE`.

### 15.5 Errors

Docker API errors are wrapped in `DockerHealthCollectorError`. Invalid inspection structures are also rejected. The collector does not silently classify malformed inspection data as healthy.

## 16. HealthEngine

File: `src/sentinelops/health/engine.py`.

### 16.1 Purpose

`HealthEngine` combines two independent sources:

1. Prometheus target state, using the instant query `up`.
2. Docker container health, when a Docker collector is supplied.

It returns a single `HealthSnapshot` containing each component check and an overall status.

### 16.2 Prometheus target checks

The engine queries:

```promql
up
```

It validates each returned series and requires non-empty `job` and `instance` labels plus a two-element sample. The sample value must be a finite numeric value equal to `0` or `1`.

Component identifiers use:

```text
target:<job>:<instance>
```

A target with `up == 1` is healthy; a target with `up == 0` is unhealthy.

The separate `prometheus` component is healthy when the API query succeeds and returns at least one target. If the query succeeds but returns no targets, the Prometheus component is marked degraded. If the query or response validation fails, it is marked unhealthy.

This check is based on the `up` query; it is not a separate request to Prometheus's `/-/healthy` endpoint.

### 16.3 Docker collection and asynchronous behavior

The Docker collector is optional. When provided, its synchronous `collect()` method is run through `asyncio.to_thread(...)`. This avoids executing the synchronous Docker SDK operation directly on the event-loop thread.

If Docker collection fails, the engine adds a `docker` component with `UNKNOWN` status and a message describing the collection failure. Prometheus evaluation remains available.

If Prometheus fails, the engine records Prometheus as `UNHEALTHY` and still attempts Docker collection when configured.

### 16.4 Overall status precedence

The engine calculates the overall status using this precedence:

1. Any `UNHEALTHY` component -> overall `UNHEALTHY`.
2. Otherwise, any `DEGRADED` component -> overall `DEGRADED`.
3. Otherwise, any `UNKNOWN` component -> overall `UNKNOWN`.
4. Otherwise -> overall `HEALTHY`.
5. An empty component mapping -> `UNKNOWN`.

This ordering ensures that a known failure is not hidden by healthy or unknown components.

## 17. End-to-end data flow

### 17.1 Metrics path

```mermaid
sequenceDiagram
    participant Demo as OpenTelemetry Demo
    participant OTel as OpenTelemetry Collector
    participant Prom as Prometheus
    participant Client as PrometheusClient
    participant Collector as MetricsCollector
    participant Models as MetricsSnapshot

    Demo->>OTel: OTLP application telemetry
    OTel->>OTel: Receive and process metrics
    OTel->>Prom: OTLP HTTP export
    Client->>Prom: Six instant PromQL queries
    Prom-->>Client: Query responses
    Client-->>Collector: Validated response data
    Collector->>Collector: Parse vectors and normalize labels
    Collector->>Models: Construct container and service models
```

### 17.2 Health path

```mermaid
sequenceDiagram
    participant Engine as HealthEngine
    participant Prom as PrometheusClient
    participant DockerCollector as DockerHealthCollector
    participant Docker as Docker Engine
    participant Snapshot as HealthSnapshot

    Engine->>Prom: Query up
    Prom-->>Engine: Target states
    Engine->>DockerCollector: Collect container checks
    DockerCollector->>Docker: List and inspect containers
    Docker-->>DockerCollector: State, health, restarts and OOM data
    DockerCollector-->>Engine: HealthCheck mapping
    Engine->>Engine: Merge checks and calculate precedence
    Engine->>Snapshot: Build consolidated snapshot
```

## 18. Testing strategy

### 18.1 Principles

Unit tests isolate business logic from external services. HTTPX `MockTransport` tests Prometheus HTTP behavior. Fake Prometheus and Docker clients test parsing and state mapping without requiring live infrastructure. In addition, the Docker and Prometheus integrations were exercised against the local real environment.

### 18.2 Phase 1 test modules

| Test file | Main coverage | Tests |
|---|---|---:|
| `test_prometheus_client.py` | Instant/range queries, HTTP errors, timeouts, connection errors, invalid JSON and API payloads | 10 |
| `test_metrics_models.py` | Metric model validation, defaults, nested values and UTC timestamp | 7 |
| `test_metrics_collector.py` | Six-query snapshot, concurrency, vector parsing and invalid samples | 10 |
| `test_health_models.py` | Health enums, defaults, nested models and invalid fields | 9 |
| `test_health_engine.py` | Prometheus target states, empty results, malformed responses and failures | 12 |
| `test_docker_health_collector.py` | Docker health states, restart count, OOM and API errors | 10 |
| `test_health_engine_integration.py` | Prometheus/Docker merging and status precedence | 5 |
| **Total** | | **63** |

### 18.3 Commands

```bash
pytest -v tests/unit/test_prometheus_client.py
pytest -v tests/unit/test_metrics_models.py
pytest -v tests/unit/test_metrics_collector.py
pytest -v tests/unit/test_health_models.py
pytest -v tests/unit/test_health_engine.py
pytest -v tests/unit/test_docker_health_collector.py
pytest -v tests/unit/test_health_engine_integration.py
```

Run all quality checks:

```bash
ruff check src tests
ruff format --check src tests
pytest -v
```

## 19. Installation and usage

### 19.1 Python environment

```bash
cd ~/sentinelops-ai
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev]"
python -m pip install -e ".[docker]"
```

### 19.2 Start demo infrastructure

```bash
cd ~/opentelemetry-demo

docker compose \
  -f compose.yaml \
  -f ~/sentinelops-ai/deploy/docker-compose.otel.yaml \
  up -d
```

### 19.3 Inspect containers

```bash
docker ps --format "table {{.Names}}\t{{.Status}}"
```

### 19.4 Query Prometheus

```python
import asyncio
from sentinelops.collectors.prometheus import PrometheusClient

async def main():
    async with PrometheusClient() as client:
        print(await client.query("up"))

asyncio.run(main())
```

### 19.5 Collect metrics

```python
import asyncio
from sentinelops.collectors.metrics import MetricsCollector
from sentinelops.collectors.prometheus import PrometheusClient

async def main():
    async with PrometheusClient() as client:
        snapshot = await MetricsCollector(client).collect()
        print(snapshot.model_dump_json(indent=2))

asyncio.run(main())
```

### 19.6 Collect consolidated health

```python
import asyncio
import docker

from sentinelops.collectors.prometheus import PrometheusClient
from sentinelops.health.docker import DockerHealthCollector
from sentinelops.health.engine import HealthEngine

async def main():
    docker_client = docker.from_env()
    try:
        docker_collector = DockerHealthCollector(docker_client)
        async with PrometheusClient() as prometheus_client:
            engine = HealthEngine(prometheus_client, docker_collector)
            snapshot = await engine.collect()
            print(snapshot.model_dump_json(indent=2))
    finally:
        docker_client.close()

asyncio.run(main())
```

The examples are direct Python usage of the implemented components. They are not FastAPI endpoints; a continuous service/API wrapper is planned for a later phase.

## 20. Observed infrastructure results

### 20.1 Container inventory

During the recorded integration session, Docker returned 22 containers, including frontend, frontend-proxy, checkout, cart, product-catalog, recommendation, payment, shipping, currency, email, ad, image-provider, flagd, astronomy-db, valkey-cart, load-generator, OpenTelemetry Collector, Prometheus, Grafana, telemetry-docs, flagd-ui and quote.

### 20.2 Prometheus target observations

The `up` query returned two scrape-target series in the observed setup:

- `ad:ad:9465`
- `prometheus:localhost:9090`

Both returned `up = 1`. This does not mean that only two application services are instrumented: most application telemetry is delivered to Prometheus through OTLP rather than through a separate Prometheus scrape target per service.

### 20.3 Docker health observations

At the time of the integration run:

| State | Containers |
|---|---:|
| Healthy | 16 |
| Unhealthy | 1 |
| Unknown | 5 |
| **Total** | **22** |

`checkout` was unhealthy. Five running containers lacked a usable Docker healthcheck result and were therefore unknown, not automatically healthy.

### 20.4 Consolidated result

The real HealthEngine integration produced an overall `unhealthy` snapshot because Checkout's Docker healthcheck was failing. Prometheus API connectivity and both returned targets were healthy.

## 21. Known issues and troubleshooting

### 21.1 Checkout container unhealthy

During investigation, Checkout was observed with:

| Indicator | Observed value |
|---|---:|
| Container process | Running (`./checkout`) |
| Docker health status | Unhealthy |
| Consecutive failures | 52 at the time inspected |
| Healthcheck port | 5050 |
| Restart count | 1 |
| OOMKilled | false |
| CPU from `docker stats` | Approximately 95.15% at one observation |
| Memory use | 15.48 MiB |
| Memory limit | 20 MiB |

The healthcheck command was:

```text
/bin/grpc_health_probe -addr=:5050
```

It timed out. A direct probe to `127.0.0.1:5050` also failed. `docker top checkout` showed that the `./checkout` process existed, but that alone did not prove that the gRPC server was listening.

The effective upstream Compose configuration contained a 20 MB memory limit and `GOMEMLIMIT=16MiB`. High CPU and tight memory settings were plausible contributors, but the collected evidence did not prove the root cause. No remediation was performed as part of Phase 1.

### 21.2 Running is not healthy

A container can be running while its application healthcheck fails. The Docker collector therefore uses the healthcheck result when available, rather than assuming that a running process means the service is operational.

### 21.3 Unknown container health

A container without a configured Docker healthcheck has no Docker-provided application-health result. It is classified as `unknown`. Future active HTTP or gRPC probes may provide additional evidence for components such as Grafana, Prometheus, OpenTelemetry Collector, Cart and Flagd.

### 21.4 Histogram bucket limit

The current frontend histogram has a top finite bucket at 10 seconds. A 10,000 ms P95 graph value is a bucket-boundary limitation, not necessarily an exact percentile. Consider changing histogram bucket configuration if finer tail-latency analysis is required.

### 21.5 `up` target coverage

The Prometheus `up` metric describes scrape targets, not all OTLP-instrumented services. Use service metrics or dedicated health probes for application-level availability.

## 22. Security considerations

### 22.1 Environment files

The local `.env` file is excluded from Git. Do not commit passwords, tokens or other secrets. Use placeholders in `.env.example`.

### 22.2 Docker socket access

OpenTelemetry Collector's Docker Stats Receiver accesses the Docker socket. A read-only bind mount protects the mount from filesystem writes but does not make Docker API access equivalent to an unprivileged metrics endpoint. Docker socket access can expose powerful host-level control. Keep access restricted and review privileges before production deployment.

The future Controlled Executor must use explicit allowlisted operations. The LLM must not receive unrestricted Docker socket or shell access.

### 22.3 Telemetry redaction

The Collector configuration includes transformations for known sensitive attributes and a broader redaction safety net. The preferred approach is to avoid collecting sensitive data in the first place.

### 22.4 Network and authentication

The current stack is a local development environment. Production deployment requires deliberate network exposure, authentication, authorization and TLS configuration for monitoring interfaces and APIs.

## 23. Current limitations

The following are not implemented in Phase 1:

1. FastAPI health or metrics endpoints.
2. Scheduled/background collection loop.
3. Persistent metrics history inside SentinelIOps.
4. Active service-specific health probes for containers without Docker healthchecks.
5. Trace or log query integration for incident diagnosis.
6. Automatic incident creation.
7. AI-based diagnosis or remediation.
8. Version-controlled Grafana dashboard JSON provisioning.
9. Production authentication and authorization.

## 24. Future improvements

- Add active HTTP health probes for Grafana, Prometheus and selected application services.
- Add gRPC probes where service health protocols are available.
- Version-control the Grafana dashboard JSON.
- Review histogram buckets for P95 analysis.
- Improve partial metrics collection behavior and error reporting.
- Introduce a service health policy registry.
- Expose metrics and health snapshots through FastAPI in a later phase.
- Add structured logging and persistence for historical observations.
- Review Docker privileges and network controls for production deployments.

## 25. Phase completion summary

Phase 1 provides the observability and infrastructure-health foundation for SentinelIOps.

Implemented capabilities:

- OpenTelemetry telemetry ingestion and processing.
- Prometheus OTLP metrics ingestion and PromQL querying.
- Grafana Prometheus datasource and manually created dashboard.
- Asynchronous Prometheus client.
- Structured container and service metrics models.
- Concurrent metrics retrieval and normalization.
- Docker container state and healthcheck inspection.
- Prometheus scrape-target evaluation.
- Consolidated health snapshot and overall-status calculation.

**Recorded validation:** 63 Phase 1 unit and integration tests passed. Prometheus connectivity was checked against the real service, Docker SDK connectivity was verified against Docker Engine 29.9.2, all 22 containers were inspected and a real combined HealthSnapshot was generated.
