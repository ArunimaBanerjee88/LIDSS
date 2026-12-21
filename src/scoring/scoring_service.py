"""Canonical scoring service providing a single source of truth for location evaluation.

Used across:
- Instant UI calculation
- Benchmark leaderboard
- Head-to-head comparison
- PowerPoint (PPT) report generator
- PDF report generator
- Audit tables & category scores
"""

import logging
import re
from typing import List, Dict, Any, Optional, Tuple
import pandas as pd
import numpy as np

from src.scoring.scoring_engine import ScoringEngine
from src.scoring.ranking import LocationRanker
from src.scoring.validator import CrossSystemValidator, ScoringValidationError
from src.database import get_extracted_values, get_all_locations, get_project, save_project_state
from src.extraction.parameter_registry import global_parameter_registry
from src.ingestion.nic_parser import global_nic_parser

logger = logging.getLogger(__name__)


class CanonicalScoringService:
    """Canonical service ensuring unified scoring, strict weighting, and audit-grade verification."""

    @classmethod
    def normalize_weights(
        cls,
        active_params_df: pd.DataFrame,
        custom_weights: Optional[Dict[str, float]] = None
    ) -> Dict[str, float]:
        """Validate and normalize weights across active parameters so they sum exactly to 1.0."""
        raw_weights = {}
        param_codes = active_params_df["metric_code"].tolist()

        for _, row in active_params_df.iterrows():
            m_code = row["metric_code"]
            if (str(row.get("scoring_type", "")).upper() == "NA"
                    or str(row.get("unit", "")).lower() == "name"
                    or str(row.get("data_type", "")).lower() == "string"
                    or m_code in {"LOG-CMP-001", "LOG-AIR-001"}):
                continue
            def_w = float(row.get("default_weight", 0.0))
            if custom_weights and m_code in custom_weights:
                val = float(custom_weights[m_code])
                if val > 1.0:
                    val = val / 100.0
                raw_weights[m_code] = max(0.0, val)
            else:
                curr_w = float(row.get("current_weight", 0.0))
                val = curr_w if curr_w > 0 else def_w
                if val > 1.0:
                    val = val / 100.0
                raw_weights[m_code] = max(0.0, val)

        total_w = sum(raw_weights.values())
        if total_w <= 0:
            # Fallback to equal weighting if all weights are zero
            eq_val = 1.0 / max(len(raw_weights), 1)
            normalized = {code: eq_val for code in raw_weights}
        elif abs(total_w - 1.0) > 0.001:
            logger.info(f"Normalizing weights sum from {total_w:.4f} to 1.0000 across {len(param_codes)} metrics.")
            normalized = {code: raw_weights[code] / total_w for code in raw_weights}
        else:
            normalized = raw_weights

        return {code: normalized.get(code, 0.0) for code in param_codes}

    @classmethod
    def _add_recent_period_parameters(
        cls,
        active_params: pd.DataFrame,
        extracted_df: pd.DataFrame,
        custom_weights: Optional[Dict[str, float]],
    ) -> tuple[pd.DataFrame, Dict[str, float]]:
        """Add verified Agent 1 periods and preserve each parent metric's total weight.

        A recent period is a new scored row, but it must not inflate the metric
        family's importance.  The parent weight is therefore divided equally
        across the configured period and each verified recent period.
        """
        working_weights = dict(custom_weights or {})
        if active_params.empty or extracted_df is None or extracted_df.empty:
            return active_params, working_weights
        verified = extracted_df[
            (extracted_df["extraction_status"].astype(str).str.lower() == "extracted")
            & extracted_df["raw_value"].notna()
            & extracted_df["metric_code"].astype(str).str.contains(
                r"-RECENT-20\d{2}$|^LOG-CMP-001-FY20\d{2}$", regex=True
            )
        ].copy()
        if verified.empty:
            return active_params, working_weights

        rows_by_code = {str(row["metric_code"]): row for _, row in active_params.iterrows()}
        port_candidates = active_params[
            active_params["metric_code"].astype(str).str.match(r"^LOG-CMP-001-\d+$")
            & active_params["metric_name"].astype(str).str.contains("container traffic", case=False, na=False)
        ]
        if not port_candidates.empty:
            port_candidates = port_candidates.copy()
            port_candidates["_period"] = port_candidates["metric_name"].astype(str).str.extract(r"(\d{2,4})", expand=False)
            port_parent = port_candidates.sort_values("_period", ascending=False).iloc[0]
        else:
            port_parent = None

        additions = []
        family_codes: Dict[str, List[str]] = {}
        for dynamic_code, group in verified.groupby("metric_code", sort=False):
            dynamic_code = str(dynamic_code)
            match = re.match(r"^(.*)-RECENT-(20\d{2})$", dynamic_code)
            parent_code = match.group(1) if match else None
            parent = rows_by_code.get(parent_code) if parent_code else port_parent
            if parent is None:
                continue
            clone = parent.to_dict()
            example = group.iloc[0]
            clone.update({
                "metric_code": dynamic_code,
                "metric_name": str(example.get("metric_name") or dynamic_code),
                "data_year": int(example.get("year")) if pd.notna(example.get("year")) else None,
                "reference_value": 0.0,
                "benchmark_source": "Computed from verified recent-period values among selected candidates",
                "source_url": str(example.get("source_url") or ""),
                "canonical_source_url": str(example.get("source_url") or ""),
                "source_name": str(example.get("source_document") or "Official recent-period source"),
                "source_agency": str(example.get("source_agency") or ""),
            })
            additions.append(clone)
            resolved_parent_code = str(parent["metric_code"])
            family_codes.setdefault(resolved_parent_code, []).append(dynamic_code)

        if not additions:
            return active_params, working_weights
        augmented = pd.concat([active_params, pd.DataFrame(additions)], ignore_index=True, sort=False)

        # Preserve, rather than increase, each family's configured/custom weight.
        for parent_code, dynamic_codes in family_codes.items():
            count = len(dynamic_codes) + 1
            if parent_code in working_weights:
                split = float(working_weights[parent_code]) / count
                working_weights[parent_code] = split
                for code in dynamic_codes:
                    working_weights[code] = split
                continue
            parent_mask = augmented["metric_code"] == parent_code
            for column in ("current_weight", "default_weight"):
                if column not in augmented.columns or not parent_mask.any():
                    continue
                value = float(augmented.loc[parent_mask, column].iloc[0] or 0.0)
                split = value / count
                augmented.loc[parent_mask, column] = split
                augmented.loc[augmented["metric_code"].isin(dynamic_codes), column] = split
        return augmented, working_weights

    @classmethod
    def compute_hierarchical_assessment(
        cls,
        state_locations: List[str],
        district_locations: List[str],
        nic_code: str,
        custom_weights: Optional[Dict[str, float]] = None,
        project_id: Optional[str] = None,
        params_df: Optional[pd.DataFrame] = None,
        extracted_df: Optional[pd.DataFrame] = None,
        scoring_method: str = "diminishing_returns",
        run_validation: bool = True,
        fail_on_validation_error: bool = False
    ) -> Dict[str, Any]:
        """Compute independent State-vs-State AND District-vs-District assessments simultaneously."""
        if not nic_code or not str(nic_code).strip() or str(nic_code).strip().upper() in ["PENDING CLASSIFICATION", "NULL", "NONE"]:
            raise ValueError(f"Valid NIC code is required for hierarchical assessment computation. Got: '{nic_code}'. No fallbacks allowed.")

        # 1. State assessment: only states scored against states
        state_res = cls.compute_assessment(
            locations=state_locations,
            nic_code=nic_code,
            geography_level="State",
            custom_weights=custom_weights,
            project_id=project_id,
            params_df=params_df,
            extracted_df=extracted_df,
            scoring_method=scoring_method,
            run_validation=run_validation,
            fail_on_validation_error=fail_on_validation_error
        )
        # 2. District assessment: only districts scored against districts
        dist_res = cls.compute_assessment(
            locations=district_locations,
            nic_code=nic_code,
            geography_level="District",
            custom_weights=custom_weights,
            project_id=project_id,
            params_df=params_df,
            extracted_df=extracted_df,
            scoring_method=scoring_method,
            run_validation=run_validation,
            fail_on_validation_error=fail_on_validation_error
        )
        return {
            "status": "success",
            "geography_level": "State vs State & District vs District",
            "is_hierarchical": True,
            "state_assessment": state_res,
            "district_assessment": dist_res,
            "applied_weights": dist_res.get("applied_weights", state_res.get("applied_weights", {})),
            "summary_df": dist_res["summary_df"],
            "category_pivot": dist_res["category_pivot"],
            "scored_df": dist_res["scored_df"],
            "rank_results": dist_res["rank_results"],
            "head_to_head": dist_res["head_to_head"],
            "validation_report": dist_res.get("validation_report", {}),
            "failed_parameters": list(dict.fromkeys(
                [f["metric_code"] if isinstance(f, dict) else str(f) for f in state_res.get("failed_parameters", [])] +
                [f["metric_code"] if isinstance(f, dict) else str(f) for f in dist_res.get("failed_parameters", [])]
            ))
        }

    @classmethod
    def compute_assessment(
        cls,
        locations: List[str],
        nic_code: str,
        geography_level: str = "State",
        custom_weights: Optional[Dict[str, float]] = None,
        project_id: Optional[str] = None,
        params_df: Optional[pd.DataFrame] = None,
        extracted_df: Optional[pd.DataFrame] = None,
        scoring_method: str = "diminishing_returns",
        run_validation: bool = True,
        fail_on_validation_error: bool = False
    ) -> Dict[str, Any]:
        """Single canonical calculation entry point for all assessment computations."""
        if not nic_code or not str(nic_code).strip() or str(nic_code).strip().upper() in ["PENDING CLASSIFICATION", "NULL", "NONE"]:
            raise ValueError(f"Valid NIC code is required for assessment computation. Got: '{nic_code}'. No fallbacks allowed.")
        # Check for hierarchical assessment (State vs State & District vs District)
        geo_norm = str(geography_level or "").strip().lower()
        if geo_norm in ["both", "state_district", "state vs state & district vs district", "hierarchical"]:
            all_locs = get_all_locations()
            st_set = set(all_locs[all_locs["level"] == "State"]["location_name"].values)
            dist_set = set(all_locs[all_locs["level"] == "District"]["location_name"].values)
            st_locs = [l for l in locations if l in st_set or l.split('(')[0].strip() in st_set]
            dist_locs = [l for l in locations if l in dist_set or l.split('(')[0].strip() in dist_set]
            if st_locs and dist_locs:
                return cls.compute_hierarchical_assessment(
                    state_locations=st_locs,
                    district_locations=dist_locs,
                    nic_code=nic_code,
                    custom_weights=custom_weights,
                    project_id=project_id,
                    params_df=params_df,
                    extracted_df=extracted_df,
                    scoring_method=scoring_method,
                    run_validation=run_validation,
                    fail_on_validation_error=fail_on_validation_error
                )

        # 1. Parameter Discovery
        if params_df is None or params_df.empty:
            params_df = global_parameter_registry.discover_parameters_df(nic_code, geography_level=geography_level)

        if "is_active" in params_df.columns:
            active_params = params_df[params_df["is_active"] == 1].copy()
        else:
            active_params = params_df.copy()

        # 2. Data Extraction Retrieval
        if extracted_df is None or extracted_df.empty:
            extracted_df = get_extracted_values(locations, project_id=project_id)

        # Manual Agent 1 recent-period rows become real scoring parameters.  The
        # original family weight is split so adding a year never inflates weight.
        recent_scope = extracted_df[
            extracted_df["location_name"].isin(locations)
        ] if "location_name" in extracted_df.columns else extracted_df
        active_params, scoring_weights = cls._add_recent_period_parameters(
            active_params, recent_scope, custom_weights,
        )
        normalized_weights = cls.normalize_weights(active_params, scoring_weights)

        # Automatically extract for any requested locations that have no extractions in DB
        existing_locs = set(extracted_df["location_name"].unique()) if not extracted_df.empty else set()
        missing_locs = [l for l in locations if l not in existing_locs]
        if missing_locs:
            from src.extraction.extraction_agent import ExtractionAgent
            from src.extraction.retrieval import MetricRetriever
            from src.extraction.validation import ExtractionValidator
            from src.database import upsert_extracted_value
            from src.models import MetricMetadata

            sector_name = ""
            if project_id:
                proj_rec = get_project(project_id)
                if proj_rec and proj_rec.sector_name:
                    sector_name = proj_rec.sector_name
            if not sector_name:
                sector_family = global_nic_parser.detect_sector_family(nic_code)
                sector_name = sector_family.capitalize()

            agent = ExtractionAgent()
            retriever = MetricRetriever()
            validator = ExtractionValidator()
            for loc in missing_locs:
                for _, p_row in active_params.iterrows():
                    metric_obj = MetricMetadata(**p_row.to_dict())
                    ctx = retriever.retrieve_context_for_metric(loc, metric_obj, nic_code, sector_name)
                    res = agent.extract_metric(loc, metric_obj, ctx, nic_code, sector_name)
                    if project_id:
                        res.project_id = project_id
                    val_res = validator.validate_extracted_value(res, metric_obj)
                    upsert_extracted_value(val_res)
            extracted_df = get_extracted_values(locations, project_id=project_id)

        # 3b. Phase 9 Dynamic Benchmark Computation
        # Dynamic benchmark: selected locations only
        for idx, p_row in active_params.iterrows():
            scoring_type = str(
                p_row.get("scoring_type", "H")
            ).strip().upper()

            if scoring_type == "NA":
                continue

            metric_code = p_row["metric_code"]

            metric_values = extracted_df[
                (extracted_df["metric_code"] == metric_code)
                & (extracted_df["location_name"].isin(locations))
                & (extracted_df["raw_value"].notna())
                & (extracted_df["extraction_status"] == "extracted")
            ].copy()

            values = pd.to_numeric(
                metric_values["raw_value"], errors="coerce"
            ).dropna()

            if values.empty:
                continue

            if scoring_type == "H":
                benchmark = float(values.max())
            elif scoring_type == "L":
                benchmark = float(values.min())
            elif scoring_type == "QUAL":
                benchmark = float(values.max())
            else:
                continue

            benchmark_location = metric_values.loc[
                pd.to_numeric(
                    metric_values["raw_value"], errors="coerce"
                ) == benchmark,
                "location_name"
            ].iloc[0]

            active_params.at[idx, "reference_value"] = benchmark
            active_params.at[idx, "benchmark_source"] = (
                f"{'Max' if scoring_type in ('H', 'QUAL') else 'Min'} "
                f"among selected candidates "
                f"({benchmark_location}: {benchmark})"
            )
            
        # 4. Canonical Scoring Engine Table Computation
        scored_df = ScoringEngine.score_metrics_table(
            parameters_df=active_params,
            extracted_df=extracted_df,
            custom_weights=normalized_weights,
            scoring_method=scoring_method,
            fail_on_validation_error=fail_on_validation_error,
            locations=locations
        )

        # 5. Canonical Ranking & Category Rollup
        summary_df, category_pivot, rank_results = LocationRanker.rank_locations(
            scored_df=scored_df,
            geography_level=geography_level
        )

        # 6. Canonical Head-to-Head Matrix
        head_to_head = LocationRanker.compute_head_to_head_comparison(scored_df, rank_results)

        # 7. Cross-System Automated Validation Gate
        validation_report = {}
        if run_validation and not scored_df.empty:
            validation_report = CrossSystemValidator.validate_assessment(
                scored_df=scored_df,
                summary_df=summary_df,
                category_pivot=category_pivot,
                rank_results=rank_results,
                head_to_head=head_to_head,
                expected_weights=normalized_weights
            )

        # 8. Synchronize with project if project_id is provided
        if project_id:
            proj = get_project(project_id)
            if proj:
                proj.geography_level = geography_level
                proj.applied_weights = normalized_weights
                if custom_weights:
                    proj.custom_weights = custom_weights
                clean_summary = summary_df.where(pd.notnull(summary_df), None).to_dict(orient="records")
                proj.summary_scores = {
                    "leaderboard": clean_summary,
                    "top_location": rank_results[0].location_name if rank_results else ""
                }
                save_project_state(proj)

        return {
            "status": "success",
            "geography_level": geography_level,
            "nic_code": nic_code,
            "applied_weights": normalized_weights,
            "scored_df": scored_df,
            "summary_df": summary_df,
            "category_pivot": category_pivot,
            "rank_results": rank_results,
            "head_to_head": head_to_head,
            "validation_report": validation_report,
            "failed_parameters": scored_df.attrs.get("failed_parameters", [])
        }
