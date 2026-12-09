import pytest
from pydantic import ValidationError

from sentinelops.models.anomaly import ResourceType
from sentinelops.models.detection import IsolationForestRule


@pytest.fixture
def valid_rule_data():
    return {
        "resource_type": ResourceType.CONTAINER,
        "metric_name": "cpu_utilization_percent",
    }


def test_isolation_forest_rule_defaults(valid_rule_data):
    rule = IsolationForestRule(**valid_rule_data)

    assert rule.contamination == 0.05
    assert rule.n_estimators == 100
    assert rule.min_samples == 20
    assert rule.random_state == 42
    assert rule.enabled is True


def test_isolation_forest_rule_custom_values(valid_rule_data):
    valid_rule_data.update(
        {
            "contamination": 0.1,
            "n_estimators": 200,
            "min_samples": 30,
            "random_state": 123,
            "enabled": False,
        }
    )

    rule = IsolationForestRule(**valid_rule_data)

    assert rule.contamination == 0.1
    assert rule.n_estimators == 200
    assert rule.min_samples == 30
    assert rule.random_state == 123
    assert rule.enabled is False


@pytest.mark.parametrize(
    "value",
    [0, -0.1, 0.6, float("nan"), float("inf"), -float("inf")],
)
def test_rejects_invalid_contamination(valid_rule_data, value):
    valid_rule_data["contamination"] = value

    with pytest.raises(ValidationError):
        IsolationForestRule(**valid_rule_data)


@pytest.mark.parametrize("value", [0.001, 0.5])
def test_accepts_contamination_boundaries(valid_rule_data, value):
    valid_rule_data["contamination"] = value

    rule = IsolationForestRule(**valid_rule_data)

    assert rule.contamination == value


@pytest.mark.parametrize("value", [0, 9, -1])
def test_rejects_invalid_n_estimators(valid_rule_data, value):
    valid_rule_data["n_estimators"] = value

    with pytest.raises(ValidationError):
        IsolationForestRule(**valid_rule_data)


@pytest.mark.parametrize("value", [0, 1, -1])
def test_rejects_invalid_min_samples(valid_rule_data, value):
    valid_rule_data["min_samples"] = value

    with pytest.raises(ValidationError):
        IsolationForestRule(**valid_rule_data)


def test_rejects_empty_metric_name(valid_rule_data):
    valid_rule_data["metric_name"] = ""

    with pytest.raises(ValidationError):
        IsolationForestRule(**valid_rule_data)


def test_rejects_invalid_resource_type(valid_rule_data):
    valid_rule_data["resource_type"] = "invalid"

    with pytest.raises(ValidationError):
        IsolationForestRule(**valid_rule_data)


def test_rejects_extra_fields(valid_rule_data):
    valid_rule_data["unexpected"] = "value"

    with pytest.raises(ValidationError):
        IsolationForestRule(**valid_rule_data)


def test_rule_is_immutable(valid_rule_data):
    rule = IsolationForestRule(**valid_rule_data)

    with pytest.raises(ValidationError):
        rule.enabled = False


def test_rule_can_be_disabled(valid_rule_data):
    valid_rule_data["enabled"] = False

    rule = IsolationForestRule(**valid_rule_data)

    assert rule.enabled is False
