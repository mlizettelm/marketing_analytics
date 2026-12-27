import unittest
import numpy as np
import pandas as pd
from src.allocation import allocate_integer
from src.dimensions import build_dimensions, build_executions, load_config
from src.historical import simulate_month, validate_month, to_arrow
import json
from src.dimensions import ROOT


class HistoricalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config = load_config()
        cls.dims = build_dimensions(cls.config)
        cls.execution = build_executions(cls.config, cls.dims)
        cls.assumptions = json.loads((ROOT/"config/historical_simulation.json").read_text())
        cls.args = (cls.config, cls.dims, cls.execution, cls.assumptions)
        cls.fact, cls.daily = simulate_month(1, *cls.args)

    def test_largest_remainder(self):
        np.testing.assert_array_equal(allocate_integer(11, [1,1,1]), [4,4,3])
        self.assertEqual(allocate_integer(1000000001, [3,7,9]).sum(), 1000000001)
        with self.assertRaises(ValueError):
            allocate_integer(10, [0,0])

    def test_exact_spend(self):
        self.assertEqual(self.fact.actual_spend_cents.sum(), 1005000000)
        self.assertEqual(self.fact.loc[self.daily.channel.eq("Organic"), "actual_spend_cents"].sum(), 0)

    def test_reproducible_month(self):
        other, _ = simulate_month(1, *self.args)
        pd.testing.assert_frame_equal(self.fact, other)

    def test_funnel_violation_detected(self):
        invalid = self.fact.copy()
        invalid.loc[0, "clicks"] = invalid.loc[0,"impressions"] + 1
        with self.assertRaisesRegex(ValueError, "Invalid click conversion funnel"):
            validate_month(invalid, self.daily, self.config["budget"].set_index("month").loc[1], self.config)

    def test_decimal_storage(self):
        table = to_arrow(self.fact)
        self.assertEqual(str(table.schema.field("actual_spend").type), "decimal128(18, 2)")
        self.assertEqual(table.num_rows, len(self.fact))


if __name__ == "__main__":
    unittest.main()
