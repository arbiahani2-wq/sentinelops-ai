from __future__ import annotations

from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


class RunbookStepEnrichment(BaseModel):
    """Explanatory enrichment for an existing runbook step."""

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
    )

    step_id: str = Field(min_length=1, max_length=64)
    explanation: str = Field(min_length=10, max_length=600)


class RunbookEnrichment(BaseModel):
    """Validated enrichment with a deterministic summary."""

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
    )

    summary: str = Field(min_length=10, max_length=1000)

    step_explanations: list[RunbookStepEnrichment] = Field(
        default_factory=list,
        max_length=30,
    )

    @model_validator(mode="after")
    def validate_unique_step_ids(self) -> RunbookEnrichment:
        step_ids = [item.step_id for item in self.step_explanations]

        if len(step_ids) != len(set(step_ids)):
            raise ValueError("Enrichment step IDs must be unique.")

        return self


class RunbookEnrichmentItem(BaseModel):
    """LLM output associated with one existing runbook."""

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
    )

    runbook_id: UUID

    step_explanations: list[RunbookStepEnrichment] = Field(
        default_factory=list,
        max_length=30,
    )

    @model_validator(mode="after")
    def validate_unique_step_ids(self) -> RunbookEnrichmentItem:
        step_ids = [item.step_id for item in self.step_explanations]

        if len(step_ids) != len(set(step_ids)):
            raise ValueError("Enrichment step IDs must be unique.")

        return self


class RunbookEnrichmentBatch(BaseModel):
    """Structured response containing multiple runbook enrichments."""

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
    )

    items: list[RunbookEnrichmentItem] = Field(
        min_length=1,
        max_length=20,
    )

    @model_validator(mode="after")
    def validate_unique_runbook_ids(self) -> RunbookEnrichmentBatch:
        runbook_ids = [item.runbook_id for item in self.items]

        if len(runbook_ids) != len(set(runbook_ids)):
            raise ValueError("Enrichment runbook IDs must be unique.")

        return self
