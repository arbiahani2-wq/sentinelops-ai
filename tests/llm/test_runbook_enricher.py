import json
from datetime import UTC, datetime
from uuid import uuid4

import pytest

from sentinelops.agents.runbook_generator import RunbookGeneratorAgent
from sentinelops.llm.retry import RetryPolicy
from sentinelops.llm.runbook_enricher import RunbookEnricher
from sentinelops.models.diagnosis import (
    DiagnosticConfidence,
    DiagnosticEvidence,
    DiagnosticEvidenceSource,
    DiagnosticReport,
    IncidentHypothesis,
)
from sentinelops.models.runbook import RunbookEnrichmentStatus


class TemporaryClientError(RuntimeError):
    retryable = True


class PermanentClientError(RuntimeError):
    retryable = False


class FakeOllamaClient:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = 0
        self.messages = []
        self.schemas = []

    async def chat(self, messages, *, response_format=None):
        self.calls += 1
        self.messages.append(messages)
        self.schemas.append(response_format)

        response = self.responses.pop(0)

        if isinstance(response, Exception):
            raise response

        return response


async def make_runbooks(count=1):
    hypotheses = []

    for index in range(count):
        anomaly_id = uuid4()

        hypotheses.append(
            IncidentHypothesis(
                code="MEMORY_PRESSURE",
                title="Potential memory pressure",
                summary="Abnormal memory utilization detected.",
                confidence=DiagnosticConfidence.HIGH,
                affected_resources=[f"container:checkout-{index}"],
                anomaly_ids=[anomaly_id],
                evidence=[
                    DiagnosticEvidence(
                        source=DiagnosticEvidenceSource.ANOMALY,
                        description=(
                            "Memory utilization exceeded its threshold."
                        ),
                        anomaly_id=anomaly_id,
                    )
                ],
                recommended_checks=[
                    "Inspect container memory metrics."
                ],
            )
        )

    now = datetime.now(UTC)

    report = DiagnosticReport(
        source_run_id=uuid4(),
        execution_status="success",
        diagnostic_status="findings",
        started_at=now,
        completed_at=now,
        duration_ms=10.0,
        anomaly_count=count,
        hypotheses=hypotheses,
    )

    return await RunbookGeneratorAgent().run(report)


def make_valid_response(runbooks):
    items = []

    for runbook in runbooks:
        explanations = []

        if runbook.steps:
            explanations.append(
                {
                    "step_id": runbook.steps[0].step_id,
                    "explanation": (
                        "Cette étape permet d'examiner les métriques "
                        "de consommation mémoire."
                    ),
                }
            )

        items.append(
            {
                "runbook_id": str(runbook.runbook_id),
                "step_explanations": explanations,
            }
        )

    return json.dumps({"items": items})


@pytest.mark.asyncio
async def test_successful_enrichment_preserves_deterministic_steps():
    runbooks = await make_runbooks()
    original_steps = [
        step.model_dump(mode="json")
        for step in runbooks[0].steps
    ]

    client = FakeOllamaClient([make_valid_response(runbooks)])
    enricher = RunbookEnricher(client)

    enriched = await enricher.enrich(runbooks)

    result = enriched[0]

    assert client.calls == 1
    assert result.enrichment_status == RunbookEnrichmentStatus.SUCCESS
    assert result.enrichment_attempts == 1
    assert result.enrichment is not None
    assert result.enrichment.summary == runbooks[0].hypothesis.summary
    assert result.enrichment_error is None

    assert [
        step.model_dump(mode="json")
        for step in result.steps
    ] == original_steps

    assert result.runbook_id == runbooks[0].runbook_id
    assert result.hypothesis == runbooks[0].hypothesis
    assert result.overall_risk == runbooks[0].overall_risk
    assert result.status == runbooks[0].status


@pytest.mark.asyncio
async def test_enriches_multiple_runbooks_in_one_request():
    runbooks = await make_runbooks(count=2)

    client = FakeOllamaClient([make_valid_response(runbooks)])
    enricher = RunbookEnricher(client)

    enriched = await enricher.enrich(runbooks)

    assert client.calls == 1
    assert len(enriched) == 2

    assert all(
        item.enrichment_status == RunbookEnrichmentStatus.SUCCESS
        for item in enriched
    )


@pytest.mark.asyncio
async def test_retries_then_succeeds():
    runbooks = await make_runbooks()
    delays = []

    async def fake_sleep(delay):
        delays.append(delay)

    client = FakeOllamaClient(
        [
            TemporaryClientError("Temporary failure"),
            make_valid_response(runbooks),
        ]
    )

    enricher = RunbookEnricher(
        client,
        retry_policy=RetryPolicy(sleep=fake_sleep),
    )

    enriched = await enricher.enrich(runbooks)

    assert client.calls == 2
    assert delays == [1.0]
    assert enriched[0].enrichment_status == RunbookEnrichmentStatus.SUCCESS
    assert enriched[0].enrichment_attempts == 2


@pytest.mark.asyncio
async def test_fallback_after_three_failures():
    runbooks = await make_runbooks()
    delays = []

    async def fake_sleep(delay):
        delays.append(delay)

    client = FakeOllamaClient(
        [
            TemporaryClientError("Failure 1"),
            TemporaryClientError("Failure 2"),
            TemporaryClientError("Failure 3"),
        ]
    )

    enricher = RunbookEnricher(
        client,
        retry_policy=RetryPolicy(sleep=fake_sleep),
    )

    enriched = await enricher.enrich(runbooks)

    result = enriched[0]

    assert client.calls == 3
    assert delays == [1.0, 2.0]
    assert result.enrichment_status == RunbookEnrichmentStatus.FALLBACK
    assert result.enrichment_attempts == 3
    assert result.enrichment is None
    assert result.enrichment_error is not None

    assert [
        step.step_id for step in result.steps
    ] == [
        step.step_id for step in runbooks[0].steps
    ]


@pytest.mark.asyncio
async def test_permanent_error_falls_back_without_retry():
    runbooks = await make_runbooks()
    delays = []

    async def fake_sleep(delay):
        delays.append(delay)

    client = FakeOllamaClient(
        [PermanentClientError("Forbidden")]
    )

    enricher = RunbookEnricher(
        client,
        retry_policy=RetryPolicy(sleep=fake_sleep),
    )

    enriched = await enricher.enrich(runbooks)

    result = enriched[0]

    assert client.calls == 1
    assert delays == []
    assert result.enrichment_status == RunbookEnrichmentStatus.FALLBACK
    assert result.enrichment_attempts == 1
    assert "Forbidden" in result.enrichment_error


@pytest.mark.asyncio
async def test_empty_runbook_list_does_not_call_ollama():
    client = FakeOllamaClient([])
    enricher = RunbookEnricher(client)

    result = await enricher.enrich([])

    assert result == []
    assert client.calls == 0
