import argparse
import asyncio
import sys
from collections import Counter

import docker

from sentinelops.agents.factory import (
    create_anomaly_detector_agent,
    create_diagnostician_agent,
)
from sentinelops.collectors.prometheus import PrometheusClient
from sentinelops.health.docker import DockerHealthCollector
from sentinelops.health.engine import HealthEngine


class ReportingHealthProvider:
    """Expose the HealthEngine snapshot for validation reporting."""

    def __init__(self, engine: HealthEngine) -> None:
        self._engine = engine
        self.snapshot = None

    async def collect(self):
        self.snapshot = await self._engine.collect()
        return self.snapshot


def print_anomaly_report(report) -> None:
    print("\n========== AGENT 1 SUMMARY ==========")
    print(f"Execution status : {report.execution_status}")
    print(f"History status   : {report.history_status}")
    print(f"Duration         : {report.duration_ms:.2f} ms")
    print(f"Containers       : {len(report.metrics_snapshot.containers)}")
    print(f"Services         : {len(report.metrics_snapshot.services)}")
    print(f"History series   : {report.history_series_count}")
    print(f"History samples  : {report.history_sample_count}")
    print(f"Anomalies        : {report.anomaly_count}")

    print("\nDetector statuses:")
    for name, status in report.detector_statuses.items():
        print(f"  {name:<24}: {status}")

    if report.detector_errors:
        print("\nDetector errors:")
        for name, error in report.detector_errors.items():
            print(f"  {name}: {error}")

    if not report.anomalies:
        print("\nNo anomalies detected.")
        return

    print("\nDetected anomalies:")
    for anomaly in report.anomalies:
        print(
            f"  [{anomaly.severity.value}] "
            f"{anomaly.resource_type.value}:{anomaly.resource_name} / "
            f"{anomaly.metric_name} = {anomaly.observed_value:.4g} "
            f"({anomaly.detection_method.value})"
        )


def print_health_snapshot(snapshot) -> None:
    print("\n========== INFRASTRUCTURE HEALTH ==========")

    if snapshot is None:
        print("No health snapshot available.")
        return

    print(f"Overall status: {snapshot.overall_status.value}")

    docker_checks = {
        name: check
        for name, check in snapshot.components.items()
        if name.startswith("container:")
    }

    target_checks = {
        name: check
        for name, check in snapshot.components.items()
        if name.startswith("target:")
    }

    docker_statuses = Counter(
        check.status.value for check in docker_checks.values()
    )

    print(f"Docker containers inspected: {len(docker_checks)}")
    for status, count in sorted(docker_statuses.items()):
        print(f"  {status:<14}: {count}")

    target_up = sum(
        check.details.get("up") == 1.0
        for check in target_checks.values()
    )

    print(f"Prometheus targets: {len(target_checks)}")
    print(f"  up: {target_up}")
    print(f"  down: {len(target_checks) - target_up}")

    for name in sorted(snapshot.components):
        if name in {"prometheus", "docker"}:
            check = snapshot.components[name]
            print(
                f"  {name}: {check.status.value} - "
                f"{check.message or 'No message'}"
            )


def print_diagnostic_report(report) -> None:
    print("\n========== AGENT 2 DIAGNOSTIC REPORT ==========")
    print(f"Run ID             : {report.run_id}")
    print(f"Source Agent 1 ID  : {report.source_run_id}")
    print(f"Execution status   : {report.execution_status}")
    print(f"Diagnostic status  : {report.diagnostic_status}")
    print(f"Health collection  : {report.health_status}")
    print(f"Duration           : {report.duration_ms:.2f} ms")
    print(f"Anomaly count      : {report.anomaly_count}")
    print(f"Hypotheses         : {len(report.hypotheses)}")

    if report.health_error:
        print(f"Health error       : {report.health_error}")

    if not report.hypotheses:
        print("\nNo diagnostic hypotheses generated.")
        return

    for index, hypothesis in enumerate(report.hypotheses, start=1):
        print(f"\n--- Hypothesis {index} ---")
        print(f"Code       : {hypothesis.code}")
        print(f"Title      : {hypothesis.title}")
        print(f"Confidence : {hypothesis.confidence.value}")
        print(f"Summary    : {hypothesis.summary}")

        print("Affected resources:")
        for resource in hypothesis.affected_resources:
            print(f"  - {resource}")

        print("Evidence:")
        for evidence in hypothesis.evidence:
            classification = {
                True: "SUPPORTS",
                False: "CONTRADICTS",
                None: "CONTEXT",
            }[evidence.supports_hypothesis]

            resource = (
                f"{evidence.resource_type.value}:{evidence.resource_name}"
                if evidence.resource_type and evidence.resource_name
                else "N/A"
            )

            print(
                f"  [{classification}] [{evidence.source.value}] "
                f"{resource}"
            )
            print(f"      {evidence.description}")

            if evidence.metric_name:
                print(f"      Metric: {evidence.metric_name}")

            if evidence.observed_value is not None:
                print(f"      Value: {evidence.observed_value}")

        if hypothesis.missing_information:
            print("Missing information:")
            for item in hypothesis.missing_information:
                print(f"  - {item}")

        if hypothesis.recommended_checks:
            print("Recommended checks:")
            for item in hypothesis.recommended_checks:
                print(f"  - {item}")


async def main(args: argparse.Namespace) -> None:
    print("========== SENTINELIOPS - AGENT 2 VALIDATION ==========")
    print(f"Prometheus URL : {args.url}")
    print(f"History window : {args.window}s")
    print(f"History step   : {args.step}s")
    print(f"History enabled: {not args.no_history}")

    docker_client = None

    try:
        # One Docker client shared with the Docker health collector.
        docker_client = docker.from_env()
        docker_client.ping()
        print("Docker connection: OK")

        # One Prometheus client shared by Agent 1 and HealthEngine.
        async with PrometheusClient(base_url=args.url) as prometheus:
            health_engine = HealthEngine(
                client=prometheus,
                docker_collector=DockerHealthCollector(docker_client),
            )

            reporting_health = ReportingHealthProvider(health_engine)

            anomaly_agent = create_anomaly_detector_agent(
                prometheus,
                use_prometheus_history=not args.no_history,
                history_window_seconds=args.window,
                history_step_seconds=args.step,
            )

            diagnostician = create_diagnostician_agent(
                health_provider=reporting_health,
            )

            # Stage 1: collect metrics and detect anomalies.
            anomaly_report = await anomaly_agent.run()
            print_anomaly_report(anomaly_report)

            # Stage 2: collect health, correlate and diagnose.
            diagnostic_report = await diagnostician.run(anomaly_report)

            print_health_snapshot(reporting_health.snapshot)
            print_diagnostic_report(diagnostic_report)

            # Verify the hand-off between Agent 1 and Agent 2.
            assert (
                diagnostic_report.source_run_id == anomaly_report.run_id
            ), "Agent 2 report does not reference the Agent 1 run."

            print("\n========== VALIDATION RESULT ==========")
            print("Agent 1 execution completed.")
            print("Agent 2 execution completed.")
            print("Agent 1 -> Agent 2 hand-off verified.")
            print("No remediation action was executed.")

    finally:
        if docker_client is not None:
            docker_client.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Validate Agent 2 against real Prometheus and Docker."
    )

    parser.add_argument(
        "--url",
        default="http://localhost:9090",
        help="Prometheus base URL.",
    )
    parser.add_argument(
        "--window",
        type=int,
        default=3600,
        help="Agent 1 history window in seconds.",
    )
    parser.add_argument(
        "--step",
        type=int,
        default=60,
        help="Agent 1 history query step in seconds.",
    )
    parser.add_argument(
        "--no-history",
        action="store_true",
        help="Disable Agent 1 historical metric collection.",
    )

    arguments = parser.parse_args()

    if arguments.window <= 0 or arguments.step <= 0:
        parser.error("--window and --step must be positive.")

    try:
        asyncio.run(main(arguments))
    except Exception as exc:
        print(
            f"\nVALIDATION FAILED: {type(exc).__name__}: {exc}",
            file=sys.stderr,
        )
        raise SystemExit(1) from exc
