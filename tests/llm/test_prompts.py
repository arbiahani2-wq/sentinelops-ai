import json
from types import SimpleNamespace
from uuid import uuid4

import pytest

from sentinelops.llm.prompts import (
    RUNBOOK_ENRICHMENT_SYSTEM_PROMPT,
    build_runbook_enrichment_messages,
)
from sentinelops.models.runbook import (
    RunbookRiskLevel,
    RunbookStatus,
)


def make_runbook():
    runbook_id = uuid4()

    hypothesis = SimpleNamespace(
        model_dump=lambda mode: {
            "code": "MEMORY_PRESSURE",
            "title": "Memory pressure",
            "summary": "Elevated memory consumption detected.",
            "confidence": "medium",
            "affected_resources": ["astronomy-db"],
        }
    )

    step = SimpleNamespace(
        step_id="observe_memory",
        title="Observe memory utilization",
        step_type=SimpleNamespace(value="observation"),
        description="Inspect current memory utilization.",
        instructions=["Check the memory utilization metric."],
        preconditions=[],
        expected_results=["Current memory utilization is available."],
    )

    return SimpleNamespace(
        runbook_id=runbook_id,
        status=RunbookStatus.READY_FOR_REVIEW,
        overall_risk=RunbookRiskLevel.LOW,
        human_approval_required=False,
        blockers=[],
        hypothesis=hypothesis,
        steps=[step],
    )


def extract_payload(messages):
    content = messages[1]["content"]
    json_content = content.split(
        "<RUNBOOK_DATA_JSON>\n", 1
    )[1].split("\n</RUNBOOK_DATA_JSON>", 1)[0]

    return json.loads(json_content)


def test_builds_system_and_user_messages():
    messages = build_runbook_enrichment_messages([make_runbook()])

    assert len(messages) == 2
    assert messages[0]["role"] == "system"
    assert messages[1]["role"] == "user"


def test_includes_runbook_and_diagnostic_context():
    runbook = make_runbook()
    messages = build_runbook_enrichment_messages([runbook])

    payload = extract_payload(messages)

    item = payload["runbooks"][0]

    assert item["runbook_id"] == str(runbook.runbook_id)
    assert "hypothesis" not in item
    assert item["steps"][0]["step_id"] == "observe_memory"


def test_does_not_send_action_references_or_step_risk():
    messages = build_runbook_enrichment_messages([make_runbook()])
    content = messages[1]["content"]

    assert "action_ref" not in content
    assert "risk_level" not in content
    assert '"status"' not in content
    assert '"overall_risk"' not in content
    assert '"human_approval_required"' not in content


def test_excludes_operational_metadata_from_payload():
    runbook = make_runbook()
    runbook.human_approval_required = True
    runbook.blockers = ["Manual review required."]

    payload = extract_payload(
        build_runbook_enrichment_messages([runbook])
    )

    item = payload["runbooks"][0]

    assert "human_approval_required" not in item
    assert "status" not in item
    assert "overall_risk" not in item
    assert "blockers" not in item


def test_rejects_empty_runbook_list():
    with pytest.raises(ValueError, match="At least one runbook"):
        build_runbook_enrichment_messages([])


def test_rejects_duplicate_runbook_ids():
    runbook = make_runbook()

    with pytest.raises(ValueError, match="Runbook IDs must be unique"):
        build_runbook_enrichment_messages([runbook, runbook])


def test_system_prompt_contains_safety_rules():
    prompt = RUNBOOK_ENRICHMENT_SYSTEM_PROMPT

    assert "N'invente aucune commande shell" in prompt
    assert "Ne modifie aucune instruction originale" in prompt
    assert "Ne transfère jamais à une étape une information" in prompt
    assert "Ne recommande aucune correction" in prompt
    assert "N'ajoute aucun nombre ou seuil absent" in prompt
    assert "français grammatical et naturel" in prompt
    assert "une ou deux phrases courtes" in prompt
    assert "EXEMPLE DE STYLE" in prompt
    assert "vocabulaire français courant et professionnel" in prompt
    assert "examiner, vérifier, relever, comparer" in prompt
    assert "N'utilise jamais « inspectuer »" in prompt
    assert "l'orthographe, les accords" in prompt
    assert "Aucune vérification importante ne" in prompt
    assert "La concision ne doit jamais entraîner" in prompt
    assert "jusqu'à trois phrases" in prompt
