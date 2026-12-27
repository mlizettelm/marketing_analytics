import unittest
import copy
import numpy as np
import pandas as pd

from src.analytical_layer import (
    ADDITIVE, PLAN_COUNTS, build_strategy, executive_snapshot, kpi, read_objectives,
    safe_divide, score_status, yoy,
)
from src.dimensions import ROOT, CHANNELS, load_config


class AnalyticalLayerTests(unittest.TestCase):
    def test_weighted_cost_and_rate(self):
        row = {"actual_spend_cents": 10000, "paid_impressions": 20000,
               "impressions": 100000, "clicks": 1000, "paid_clicks": 500,
               "conversions": 100, "paid_conversions": 50}
        self.assertEqual(kpi(row,"CPM"),5)
        self.assertEqual(kpi(row,"CPC"),.2)
        self.assertEqual(kpi(row,"CPA"),2)
        self.assertEqual(kpi(row,"CTR"),.01)
        self.assertEqual(kpi(row,"CVR"),.1)
        row["paid_impressions"] = 0
        self.assertTrue(np.isnan(kpi(row,"CPM")))

    def test_scoped_session_and_social_costs(self):
        row = {"actual_spend_cents": 100000, "session_eligible_spend_cents": 10000,
               "attributed_sessions": 50, "session_eligible_clicks": 100,
               "engaged_sessions": 20, "paid_social_spend_cents": 2000,
               "paid_social_interactions": 40, "interactions": 100,
               "social_impressions": 10000}
        self.assertEqual(kpi(row,"Cost per Session"),2)
        self.assertEqual(kpi(row,"Click to Session Rate"),.5)
        self.assertEqual(kpi(row,"Session Engagement Rate"),.4)
        self.assertEqual(kpi(row,"CPE"),.5)
        self.assertEqual(kpi(row,"Social Engagement Rate"),.01)
        row["paid_social_interactions"] = pd.NA
        self.assertTrue(np.isnan(kpi(row,"CPE")))

    def test_comparison_nulls_and_zero_baseline(self):
        delta, relative = yoy(100,0)
        self.assertEqual(delta,100)
        self.assertTrue(np.isnan(relative))
        self.assertTrue(all(np.isnan(x) for x in yoy(10,pd.NA)))
        self.assertTrue(np.isnan(safe_divide(1,0)))
        self.assertEqual(safe_divide(0,100),0)

    def test_yoy_uses_identical_months_and_campaign_family(self):
        data = []
        for year, month, impressions in [(2023,1,100),(2024,1,120),(2023,2,500),(2024,2,10)]:
            row = {col:1 for col in ADDITIVE}
            row.update(year=year, month=month, campaign_family="Campaign A", impressions=impressions)
            data.append(row)
        result = executive_snapshot(pd.DataFrame(data),1,1,"campaign_family").iloc[0]
        self.assertEqual(result.impressions_2024,120)
        self.assertEqual(result.impressions_2023,100)
        self.assertAlmostEqual(result.impressions_yoy,.2)

    def test_period_scores_recompute_from_totals_and_global_weights(self):
        config = copy.deepcopy(load_config(ROOT))
        config["strategy"]["budget"]["planned_budget"] = 360
        objectives = read_objectives(ROOT)
        actual, targets = [], []
        for month in range(1,13):
            for channel in CHANNELS:
                amount = 0 if channel=="Organic" else 10
                p = {f"target_{col}":100 for col in PLAN_COUNTS}
                p.update(year=2024,month=month,channel=channel,planned_budget=amount)
                if channel=="Organic":
                    p.update(target_paid_impressions=0,target_paid_clicks=0,target_paid_conversions=0)
                if channel=="Programmatic":
                    # January is small but perfect; February is large and poor.
                    p["target_impressions"] = p["target_paid_impressions"] = 100 if month==1 else 900
                targets.append(p)
                a = {col:1 for col in ADDITIVE}
                a.update({col:p[f"target_{col}"] for col in PLAN_COUNTS})
                a.update(year=2024,month=month,channel=channel,actual_spend_cents=amount*100)
                if channel=="Programmatic" and month==2:
                    a["impressions"] = a["paid_impressions"] = 450
                actual.append(a)
        channels, marketing = build_strategy(pd.DataFrame(actual),pd.DataFrame(targets),config,objectives)
        self.assertEqual(len(channels),312)
        self.assertEqual(len(marketing),78)
        jan_feb = channels.query("start_month == 1 and end_month == 2 and channel == 'Programmatic'").iloc[0]
        self.assertAlmostEqual(jan_feb.channel_score,.55)
        self.assertEqual(jan_feb.channel_status,"Below Target")
        global_row = marketing.query("start_month==1 and end_month==2").iloc[0]
        self.assertAlmostEqual(global_row.marketing_performance_index,.25*.55+.75)
        self.assertEqual(global_row.critical_channels,"Programmatic")
        organic = channels.query("channel=='Organic'")
        self.assertTrue(organic.budget_utilization.isna().all())

    def test_thresholds(self):
        settings = load_config(ROOT)["strategy"]["performance_evaluation"]
        self.assertEqual(score_status(1,settings),"On Target")
        self.assertEqual(score_status(.9,settings),"At Risk")
        self.assertEqual(score_status(.89,settings),"Below Target")
        self.assertEqual(score_status(np.nan,settings),"Not Available")


if __name__ == "__main__":
    unittest.main()
