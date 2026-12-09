import pytest
from pydantic import ValidationError

from sentinelops.models.anomaly import ResourceType
from sentinelops.models.detection import EWMARule


@pytest.fixture
def valid_rule_data():
    return {
        "resource_type": ResourceType.CONTAINER,
        "metric_name": "cpu_utilization_percent",
    }


def test_ewma_rule_defaults(valid_rule_data):
    rule = EWMARule(**valid_rule_data)

    assert rule.alpha == 0.3
    assert rule.deviation_threshold == 3.0
    assert rule.min_samples == 10
    assert rule.enabled is True


def test_ewma_rule_custom_values(valid_rule_data):
    valid_rule_data.update(
        {
            "alpha": 0.5,
            "deviation_threshold": 2.5,
            "min_samples": 20,
            "enabled": False,
        }
    )

    rule = EWMARule(**valid_rule_data)

    assert rule.alpha == 0.5
    assert rule.deviation_threshold == 2.5
    assert rule.min_samples == 20
    assert rule.enabled is False


@pytest.mark.parametrize("value", [0, -0.1, 1.1, 2])
def test_ewma_rule_rejects_invalid_alpha(valid_rule_data, value):
    valid_rule_data["alpha"] = value

    with pytest.raises(ValidationError):
        EWMARule(**valid_rule_data)


def test_ewma_rule_accepts_alpha_boundaries(valid_rule_data):
    for alpha in (0.001, 1.0):
        valid_rule_data["alpha"] = alpha
        rule = EWMARule(**valid_rule_data)
        assert rule.alpha == alpha


@pytest.mark.parametrize(
    "value",
    [0, -1, -3.5, float("nan"), float("inf"), -float("inf")],
)
def test_ewma_rule_rejects_invalid_deviation_threshold(valid_rule_data, value):
    valid_rule_data["deviation_threshold"] = value

    with pytest.raises(ValidationError):
        EWMARule(**valid_rule_data)


@pytest.mark.parametrize("value", [0, 1, -1])
def test_ewma_rule_rejects_invalid_min_samples(valid_rule_data, value):
    valid_rule_data["min_samples"] = value

    with pytest.raises(ValidationError):
        EWMARule(**valid_rule_data)


def test_ewma_rule_rejects_empty_metric_name(valid_rule_data):
    valid_rule_data["metric_name"] = ""

    with pytest.raises(ValidationError):
        EWMARule(**valid_rule_data)


def test_ewma_rule_rejects_invalid_resource_type(valid_rule_data):
    valid_rule_data["resource_type"] = "invalid"

    with pytest.raises(ValidationError):
        EWMARule(**valid_rule_data)


def test_ewma_rule_rejects_extra_fields(valid_rule_data):
    valid_rule_data["unexpected"] = "value"

    with pytest.raises(ValidationError):
        EWMARule(**valid_rule_data)


def test_ewma_rule_is_immutable(valid_rule_data):
    rule = EWMARule(**valid_rule_data)

    with pytest.raises(ValidationError):
        rule.enabled = False


def test_ewma_rule_can_be_disabled(valid_rule_data):
    valid_rule_data["enabled"] = False

    rule = EWMARule(**valid_rule_data)

    assert rule.enabled is False
