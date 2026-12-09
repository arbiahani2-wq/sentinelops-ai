import pytest
from pydantic import ValidationError

from sentinelops.models.anomaly import ResourceType
from sentinelops.models.detection import (
    ThresholdOperator,
    ThresholdRule,
)


@pytest.fixture
def valid_rule_data():
    return {
        "resource_type": ResourceType.CONTAINER,
        "metric_name": "cpu_utilization_percent",
        "warning_threshold": 70.0,
        "critical_threshold": 90.0,
    }


def test_threshold_rule_creation(valid_rule_data):
    rule = ThresholdRule(**valid_rule_data)

    assert rule.metric_name == "cpu_utilization_percent"
    assert rule.operator == ThresholdOperator.GREATER_THAN
    assert rule.enabled is True


def test_threshold_rule_accepts_greater_than(valid_rule_data):
    rule = ThresholdRule(**valid_rule_data)

    assert rule.warning_threshold == 70.0
    assert rule.critical_threshold == 90.0


def test_threshold_rule_accepts_less_than(valid_rule_data):
    valid_rule_data.update(
        {
            "operator": ThresholdOperator.LESS_THAN,
            "warning_threshold": 20.0,
            "critical_threshold": 10.0,
        }
    )

    rule = ThresholdRule(**valid_rule_data)

    assert rule.operator == ThresholdOperator.LESS_THAN
    assert rule.warning_threshold == 20.0
    assert rule.critical_threshold == 10.0


def test_threshold_rule_rejects_invalid_greater_than_order(valid_rule_data):
    valid_rule_data["critical_threshold"] = 60.0

    with pytest.raises(ValidationError):
        ThresholdRule(**valid_rule_data)


def test_threshold_rule_rejects_invalid_less_than_order(valid_rule_data):
    valid_rule_data.update(
        {
            "operator": ThresholdOperator.LESS_THAN,
            "warning_threshold": 10.0,
            "critical_threshold": 20.0,
        }
    )

    with pytest.raises(ValidationError):
        ThresholdRule(**valid_rule_data)


def test_threshold_rule_rejects_equal_thresholds(valid_rule_data):
    valid_rule_data["critical_threshold"] = 70.0

    with pytest.raises(ValidationError):
        ThresholdRule(**valid_rule_data)


def test_threshold_rule_rejects_empty_metric_name(valid_rule_data):
    valid_rule_data["metric_name"] = ""

    with pytest.raises(ValidationError):
        ThresholdRule(**valid_rule_data)


@pytest.mark.parametrize("value", [float("nan"), float("inf"), -float("inf")])
def test_threshold_rule_rejects_non_finite_thresholds(valid_rule_data, value):
    valid_rule_data["warning_threshold"] = value

    with pytest.raises(ValidationError):
        ThresholdRule(**valid_rule_data)


def test_threshold_rule_rejects_extra_fields(valid_rule_data):
    valid_rule_data["unexpected"] = "value"

    with pytest.raises(ValidationError):
        ThresholdRule(**valid_rule_data)


def test_threshold_rule_is_immutable(valid_rule_data):
    rule = ThresholdRule(**valid_rule_data)

    with pytest.raises(ValidationError):
        rule.enabled = False


def test_threshold_rule_can_be_disabled(valid_rule_data):
    valid_rule_data["enabled"] = False

    rule = ThresholdRule(**valid_rule_data)

    assert rule.enabled is False
