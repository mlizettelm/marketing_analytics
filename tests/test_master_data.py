import copy
import unittest
from decimal import Decimal
import pandas as pd

from src.dimensions import load_config, build_dimensions, build_executions
from src.validation import validate_config, validate_master_data


class MasterDataTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config = load_config()
        cls.dimensions = build_dimensions(cls.config)
        cls.execution = build_executions(cls.config, cls.dimensions)

    def test_budget(self):
        preview = validate_config(self.config)
        self.assertEqual(sum(preview.planned_budget), Decimal("184957500.00"))
        totals = preview.groupby("channel").planned_budget.sum().to_dict()
        self.assertEqual(totals, {"Programmatic": Decimal("89565000.00"),
                                  "Paid Search": Decimal("60165000.00"),
                                  "Paid Social": Decimal("35227500.00"), "Organic": Decimal("0.00")})

    def test_master_data(self):
        report = validate_master_data(self.config, self.dimensions, self.execution)
        self.assertEqual(report["dimensions"], 9)
        self.assertEqual(report["campaign_channel_counts"],
                         {"Programmatic":12,"Paid Search":12,"Paid Social":15,"Organic":14})

    def test_repeatability(self):
        dims = build_dimensions(self.config)
        execution = build_executions(self.config, dims)
        pd.testing.assert_frame_equal(self.execution, execution)
        for name in dims:
            pd.testing.assert_frame_equal(dims[name], self.dimensions[name])

    def test_duplicate_rejected(self):
        invalid = pd.concat([self.execution, self.execution.iloc[[0]]], ignore_index=True)
        with self.assertRaisesRegex(ValueError, "Duplicate execution"):
            validate_master_data(self.config, self.dimensions, invalid)

    def test_budget_mismatch_rejected(self):
        config = copy.deepcopy(self.config)
        config["budget"].loc[0, "Programmatic"] += 100
        with self.assertRaisesRegex(ValueError, "Historical total mismatch"):
            validate_config(config)

    def test_invalid_foreign_key_rejected(self):
        invalid = self.execution.copy()
        invalid.loc[0, "source_id"] = 999
        with self.assertRaisesRegex(ValueError, "Invalid FK source_id"):
            validate_master_data(self.config, self.dimensions, invalid)


if __name__ == "__main__":
    unittest.main()
