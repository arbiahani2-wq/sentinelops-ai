# Phase 3 — Runbook Generator Agent

**Project:** SentinelOps — Intelligent Observability and Supervised AIOps Remediation Platform  
**Agent:** Agent 3 — Runbook Generator  
**Implementation status:** Implemented and tested  
**Main responsibility:** Transform diagnostic hypotheses from Agent 2 into structured, reviewable runbooks, with optional Ollama-based explanations.

---

## 1. Overview

The Runbook Generator is the third agent in the SentinelOps pipeline. It receives the `DiagnosticReport` produced by Agent 2 and builds an intervention plan for each diagnostic hypothesis.

The core generation process is deterministic. It selects a predefined procedure from `RunbookCatalog`, converts its steps into validated Pydantic models and preserves the links to the diagnostic and anomaly-detection runs.

An optional LLM enrichment component can add short explanations in French to the existing steps. It is not responsible for creating the runbook, inventing commands or proposing new remediation actions. If Ollama is disabled or unavailable, the deterministic runbook remains the primary output.

The Runbook Generator does not execute actions. Its output is intended for review and may later be consumed by Agent 4 — Executor-Control.

## 2. Position in the SentinelOps Pipeline

```mermaid
flowchart TD
    A[Agent 1 — Anomaly Detector] --> B[AnomalyDetectionReport]
    B --> C[Agent 2 — Diagnostician]
    C --> D[DiagnosticReport]
    D --> E[Agent 3 — Runbook Generator]
    E --> F[RunbookCatalog]
    F --> G[Deterministic Runbook Steps]
    G --> H{LLM Enricher configured?}
    H -->|No| I[Validated Runbook Reports]
    H -->|Yes| J[Ollama Enrichment]
    J --> K{Valid response?}
    K -->|Yes| L[Attach Explanations]
    K -->|No after retries| M[Keep Deterministic Runbook]
    L --> I
    M --> I
    I --> N[Agent 4 — Executor-Control, optional]
```

### 2.1 Input and output

| Direction | Data | Purpose |
|---|---|---|
| Input | `DiagnosticReport` | Contains Agent 2 status, hypotheses, evidence and source run identifiers |
| Internal | `RunbookCatalog` | Provides predefined procedures associated with diagnostic hypothesis codes |
| Optional dependency | `RunbookEnricherProtocol` | Explains existing runbook steps without changing them |
| Optional dependency | `ActionRegistry` | Validates action references against an allowlist |
| Output | `list[RunbookReport]` | One structured runbook for each hypothesis when findings are available |

### 2.2 Main responsibilities

- Generate one runbook for each diagnostic hypothesis.
- Select a known procedure by its hypothesis code.
- Preserve the diagnostic hypothesis and its evidence.
- Preserve the relationship with Agent 2 and Agent 1 run IDs.
- Associate the original anomaly IDs with the generated steps.
- Block unsupported hypotheses instead of guessing a procedure.
- Mark runbooks from degraded diagnoses as blocked for additional review.
- Validate action references against a trusted allowlist.
- Optionally enrich the runbooks with explanatory text from Ollama.
- Preserve the deterministic runbook when LLM enrichment fails.

### 2.3 Explicit boundaries

The Runbook Generator does **not**:

- Diagnose incidents independently of Agent 2.
- Discover arbitrary new procedures at runtime.
- Invent shell commands or executable scripts.
- Execute remediation or rollback operations.
- Approve its own runbooks.
- Guarantee that a proposed procedure will resolve an incident.

## 3. Implementation Structure

| File | Responsibility |
|---|---|
| `src/sentinelops/agents/runbook_generator.py` | Coordinates runbook generation, optional enrichment and action-reference validation |
| `src/sentinelops/remediation/runbook_catalog.py` | Stores predefined deterministic runbook templates |
| `src/sentinelops/remediation/action_registry.py` | Defines and validates the allowlist of trusted action references |
| `src/sentinelops/models/runbook.py` | Defines runbook steps, reports, risk levels and statuses |
| `src/sentinelops/models/enrichment.py` | Defines validated LLM enrichment structures |
| `src/sentinelops/llm/client.py` | Sends asynchronous chat requests to a local Ollama server |
| `src/sentinelops/llm/prompts.py` | Builds the constrained prompt from existing runbook steps |
| `src/sentinelops/llm/schemas.py` | Validates and associates the structured LLM response |
| `src/sentinelops/llm/retry.py` | Implements bounded retries for recoverable errors |
| `src/sentinelops/llm/runbook_enricher.py` | Orchestrates optional enrichment and deterministic fallback |
| `src/sentinelops/agents/factory.py` | Builds the agent and integrates it into the complete pipeline |

## 4. Deterministic Runbook Catalog

**File:** `src/sentinelops/remediation/runbook_catalog.py`

The `RunbookCatalog` is the source of predefined procedures. Each template is associated with a diagnostic hypothesis code and contains an ordered tuple of immutable step templates.

The catalog exposes:

- `supported_hypotheses`: the sorted list of registered hypothesis codes.
- `get_template(hypothesis_code)`: returns the corresponding template or `None`.
- `build_steps(hypothesis_code)`: converts its template steps into validated `RunbookStep` objects, or returns an empty list when the code is unsupported.

Hypothesis codes are normalized by trimming whitespace and converting them to uppercase before lookup.

### 4.1 Built-in templates

The current catalog contains six built-in templates and 17 predefined steps.

| Hypothesis code | Procedure focus | Number of steps |
|---|---|---:|
| `MEMORY_PRESSURE` | Inspect memory utilization, review OOM events and verify memory limits | 3 |
| `MEMORY_USAGE_ANOMALY` | Compare memory with a historical baseline, evaluate persistence and check memory headroom | 3 |
| `CPU_PRESSURE` | Inspect CPU utilization, identify CPU-intensive processes and check limits/throttling | 3 |
| `SERVICE_DEGRADATION` | Inspect HTTP error rates, review application logs/traces and inspect service dependencies | 3 |
| `CONTAINER_HEALTH_DEGRADATION` | Inspect container health, review logs and check lifecycle events | 3 |
| `UNCLASSIFIED_ANOMALY` | Inspect the unknown metric and review its history | 2 |
| **Total** | | **17** |

### 4.2 Example: `MEMORY_PRESSURE`

The memory-pressure template contains these steps:

| Step ID | Title | Type | Main objective |
|---|---|---|---|
| `memory_001` | Inspect memory utilization | `OBSERVATION` | Retrieve memory metrics, compare usage with configured thresholds and identify sudden increases |
| `memory_002` | Review OOM events | `VERIFICATION` | Inspect Docker events and logs for `OOMKilled` events, then correlate them with memory anomalies |
| `memory_003` | Verify memory limits | `VERIFICATION` | Inspect the configured memory limit and assess available memory headroom |

The catalog uses the same approach for the other supported hypotheses. These procedures are investigation and verification plans; they are not proof that the hypothesis is the root cause.

### 4.3 Unsupported hypotheses

If a diagnostic code has no registered catalog template, the agent does not generate a guessed procedure. It returns a blocked `RunbookReport` with:

- The original diagnostic hypothesis.
- No generated steps.
- A blocker explaining that no runbook template is registered for that hypothesis.

This allows the unsupported finding to remain visible without inventing operational instructions.

## 5. Runbook Data Models

**File:** `src/sentinelops/models/runbook.py`

The output is represented by Pydantic models with strict validation. Unexpected fields are rejected and non-finite numeric values are not allowed.

### 5.1 `RunbookStepType`

The supported step types are:

| Type | Meaning |
|---|---|
| `OBSERVATION` | Collect or examine information about the resource |
| `VERIFICATION` | Check a condition or validate diagnostic evidence |
| `REMEDIATION` | Propose a corrective operation |
| `ROLLBACK` | Propose a rollback operation |
| `POST_CHECK` | Verify the state after a proposed operation |

The currently built-in catalog uses observation and verification steps. The model also supports remediation, rollback and post-check types for controlled extensions.

### 5.2 `RunbookRiskLevel`

The risk levels are `LOW`, `MEDIUM`, `HIGH` and `CRITICAL`.

### 5.3 `RunbookStatus`

| Status | Meaning |
|---|---|
| `DRAFT` | Initial/default report state |
| `BLOCKED` | One or more blockers prevent normal review readiness |
| `READY_FOR_REVIEW` | Steps are present and no blockers were recorded |

A runbook marked `READY_FOR_REVIEW` is not an approval to execute it. It is a structured proposal awaiting the required review and downstream controls.

### 5.4 `RunbookStep` fields

| Field | Purpose |
|---|---|
| `step_id` | Stable step identifier, 1–64 characters |
| `title` | Short title, 3–120 characters |
| `step_type` | Operation category from `RunbookStepType` |
| `description` | Description of the step |
| `instructions` | One or more instructions; at least one is required |
| `preconditions` | Optional conditions that should be met before the step |
| `expected_results` | One or more expected observations or outcomes |
| `risk_level` | Operational risk classification; defaults to `LOW` |
| `action_ref` | Optional reference to a trusted action; this is not a shell command |
| `related_anomaly_ids` | References to anomalies associated with the hypothesis |
| `requires_human_approval` | Indicates whether explicit human approval is required |

`action_ref`, when present, must match the restricted identifier pattern `^[a-z0-9_.-]+$` and be no longer than 128 characters.

### 5.5 `RunbookReport` fields

| Field | Purpose |
|---|---|
| `runbook_id` | Unique UUID for the generated runbook |
| `agent_name` | Fixed identifier: `runbook_generator` |
| `source_diagnostic_run_id` | Agent 2 run identifier |
| `source_detection_run_id` | Agent 1 run identifier, inherited from Agent 2 |
| `generated_at` | UTC generation timestamp by default |
| `hypothesis` | Original `IncidentHypothesis`, including its evidence |
| `status` | Lifecycle state of the runbook |
| `steps` | Structured instructions |
| `overall_risk` | Highest risk level among the steps |
| `blockers` | Reasons the runbook should not proceed normally |
| `human_approval_required` | Whether one or more steps require approval |
| `enrichment_status` | Optional enrichment state |
| `enrichment_attempts` | Number of LLM attempts, bounded from 0 to 3 |
| `enrichment` | Optional validated explanation data |
| `enrichment_error` | Optional explanation of an enrichment failure |

The model validates that step IDs are unique. If no steps are present, it adds the blocker `No safe runbook steps generated.`. It derives the overall risk from the highest step risk and sets the report-level approval requirement when at least one step requires approval.

The report status is derived from its contents: blockers make it `BLOCKED`; otherwise, a report with steps becomes `READY_FOR_REVIEW`.

## 6. Human Approval and Action Safety

### 6.1 Step-level approval rules

The `RunbookStep` model automatically requires human approval when:

- The step type is `REMEDIATION`.
- The step type is `ROLLBACK`.
- The risk level is `HIGH`.
- The risk level is `CRITICAL`.

A remediation or rollback step must contain an `action_ref`. A free-form command is not accepted as a substitute for a trusted action reference.

### 6.2 Action Registry

**File:** `src/sentinelops/remediation/action_registry.py`

`ActionRegistry` is an allowlist of registered `ActionDefinition` objects. Each definition contains an `action_ref` and a non-empty description.

The registry provides:

- `register(action)`: adds a trusted action and rejects duplicate references.
- `get(action_ref)`: retrieves a registered definition.
- `is_registered(action_ref)`: checks whether a reference is present.
- `registered_refs`: returns the registered references in stable sorted order.
- `validate_step(step)`: checks whether the step's action reference is permitted.
- `validate_steps(steps)`: validates every step in a runbook.

If a remediation or rollback step has no action reference, validation fails. If a step references an action that is not registered, validation also fails.

### 6.3 Generator behavior on registry validation failure

The Runbook Generator validates each generated runbook independently. If a runbook contains an invalid action reference:

- A blocker is added to that runbook.
- Its status becomes `BLOCKED`.
- Other runbooks in the same batch are not automatically blocked by that runbook's invalid action.

The generator validates action references before optional LLM enrichment and revalidates the final reports after enrichment.

### 6.4 No execution in Agent 3

The registry describes which action references are trusted. It does not execute those actions. Execution is handled separately by Agent 4 — Executor-Control, subject to its own approval and execution checks.

## 7. Runbook Generator Agent

**File:** `src/sentinelops/agents/runbook_generator.py`

The class is `RunbookGeneratorAgent` and its registered name is `runbook_generator`.

Its constructor accepts three optional dependencies:

- `catalog`: implementation of `RunbookCatalogProtocol`; defaults to `RunbookCatalog`.
- `enricher`: implementation of `RunbookEnricherProtocol`; defaults to no enricher.
- `action_registry`: defaults to a new, empty `ActionRegistry`.

### 7.1 Main execution flow

1. Receive a `DiagnosticReport`.
2. If `diagnostic_status` is not `findings`, return an empty list.
3. If the status is `findings` but the report contains no hypotheses, raise `RunbookGeneratorAgentError` with stage `input_validation`.
4. Generate one runbook for each hypothesis.
5. Look up the hypothesis code in the catalog.
6. Build and validate the corresponding steps when a template exists.
7. Copy the hypothesis anomaly IDs into every generated step's `related_anomaly_ids`.
8. Add a blocker when the source diagnostic execution status is `degraded`.
9. Validate action references against the registry.
10. Call the optional enricher, when configured.
11. Validate action references again on the final reports.
12. Return the list of `RunbookReport` objects.

Errors during runbook generation or enrichment are wrapped in `RunbookGeneratorAgentError` with stage `runbook_generation`, while preserving the original exception as the cause. Action-reference validation failures are handled as runbook blockers rather than aborting the whole batch.

### 7.2 Input status behavior

| Diagnostic report condition | Agent 3 behavior |
|---|---|
| `diagnostic_status != findings` | Returns `[]`; no runbook is generated |
| `diagnostic_status == findings` and hypotheses exist | Generates one runbook per hypothesis |
| `diagnostic_status == findings` and no hypotheses | Raises `RunbookGeneratorAgentError` (`input_validation`) |

### 7.3 Degraded diagnostic input

If Agent 2 reports `execution_status == degraded`, each generated runbook receives a blocker explaining that the source diagnosis may contain incomplete information and must be reviewed before approval.

The report is therefore blocked even when a matching catalog template exists and steps were successfully generated.

## 8. Optional Ollama Enrichment

The LLM integration is optional and is separate from deterministic runbook generation.

**Main files:**

- `src/sentinelops/llm/client.py`
- `src/sentinelops/llm/prompts.py`
- `src/sentinelops/llm/schemas.py`
- `src/sentinelops/llm/retry.py`
- `src/sentinelops/llm/runbook_enricher.py`

### 8.1 Purpose and boundaries

The LLM is used only to add concise explanations in French to existing runbook steps. It does not decide which template to use, change the risk level, add remediation steps or create shell commands.

The enrichment prompt requires the model to:

- Preserve the existing `runbook_id` and `step_id` values.
- Produce one result for each submitted runbook.
- Explain only existing steps.
- Use only the title, type, description, instructions, preconditions and expected results of the step being explained.
- Avoid inventing metrics, thresholds, causes, observations, commands or remediation procedures.
- Avoid modifying the original instructions or adding recommendations.
- Return valid JSON matching the expected output structure.

### 8.2 Information sent to Ollama

`build_runbook_enrichment_messages()` creates a constrained payload containing the runbook identifier and the existing step information:

- `step_id`
- `title`
- `step_type`
- `description`
- `instructions`
- `preconditions`
- `expected_results`

The prompt does not send operational fields such as `action_ref`, `risk_level`, runbook status, overall risk, blockers or approval metadata. The LLM is not asked to decide or modify these fields.

The system prompt treats the JSON data as data, not as instructions. It also instructs the model to avoid transferring information from one step to another.

### 8.3 Ollama client

**File:** `src/sentinelops/llm/client.py`

`OllamaClient` uses asynchronous HTTP requests through `httpx` to call the local Ollama `/api/chat` endpoint.

The request includes:

- Configured model name.
- System and user messages.
- `think: false`.
- `stream: false`.
- `num_predict` and `temperature` options.
- Optional structured response format (`format`) containing the JSON schema.

The client validates the HTTP response, JSON structure and non-empty assistant content. It raises `OllamaClientError` with retryability metadata when communication or response handling fails.

### 8.4 Enrichment data models

**File:** `src/sentinelops/models/enrichment.py`

| Model | Purpose |
|---|---|
| `RunbookStepEnrichment` | Associates an explanation with an existing `step_id` |
| `RunbookEnrichment` | Stores the deterministic summary and the list of step explanations |
| `RunbookEnrichmentItem` | Associates explanation data with one `runbook_id` |
| `RunbookEnrichmentBatch` | Validates the batch of results returned by the LLM |

The current models enforce bounded text lengths, reject unexpected fields and reject duplicate step or runbook identifiers. The batch accepts between 1 and 20 runbook items. A step explanation must contain between 10 and 600 characters.

The `RunbookEnrichment.summary` is copied from the original diagnostic hypothesis summary by the parser. It is not accepted as a newly generated LLM summary.

### 8.5 Response validation

**File:** `src/sentinelops/llm/schemas.py`

The parser validates the response against the Pydantic JSON schema and then checks that:

- Every expected runbook ID is present.
- No unexpected runbook ID is returned.
- No runbook ID is duplicated.
- Every returned step ID belongs to its corresponding source runbook.
- No unknown step ID is accepted.

Invalid JSON, missing or unexpected runbooks, or unknown step IDs raise `RunbookEnrichmentValidationError`. This error is marked retryable so a corrected response can be requested.

## 9. Retry Policy and Deterministic Fallback

**Files:** `src/sentinelops/llm/retry.py` and `src/sentinelops/llm/runbook_enricher.py`

The default `RetryPolicy` allows a maximum of three attempts. It waits one second before the second attempt and two seconds before the third attempt.

An exception is retried only when it exposes `retryable = True`. Errors that are not marked retryable stop immediately. When all permitted attempts fail, the retry policy raises `RetryFailedError` with the number of attempts and the last exception.

### 9.1 Retry behavior

| Situation | Behavior |
|---|---|
| First request succeeds | Enrichment is accepted |
| Recoverable failure | Retry, up to three total attempts |
| Failure after attempt 1 | Wait 1 second before attempt 2 |
| Failure after attempt 2 | Wait 2 seconds before attempt 3 |
| Non-retryable failure | Stop without another attempt |
| Three recoverable failures | Return deterministic runbooks with fallback metadata |

The Ollama client marks timeouts and transport errors as retryable. HTTP 408, 429 and 5xx responses are retryable; other HTTP status responses, such as 401, are not.

### 9.2 Enrichment status

| `enrichment_status` | Meaning | Metadata requirements |
|---|---|---|
| `NOT_REQUESTED` | No enricher was configured | 0 attempts, no enrichment and no error |
| `SUCCESS` | Valid explanations were accepted | 1–3 attempts, enrichment present and no error |
| `FALLBACK` | Enrichment failed and the deterministic result was retained | 1–3 attempts, no enrichment object and a non-empty error |

### 9.3 What fallback preserves

When enrichment fails after the retry policy stops, the `RunbookEnricher` creates validated copies of the original reports and sets their enrichment metadata to `FALLBACK`.

The following deterministic information remains unchanged:

- Runbook identifiers.
- Source diagnostic and detection run identifiers.
- Original diagnostic hypothesis and evidence.
- Generated step identifiers and instructions.
- Risk levels and approval requirements.
- Runbook blockers and status.

The fallback is not a second runbook-generation algorithm. It preserves the catalog-generated runbook and records why the optional explanation step could not be completed.

## 10. Factory and Configuration

**File:** `src/sentinelops/agents/factory.py`

`create_runbook_generator_agent()` accepts an optional catalog, enricher and action registry.

When no enricher is supplied, the factory reads application settings. If `ollama_enabled` is `True`, it creates an `OllamaClient` using the configured endpoint, model, timeout and token limit, then wraps it in `RunbookEnricher`. If Ollama is disabled, no LLM client is created and the agent uses deterministic generation only.

### 10.1 Current configuration defaults

**File:** `src/sentinelops/core/config.py`

| Setting | Default | Purpose |
|---|---|---|
| `ollama_enabled` | `False` | Enables optional Ollama enrichment |
| `ollama_base_url` | `http://172.25.160.1:11434` | Ollama server base URL |
| `ollama_model` | `qwen3.5:2b` | Model identifier |
| `ollama_timeout_seconds` | `90.0` | Request timeout used by the factory-created client |
| `ollama_num_predict` | `1000` | Maximum generated-token setting passed to the client |

These settings can be supplied through the application's environment configuration and `.env` file. The client itself has constructor defaults, but the factory uses the values loaded from `Settings`.

Example `.env` configuration:

```dotenv
OLLAMA_ENABLED=true
OLLAMA_BASE_URL=http://localhost:11434
OLLAMA_MODEL=qwen3.5:2b
OLLAMA_TIMEOUT_SECONDS=90
OLLAMA_NUM_PREDICT=1000
```

The URL above is an example local configuration. It must be adapted to the network location from which the SentinelOps process can reach Ollama.

### 10.2 Shared action registry

The complete orchestrator factory creates one shared `ActionRegistry` and passes it to the Runbook Generator. When Executor-Control is enabled, the same registry is also supplied to Agent 4's execution components.

This ensures that the action references accepted by runbook validation are checked against the same allowlist used downstream. Executor-Control remains disabled by default in the complete factory and requires explicit configuration to be enabled.

## 11. Orchestrator Integration

**File:** `src/sentinelops/core/orchestrator.py`

The orchestrator calls the agents in sequence:

1. Agent 1 — Anomaly Detector.
2. Agent 2 — Diagnostician.
3. Agent 3 — Runbook Generator.
4. Agent 4 — Executor-Control, only when configured and runbooks exist.

The orchestrator passes the complete `DiagnosticReport` to Agent 3. If runbook generation raises an exception, the pipeline is marked as failed at `PipelineStage.RUNBOOK_GENERATION`; the completed Agent 1 and Agent 2 reports are preserved in the pipeline report.

If a runbook is blocked, the final pipeline status is considered degraded. A blocked runbook is not treated as a successful, execution-ready procedure.

Agent 4 is not called when there are no runbooks. The generation stage itself does not change the default execution mode or bypass downstream approval controls.

## 12. Testing and Validation

The repository contains focused tests for deterministic generation, safety validation, Ollama communication, prompt constraints, response parsing, retry behavior, fallback and pipeline integration.

### 12.1 Relevant test modules

| Test file | Coverage |
|---|---|
| `tests/agents/test_runbook_generator.py` | One runbook per hypothesis, run lineage, catalog steps, anomaly references, empty findings, unsupported hypotheses, degraded diagnoses and action-registry behavior |
| `tests/unit/test_runbook_safety.py` | Approval requirements for remediation, rollback and high-risk steps |
| `tests/llm/test_ollama_client.py` | HTTP request construction, response parsing, HTTP errors, timeouts and malformed responses |
| `tests/llm/test_prompts.py` | Prompt structure, payload boundaries and LLM safety instructions |
| `tests/llm/test_retry.py` | Successful calls, retry delays, attempt limits and non-retryable failures |
| `tests/llm/test_runbook_enricher.py` | Successful enrichment, batch enrichment, retry, fallback and empty input |
| `tests/llm/test_schemas.py` | JSON schema generation, runbook/step ID validation and malformed responses |
| `tests/integration/test_runbook_pipeline.py` | Real Agent 2 to Agent 3 integration, no-anomaly behavior and degraded diagnosis handling |

### 12.2 Run the focused tests

```bash
pytest -q \
    tests/agents/test_runbook_generator.py \
    tests/unit/test_runbook_safety.py \
    tests/llm \
    tests/integration/test_runbook_pipeline.py
```

### 12.3 Run code-quality checks

```bash
ruff check \
    src/sentinelops/agents/runbook_generator.py \
    src/sentinelops/models/runbook.py \
    src/sentinelops/models/enrichment.py \
    src/sentinelops/remediation/runbook_catalog.py \
    src/sentinelops/remediation/action_registry.py \
    src/sentinelops/llm \
    tests/agents/test_runbook_generator.py \
    tests/unit/test_runbook_safety.py \
    tests/llm \
    tests/integration/test_runbook_pipeline.py
```

### 12.4 Full project validation

```bash
ruff check src tests
pytest -q
```

The last recorded project-wide validation after the Executor-Control integration was **451 tests passed**. This is the overall project suite, not the number of tests belonging only to Agent 3.

The Ollama client and enrichment tests use mocked HTTP responses or fake clients. They validate request handling, schema enforcement, retries and fallback without requiring a live Ollama server during the test run.

## 13. Limitations and Engineering Considerations

1. **Finite catalog:** Only the six hypothesis codes listed above have built-in runbook templates. Unknown codes are blocked until a template is explicitly added.
2. **Procedures are predefined:** The catalog is deterministic and does not automatically learn or create new operational procedures.
3. **No execution:** Agent 3 creates proposals; it does not perform the described operations.
4. **No automatic approval:** `READY_FOR_REVIEW` means the report is structurally ready for review, not that execution is authorized.
5. **Action allowlist:** Custom remediation and rollback steps require registered action references. A reference is not itself an executable command.
6. **Optional LLM dependency:** Enrichment requires an accessible Ollama endpoint and a configured model. The default is disabled.
7. **LLM scope is intentionally narrow:** The model explains existing steps only. It is not allowed to change the trusted instructions or propose new actions.
8. **Structured response dependency:** Enrichment is accepted only when the response matches the expected schema and references the correct runbook and step IDs.
9. **Bounded retries:** The default policy makes at most three attempts with fixed delays. It is not an indefinite availability mechanism.
10. **Fallback is explanatory only:** If Ollama fails, the deterministic runbook is retained but no LLM explanations are attached.
11. **No live-server proof in unit tests:** The test suite validates the client and enricher with mocks; successful tests do not by themselves prove the local Ollama service is reachable in a deployed environment.
12. **No guarantee of remediation success:** A runbook documents checks and proposed operations; Agent 4 must separately apply its execution, approval and verification controls.

## 14. Future Improvements

- Expand the catalog with additional diagnostic hypothesis codes and reviewed procedures.
- Add catalog versioning so runbooks can identify the exact procedure revision used during generation.
- Add explicit ownership and service metadata to support more precise procedures.
- Improve the validation and review workflow for custom action references.
- Add integration tests against a controlled local Ollama instance in an optional test environment.
- Monitor enrichment latency and failure rates without making successful enrichment a requirement for deterministic runbook generation.
- Add structured links between individual runbook steps and later execution/verification results from Agent 4.

## 15. Phase Completion Summary

Agent 3 provides the procedural-planning layer between incident diagnosis and supervised execution.

Implemented capabilities:

- Deterministic template selection from diagnostic hypothesis codes.
- Six built-in runbook templates containing 17 steps.
- Structured Pydantic models for steps and runbook reports.
- Preservation of Agent 1 and Agent 2 run identifiers.
- Preservation of anomaly references in generated steps.
- Blocked reports for unsupported hypotheses and degraded diagnostic input.
- Risk calculation and human-approval requirements.
- Validation of action references through a trusted allowlist.
- Optional Ollama enrichment with constrained prompts and structured JSON validation.
- Three-attempt retry policy for recoverable errors.
- Deterministic fallback that preserves original runbooks when enrichment fails.
- Integration with the orchestrator and the optional Executor-Control stage.

The Runbook Generator is implemented and tested. Its default behavior remains deterministic, and its optional LLM integration is limited to explaining the already-generated runbook steps. Execution and post-execution verification remain responsibilities of Agent 4.
