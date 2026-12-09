import argparse
import asyncio
import sys
from collections import Counter

from sentinelops.agents.factory import create_anomaly_detector_agent
from sentinelops.collectors.prometheus import PrometheusClient


def print_quality(rows: list[dict]) -> None:
    print("\\n========== HISTORICAL SERIES QUALITY ==========")

    if not rows:
        print("No per-series quality metadata available.")
        return

    print(
        f"{'RESOURCE':<22} {'METRIC':<27} {'POINTS':>7} "
        f"{'COVERAGE':>9} {'FIRST EVAL':>20} {'LAST EVAL':>20}"
    )
    print("-" * 112)

    for row in rows:
        first = row.get("first_sample_at")
        last = row.get("last_sample_at")
        first_text = first.replace("T", " ")[:19] if first else "N/A"
        last_text = last.replace("T", " ")[:19] if last else "N/A"

        print(
            f"{row.get('resource_name', '')[:21]:<22} "
            f"{row.get('metric_name', '')[:26]:<27} "
            f"{row.get('sample_count', 0):>7} "
            f"{row.get('coverage_ratio', 0.0) * 100:>8.1f}% "
            f"{first_text:>20} {last_text:>20}"
        )

    print("\\nDetector eligibility:")
    for detector, key in [
        ("Z-Score", "z_score_ready"),
        ("EWMA", "ewma_ready"),
        ("Isolation Forest", "isolation_forest_ready"),
    ]:
        ready = sum(bool(row.get(key)) for row in rows)
        print(f"  {detector:<20}: {ready}/{len(rows)} series ready")


def print_anomalies(anomalies: list) -> None:
    print("\n========== DETECTED ANOMALIES ==========")

    print(f"Total anomalies: {len(anomalies)}")

    methods = Counter(
        getattr(item.detection_method, "value", str(item.detection_method)) for item in anomalies
    )

    for method in (
        "threshold",
        "z_score",
        "ewma",
        "isolation_forest",
    ):
        print(f"  {method:<20}: {methods.get(method, 0)}")

    for anomaly in anomalies:
        method = getattr(
            anomaly.detection_method,
            "value",
            str(anomaly.detection_method),
        )
        severity = getattr(
            anomaly.severity,
            "value",
            str(anomaly.severity),
        )

        print(
            f"  [{severity}] {anomaly.resource_name} / "
            f"{anomaly.metric_name} = {anomaly.observed_value:.4g} "
            f"({method})"
        )


async def main(args: argparse.Namespace) -> None:
    print("========== SENTINELIOPS - AGENT 1 VALIDATION ==========")
    print(f"Prometheus URL : {args.url}")
    print(f"History window : {args.window}s")
    print(f"History step   : {args.step}s")

    async with PrometheusClient(base_url=args.url) as client:
        agent = create_anomaly_detector_agent(
            client,
            use_prometheus_history=True,
            history_window_seconds=args.window,
            history_step_seconds=args.step,
        )

        report = await agent.run()

    print("\n========== EXECUTION SUMMARY ==========")
    print(f"Execution status    : {report.execution_status}")
    print(f"History status      : {report.history_status}")
    print(f"Duration            : {report.duration_ms:.2f} ms")
    print(f"Containers          : {len(report.metrics_snapshot.containers)}")
    print(f"Services            : {len(report.metrics_snapshot.services)}")
    print(f"History series      : {report.history_series_count}")
    print(f"History samples     : {report.history_sample_count}")
    print(f"Quality records     : {len(report.history_series_quality)}")

    if report.history_error:
        print(f"History error       : {report.history_error}")

    print("\n========== DETECTOR STATUSES ==========")
    for name, status in report.detector_statuses.items():
        print(f"{name:<24}: {status}")

    if report.detector_errors:
        print("\nDetector errors:")
        for name, error in report.detector_errors.items():
            print(f"  {name}: {error}")

    print_quality(report.history_series_quality)
    print_anomalies(report.anomalies)

    print("\n========== VALIDATION RESULT ==========")
    print(f"Agent run ID: {report.run_id}")
    print(f"Completed at: {report.completed_at.isoformat()}")
    print("Agent execution completed.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run Agent 1 against a real Prometheus instance.")
    parser.add_argument(
        "--url",
        default="http://localhost:9090",
        help="Prometheus base URL.",
    )
    parser.add_argument(
        "--window",
        type=int,
        default=3600,
        help="History window in seconds (default: 3600).",
    )
    parser.add_argument(
        "--step",
        type=int,
        default=60,
        help="Prometheus history query step in seconds (default: 60).",
    )

    arguments = parser.parse_args()

    try:
        asyncio.run(main(arguments))
    except Exception as exc:
        print(
            f"\nVALIDATION FAILED: {type(exc).__name__}: {exc}",
            file=sys.stderr,
        )
        raise SystemExit(1) from exc
