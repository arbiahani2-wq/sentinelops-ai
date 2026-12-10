
from typing import Any

import pytest

from sentinelops.agents import create_sentinelops_orchestrator
from sentinelops.models.anomaly import ResourceType
from sentinelops.models.pipeline import PipelineStage, PipelineStatus


class FakePrometheusClient:
    """Simulate the Prometheus instant-query API."""

    def __init__(
        self,
        include_anomalies: bool = True,
        fail: bool = False,
    ) -> None:
        self.include_anomalies = include_anomalies
        self.fail = fail
        self.query_count = 0

    async def query(self, expression: str) -> dict[str, Any]:
        self.query_count += 1

        if self.fail:
            raise RuntimeError("Synthetic Prometheus failure.")

        if not self.include_anomalies:
            return {"result": []}

        metric_name = None
        value = None

        if "container_cpu_utilization_ratio" in expression:
            metric_name = "container_name"
            value = "92.0"

        elif "container_memory_usage_total_bytes" in expression:
            metric_name = "container_name"
            value = "970000000"

        elif "container_memory_usage_limit_bytes" in expression:
            metric_name = "container_name"
            value = "1000000000"

        if metric_name is not None:
            return {
                "result": [
                    {
                        "metric": {"container_name": "checkout"},
                        "value": [1700000000, value],
                    }
                ]
            }

        # HTTP service metrics are empty in this scenario.
        return {"result": []}


def build_metric_history():
    """Provide enough historical samples for the Z-score detector."""

    return {
        (
            ResourceType.CONTAINER,
            "checkout",
            "cpu_utilization_percent",
        ): [
            39.0, 40.0, 41.0, 39.0, 40.0,
            41.0, 39.0, 40.0, 41.0, 40.0,
        ],
        (
            ResourceType.CONTAINER,
            "checkout",
            "memory_utilization_ratio",
        ): [
            0.39, 0.40, 0.41, 0.39, 0.40,
            0.41, 0.39, 0.40, 0.41, 0.40,
        ],
    }


@pytest.mark.asyncio
async def test_complete_pipeline_with_real_three_agents():
    """Test the complete Agent 1 -> Agent 2 -> Agent 3 workflow."""

    prometheus = FakePrometheusClient()

    orchestrator = create_sentinelops_orchestrator(
        prometheus_client=prometheus,
        history=build_metric_history(),
    )

    result = await orchestrator.run()

    # 1. Validate Prometheus collection.
    assert prometheus.query_count == 6

    # 2. Validate Agent 1.
    assert result.anomaly_report is not None
    assert result.anomaly_report.execution_status == "success"

    assert result.anomaly_report.detector_statuses["threshold"] == "success"
    assert result.anomaly_report.detector_statuses["z_score"] == "success"

    assert result.anomaly_report.anomaly_count >= 2

    # 3. Validate Agent 2.
    assert result.diagnostic_report is not None
    assert result.diagnostic_report.diagnostic_status == "findings"

    hypothesis_codes = {
        hypothesis.code
        for hypothesis in result.diagnostic_report.hypotheses
    }

    assert "MEMORY_PRESSURE" in hypothesis_codes
    assert "MEMORY_USAGE_ANOMALY" in hypothesis_codes
    assert "CPU_PRESSURE" in hypothesis_codes

    # 4. Validate Agent 3.
    assert len(result.runbooks) == 3

    runbooks_by_code = {
        runbook.hypothesis.code: runbook
        for runbook in result.runbooks
    }

    assert set(runbooks_by_code) == hypothesis_codes

    for runbook in result.runbooks:
        assert runbook.steps
        assert runbook.status.value == "ready_for_review"

    # 5. Validate complete execution lineage.
    for runbook in result.runbooks:
        assert (
            runbook.source_detection_run_id
            == result.anomaly_report.run_id
        )
        assert (
            runbook.source_diagnostic_run_id
            == result.diagnostic_report.run_id
        )

    # 6. Validate final pipeline.
    assert result.status == PipelineStatus.SUCCESS
    assert result.failed_stage is None
    assert result.error is None

    assert result.duration_ms > 0


@pytest.mark.asyncio
async def test_complete_pipeline_without_anomalies():
    """The complete pipeline must handle healthy metrics."""

    prometheus = FakePrometheusClient(
        include_anomalies=False,
    )

    orchestrator = create_sentinelops_orchestrator(
        prometheus_client=prometheus,
        history=build_metric_history(),
    )

    result = await orchestrator.run()

    assert result.status == PipelineStatus.SUCCESS

    assert result.anomaly_report is not None
    assert result.anomaly_report.anomaly_count == 0

    assert result.diagnostic_report is not None
    assert result.diagnostic_report.diagnostic_status == "no_anomalies"

    assert result.runbooks == []


@pytest.mark.asyncio
async def test_complete_pipeline_handles_prometheus_failure():
    """A Prometheus failure must stop the pipeline at Agent 1."""

    prometheus = FakePrometheusClient(fail=True)

    orchestrator = create_sentinelops_orchestrator(
        prometheus_client=prometheus,
        history=build_metric_history(),
    )

    result = await orchestrator.run()

    assert result.status == PipelineStatus.FAILED

    assert result.failed_stage == PipelineStage.ANOMALY_DETECTION

    assert result.anomaly_report is None
    assert result.diagnostic_report is None
    assert result.runbooks == []

    assert result.error is not None
