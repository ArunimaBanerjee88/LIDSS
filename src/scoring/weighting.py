"""Weight management and validation module."""

from typing import Dict, List, Tuple
import pandas as pd


class WeightManager:
    """Manages weight assignment, hierarchy validation, and normalization."""

    @staticmethod
    def validate_weights_sum(weights: Dict[str, float], tolerance: float = 0.01) -> Tuple[bool, float, str]:
        """Validate if total weights equal 1.0 (or 100%)."""
        total = sum(weights.values())
        is_valid = abs(total - 1.0) <= tolerance or abs(total - 100.0) <= tolerance
        
        if abs(total - 100.0) <= tolerance:
            # Scaled to 100, normalize representation to 100%
            msg = f"Total weight is {total:.1f}% (Valid)"
        elif abs(total - 1.0) <= tolerance:
            msg = f"Total weight is {total * 100:.1f}% (Valid)"
        else:
            msg = f"Total weight is {total * 100 if total <= 1.0 else total:.1f}%, expected 100%"
        
        return is_valid, total, msg

    @staticmethod
    def normalize_weights(weights: Dict[str, float]) -> Dict[str, float]:
        """Normalize a dictionary of weights so they sum exactly to 1.0."""
        total = sum(weights.values())
        if total <= 0:
            count = len(weights)
            return {k: (1.0 / count) if count > 0 else 0.0 for k in weights}
        return {k: round(v / total, 6) for k, v in weights.items()}

    @staticmethod
    def calculate_category_weights_from_metrics(params_df: pd.DataFrame) -> Dict[str, float]:
        """Roll up metric weights to category level weights."""
        if "category_name" not in params_df.columns or "default_weight" not in params_df.columns:
            return {}
        cat_weights = params_df.groupby("category_name")["default_weight"].sum().to_dict()
        return cat_weights
