"""Unit tests for weight validation, scaling, and normalization."""

import pytest
import pandas as pd
from src.scoring.weighting import WeightManager


def test_validate_weights_sum_exact():
    """Test validation of weights summing to 1.0 (100%)."""
    weights = {
        "M1": 0.30,
        "M2": 0.40,
        "M3": 0.30
    }
    is_valid, total, msg = WeightManager.validate_weights_sum(weights)
    assert is_valid is True
    assert total == 1.0


def test_validate_weights_sum_percentage():
    """Test validation of weights expressed on 100-point scale."""
    weights = {
        "M1": 30.0,
        "M2": 40.0,
        "M3": 30.0
    }
    is_valid, total, msg = WeightManager.validate_weights_sum(weights)
    assert is_valid is True
    assert total == 100.0


def test_validate_weights_invalid():
    """Test detection of invalid non-100% weight allocations."""
    weights = {
        "M1": 0.20,
        "M2": 0.30
    }
    is_valid, total, msg = WeightManager.validate_weights_sum(weights)
    assert is_valid is False
    assert total == 0.50


def test_normalize_weights():
    """Test automatic normalization of arbitrary weight allocations to sum to 1.0."""
    weights = {
        "M1": 2.0,
        "M2": 2.0,
        "M3": 4.0
    }
    norm = WeightManager.normalize_weights(weights)
    assert sum(norm.values()) == pytest.approx(1.0, 1e-4)
    assert norm["M1"] == 0.25
    assert norm["M2"] == 0.25
    assert norm["M3"] == 0.50
