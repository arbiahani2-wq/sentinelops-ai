from datetime import UTC
from math import inf, nan
from uuid import UUID

import pytest
from pydantic import ValidationError

from sentinelops.models.anomaly import (
    Anomaly,
    AnomalySeverity,
    DetectionMethod,
    ResourceType,
)


@pytest.fixture
def valid_anomaly_data():
    return {
        "resource_type": ResourceType.CONTAINER,
        "resource_name": "checkout",
        "metric_name": "cpu_utilization_percent",
        "observed_value": 95.5,
        "detection_method": DetectionMethod.THRESHOLD,
        "severity": AnomalySeverity.HIGH,
        "message": "Container CPU usage exceeds the configured threshold",
    }


def test_anomaly_creation_with_required_fields(valid_anomaly_data):
    anomaly = Anomaly(**valid_anomaly_data)

    assert anomaly.resource_name == "checkout"
    assert anomaly.observed_value == 95.5
    assert anomaly.severity == AnomalySeverity.HIGH


def test_anomaly_generates_unique_ids(valid_anomaly_data):
    first = Anomaly(**valid_anomaly_data)
    second = Anomaly(**valid_anomaly_data)

    assert isinstance(first.anomaly_id, UUID)
    assert first.anomaly_id != second.anomaly_id


def test_anomaly_default_timestamp_is_utc(valid_anomaly_data):
    anomaly = Anomaly(**valid_anomaly_data)

    assert anomaly.detected_at.tzinfo == UTC


def test_anomaly_accepts_optional_details(valid_anomaly_data):
    valid_anomaly_data.update(
        {
            "expected_value": 40.0,
            "threshold_value": 80.0,
            "score": 2.5,
        }
    )

    anomaly = Anomaly(**valid_anomaly_data)

    assert anomaly.expected_value == 40.0
    assert anomaly.threshold_value == 80.0
    assert anomaly.score == 2.5


def test_anomaly_optional_fields_default_to_none(valid_anomaly_data):
    anomaly = Anomaly(**valid_anomaly_data)

    assert anomaly.expected_value is None
    assert anomaly.threshold_value is None
    assert anomaly.score is None


def test_anomaly_rejects_extra_fields(valid_anomaly_data):
    valid_anomaly_data["unexpected"] = "value"

    with pytest.raises(ValidationError):
        Anomaly(**valid_anomaly_data)


@pytest.mark.parametrize(
    "field,value",
    [
        ("resource_type", "invalid"),
        ("detection_method", "invalid"),
        ("severity", "invalid"),
    ],
)
def test_anomaly_rejects_invalid_enum_values(valid_anomaly_data, field, value):
    valid_anomaly_data[field] = value

    with pytest.raises(ValidationError):
        Anomaly(**valid_anomaly_data)


@pytest.mark.parametrize(
    "field",
    ["resource_name", "metric_name", "message"],
)
def test_anomaly_rejects_empty_strings(valid_anomaly_data, field):
    valid_anomaly_data[field] = ""

    with pytest.raises(ValidationError):
        Anomaly(**valid_anomaly_data)


@pytest.mark.parametrize("value", [nan, inf, -inf])
def test_anomaly_rejects_non_finite_observed_value(valid_anomaly_data, value):
    valid_anomaly_data["observed_value"] = value

    with pytest.raises(ValidationError):
        Anomaly(**valid_anomaly_data)


@pytest.mark.parametrize(
    "field",
    ["expected_value", "threshold_value", "score"],
)
@pytest.mark.parametrize("value", [nan, inf, -inf])
def test_anomaly_rejects_non_finite_optional_values(valid_anomaly_data, field, value):
    valid_anomaly_data[field] = value

    with pytest.raises(ValidationError):
        Anomaly(**valid_anomaly_data)


def test_anomaly_enum_values():
    assert AnomalySeverity.CRITICAL == "critical"
    assert DetectionMethod.Z_SCORE == "z_score"
    assert ResourceType.SERVICE == "service"
