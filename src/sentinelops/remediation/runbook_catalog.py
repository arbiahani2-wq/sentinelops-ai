
from dataclasses import dataclass

from sentinelops.models.runbook import (
    RunbookRiskLevel,
    RunbookStep,
    RunbookStepType,
)


@dataclass(frozen=True, slots=True)
class RunbookStepTemplate:
    """Immutable definition of a reusable runbook step."""

    step_id: str
    title: str
    step_type: RunbookStepType
    description: str
    instructions: tuple[str, ...]
    expected_results: tuple[str, ...]
    preconditions: tuple[str, ...] = ()
    risk_level: RunbookRiskLevel = RunbookRiskLevel.LOW

    def to_model(self) -> RunbookStep:
        """Convert a catalog template into a validated Pydantic model."""

        return RunbookStep(
            step_id=self.step_id,
            title=self.title,
            step_type=self.step_type,
            description=self.description,
            instructions=list(self.instructions),
            preconditions=list(self.preconditions),
            expected_results=list(self.expected_results),
            risk_level=self.risk_level,
        )


@dataclass(frozen=True, slots=True)
class RunbookTemplate:
    """Collection of steps for a diagnostic hypothesis."""

    hypothesis_code: str
    steps: tuple[RunbookStepTemplate, ...]


class RunbookCatalog:
    """Retrieve predefined procedures for diagnosed incidents."""

    def __init__(self) -> None:
        self._templates = self._build_catalog()

    @staticmethod
    def _build_catalog() -> dict[str, RunbookTemplate]:
        """Build the initial deterministic runbook library."""

        return {
            "MEMORY_PRESSURE": RunbookTemplate(
                hypothesis_code="MEMORY_PRESSURE",
                steps=(
                    RunbookStepTemplate(
                        step_id="memory_001",
                        title="Inspect memory utilization",
                        step_type=RunbookStepType.OBSERVATION,
                        description="Inspect memory consumption over time.",
                        instructions=(
                            "Retrieve container memory usage metrics.",
                            "Compare current usage with configured thresholds.",
                            "Identify sudden increases in memory consumption.",
                        ),
                        expected_results=(
                            "Current memory utilization is documented.",
                            "Memory consumption trend is identified.",
                        ),
                    ),
                    RunbookStepTemplate(
                        step_id="memory_002",
                        title="Review OOM events",
                        step_type=RunbookStepType.VERIFICATION,
                        description="Check whether the container experienced OOM events.",
                        instructions=(
                            "Inspect Docker container events.",
                            "Check logs for OOMKilled events.",
                            "Correlate OOM events with memory anomalies.",
                        ),
                        expected_results=(
                            "OOM events are identified or ruled out.",
                        ),
                    ),
                    RunbookStepTemplate(
                        step_id="memory_003",
                        title="Verify memory limits",
                        step_type=RunbookStepType.VERIFICATION,
                        description="Inspect configured memory limits and available headroom.",
                        instructions=(
                            "Inspect the container memory limit.",
                            "Compare memory consumption with the configured limit.",
                            "Identify whether available memory headroom is insufficient.",
                        ),
                        expected_results=(
                            "Memory limits are documented.",
                            "Available memory headroom is assessed.",
                        ),
                        risk_level=RunbookRiskLevel.MEDIUM,
                    ),
                ),
            ),

            "MEMORY_USAGE_ANOMALY": RunbookTemplate(
                hypothesis_code="MEMORY_USAGE_ANOMALY",
                steps=(
                    RunbookStepTemplate(
                        step_id="memory_anomaly_001",
                        title="Compare memory with historical baseline",
                        step_type=RunbookStepType.OBSERVATION,
                        description="Investigate unusual memory utilization patterns.",
                        instructions=(
                            "Retrieve historical memory metrics.",
                            "Compare current utilization with its historical baseline.",
                        ),
                        expected_results=(
                            "The memory deviation is quantified.",
                        ),
                    ),
                    RunbookStepTemplate(
                        step_id="memory_anomaly_002",
                        title="Evaluate deviation persistence",
                        step_type=RunbookStepType.VERIFICATION,
                        description=(
                            "Determine whether the memory deviation "
                            "is temporary or persistent."
                        ),
                        instructions=(
                            "Inspect memory usage over time.",
                            "Identify whether utilization returns to baseline.",
                        ),
                        expected_results=(
                            "The duration and persistence of the deviation are documented.",
                        ),
                    ),
                    RunbookStepTemplate(
                        step_id="memory_anomaly_003",
                        title="Check available memory headroom",
                        step_type=RunbookStepType.VERIFICATION,
                        description="Assess whether the deviation creates memory pressure.",
                        instructions=(
                            "Inspect configured container memory limits.",
                            "Compare current usage with available memory headroom.",
                        ),
                        expected_results=(
                            "Potential memory pressure is assessed separately.",
                        ),
                    ),
                ),
            ),

            "CPU_PRESSURE": RunbookTemplate(
                hypothesis_code="CPU_PRESSURE",
                steps=(
                    RunbookStepTemplate(
                        step_id="cpu_001",
                        title="Inspect CPU utilization",
                        step_type=RunbookStepType.OBSERVATION,
                        description="Investigate abnormal CPU utilization.",
                        instructions=(
                            "Retrieve CPU utilization metrics.",
                            "Compare current utilization with historical values.",
                        ),
                        expected_results=(
                            "CPU utilization trend is documented.",
                        ),
                    ),
                    RunbookStepTemplate(
                        step_id="cpu_002",
                        title="Identify CPU-intensive processes",
                        step_type=RunbookStepType.VERIFICATION,
                        description="Identify processes contributing to CPU consumption.",
                        instructions=(
                            "Inspect process-level CPU consumption.",
                            "Identify processes with unusually high utilization.",
                        ),
                        expected_results=(
                            "Potential CPU-intensive processes are identified.",
                        ),
                    ),
                    RunbookStepTemplate(
                        step_id="cpu_003",
                        title="Check CPU limits and throttling",
                        step_type=RunbookStepType.VERIFICATION,
                        description="Inspect CPU resource constraints.",
                        instructions=(
                            "Inspect configured container CPU limits.",
                            "Review CPU throttling metrics.",
                        ),
                        expected_results=(
                            "CPU resource constraints are documented.",
                        ),
                        risk_level=RunbookRiskLevel.MEDIUM,
                    ),
                ),
            ),

            "SERVICE_DEGRADATION": RunbookTemplate(
                hypothesis_code="SERVICE_DEGRADATION",
                steps=(
                    RunbookStepTemplate(
                        step_id="service_001",
                        title="Inspect HTTP error rates",
                        step_type=RunbookStepType.OBSERVATION,
                        description="Investigate abnormal application error rates.",
                        instructions=(
                            "Retrieve HTTP error-rate metrics.",
                            "Identify affected response status codes.",
                            "Compare error rates with normal operation.",
                        ),
                        expected_results=(
                            "Affected HTTP errors are identified.",
                        ),
                    ),
                    RunbookStepTemplate(
                        step_id="service_002",
                        title="Review application logs and traces",
                        step_type=RunbookStepType.VERIFICATION,
                        description="Investigate application-level failures and latency.",
                        instructions=(
                            "Inspect application logs.",
                            "Review distributed traces.",
                            "Identify slow or failing operations.",
                        ),
                        expected_results=(
                            "Relevant application errors and slow operations are documented.",
                        ),
                    ),
                    RunbookStepTemplate(
                        step_id="service_003",
                        title="Inspect service dependencies",
                        step_type=RunbookStepType.VERIFICATION,
                        description="Identify potential upstream and downstream failures.",
                        instructions=(
                            "Inspect dependency health information.",
                            "Correlate dependency failures with service degradation.",
                        ),
                        expected_results=(
                            "Potential dependency-related problems are identified.",
                        ),
                    ),
                ),
            ),

            "CONTAINER_HEALTH_DEGRADATION": RunbookTemplate(
                hypothesis_code="CONTAINER_HEALTH_DEGRADATION",
                steps=(
                    RunbookStepTemplate(
                        step_id="container_001",
                        title="Inspect container health status",
                        step_type=RunbookStepType.OBSERVATION,
                        description="Inspect the container healthcheck state.",
                        instructions=(
                            "Retrieve the current container health status.",
                            "Inspect healthcheck output and failure information.",
                        ),
                        expected_results=(
                            "The container health state is documented.",
                        ),
                    ),
                    RunbookStepTemplate(
                        step_id="container_002",
                        title="Review container logs",
                        step_type=RunbookStepType.VERIFICATION,
                        description="Investigate errors associated with container health failures.",
                        instructions=(
                            "Inspect recent container logs.",
                            "Identify repeated errors and failed operations.",
                        ),
                        expected_results=(
                            "Relevant container errors are identified.",
                        ),
                    ),
                    RunbookStepTemplate(
                        step_id="container_003",
                        title="Check container lifecycle events",
                        step_type=RunbookStepType.VERIFICATION,
                        description="Investigate container restarts and lifecycle events.",
                        instructions=(
                            "Inspect recent container lifecycle events.",
                            "Review restart counts and termination reasons.",
                        ),
                        expected_results=(
                            "Container restart history is documented.",
                        ),
                    ),
                ),
            ),

            "UNCLASSIFIED_ANOMALY": RunbookTemplate(
                hypothesis_code="UNCLASSIFIED_ANOMALY",
                steps=(
                    RunbookStepTemplate(
                        step_id="unknown_001",
                        title="Inspect unknown metric",
                        step_type=RunbookStepType.OBSERVATION,
                        description="Collect contextual information about the unclassified metric.",
                        instructions=(
                            "Inspect the metric name and definition.",
                            "Identify its associated resource.",
                            "Review the observed value and timestamp.",
                        ),
                        expected_results=(
                            "The metric context is documented.",
                        ),
                    ),
                    RunbookStepTemplate(
                        step_id="unknown_002",
                        title="Review metric history",
                        step_type=RunbookStepType.VERIFICATION,
                        description="Compare the observation with historical measurements.",
                        instructions=(
                            "Retrieve historical measurements.",
                            "Compare the observation with its baseline.",
                        ),
                        expected_results=(
                            "The metric deviation is documented.",
                        ),
                    ),
                ),
            ),
        }

    @property
    def supported_hypotheses(self) -> tuple[str, ...]:
        """Return all diagnostic codes supported by this catalog."""

        return tuple(sorted(self._templates))

    def get_template(
        self,
        hypothesis_code: str,
    ) -> RunbookTemplate | None:
        """Retrieve a procedure using its diagnostic hypothesis code."""

        if not hypothesis_code or not hypothesis_code.strip():
            return None

        return self._templates.get(hypothesis_code.strip().upper())

    def build_steps(
        self,
        hypothesis_code: str,
    ) -> list[RunbookStep]:
        """Return validated Pydantic steps for a supported hypothesis."""

        template = self.get_template(hypothesis_code)

        if template is None:
            return []

        return [
            step.to_model()
            for step in template.steps
        ]
