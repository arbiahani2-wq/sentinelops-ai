import json
from types import SimpleNamespace
from uuid import uuid4

import pytest

from sentinelops.llm.schemas import (
    RunbookEnrichmentValidationError,
    get_runbook_enrichment_schema,
    parse_runbook_enrichment_response,
)


def make_runbook(runbook_id=None, step_ids=None):
    return SimpleNamespace(
        runbook_id=runbook_id or uuid4(),
        hypothesis=SimpleNamespace(
            summary="Diagnostic summary provided by Agent 2."
        ),
        steps=[
            SimpleNamespace(step_id=step_id)
            for step_id in (step_ids or ["observe_memory"])
        ],
    )


def make_response(runbook_id, step_id="observe_memory"):
    return json.dumps({
        "items": [
            {
                "runbook_id": str(runbook_id),
                "step_explanations": [
                    {
                        "step_id": step_id,
                        "explanation": (
                            "Cette étape permet de vérifier "
                            "la consommation mémoire actuelle."
                        ),
                    }
                ],
            }
        ]
    })


def test_returns_pydantic_enrichment():
    runbook = make_runbook()

    result = parse_runbook_enrichment_response(
        make_response(runbook.runbook_id),
        [runbook],
    )

    enrichment = result[runbook.runbook_id]

    assert enrichment.summary == runbook.hypothesis.summary
    assert enrichment.step_explanations[0].step_id == "observe_memory"


def test_accepts_multiple_runbooks():
    first = make_runbook()
    second = make_runbook(step_ids=["verify_memory"])

    response = {
        "items": [
            json.loads(make_response(first.runbook_id))["items"][0],
            json.loads(
                make_response(
                    second.runbook_id,
                    "verify_memory",
                )
            )["items"][0],
        ]
    }

    result = parse_runbook_enrichment_response(
        json.dumps(response),
        [first, second],
    )

    assert set(result) == {first.runbook_id, second.runbook_id}


def test_rejects_invalid_json():
    runbook = make_runbook()

    with pytest.raises(RunbookEnrichmentValidationError):
        parse_runbook_enrichment_response(
            "not valid JSON",
            [runbook],
        )


def test_rejects_missing_runbook():
    first = make_runbook()
    second = make_runbook()

    with pytest.raises(
        RunbookEnrichmentValidationError,
        match="Missing",
    ):
        parse_runbook_enrichment_response(
            make_response(first.runbook_id),
            [first, second],
        )


def test_rejects_unexpected_runbook():
    expected = make_runbook()
    unexpected = make_runbook()

    with pytest.raises(
        RunbookEnrichmentValidationError,
        match="Unexpected",
    ):
        parse_runbook_enrichment_response(
            make_response(unexpected.runbook_id),
            [expected],
        )


def test_rejects_unknown_step_id():
    runbook = make_runbook()

    with pytest.raises(
        RunbookEnrichmentValidationError,
        match="unknown step IDs",
    ):
        parse_runbook_enrichment_response(
            make_response(
                runbook.runbook_id,
                "invented_step",
            ),
            [runbook],
        )


def test_rejects_duplicate_source_runbook_ids():
    runbook = make_runbook()

    with pytest.raises(ValueError, match="must be unique"):
        parse_runbook_enrichment_response(
            make_response(runbook.runbook_id),
            [runbook, runbook],
        )


def test_rejects_empty_source_runbooks():
    with pytest.raises(ValueError, match="At least one runbook"):
        parse_runbook_enrichment_response("{}", [])


def test_generates_json_schema():
    schema = get_runbook_enrichment_schema()

    assert schema["type"] == "object"
    assert "items" in schema["properties"]
    assert "items" in schema["required"]



def test_rejects_llm_generated_summary():
    runbook = make_runbook()
    payload = json.loads(make_response(runbook.runbook_id))
    payload["items"][0]["summary"] = "Invented summary."

    with pytest.raises(RunbookEnrichmentValidationError):
        parse_runbook_enrichment_response(
            json.dumps(payload),
            [runbook],
        )
