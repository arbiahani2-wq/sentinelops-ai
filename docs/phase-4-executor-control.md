# Phase 4 — Executor-Control

**Project:** SentinelOps — Intelligent Observability and Supervised AIOps Remediation Platform  
**Agent:** Agent 4 — Executor-Control  
**Status:** Implemented and covered by unit and integration tests  
**Scope:** Controlled execution of eligible runbook actions, explicit human approval, execution reporting and post-execution infrastructure-health verification.

> **Safety note:** Executor-Control is optional and disabled by default in the orchestrator. `DRY_RUN` is the default execution mode. The repository does not register a real action executor by default. Enabling `LIVE` requires explicitly configured trusted actions, executors, an approval gate and a post-execution health provider. The current in-memory approval replay protection is not durable across process restarts; this implementation should not be described as production-ready without additional operational controls.

---

## 1. Overview

Executor-Control is the fourth agent in the SentinelOps pipeline. It receives the runbooks produced by Agent 3 — Runbook Generator — and coordinates two responsibilities:

1. Execute eligible remediation or rollback actions under explicit safety controls.
2. Verify the health of affected infrastructure after successful live execution.

Executor-Control does not interpret anomalies or invent remediation procedures. It consumes the structured runbooks generated earlier in the pipeline.

The implementation separates the execution policy from the concrete operation:

- `ActionRegistry` defines which action references are trusted.
- `ExecutorRegistry` associates trusted action references with explicit executor implementations.
- `ApprovalGate` validates human decisions for protected operations.
- `ExecutionEngine` validates and executes or simulates eligible steps.
- `PostExecutionVerifier` checks infrastructure health after successful live actions.
- `ExecutorControlAgent` coordinates the execution engine and verifier.

The execution engine itself does not contain shell commands or infrastructure-specific operation code. Concrete behavior is provided by injected executors implementing the `ActionExecutor` protocol.

## 2. Architecture

### 2.1 Main components

| Component | File | Responsibility |
|---|---|---|
| Executor-Control Agent | `src/sentinelops/agents/executor_control.py` | Coordinates execution and post-execution verification |
| Action Registry | `src/sentinelops/remediation/action_registry.py` | Allowlist of trusted action references |
| Executor Registry | `src/sentinelops/remediation/executor_registry.py` | Maps trusted action references to executor implementations |
| Approval Gate | `src/sentinelops/remediation/approval_gate.py` | Validates and consumes human approval decisions |
| Execution Engine | `src/sentinelops/remediation/execution_engine.py` | Validates runbooks and performs DRY_RUN or LIVE execution |
| Post-Execution Verifier | `src/sentinelops/remediation/post_execution_verifier.py` | Collects health observations and evaluates post-execution state |

### 2.2 Execution workflow

```mermaid
flowchart TD
    A[Runbooks from Agent 3] --> B[Executor-Control Agent]
    B --> C[Execution Engine]
    C --> D{Runbook eligible?}
    D -->|No| X[Blocked result]
    D -->|Yes| E{Step type}
    E -->|Observation / Verification / Post-check| S[Skipped: no action executed]
    E -->|Remediation / Rollback| F[Validate trusted action]
    F --> G{Action registered?}
    G -->|No| X
    G -->|Yes| H{Executor available?}
    H -->|No| X
    H -->|Yes| I{Execution mode}
    I -->|DRY_RUN| J[Record simulated action; do not invoke executor]
    I -->|LIVE| K[Approval Gate]
    K -->|Missing / invalid / rejected| L[Pending, rejected or blocked result]
    K -->|Approved or not required| M[Invoke registered executor]
    M --> N[Execution Report]
    J --> N
    L --> N
    X --> N
    S --> N
    N --> O{LIVE mode?}
    O -->|No| P[Executor-Control Report]
    O -->|Yes| Q[Post-Execution Verifier]
    Q --> R[Verification Report]
    R --> P
```

### 2.3 Boundaries

Executor-Control is a policy and coordination layer, not an unrestricted automation shell.

- Only `REMEDIATION` and `ROLLBACK` steps are executable by the engine.
- Observation, verification and post-check steps are recorded as skipped by the execution engine; they are not run as commands by Agent 4.
- A runbook must be in `READY_FOR_REVIEW` status and have no blockers before any action in it can be considered.
- An executable step must reference a trusted action.
- A trusted action must have an explicitly registered executor before it can be executed.
- A protected live action requires a matching human approval decision.
- Live mode requires a post-execution verifier.

## 3. Action Registry

**File:** `src/sentinelops/remediation/action_registry.py`

`ActionRegistry` is the allowlist of action references that the system considers trusted.

### 3.1 `ActionDefinition`

Each registered action is represented by an immutable `ActionDefinition`:

| Field | Meaning |
|---|---|
| `action_ref` | Stable reference used by a runbook step |
| `description` | Non-empty description of the trusted action |

The action reference must match the pattern `^[a-z0-9_.-]{1,128}$`. Empty descriptions and duplicate action references are rejected.

### 3.2 Validation behavior

`ActionRegistry.validate_step()` applies these rules:

- A `REMEDIATION` or `ROLLBACK` step must contain an `action_ref`.
- Any supplied `action_ref` must be present in the trusted registry.
- Observation or verification steps may omit an action reference.
- An unregistered action causes validation to fail.

`validate_steps()` applies the same validation to every step in a runbook.

The registry stores action definitions and metadata only. It does not execute operations.

## 4. Executor Registry

**File:** `src/sentinelops/remediation/executor_registry.py`

`ExecutorRegistry` maps trusted action references to concrete executor implementations.

### 4.1 Executor interface

An executor must implement the asynchronous interface:

```python
class ActionExecutor(Protocol):
    async def execute(
        self,
        request: ExecutionRequest,
    ) -> ExecutorOutcome:
        ...
```

An executor receives an `ExecutionRequest` and returns an `ExecutorOutcome`.

### 4.2 Execution request

`ExecutionRequest` carries the identity of the operation:

| Field | Purpose |
|---|---|
| `execution_id` | Identifies the complete execution request |
| `runbook_id` | Identifies the originating runbook |
| `step_id` | Identifies the runbook step |
| `action_ref` | Identifies the trusted action |
| `intent_fingerprint` | SHA-256 fingerprint of the action intent |

The executor receives a bounded request object rather than an arbitrary command string from a runbook.

### 4.3 Executor outcome

`ExecutorOutcome` contains:

- `succeeded`: whether the executor reports success.
- `output_summary`: optional human-readable outcome summary.
- `error`: optional failure description.

A successful outcome cannot include an error. A failed outcome must include a non-empty error description.

### 4.4 Registration rules

An executor can be registered only when:

- Its `action_ref` is already present in the `ActionRegistry`.
- It exposes a callable `execute` method.
- No executor has already been registered for that action reference.

The registry rejects executors for untrusted actions and duplicate executor registrations. It does not create executors automatically.

**Default behavior:** the factory creates an empty `ExecutorRegistry` unless an `executors` mapping is explicitly supplied. Therefore, a trusted action without a registered executor remains unavailable and is blocked by the execution engine.

## 5. Approval Gate

**File:** `src/sentinelops/remediation/approval_gate.py`

The `ApprovalGate` validates a human decision before the execution engine invokes an executor for a protected operation.

### 5.1 Approval decision

`ApprovalDecision` is a frozen Pydantic model. Its main fields are:

| Field | Meaning |
|---|---|
| `approval_id` | Unique identifier of the decision |
| `execution_id` | Execution request to which the decision applies |
| `runbook_id` | Runbook being approved |
| `step_id` | Exact step being approved |
| `action_ref` | Trusted action being approved |
| `intent_fingerprint` | Fingerprint of the exact operation intent |
| `outcome` | `approved` or `rejected` |
| `decided_by` | Identity of the person who made the decision |
| `decided_at` | Time of the decision; must be timezone-aware |
| `reason` | Optional decision explanation |

### 5.2 Exact intent binding

The gate compares the approval with the current request using all five identifiers:

- `execution_id`
- `runbook_id`
- `step_id`
- `action_ref`
- `intent_fingerprint`

An approval for a different execution, runbook, step, action or intent cannot authorize the current operation.

### 5.3 Approval checks

When approval is required, the gate verifies that:

1. A decision exists and is an `ApprovalDecision`.
2. The decision matches the exact execution request.
3. The approver is authorized by the injected `ApproverAuthorizer`.
4. The gate clock returns a timezone-aware timestamp.
5. The decision timestamp is not in the future.
6. The decision has not expired.
7. The approval identifier has not already been consumed.
8. The outcome is `APPROVED`, not `REJECTED`.

The default maximum age is **900 seconds (15 minutes)**. This can be changed through `max_age_seconds`.

### 5.4 Approval outcomes

| Situation | Result |
|---|---|
| Approval is required but missing | `AWAITING_APPROVAL` at step level |
| Human rejects the operation | `APPROVAL_REJECTED` at step level |
| Approver is not authorized | Blocked result |
| Approval does not match the intent | Blocked result |
| Approval is expired or has a future timestamp | Blocked result |
| Approval was already consumed | Blocked result |
| Valid approval | The executor may be invoked |

When approval is not required, the gate returns no approval decision. Supplying an approval to an operation that does not require it is rejected.

### 5.5 Replay protection limitation

The current gate stores consumed `approval_id` values in an in-memory Python set. It prevents reuse while that gate instance remains alive, but the set is not durable across restarts and is not a distributed replay-protection store.

A production deployment would need durable, atomic approval consumption and an authenticated approver identity source.

## 6. Execution Engine

**File:** `src/sentinelops/remediation/execution_engine.py`

`ExecutionEngine` validates runbooks, resolves approved and trusted actions, and records the result of each step.

### 6.1 Supported execution modes

`ExecutionMode` defines two modes:

| Mode | Behavior |
|---|---|
| `DRY_RUN` | Validates eligible actions and records what would be executed; never invokes the executor |
| `LIVE` | Invokes an explicitly registered executor after all applicable controls pass |

The default mode is `DRY_RUN`.

### 6.2 Runbook eligibility

A runbook is treated as blocked when:

- Its status is not `READY_FOR_REVIEW`, or
- Its `blockers` list is not empty.

Actions in a blocked runbook are not executed. Their executable steps receive blocked results with the reason recorded.

### 6.3 Step handling

| Step type | Execution engine behavior |
|---|---|
| `OBSERVATION` | `SKIPPED`; no operation is executed |
| `VERIFICATION` | `SKIPPED`; no operation is executed |
| `POST_CHECK` | `SKIPPED`; no operation is executed |
| `REMEDIATION` | Eligible for controlled action execution |
| `ROLLBACK` | Eligible for controlled action execution |

For executable steps, the engine validates the action reference, resolves the matching executor and creates an execution request.

### 6.4 DRY_RUN behavior

In `DRY_RUN`:

1. The runbook and action references are validated.
2. The engine confirms that a registered executor is available for the trusted action.
3. A result with status `DRY_RUN` is recorded.
4. The executor is **not called**.

A dry-run result means that the action passed the relevant validation path and was simulated. It does not mean that infrastructure was changed.

An untrusted action, missing executor or blocked runbook still produces a blocked result, including in dry-run mode.

### 6.5 LIVE behavior

In `LIVE`:

1. The engine requires an `ApprovalGate`.
2. The runbook must be eligible.
3. The action must be trusted and its executor must be registered.
4. The engine computes the action intent fingerprint.
5. The approval decision is looked up by `(runbook_id, step_id)`.
6. The gate validates the decision when approval is required.
7. Only then does the engine call `executor.execute(request)`.
8. The executor outcome is converted into a step result.

If an executor returns an invalid outcome or raises an exception, the step is recorded as `FAILED` with a bounded error description. Execution results for other steps are still collected.

### 6.6 Intent fingerprint

The engine serializes a canonical payload containing:

- A schema version.
- Runbook identifier.
- Diagnostic hypothesis code.
- Affected resources.
- The serialized runbook step.

The JSON is serialized with stable key ordering and compact separators. A SHA-256 digest is calculated from the resulting UTF-8 payload.

This fingerprint binds the approval to the specific content of the action request. A materially changed step or intent produces a different fingerprint.

### 6.7 Step execution statuses

`StepExecutionStatus` supports:

- `BLOCKED`
- `AWAITING_APPROVAL`
- `APPROVAL_REJECTED`
- `DRY_RUN`
- `SUCCEEDED`
- `FAILED`
- `SKIPPED`

Each step result can preserve its action reference, intent fingerprint, approval decision, timestamps, duration, output summary and error.

### 6.8 Overall execution statuses

`ExecutionStatus` supports:

- `BLOCKED`
- `AWAITING_APPROVAL`
- `DRY_RUN`
- `SUCCESS`
- `PARTIAL`
- `FAILED`

The engine aggregates step results to determine the report status. A `PARTIAL` result can occur when some actions succeed while others fail, await approval, are rejected or are blocked.

**Important interpretation:** inspect the individual `step_results` as well as the report-level status. Non-executable steps are represented as `SKIPPED`; a report-level `SUCCESS` alone must not be interpreted as proof that every runbook step performed a real infrastructure change.

## 7. Post-Execution Verifier

**File:** `src/sentinelops/remediation/post_execution_verifier.py`

The `PostExecutionVerifier` evaluates infrastructure-health observations after live execution.

It uses an injected asynchronous provider implementing `collect() -> HealthSnapshot`. It does not execute remediation and does not infer success from the executor's output summary alone.

### 7.1 When verification runs

The verifier is called by `ExecutorControlAgent` after the execution engine returns in `LIVE` mode.

It collects a health snapshot only when:

- The execution mode is `LIVE`, and
- At least one step has status `SUCCEEDED`.

Dry-run steps and unsuccessful steps are marked `SKIPPED` by verification; they do not trigger health collection.

### 7.2 Resource matching

For each successful step, the verifier retrieves the originating runbook and examines the runbook hypothesis's `affected_resources`.

Each resource key is matched exactly against `HealthSnapshot.components`. A missing runbook, an empty affected-resource list, or a resource missing from the snapshot cannot be considered verified.

### 7.3 Freshness validation

The default maximum snapshot age is **120 seconds**.

The verifier rejects observations when:

- The timestamp is missing timezone information.
- The timestamp is in the future relative to the verifier's clock.
- The observation is older than the configured maximum age.

Freshness is checked for both the snapshot collection timestamp and each targeted component's health-check timestamp.

### 7.4 Verification statuses

| Status | Meaning |
|---|---|
| `VERIFIED` | Every targeted resource has a fresh `HEALTHY` observation |
| `NOT_VERIFIED` | At least one targeted resource is `UNHEALTHY` or `DEGRADED` |
| `UNKNOWN` | Evidence is missing, incomplete, stale or unavailable |
| `SKIPPED` | The action was not successfully executed or the execution was a dry-run |

If health collection fails, the verifier records the error and produces `UNKNOWN` results for successful actions that could not be checked. Missing or stale health data is not treated as success.

### 7.5 Verification report

`PostExecutionVerificationReport` contains:

- A verification identifier.
- The originating `execution_id`.
- Per-step verification results.
- Start and completion timestamps.
- Duration.
- An optional collection error.
- A computed `overall_status`.

The computed status can be `VERIFIED`, `NOT_VERIFIED`, `UNKNOWN`, `PARTIAL` or `SKIPPED`, depending on the step results.

A `VERIFIED` result establishes that the targeted resources were reported healthy in the fresh snapshot. It does **not** by itself prove that the intended business-level effect of the action occurred. Action-specific verification would require additional checks.

## 8. Executor-Control Agent

**File:** `src/sentinelops/agents/executor_control.py`

`ExecutorControlAgent` coordinates the execution engine and the optional verifier.

### 8.1 Main operation

`run()` receives:

- A list of `RunbookReport` objects.
- An execution mode, defaulting to `DRY_RUN`.
- An optional mapping of approval decisions keyed by `(runbook_id, step_id)`.

The method:

1. Rejects `LIVE` mode before execution if no verifier is configured.
2. Calls the execution engine.
3. In `LIVE` mode, calls the verifier after the execution engine returns.
4. Returns an `ExecutorControlReport` containing the execution report and optional verification report.

### 8.2 LIVE prerequisites enforced by the agent and engine

For live execution, both conditions must be met:

- `ExecutorControlAgent` has a configured post-execution verifier.
- `ExecutionEngine` has a configured `ApprovalGate`.

The engine also requires trusted action definitions and registered executors for the action references being executed. These dependencies are not supplied automatically by the default factory configuration.

## 9. Data Models

### 9.1 `ExecutionMode`

**File:** `src/sentinelops/models/execution.py`

- `DRY_RUN`
- `LIVE`

### 9.2 `ApprovalDecision`

An immutable approval record bound to an exact execution intent. Its timestamp must be timezone-aware and its action reference and fingerprint must satisfy the model constraints.

### 9.3 `StepExecutionResult`

Represents one step's execution outcome, including identifiers, action reference, fingerprint, status, approval information, timestamps, duration, output summary and error.

Model validators enforce consistency, including:

- Action reference and fingerprint must be present together.
- A pending approval requires `approval_required=True`.
- A protected successful action must contain a matching approved decision.
- A rejected decision cannot be represented as a successful execution.
- A failed step must contain an error.
- Completion cannot precede start.

### 9.4 `ExecutionReport`

Represents the complete execution request. It includes the execution identifier, mode, overall status, runbook identifiers, step results, timestamps, duration and optional error.

Validators check unique runbook and step references, approval execution lineage and mode/status consistency.

### 9.5 `ExecutorControlReport`

**File:** `src/sentinelops/models/executor_control.py`

Aggregates the `ExecutionReport` and an optional `PostExecutionVerificationReport`. If a verification report is present, its `execution_id` must match the execution report's identifier.

### 9.6 Verification models

**File:** `src/sentinelops/models/verification.py`

- `VerificationStatus`: per-step outcome.
- `VerificationReportStatus`: aggregate outcome.
- `ComponentVerificationResult`: observed health for one resource.
- `StepVerificationResult`: verification outcome for one runbook step.
- `PostExecutionVerificationReport`: complete verification record.

The models validate unique resource checks, per-step lineage, timestamp ordering and the health evidence required for `VERIFIED` or `NOT_VERIFIED`.

## 10. Factory and Configuration

**File:** `src/sentinelops/agents/factory.py`

### 10.1 `create_executor_control_agent()`

This factory accepts:

- A required `ActionRegistry`.
- An optional mapping of action references to executor implementations.
- An optional `ApprovalGate`.
- An optional health provider for post-execution verification.

It creates the `ExecutorRegistry`, registers the supplied executors, builds the `ExecutionEngine`, and constructs a `PostExecutionVerifier` only when a health provider is supplied.

### 10.2 `create_sentinelops_orchestrator()`

Executor-Control is **disabled by default** through:

```python
enable_executor_control: bool = False
```

When enabled, the factory creates Agent 4 and shares the same `ActionRegistry` with Agent 3 — Runbook Generator. This ensures that both the runbook-generation and execution layers validate action references against the same allowlist.

Supplying `executors`, `approval_gate` or `verification_health_provider` while `enable_executor_control=False` raises a `ValueError`. These dependencies require explicit activation.

The orchestrator's `execution_mode` also defaults to `DRY_RUN`.

### 10.3 Conceptual configuration

```python
from sentinelops.agents.factory import create_sentinelops_orchestrator
from sentinelops.remediation.action_registry import (
    ActionDefinition,
    ActionRegistry,
)

action_registry = ActionRegistry(
    [
        ActionDefinition(
            action_ref="restart_service",
            description="A trusted service operation.",
        )
    ]
)

# The concrete executor, approval gate and health provider
# must be implemented and injected explicitly.
orchestrator = create_sentinelops_orchestrator(
    prometheus_client=prometheus_client,
    action_registry=action_registry,
    enable_executor_control=True,
    executors=registered_executors,
    approval_gate=approval_gate,
    verification_health_provider=health_provider,
)
```

This example illustrates dependency injection. It is not a ready-to-run deployment recipe: the named dependencies must be implemented and configured by the application.

## 11. Orchestrator Integration

**File:** `src/sentinelops/core/orchestrator.py`

The orchestrator executes the agents sequentially:

1. Agent 1 — Anomaly Detector.
2. Agent 2 — Diagnostician.
3. Agent 3 — Runbook Generator.
4. Agent 4 — Executor-Control, when configured and when runbooks exist.

### 11.1 Optional execution

- When Agent 4 is not configured, the pipeline ends after runbook generation.
- When no runbooks are generated, Agent 4 is not called.
- When Agent 4 is configured, the orchestrator passes the requested execution mode and approval mapping.
- If Agent 4 fails, the pipeline records `EXECUTOR_CONTROL` as the failed stage and preserves the completed Agent 1, Agent 2 and Agent 3 outputs.

### 11.2 Pipeline status

The orchestrator marks the pipeline as degraded when an execution outcome is not `DRY_RUN` or `SUCCESS`, when a verification report is present but is not fully `VERIFIED`, or when upstream reports indicate degraded or blocked results.

The final `PipelineReport` preserves the reports from all completed stages and validates that the Agent 4 report references exactly the runbooks belonging to that pipeline.

## 12. Validation and Testing

Executor-Control is covered by unit and integration tests for action allowlisting, approval validation, execution modes, model invariants, executor registration, health verification and orchestrator behavior.

### 12.1 Focused test inventory

| Test file | Main coverage | Test functions |
|---|---|---:|
| `tests/unit/test_action_registry.py` | Trusted action registration and validation | 7 |
| `tests/unit/test_approval_gate.py` | Required, rejected, expired, unauthorized, mismatched and replayed approvals | 11 |
| `tests/unit/test_execution_engine.py` | Dry-run, live execution, blocking, approval and result aggregation | 13 |
| `tests/unit/test_execution_models.py` | Approval and execution model invariants | 8 |
| `tests/unit/test_executor_control_agent.py` | Default mode and live verifier requirement | 3 |
| `tests/unit/test_executor_control_models.py` | Execution/verification report association | 3 |
| `tests/unit/test_executor_registry.py` | Trusted executor registration and outcomes | 9 |
| `tests/unit/test_post_execution_verifier.py` | Healthy, unhealthy, stale, missing and failed health evidence | 11 |
| `tests/unit/test_verification_models.py` | Verification model constraints and status aggregation | 9 |
| `tests/unit/test_runbook_safety.py` | Human approval required for remediation and rollback steps | 4 |
| `tests/agents/test_factory.py` | Agent 4 activation and shared action registry | 7 |
| `tests/integration/test_orchestrator.py` | Agent 4 integration, skipping and failure preservation | 11 |
| `tests/integration/test_end_to_end_pipeline.py` | Full Agent 1 → Agent 2 → Agent 3 pipeline regression | 3 |
| **Total** | **Focused tests across the listed files** | **99** |

The end-to-end pipeline tests validate the complete Agent 1 → Agent 2 → Agent 3 flow. Agent 4's orchestration behavior is covered separately by the orchestrator integration tests and Agent 4 unit tests.

### 12.2 Run focused tests

```bash
python -m pytest -q \
    tests/unit/test_action_registry.py \
    tests/unit/test_approval_gate.py \
    tests/unit/test_execution_engine.py \
    tests/unit/test_execution_models.py \
    tests/unit/test_executor_control_agent.py \
    tests/unit/test_executor_control_models.py \
    tests/unit/test_executor_registry.py \
    tests/unit/test_post_execution_verifier.py \
    tests/unit/test_verification_models.py \
    tests/unit/test_runbook_safety.py \
    tests/agents/test_factory.py \
    tests/integration/test_orchestrator.py \
    tests/integration/test_end_to_end_pipeline.py
```

### 12.3 Run project-wide checks

```bash
ruff check src tests
pytest -q
git diff --check
```

The last project-wide validation recorded for this repository in the development session was **451 tests passed** on **11 December 2026**, with Ruff and whitespace checks also reported clean. This documentation pass did not re-run the complete test suite; run the commands above to verify the current local checkout.

## 13. Limitations and Production Considerations

1. **No default real executor:** the factory creates an empty executor registry unless implementations are injected. A trusted action definition alone does not execute anything.
2. **No default live approval gate:** live execution requires a configured `ApprovalGate` and an `ApproverAuthorizer`. The repository provides the protocol and validation layer, not a complete identity-management service.
3. **No default post-execution verifier:** live mode requires a health provider configured for verification.
4. **In-memory replay protection:** consumed approval identifiers are stored in process memory. This is insufficient for durable or distributed exactly-once approval consumption.
5. **No persistent audit store:** the execution and verification reports are structured outputs; the inspected implementation does not persist them to a durable audit database.
6. **No transaction across multiple executors:** the engine processes steps and collects individual outcomes. It does not provide an atomic transaction spanning multiple infrastructure operations.
7. **Health verification is not action-specific:** the verifier checks the health of affected resources. A healthy resource does not necessarily prove that a specific business operation achieved its intended effect.
8. **Unknown is not success:** stale, missing or unavailable health evidence produces `UNKNOWN`, not `VERIFIED`.
9. **Runbook content remains a prerequisite:** blocked runbooks are not executed, and runbook steps must contain trusted action references when they represent remediation or rollback.
10. **Overall status needs step-level inspection:** a report-level status must be interpreted together with individual step results, particularly when many steps are non-executable and marked `SKIPPED`.
11. **External executor safety is out of scope:** authorization inside SentinelOps does not automatically make an injected executor safe. Each executor needs its own input validation, least-privilege access, timeouts, logging and failure handling.
12. **Not production-ready by default:** durable approvals, persistent audit records, authenticated identity integration, operational monitoring, recovery policies and deployment-specific security controls remain necessary before production use.

## 14. Future Improvements

- Replace in-memory approval consumption with a durable, atomic store.
- Integrate approver identities with an authenticated authorization service.
- Persist immutable execution and verification audit records.
- Add action-specific postconditions in addition to general resource-health checks.
- Introduce explicit timeouts, cancellation and idempotency policies for executors.
- Add concurrency and ordering policies for runbook steps.
- Define compensating actions for partial multi-step execution where appropriate.
- Add integration tests using controlled infrastructure test environments.
- Provide operational metrics for approval latency, blocked actions, executor failures and verification outcomes.
- Document and validate deployment-specific least-privilege permissions for every executor.

## 15. Phase Completion Summary

Executor-Control implements the fourth stage of the SentinelOps pipeline.

Implemented capabilities:

- Optional integration into the orchestrator.
- `DRY_RUN` as the default execution mode.
- Explicit `LIVE` mode with required safety dependencies.
- Trusted action allowlisting through `ActionRegistry`.
- Explicit executor registration through `ExecutorRegistry`.
- Structured execution requests and outcomes.
- SHA-256 fingerprinting of action intent.
- Human approval bound to a specific execution, runbook, step and action.
- Approver authorization, timestamp validation, expiry and in-process replay checks.
- Blocking of runbooks with blockers or non-reviewable status.
- Per-step and aggregate execution reports.
- Post-execution health verification using fresh component observations.
- Traceability between execution and verification reports.
- Optional orchestration with preservation of upstream results on Agent 4 failure.

Executor-Control is implemented and tested as a controlled execution layer. However, actual live operations depend on explicitly supplied executors, approval infrastructure and health providers. The default configuration remains non-executing and should be treated as a development integration rather than a production deployment.
