import pytest
from pydantic import ValidationError

from sentinelops.models.anomaly import ResourceType
from sentinelops.models.detection import ZScoreRule


@pytest.fixture
def valid_rule_data():
    return {
        "resource_type": ResourceType.CONTAINER,
        "metric_name": "cpu_utilization_percent",
    }


def test_zscore_rule_defaults(valid_rule_data):
    rule = ZScoreRule(**valid_rule_data)

    assert rule.z_score_threshold == 3.0
    assert rule.min_samples == 10
    assert rule.enabled is True


def test_zscore_rule_custom_values(valid_rule_data):
    valid_rule_data.update(
        {
            "z_score_threshold": 2.5,
            "min_samples": 20,
            "enabled": False,
        }
    )

    rule = ZScoreRule(**valid_rule_data)

    assert rule.z_score_threshold == 2.5
    assert rule.min_samples == 20
    assert rule.enabled is False


@pytest.mark.parametrize("value", [0, -1, -3.5])
def test_zscore_rule_rejects_non_positive_threshold(valid_rule_data, value):
    valid_rule_data["z_score_threshold"] = value

    with pytest.raises(ValidationError):
        ZScoreRule(**valid_rule_data)


@pytest.mark.parametrize("value", [float("nan"), float("inf"), -float("inf")])
def test_zscore_rule_rejects_non_finite_threshold(valid_rule_data, value):
    valid_rule_data["z_score_threshold"] = value

    with pytest.raises(ValidationError):
        ZScoreRule(**valid_rule_data)


@pytest.mark.parametrize("value", [0, 1, -1])
def test_zscore_rule_rejects_invalid_min_samples(valid_rule_data, value):
    valid_rule_data["min_samples"] = value

    with pytest.raises(ValidationError):
        ZScoreRule(**valid_rule_data)


def test_zscore_rule_rejects_empty_metric_name(valid_rule_data):
    valid_rule_data["metric_name"] = ""

    with pytest.raises(ValidationError):
        ZScoreRule(**valid_rule_data)


def test_zscore_rule_rejects_invalid_resource_type(valid_rule_data):
    valid_rule_data["resource_type"] = "invalid"

    with pytest.raises(ValidationError):
        ZScoreRule(**valid_rule_data)


def test_zscore_rule_rejects_extra_fields(valid_rule_data):
    valid_rule_data["unexpected"] = "value"

    with pytest.raises(ValidationError):
        ZScoreRule(**valid_rule_data)


def test_zscore_rule_is_immutable(valid_rule_data):
    rule = ZScoreRule(**valid_rule_data)

    with pytest.raises(ValidationError):
        rule.enabled = False


def test_zscore_rule_can_be_disabled(valid_rule_data):
    valid_rule_data["enabled"] = False

    rule = ZScoreRule(**valid_rule_data)

    assert rule.enabled is False
