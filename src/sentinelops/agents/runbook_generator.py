from typing import Protocol

from sentinelops.models.diagnosis import DiagnosticReport, IncidentHypothesis
from sentinelops.models.runbook import (
    RunbookReport,
    RunbookStatus,
    RunbookStep,
)
from sentinelops.remediation.action_registry import ActionRegistry
from sentinelops.remediation.runbook_catalog import RunbookCatalog


class RunbookCatalogProtocol(Protocol):
    """Interface expected from a runbook catalog."""

    def get_template(self, hypothesis_code: str):
        """Return a matching template or None."""

    def build_steps(self, hypothesis_code: str) -> list[RunbookStep]:
        """Build validated steps for a diagnostic hypothesis."""


class RunbookEnricherProtocol(Protocol):
    """Interface expected from an optional runbook enricher."""

    async def enrich(
        self,
        runbooks: list[RunbookReport],
    ) -> list[RunbookReport]:
        """Enrich deterministic runbooks."""


class RunbookGeneratorAgentError(RuntimeError):
    """Raised when the Runbook Generator cannot complete its run."""

    def __init__(self, stage: str, message: str) -> None:
        self.stage = stage
        super().__init__(message)


class RunbookGeneratorAgent:
    """Generate structured intervention plans from diagnostic reports."""

    name = "runbook_generator"

    def __init__(
        self,
        catalog: RunbookCatalogProtocol | None = None,
        enricher: RunbookEnricherProtocol | None = None,
        action_registry: ActionRegistry | None = None,
    ) -> None:
        self._catalog = catalog if catalog is not None else RunbookCatalog()
        self._enricher = enricher
        self._action_registry = (
            action_registry
            if action_registry is not None
            else ActionRegistry()
        )

    async def run(
        self,
        diagnostic_report: DiagnosticReport,
    ) -> list[RunbookReport]:
        """
        Generate deterministic runbooks and optionally enrich them.

        Unsupported hypotheses produce blocked reports rather than
        guessed procedures. Enrichment is optional.
        """

        if diagnostic_report.diagnostic_status != "findings":
            return []

        if not diagnostic_report.hypotheses:
            raise RunbookGeneratorAgentError(
                stage="input_validation",
                message=(
                    "Diagnostic status is 'findings' but no hypotheses "
                    "were provided."
                ),
            )

        try:
            runbooks = [
                self._generate_for_hypothesis(
                    diagnostic_report,
                    hypothesis,
                )
                for hypothesis in diagnostic_report.hypotheses
            ]

            # Validate action references before optional LLM enrichment.
            for runbook in runbooks:
                self._validate_action_references(runbook)

            if self._enricher is not None:
                runbooks = await self._enricher.enrich(runbooks)

            # Revalidate the final output after enrichment.
            for runbook in runbooks:
                self._validate_action_references(runbook)

            return runbooks

        except Exception as exc:
            raise RunbookGeneratorAgentError(
                stage="runbook_generation",
                message="Runbook Generator could not build the runbooks.",
            ) from exc

    def _generate_for_hypothesis(
        self,
        diagnostic_report: DiagnosticReport,
        hypothesis: IncidentHypothesis,
    ) -> RunbookReport:
        """Build a deterministic runbook for one diagnostic hypothesis."""

        template = self._catalog.get_template(hypothesis.code)

        blockers: list[str] = []

        if template is None:
            blockers.append(
                f"No runbook template registered for hypothesis "
                f"'{hypothesis.code}'."
            )
            steps: list[RunbookStep] = []

        else:
            steps = self._catalog.build_steps(hypothesis.code)

            steps = [
                RunbookStep.model_validate(
                    {
                        **step.model_dump(),
                        "related_anomaly_ids": list(hypothesis.anomaly_ids),
                    }
                )
                for step in steps
            ]

        if diagnostic_report.execution_status == "degraded":
            blockers.append(
                "Source diagnosis was degraded. Review incomplete "
                "diagnostic information before approving this runbook."
            )

        return RunbookReport(
            agent_name=self.name,
            source_diagnostic_run_id=diagnostic_report.run_id,
            source_detection_run_id=diagnostic_report.source_run_id,
            hypothesis=hypothesis,
            steps=steps,
            blockers=blockers,
        )


    def _validate_action_references(self, runbook: RunbookReport) -> None:
        """Block runbooks that reference actions outside the allowlist."""

        try:
            self._action_registry.validate_steps(runbook.steps)
        except ValueError as exc:
            blocker = f"Action registry validation failed: {exc}"

            if blocker not in runbook.blockers:
                runbook.blockers.append(blocker)

            runbook.status = RunbookStatus.BLOCKED
