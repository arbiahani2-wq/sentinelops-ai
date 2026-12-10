from collections.abc import Sequence
from typing import Any, Protocol

from sentinelops.llm.prompts import build_runbook_enrichment_messages
from sentinelops.llm.retry import RetryFailedError, RetryPolicy
from sentinelops.llm.schemas import (
    get_runbook_enrichment_schema,
    parse_runbook_enrichment_response,
)
from sentinelops.models.enrichment import RunbookEnrichment
from sentinelops.models.runbook import (
    RunbookEnrichmentStatus,
    RunbookReport,
)


class OllamaChatProtocol(Protocol):
    """Interface expected from an Ollama-compatible chat client."""

    async def chat(
        self,
        messages: list[dict[str, str]],
        *,
        response_format: str | dict[str, Any] | None = None,
    ) -> str:
        """Generate a response using the configured LLM."""


class RunbookEnricher:
    """Enrich deterministic runbooks without modifying trusted steps."""

    def __init__(
        self,
        client: OllamaChatProtocol,
        *,
        retry_policy: RetryPolicy | None = None,
    ) -> None:
        self._client = client
        self._retry_policy = (
            retry_policy if retry_policy is not None else RetryPolicy()
        )

    async def enrich(
        self,
        runbooks: Sequence[RunbookReport],
    ) -> list[RunbookReport]:
        """Enrich a batch of runbooks or preserve them through fallback."""

        if not runbooks:
            return []

        messages = build_runbook_enrichment_messages(runbooks)
        schema = get_runbook_enrichment_schema()

        attempts_used = 0

        async def request_enrichment(attempt: int):
            nonlocal attempts_used
            attempts_used = attempt

            content = await self._client.chat(
                messages,
                response_format=schema,
            )

            return parse_runbook_enrichment_response(
                content,
                runbooks,
            )

        try:
            enrichments = await self._retry_policy.execute(
                request_enrichment
            )

        except RetryFailedError as exc:
            error = (
                f"{type(exc.last_error).__name__}: {exc.last_error}"
            )[:1000]

            return [
                self._update_report(
                    runbook,
                    status=RunbookEnrichmentStatus.FALLBACK,
                    attempts=exc.attempts,
                    error=error,
                )
                for runbook in runbooks
            ]

        return [
            self._update_report(
                runbook,
                status=RunbookEnrichmentStatus.SUCCESS,
                attempts=attempts_used,
                enrichment=enrichments[runbook.runbook_id],
            )
            for runbook in runbooks
        ]

    @staticmethod
    def _update_report(
        runbook: RunbookReport,
        *,
        status: RunbookEnrichmentStatus,
        attempts: int,
        enrichment: RunbookEnrichment | None = None,
        error: str | None = None,
    ) -> RunbookReport:
        """Create a validated copy while preserving trusted runbook data."""

        data = runbook.model_dump(mode="python")

        data.update(
            {
                "enrichment_status": status,
                "enrichment_attempts": attempts,
                "enrichment": enrichment,
                "enrichment_error": error,
            }
        )

        return RunbookReport.model_validate(data)
