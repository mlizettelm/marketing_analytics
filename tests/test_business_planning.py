import tempfile
import unittest
from pathlib import Path

import pandas as pd

from src.business_planning import achievement, metric_value, build_business_plans, validate_business_plans, evaluate_campaigns
from src.planning import resolve_simulation_plan
from src.validation import budget_preview
from src.dimensions import build_dimensions, load_config


class BusinessPlanningTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config = load_config()
        cls.dims = build_dimensions(cls.config)
        budget = budget_preview(cls.config)
        campaigns = cls.dims["dim_campaign"].query("year == 2024").campaign_id.tolist()
        rows = []
        for i, row in budget.iterrows():
            spend = row.planned_budget
            rows.append({"month": row.month, "channel": row.channel,
                         "campaign_id": campaigns[i % len(campaigns)], "spend": spend,
                         "impressions": 10000, "clicks": 1000, "conversions": 100,
                         "video_views": 5000, "video_completions": 2500, "interactions": 200,
                         "paid_impressions": 10000 if spend else 0,
                         "paid_clicks": 1000 if spend else 0,
                         "paid_conversions": 100 if spend else 0,
                         "social_impressions": 10000})
        cls.groups = pd.DataFrame(rows)

    def test_reconciliation_and_grains(self):
        plans = build_business_plans(self.groups, self.config, self.dims)
        self.assertEqual([len(plans[k]) for k in ("corporate", "channel", "campaign")], [1,48,18])
        self.assertEqual(plans["campaign"].planned_budget.sum(), 184957500)
        modified = {k:v.copy() for k,v in plans.items()}
        modified["channel"].loc[0,"planned_budget"] += 1
        modified["channel"].loc[1,"planned_budget"] -= 1
        with self.assertRaises(ValueError):
            validate_business_plans(modified, self.config)

    def test_achievement_directions_and_nulls(self):
        self.assertAlmostEqual(achievement(80,100,"MAX"), .8)
        self.assertAlmostEqual(achievement(125,100,"MIN"), .8)
        self.assertEqual(achievement(200,100,"MAX"),1)
        self.assertEqual(achievement(0,100,"MIN"),1)
        self.assertTrue(pd.isna(achievement(100,0,"MAX")))

    def test_paid_denominator(self):
        row = {"spend": 100, "impressions": 100000, "paid_impressions": 10000}
        self.assertEqual(metric_value(row,"CPM"),10)
        row["paid_impressions"] = 0
        self.assertTrue(pd.isna(metric_value(row,"CPM")))

    def test_red_campaign_and_frozen_targets(self):
        plans = build_business_plans(self.groups,self.config,self.dims)
        before = plans["campaign"].copy(deep=True)
        actual = self.groups.copy()
        actual["impressions"] *= .5
        actual["paid_impressions"] *= .5
        comparison = evaluate_campaigns(plans["campaign"],actual,self.config,self.dims)
        self.assertTrue(comparison.campaign_status.eq("Below Target").any())
        pd.testing.assert_frame_equal(before,plans["campaign"])
        self.assertTrue(comparison.campaign_score.dropna().between(0,1).all())

    def test_legacy_resolution(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)/"data"/"facts"
            folder.mkdir(parents=True)
            with self.assertRaises(FileNotFoundError):
                resolve_simulation_plan(temp)
            legacy = folder/"fact_marketing_planned_2024.parquet"
            legacy.touch()
            self.assertEqual(resolve_simulation_plan(temp),legacy)
            canonical = folder/"simulation_plan_2024.parquet"
            canonical.touch()
            self.assertEqual(resolve_simulation_plan(temp),canonical)


if __name__ == "__main__":
    unittest.main()
