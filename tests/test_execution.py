import json
import unittest

import pandas as pd
from src.dimensions import ROOT, build_dimensions, build_executions, load_config
from src.historical import simulate_month, to_arrow
from src.planning import BASE, map_historical_executions, planned_month, reconcile_targets, to_arrow_plan
from src.execution import load_scenarios, prepare_plan, simulate_actual_month, validate_actual, compare_month


class ExecutionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config = load_config()
        cls.dims = build_dimensions(cls.config)
        cls.execution = build_executions(cls.config, cls.dims)
        cls.assumptions = json.loads((ROOT/"config/historical_simulation.json").read_text())
        cls.scenarios = load_scenarios()
        actual,daily = simulate_month(1,cls.config,cls.dims,cls.execution,cls.assumptions)
        actual["interactions"] = actual[["likes","comments","shares"]].sum(axis=1,min_count=1)
        historical = actual.groupby("execution_id")[BASE].sum(min_count=1).reset_index()
        historical = historical.merge(cls.execution[["execution_id","channel"]],on="execution_id")
        history = pd.concat([historical.assign(month=m) for m in range(1,13)],ignore_index=True)
        _,targets = reconcile_targets(history,cls.config)
        mapped = map_historical_executions(history,cls.execution,cls.dims,cls.config)
        plan,_ = planned_month(1,cls.config,cls.dims,cls.execution,cls.assumptions,mapped,targets)
        cls.plan = to_arrow_plan(plan).to_pandas()
        cls.args=(1,cls.config,cls.dims,cls.execution,cls.assumptions,cls.scenarios)
        cls.actual,cls.daily = simulate_actual_month(cls.plan,*cls.args)

    def test_frozen_plan_and_reproducibility(self):
        original=self.plan.copy(deep=True)
        again,_=simulate_actual_month(self.plan,*self.args)
        pd.testing.assert_frame_equal(self.plan,original)
        pd.testing.assert_frame_equal(self.actual,again)

    def test_actual_grain_and_decimal(self):
        self.assertEqual(len(self.actual),len(self.plan))
        self.assertFalse(self.actual.duplicated(["date_id","execution_id"]).any())
        self.assertEqual(str(to_arrow(self.actual).schema.field("actual_spend").type),"decimal128(18, 2)")

    def test_spend_deviation_and_organic(self):
        self.assertNotEqual(self.actual.actual_spend_cents.sum(),self.daily.planned_budget_cents.sum())
        self.assertEqual(self.actual.loc[self.daily.channel.eq("Organic"),"actual_spend_cents"].sum(),0)

    def test_duplicate_plan_rejected(self):
        bad=pd.concat([self.plan,self.plan.iloc[[0]]],ignore_index=True)
        with self.assertRaisesRegex(ValueError,"Invalid plan grain"):
            prepare_plan(bad,1,self.config,self.dims,self.execution)

    def test_funnel_and_applicability(self):
        self.assertTrue((self.actual.conversions<=self.actual.clicks).all())
        self.assertTrue(self.actual.loc[~self.daily.is_video,"video_views"].isna().all())
        invalid=self.actual.copy()
        invalid.loc[0,"clicks"]=invalid.loc[0,"impressions"]+1
        with self.assertRaisesRegex(ValueError,"Invalid actual funnel"):
            validate_actual(invalid,self.daily)

    def test_summary_totals(self):
        comparison=compare_month(self.actual,self.daily,1)
        self.assertEqual(comparison.actual_spend_cents.sum(),self.actual.actual_spend_cents.sum())
        self.assertEqual(comparison.target_conversions.sum(),self.plan.target_conversions.sum())


if __name__=="__main__":
    unittest.main()
