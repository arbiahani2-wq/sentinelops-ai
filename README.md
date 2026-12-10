# SentinelIOps

**Intelligent Observability and Supervised AIOps Remediation Platform**

SentinelIOps is a Python-based AIOps project designed to monitor a simulated microservices environment, detect abnormal behavior, support incident diagnosis, and propose controlled remediation actions with human approval.

The project is being developed incrementally. The current implementation includes the observability and health-monitoring foundation (Phase 1) and four anomaly-detection methods with a central detection engine (Phase 2). The AI agents, orchestration, approval workflow, remediation executor and user-facing API/interface are planned for subsequent phases; they must not be considered implemented yet.

## Project goals

SentinelIOps aims to provide an end-to-end supervised AIOps workflow:

1. Observe application and infrastructure behavior.
2. Collect and normalize metrics.
3. Evaluate infrastructure health.
4. Detect abnormal metric behavior.
5. Diagnose incidents and identify probable causes.
6. Generate remediation runbooks.
7. Require explicit human approval before a state-changing operation.
8. Execute only allowlisted remediation actions.
9. Verify whether the remediation resolved the incident.

The long-term architecture contains exactly four AI agents:

- **Anomaly Detector** — interprets detection results and contributes to incident identification.
- **Diagnostician** — investigates an incident and proposes a probable root cause.
- **Runbook Generator** — prepares a structured remediation proposal.
- **Controlled Executor** — performs only approved, predefined actions.

A conventional Python orchestrator coordinates the workflow. It is not a fifth agent.

## Current implementation status

| Phase | Scope | Status |
|---|---|---|
| Phase 1 | Observability, metrics collection and health monitoring | Implemented and tested |
| Phase 2 | Threshold, Z-Score, EWMA and Isolation Forest detection | Implemented and tested |
| Phase 3 | Four AI agents and local LLM integration | Planned |
| Phase 4 | Python orchestration and incident lifecycle | Planned |
| Phase 5 | Human-approved remediation and controlled Docker execution | Planned |
| Phase 6 | FastAPI backend and incident interface | Planned |
| Phase 7 | End-to-end validation, deployment and final demonstration | Planned |

**Validation recorded at the end of Phase 2:** 207 tests passed across the project (63 Phase 1 tests and 144 Phase 2 tests). Ruff checks and formatting checks also passed in the development environment.

## Architecture overview

```mermaid
flowchart TB
    subgraph ENV[Simulated production environment]
        DEMO[OpenTelemetry Demo microservices]
        LOAD[Load generator]
        DEMO <--> LOAD
    end

    DEMO -->|OTLP telemetry| OTEL[OpenTelemetry Collector]
    OTEL -->|OTLP HTTP metrics| PROM[Prometheus]
    PROM --> GRAF[Grafana dashboards]

    subgraph CORE[SentinelIOps Python backend - implemented foundations]
        PC[PrometheusClient]
        MC[MetricsCollector]
        MM[MetricsSnapshot models]
        HC[HealthEngine]
        DC[DockerHealthCollector]
        AD[AnomalyDetectionEngine]
        DET[Threshold / Z-Score / EWMA / Isolation Forest]
    end

    PROM --> PC --> MC --> MM
    PROM --> HC
    DOCKER[Docker Engine] --> DC --> HC
    MM --> AD
    DET --> AD

    AD -. future integration .-> ORCH[Python orchestrator]
    ORCH -.-> AGENTS[Four AI agents]
    AGENTS -.-> APPROVAL[Human approval]
    APPROVAL -.-> EXEC[Controlled remediation]
```

The dotted connections represent planned integration, not current runtime behavior. Phase 1 and Phase 2 currently provide callable Python components; a continuously running backend workflow and API have not yet been implemented.

## Technology stack

| Area | Technologies |
|---|---|
| Development environment | Windows 11, WSL2, Ubuntu |
| Containers | Docker Desktop, Docker Compose |
| Demo environment | OpenTelemetry Demo |
| Telemetry | OpenTelemetry Collector, OTLP |
| Metrics storage/query | Prometheus, PromQL |
| Dashboards | Grafana |
| Backend language | Python 3.14.4 in the development environment |
| Configuration | Pydantic Settings, `.env` |
| Data models | Pydantic |
| HTTP client | HTTPX (asynchronous) |
| Docker integration | Docker SDK for Python |
| Machine learning | scikit-learn (Isolation Forest) |
| Testing | Pytest, pytest-asyncio, pytest-cov |
| Code quality | Ruff |

## Repository structure

```text
sentinelops-ai/
├── deploy/
│   └── docker-compose.otel.yaml
├── docs/
│   ├── phase-1-observability-health-monitoring.md
│   └── phase-2-anomaly-detection.md
├── monitoring/
│   ├── grafana/provisioning/datasources/prometheus.yaml
│   ├── otel/otelcol-config-base.yaml
│   ├── otel/otelcol-config-sentinelops.yaml
│   └── prometheus/prometheus.yml
├── src/sentinelops/
│   ├── agents/                 # Reserved for the four future agents
│   ├── api/                    # Reserved for the future API
│   ├── collectors/
│   │   ├── metrics.py
│   │   └── prometheus.py
│   ├── core/
│   │   └── config.py
│   ├── health/
│   │   ├── docker.py
│   │   └── engine.py
│   ├── ml/
│   │   ├── engine.py
│   │   ├── ewma.py
│   │   ├── isolation_forest.py
│   │   ├── threshold.py
│   │   └── zscore.py
│   ├── models/
│   │   ├── anomaly.py
│   │   ├── detection.py
│   │   ├── health.py
│   │   └── metrics.py
│   └── remediation/            # Reserved for future remediation components
├── tests/unit/
├── .env.example
└── pyproject.toml
```

## Documentation

The project uses one main Markdown document per phase:

- [Phase 1 — Observability & Health Monitoring](docs/phase-1-observability-health-monitoring.md)
- [Phase 2 — Anomaly Detection](docs/phase-2-anomaly-detection.md)

Each phase document explains its objectives, architecture, implementation, configuration, algorithms, tests, observed behavior and limitations.

## Prerequisites

The following tools are required for the current development setup:

- Python 3.12 or later (the implementation was tested with Python 3.14.4).
- Docker Desktop with WSL2 integration enabled.
- WSL2 Ubuntu.
- Git.
- The OpenTelemetry Demo repository.

## Python installation

From the SentinelIOps repository:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
```

Install optional integrations as needed:

```bash
# Docker Engine integration
python -m pip install -e ".[docker]"

# Machine-learning dependency (Isolation Forest)
python -m pip install -e ".[ml]"
```

The `.env.example` file documents the application settings. Copy it to `.env` and adjust values for the local environment. Do not commit real secrets or machine-specific credentials.

## Start the monitoring environment

The OpenTelemetry Demo is maintained in a separate repository. From its root directory, combine the upstream Compose file with the SentinelIOps overlay:

```bash
cd ~/opentelemetry-demo

docker compose \
  -f compose.yaml \
  -f ~/sentinelops-ai/deploy/docker-compose.otel.yaml \
  up -d
```

Inspect the containers:

```bash
docker compose \
  -f compose.yaml \
  -f ~/sentinelops-ai/deploy/docker-compose.otel.yaml \
  ps
```

Development endpoints observed during implementation:

| Service | URL |
|---|---|
| OpenTelemetry Demo frontend | http://localhost:8080 |
| Prometheus | http://localhost:9090 |
| Grafana | http://localhost:3000 |

The actual host ports depend on the Compose environment variables.

## Run quality checks and tests

```bash
ruff check src tests
ruff format --check src tests
pytest -v
```

The complete test suite had **207 passing tests** at the end of Phase 2 in the development environment.

## Safety and design principles

- AI components must not execute arbitrary shell commands.
- Docker actions must be constrained by an explicit allowlist.
- A human approval step is mandatory before remediation actions that change system state.
- Docker socket access is highly privileged; a read-only socket mount does not make Docker API access harmless.
- Health states must distinguish `healthy`, `degraded`, `unhealthy` and `unknown`. A running container without a healthcheck is not automatically healthy.
- Documentation must distinguish implemented capabilities from planned capabilities and known limitations.

## License and attribution

The monitoring environment uses the upstream OpenTelemetry Demo. Consult that project's repository and license for its source code and assets. The SentinelIOps-specific source code and documentation should carry the license selected by the project maintainers; no license is asserted here.
