"""Static workbook tests use tiny in-memory fixtures, not generated datasets."""
import unittest
from xml.etree import ElementTree as ET
import pandas as pd
from src.analytical_layer import DIRECT,RATIOS
from src.tableau_workbook import Workbook,validate_workbook,validate_reported_schema,VIEWS


def fixture():
    actual={c:1 for c in DIRECT.values()}
    for n,d,_ in RATIOS.values(): actual[n]=1;actual[d]=1
    actual.update(year=2024,month=1,channel="Paid Search",source_name="Google",
                  campaign_family="Campaign",region_name="EMEA",ad_set_filter="Example",
                  subchannel="Paid Search",media_type="Paid",device_type="Desktop",
                  format_name="Text",campaign_type="Evergreen")
    channel=dict(start_month=1,end_month=12,channel="Paid Search",channel_score=1.,
                 channel_status="On Target",budget_utilization=1.,planned_budget_cents=100,
                 actual_spend_cents=100,budget_variance_cents=0,primary_kpi="Conversions",
                 secondary_kpi="CPA",primary_target=1.,primary_actual=1.,primary_score=1.,
                 secondary_target=1.,secondary_actual=1.,secondary_score=1.)
    marketing=dict(start_month=1,end_month=12,marketing_performance_index=1.,
                   marketing_status="On Target",critical_channel_count=0,critical_channels="",
                   planned_budget_cents=100,actual_spend_cents=100,budget_variance_cents=0,
                   budget_utilization=1.)
    campaign=dict(campaign_family="Campaign",start_date=pd.Timestamp("2024-01-01"),
                  end_date=pd.Timestamp("2024-12-31"),primary_kpi="Conversions",secondary_kpi="CPA",
                  primary_target=1.,primary_actual=1.,secondary_target=1.,secondary_actual=1.,campaign_score=1.)
    return {key:pd.DataFrame([value]) for key,value in locals().items() if key in
            ("actual","channel","marketing","campaign")}


class WorkbookTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.frames=fixture()
        cls.xml=Workbook(cls.frames).build()
        cls.root=ET.fromstring(cls.xml)

    def test_menu_schema_and_references(self):
        report=validate_workbook(self.xml,self.frames)
        self.assertEqual(report["dashboards"],10)
        self.assertEqual(report["data_sources"],4)
        self.assertEqual([d.get("name") for d in self.root.findall("./dashboards/dashboard")],VIEWS)

    def test_executive_contains_three_tables(self):
        d=next(d for d in self.root.findall("./dashboards/dashboard") if d.get("name")=="Executive Summary")
        names=[z.get("name") for z in d.findall("./zones//zone") if z.get("name")]
        self.assertEqual(sum("/ KPI " in n for n in names),8)
        for name in ("Channel Performance","Data Source Performance","Campaign Performance"):
            self.assertIn("Executive Summary / "+name,names)

    def test_scope_separation(self):
        for sheet in self.root.findall("./worksheets/worksheet"):
            if sheet.get("name").startswith(("Marketing Insights /","Channel Performance /")):
                deps=sheet.findall(".//datasource-dependencies")
                p=next(dep for dep in deps if dep.get("datasource")=="Parameters")
                self.assertEqual({c.get("caption") for c in p.findall("column")},{"Start Month","End Month"})

    def test_desktop_schema_regression(self):
        self.assertEqual(validate_workbook(self.xml,self.frames)["reported_desktop_schema_checks"],"passed")
        self.assertTrue(self.root.get("source-build"))
        self.assertEqual(self.root.get("version"),"26.3")
        self.assertIsNotNone(self.root.find("./document-format-change-manifest/ManifestByVersion"))
        for dashboard in self.root.findall("./dashboards/dashboard"):
            self.assertEqual(dashboard[0].tag,"style")
            self.assertEqual(dashboard[-1].tag,"simple-id")
            self.assertEqual(dashboard.find("./devicelayouts/devicelayout").get("name"),"Desktop")
        self.assertEqual(len(self.root.findall("./worksheets/worksheet/simple-id")),75)
        self.assertEqual(len(self.root.findall("./dashboards/dashboard/simple-id")),10)
        self.assertFalse(self.root.findall(".//sort"))
        self.assertTrue(self.root.findall(".//manual-sort"))

    def test_reported_desktop_errors_detected(self):
        def missing_build(root):
            del root.attrib["source-build"]

        def invalid_derivation(root):
            root.find(".//column-instance").set("derivation","Attr")

        def worksheet_id(root):
            ET.SubElement(root.find("./worksheets/worksheet"),"simple-id",uuid="invalid")

        def dashboard_id(root):
            ET.SubElement(root.find("./dashboards/dashboard"),"simple-id",uuid="invalid")

        def misplaced_style(root):
            dash=root.find("./dashboards/dashboard")
            style=dash.find("style")
            dash.remove(style)
            dash.append(style)

        def missing_device_layouts(root):
            dash=root.find("./dashboards/dashboard")
            dash.remove(dash.find("devicelayouts"))

        def empty_device_layouts(root):
            root.find("./dashboards/dashboard/devicelayouts").clear()

        def invalid_device_name(root):
            root.find("./dashboards/dashboard/devicelayouts/devicelayout").set("name","Unknown")

        def missing_device_zones(root):
            device=root.find("./dashboards/dashboard/devicelayouts/devicelayout")
            device.remove(device.find("zones"))

        def legacy_sort(root):
            root.find(".//manual-sort").tag="sort"

        for mutation in (missing_build,invalid_derivation,worksheet_id,dashboard_id,
                         misplaced_style,missing_device_layouts,empty_device_layouts,
                         invalid_device_name,missing_device_zones,legacy_sort):
            with self.subTest(mutation=mutation.__name__):
                root=ET.fromstring(self.xml)
                mutation(root)
                with self.assertRaises(ValueError):
                    validate_reported_schema(root)

    def test_missing_navigation_detected(self):
        root=ET.fromstring(self.xml)
        root.find(".//button").set("action",'tabdoc:goto-sheet window-id="{UNKNOWN}"')
        with self.assertRaises(ValueError):
            validate_workbook(ET.tostring(root),self.frames)


if __name__=="__main__":
    unittest.main()
