from types import SimpleNamespace
from unittest.mock import patch

import pandas as pd

from src.models import Project
from src.server import _resolve_agent2_winner


def test_agent2_recomputes_and_uses_rank_one_for_requested_level():
    project = Project(
        project_id="project",
        project_name="Assessment",
        nic_code="20",
        sector_name="Chemicals",
        geography_level="Both",
        selected_locations=["State A", "District A", "District B"],
    )
    locations = pd.DataFrame([
        {"location_name": "State A", "level": "State", "state": "State A", "district": ""},
        {"location_name": "District A", "level": "District", "state": "State A", "district": "District A"},
        {"location_name": "District B", "level": "District", "state": "State A", "district": "District B"},
    ])
    assessment = {
        "rank_results": [
            SimpleNamespace(location_name="District B", total_score=8.5, rank=1),
            SimpleNamespace(location_name="District A", total_score=7.9, rank=2),
        ]
    }
    with patch("src.server.get_all_locations", return_value=locations), \
         patch("src.server.global_parameter_registry.discover_parameters_df", return_value=pd.DataFrame()), \
         patch("src.server.get_extracted_values", return_value=pd.DataFrame()), \
         patch("src.server.CanonicalScoringService.compute_assessment", return_value=assessment) as compute:
        winner = _resolve_agent2_winner(project, "District")

    assert winner["winner_location"] == "District B"
    assert winner["rank"] == 1
    assert winner["state_name"] == "State A"
    assert compute.call_args.kwargs["locations"] == ["District A", "District B"]
