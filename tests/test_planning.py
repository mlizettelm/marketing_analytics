import unittest
from decimal import Decimal, ROUND_HALF_UP

import numpy as np
import pandas as pd
from src.planning import allocate_capped, reconcile_targets, map_historical_executions, planned_month, to_arrow_plan, BASE
from src.dimensions import build_dimensions, build_executions, load_config, ROOT
from src.historical import simulate_month
import json


class PlanningTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config = load_config()
        cls.dims = build_dimensions(cls.config)
        cls.execution = build_executions(cls.config, cls.dims)
        cls.assumptions = json.loads((ROOT/"config/historical_simulation.json").read_text())
        # Build a small independent historical fixture from January and repeat
        # its channel-level volumes for annual target reconciliation tests.
        actual, daily = simulate_month(1, cls.config, cls.dims, cls.execution, cls.assumptions)
        actual["interactions"] = actual[["likes","comments","shares"]].sum(axis=1,min_count=1)
        historical = actual.groupby("execution_id")[BASE].sum(min_count=1).reset_index()
        historical = historical.merge(cls.execution[["execution_id","channel"]],on="execution_id")
        cls.history = pd.concat([historical.assign(month=m) for m in range(1,13)],ignore_index=True)
        cls.baseline, cls.targets = reconcile_targets(cls.history, cls.config)
        cls.mapped = map_historical_executions(cls.history, cls.execution, cls.dims, cls.config)
        cls.plan, cls.daily = planned_month(1,cls.config,cls.dims,cls.execution,cls.assumptions,cls.mapped,cls.targets)

    def test_bounded_allocation(self):
        result = allocate_capped(11,[100,1,1],[2,10,10])
        self.assertEqual(result.sum(),11)
        self.assertTrue((result <= [2,10,10]).all())
        with self.assertRaises(ValueError):
            allocate_capped(12,[1,1],[5,6])

    def test_exact_global_growth(self):
        for metric in BASE:
            expected = (Decimal(int(self.baseline[metric].sum())) *
                        (1+Decimal(str(self.config["strategy"]["growth_targets"][metric])))).quantize(
                            Decimal("1"), rounding=ROUND_HALF_UP)
            self.assertEqual(int(self.targets[metric].sum()),int(expected))

    def test_reconciled_budget(self):
        self.assertEqual(self.plan.planned_budget_cents.sum(),1055250000)
        self.assertEqual(self.plan.loc[self.daily.channel.eq("Organic"),"planned_budget_cents"].sum(),0)

    def test_plan_funnel(self):
        self.assertTrue((self.plan.target_conversions <= self.plan.target_clicks).all())
        self.assertTrue((self.plan.target_clicks <= self.plan.target_impressions).all())
        self.assertTrue(self.plan.loc[~self.daily.is_video,"target_video_views"].isna().all())
        self.assertTrue(self.plan.loc[self.daily.device_type.eq("Connected TV"),"target_clicks"].eq(0).all())

    def test_decimal_and_grain(self):
        arrow = to_arrow_plan(self.plan)
        self.assertEqual(str(arrow.schema.field("planned_budget").type),"decimal128(18, 2)")
        self.assertFalse(self.plan.duplicated(["date_id","execution_id"]).any())


if __name__ == "__main__":
    unittest.main()
