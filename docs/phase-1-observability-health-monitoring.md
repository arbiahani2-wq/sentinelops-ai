# Phase 1 — Observability & Health Monitoring

**Project:** SentinelIOps
**Phase:** 1
**Status:** Implemented and tested

## 1. Overview

Phase 1 establishes the observability and infrastructure health monitoring foundation of SentinelIOps.

The objective is to build a monitored environment capable of providing reliable infrastructure and application telemetry to the SentinelIOps backend.

The platform uses the OpenTelemetry Demo as a simulated production environment.

OpenTelemetry Collector receives and processes telemetry. Prometheus stores metrics and provides a query API. Grafana visualizes operational indicators.

In parallel, SentinelIOps communicates with Docker Engine to inspect container states and healthcheck results.

The Python backend combines these capabilities through reusable components:

- PrometheusClient
- MetricsCollector
- Metrics data models
- DockerHealthCollector
- Health data models
- HealthEngine

The result is a monitoring foundation capable of collecting metrics, inspecting infrastructure health and producing structured health snapshots.

AI-based diagnosis, anomaly detection and automated remediation belong to subsequent phases.

---
## 2. Objectives and Scope

The main objectives are:

1. Deploy a reproducible microservices monitoring environment.
2. Collect application and infrastructure telemetry.
3. Centralize metrics in Prometheus.
4. Visualize operational indicators in Grafana.
5. Implement asynchronous communication with Prometheus.
6. Normalize metrics into structured Python models.
7. Inspect Docker container health and lifecycle states.
8. Monitor Prometheus scrape targets.
9. Combine Docker and Prometheus observations into a unified HealthSnapshot.
10. Establish a foundation for anomaly detection.

### 2.1 Implemented Components

| Component | Responsibility |
|---|---|
| OpenTelemetry Demo | Simulated production environment |
| OpenTelemetry Collector | Telemetry reception and processing |
| Prometheus | Metrics storage and query API |
| Grafana | Monitoring dashboards |
| PrometheusClient | Asynchronous Prometheus API access |
| MetricsCollector | Metrics retrieval and normalization |
| DockerHealthCollector | Docker container inspection |
| HealthEngine | Consolidated health computation |

All components listed above have been implemented and tested.

---
## 3. System Architecture

The system separates telemetry generation, ingestion, storage, visualization and health evaluation.

### 3.1 Component Responsibilities

**OpenTelemetry Demo:** provides the simulated application workload, including frontend services, backend microservices, databases and supporting infrastructure.

**OpenTelemetry Collector:** receives application telemetry through OTLP and collects infrastructure information through specialized receivers.

**Prometheus:** stores time-series metrics and exposes an HTTP API for instant and range queries.

**Grafana:** connects to Prometheus and visualizes metrics through dashboards.

**SentinelIOps Backend:** consumes Prometheus metrics and inspects Docker containers. It converts external observations into structured Python models.

### 3.2 Separation of Responsibilities

The monitoring infrastructure does not execute remediation operations.

Prometheus and Grafana observe and expose information. SentinelIOps consumes that information and evaluates infrastructure health.

Anomaly detection, AI diagnosis, human approval and remediation are separate responsibilities developed in subsequent phases.

---
## 4. Development Environment

The implementation was developed and tested in the following environment:

| Component | Configuration |
|---|---|
| Host OS | Windows 11 |
| Linux environment | WSL2 / Ubuntu |
| Container runtime | Docker Desktop |
| Docker Engine | 29.9.2 |
| Python | 3.14.4 |
| HTTP client | HTTPX |
| Data validation | Pydantic |
| Configuration | Pydantic Settings |
| Container integration | Docker SDK for Python |
| Metrics backend | Prometheus |
| Visualization | Grafana |
| Testing | Pytest |
| Code quality | Ruff |

### 4.1 Repository Separation

Two repositories are used:

- `sentinelops-ai`: application code, monitoring configurations, deployment overlays and tests.
- `opentelemetry-demo`: upstream microservices demonstration environment.

Custom SentinelIOps configurations are maintained separately from upstream application source code.

This separation reduces coupling and makes future upstream updates easier to manage.

---
## 5. Docker Compose Infrastructure

The deployment combines two Compose files:

- Upstream `compose.yaml` from OpenTelemetry Demo.
- SentinelIOps overlay at `deploy/docker-compose.otel.yaml`.

The overlay customizes the deployment without directly modifying upstream application source code.

### 5.1 Prometheus Service

The overlay configures Prometheus with:

- A custom configuration file.
- Persistent TSDB storage.
- Three-day data retention.
- OTLP receiver support.
- Lifecycle API support.
- A memory limit of 384 MiB.

### 5.2 Grafana Service

Grafana uses persistent storage and automatically provisions its Prometheus datasource.

The overlay:
- Disables public user registration.
- Configures the HTTP port.
- Mounts the Prometheus datasource configuration.
- Applies a memory limit of 400 MiB.

### 5.3 OpenTelemetry Collector

The overlay mounts two SentinelIOps configuration files as read-only files.

The Collector starts with both configurations. The base configuration defines receivers, processors and pipelines. The SentinelIOps overlay adds the Prometheus OTLP HTTP exporter to the metrics pipeline.

### 5.4 Load Generator

Browser-generated traffic is disabled through `LOCUST_BROWSER_TRAFFIC_ENABLED=false`.

The load generator has a memory limit of 512 MiB.

### 5.5 Persistent Volumes

Two named volumes preserve monitoring data:
- `sentinelops-prometheus-data`
- `sentinelops-grafana-data`

---
## 6. OpenTelemetry Collector

### 6.1 Purpose

OpenTelemetry Collector is the telemetry ingestion and processing layer between the demo services and the monitoring backend.

It receives telemetry through OTLP and specialized infrastructure receivers.

The configuration is split into:
- `otelcol-config-base.yaml`: base receivers, processors and pipelines.
- `otelcol-config-sentinelops.yaml`: SentinelIOps-specific Prometheus export configuration.

### 6.2 OTLP Receiver

The OTLP receiver accepts telemetry through:
- gRPC.
- HTTP.

Its endpoints are configured through environment variables for the Collector host and ports.

This allows instrumented services to export telemetry without depending directly on Prometheus.

### 6.3 Infrastructure Receivers

The base configuration includes several specialized receivers:

| Receiver | Responsibility |
|---|---|
| `docker_stats` | Collects Docker container resource statistics |
| `host_metrics` | Collects host CPU, memory, disk and system metrics |
| `http_check` | Checks the frontend proxy endpoint |
| `nginx` | Collects image-provider Nginx metrics |
| `redis` | Collects Valkey resource and command metrics |
| `postgresql` | Collects database performance metrics and events |
| `prometheus/ad` | Scrapes the advertisement service metrics endpoint |
| `file_log/valkey` | Reads and parses Valkey log files |

### 6.4 Docker Stats Receiver

The Docker Stats Receiver connects to Docker Engine through the Docker socket.

It collects container CPU, memory, network, block I/O and uptime information.

The receiver is configured with selected additional metrics to enrich container observability.


### 6.5 OpenTelemetry Processors

Processors transform, enrich or filter telemetry before export.

The current configuration includes:

**Memory Limiter**

Controls Collector memory consumption.

Configuration:
- Check interval: 5 seconds.
- Memory limit: 320 MiB.
- Spike limit: 100 MiB.

These absolute limits were selected to accommodate the WSL2 and Docker Desktop environment.

**Resource Detection**

Uses environment, Docker and system detectors to enrich telemetry with resource attributes.

**Data Sanitization**

The configuration includes processors for:
- Span sanitization.
- Log sanitization.
- Browser event transformation.
- Profile filtering.
- AI telemetry normalization.
- Sensitive attribute redaction.

These processors help improve telemetry consistency and reduce the risk of exposing sensitive information.

The metrics pipeline exports to:
- `debug`: local Collector output.
- `otlp_http/prometheus`: Prometheus ingestion endpoint.

The current overlay extends the metrics pipeline only. Traces, logs and profiles are not exported to Prometheus by this configuration.

---

## 7. Prometheus Configuration

### 7.1 Global Settings

Prometheus uses a 60-second scrape interval and a 60-second rule evaluation interval.

The configuration is stored in `monitoring/prometheus/prometheus.yml`.

### 7.2 OTLP Resource Attributes

Selected resource attributes are promoted to Prometheus labels, including service name, namespace, version, criticality, container name and host name.

This preserves useful service and infrastructure identity for metric queries.

### 7.3 Time-Series Storage

Prometheus uses its TSDB storage with a 30-minute out-of-order time window.

The Docker Compose deployment configures a three-day retention period and a persistent volume.

### 7.4 Scrape Targets and OTLP Ingestion

The Prometheus server directly scrapes its own endpoint at `localhost:9090`.

The advertisement service is scraped by the OpenTelemetry Collector. Application and infrastructure metrics are also delivered to Prometheus through the Collector OTLP HTTP exporter.

### 7.5 HTTP API

The backend uses `/api/v1/query` for instant PromQL queries and `/api/v1/query_range` for range queries.

The Collector sends metrics to `/api/v1/otlp`.

---

## 8. Grafana Monitoring

### 8.1 Prometheus Datasource

Grafana uses a provisioned Prometheus datasource.

Configuration file: `monitoring/grafana/provisioning/datasources/prometheus.yaml`.

The datasource uses the Docker network address `http://prometheus:9090` and is configured as the default datasource.

Provisioning allows Grafana to configure the datasource automatically at startup.

### 8.2 System Overview Dashboard

A Grafana dashboard named `SentinelIOps - System Overview` was created during development.

It contains five panels covering container resource utilization and HTTP application performance.

### 8.3 CPU Usage by Container

PromQL query:
```promql
max by (container_name) (container_cpu_utilization_ratio)
```

Displays CPU utilization grouped by container. It helps identify containers with high CPU consumption and compare resource usage across services.

The Grafana panel uses a percentage-oriented unit. The metric scale must be verified before using it in anomaly detection rules.

### 8.4 Memory Usage by Container

PromQL query:
```promql
max by (container_name) (container_memory_usage_total_bytes) / 1024 / 1024
```

Displays container memory consumption in MiB. It helps identify memory pressure and compare usage across containers.

### 8.5 HTTP Request Rate by Service

PromQL query:
```promql
sum by (service_name) (rate(http_server_request_duration_seconds_count[5m]))
```

Calculates the average HTTP request rate per second over a five-minute window for each service.

---
