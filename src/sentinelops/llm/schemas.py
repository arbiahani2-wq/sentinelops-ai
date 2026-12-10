from collections.abc import Sequence
from uuid import UUID

from pydantic import ValidationError

from sentinelops.models.enrichment import (
    RunbookEnrichment,
    RunbookEnrichmentBatch,
)
from sentinelops.models.runbook import RunbookReport


class RunbookEnrichmentValidationError(ValueError):
    """Raised when an LLM response violates enrichment constraints."""

    retryable = True


def get_runbook_enrichment_schema() -> dict:
    """Return the JSON schema sent to Ollama."""

    return RunbookEnrichmentBatch.model_json_schema()


def parse_runbook_enrichment_response(
    content: str,
    runbooks: Sequence[RunbookReport],
) -> dict[UUID, RunbookEnrichment]:
    """Validate and associate LLM enrichments with existing runbooks."""

    if not runbooks:
        raise ValueError("At least one runbook is required.")

    expected_ids = [runbook.runbook_id for runbook in runbooks]

    if len(expected_ids) != len(set(expected_ids)):
        raise ValueError("Source runbook IDs must be unique.")

    try:
        batch = RunbookEnrichmentBatch.model_validate_json(content)
    except ValidationError as exc:
        raise RunbookEnrichmentValidationError(
            "LLM response does not match the enrichment JSON schema."
        ) from exc

    returned_ids = {item.runbook_id for item in batch.items}
    expected_id_set = set(expected_ids)

    missing_ids = expected_id_set - returned_ids
    unexpected_ids = returned_ids - expected_id_set

    if missing_ids or unexpected_ids:
        raise RunbookEnrichmentValidationError(
            "LLM returned an incorrect set of runbook IDs. "
            f"Missing: {sorted(map(str, missing_ids))}. "
            f"Unexpected: {sorted(map(str, unexpected_ids))}."
        )

    runbooks_by_id = {
        runbook.runbook_id: runbook
        for runbook in runbooks
    }

    result: dict[UUID, RunbookEnrichment] = {}

    for item in batch.items:
        runbook = runbooks_by_id[item.runbook_id]
        valid_step_ids = {
            step.step_id for step in runbook.steps
        }

        returned_step_ids = {
            explanation.step_id
            for explanation in item.step_explanations
        }

        unknown_step_ids = returned_step_ids - valid_step_ids

        if unknown_step_ids:
            raise RunbookEnrichmentValidationError(
                f"Runbook {item.runbook_id} contains unknown step IDs: "
                f"{sorted(unknown_step_ids)}."
            )

        result[item.runbook_id] = RunbookEnrichment(
            summary=runbook.hypothesis.summary,
            step_explanations=item.step_explanations,
        )

    return result
