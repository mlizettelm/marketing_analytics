"""Stage 1: generate a minimal Tableau Public 2026.3.3 compatibility probe.

The reference workbook saved by Tableau Public uses the native 18.1 document
format and feature flags (rather than ManifestByVersion). This probe uses
only the two identification features required for its single worksheet.
No data, identifiers, repository locations or credentials from the reference
workbook are copied. The full marketing workbook is not overwritten.
"""
from __future__ import annotations

import csv
import hashlib
import json
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

import pandas as pd

from .dimensions import ROOT
from .tableau_workbook import DATASETS, Source, Workbook, el, txt, uid
from .validation import require

NATIVE_VERSION = "18.1"
TARGET_BUILD = "2026.3.3 (20263.26.1214.1327)"
FEATURES = ("SheetIdentifierTracking", "WindowsPersistSimpleIdentifiers")
SHEET_NAME = "Channel Impressions - 2023 and 2024"
FILENAME = "VERTEX_Compatibility_01"


def build(frame: pd.DataFrame) -> bytes:
    root = ET.Element("workbook", {
        "original-version": NATIVE_VERSION,
        "version": NATIVE_VERSION,
        "source-build": TARGET_BUILD,
        "source-platform": "mac",
    })
    manifest = el(root, "document-format-change-manifest")
    for feature in FEATURES:
        el(manifest, feature)
    prefs = el(root, "preferences")
    el(prefs, "preference", name="ui.encoding.shelf.height", value=24)
    sources = el(root, "datasources")
    source = Source(sources, "actual", frame)
    source.ds.set("version", NATIVE_VERSION)
    sheet = el(el(root, "worksheets"), "worksheet", name=SHEET_NAME)
    table = el(sheet, "table")
    view = el(table, "view")
    el(el(view, "datasources"), "datasource", name=source.n, caption=source.caption)
    dep = el(view, "datasource-dependencies", datasource=source.n)
    refs = Workbook.dep_columns(source, [("channel", None), ("impressions", "Sum")], dep)
    el(view, "aggregation", value="true")
    el(table, "style")
    pane = el(el(table, "panes"), "pane",
              selection_relaxation_option="selection-relaxation-allow")
    el(el(pane, "view"), "breakdown", value="auto")
    mark = el(pane, "mark")
    mark.set("class", "Automatic")
    txt(table, "rows", refs[("channel", None)])
    txt(table, "cols", refs[("impressions", "Sum")])
    el(sheet, "simple-id", uuid=uid("compatibility/worksheet"))
    windows = el(root, "windows", source_height=30)
    window = el(windows, "window", name=SHEET_NAME)
    window.set("class", "worksheet")
    cards = el(window, "cards")
    edge = el(cards, "edge", name="left")
    strip = el(edge, "strip", size=160)
    for card in ("pages", "filters", "marks"):
        el(strip, "card", type=card)
    edge = el(cards, "edge", name="top")
    for card in ("columns", "rows", "title"):
        el(el(edge, "strip", size=31 if card=="title" else 2147483647), "card", type=card)
    el(window, "simple-id", uuid=uid("compatibility/window"))
    ET.indent(root, space="  ")
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def validate(xml: bytes, frame: pd.DataFrame) -> None:
    root = ET.fromstring(xml)
    require(root.get("version") == NATIVE_VERSION, "Native workbook format mismatch")
    require([c.tag for c in root.find("document-format-change-manifest")] == list(FEATURES),
            "Native identification feature flags mismatch")
    require([c.tag for c in root] ==
            ["document-format-change-manifest", "preferences", "datasources", "worksheets", "windows"],
            "Unexpected probe root structure")
    sheets = root.findall("./worksheets/worksheet")
    require(len(sheets) == 1 and len(root.findall("./windows/window")) == 1,
            "Probe must contain exactly one worksheet")
    sheet = sheets[0]
    require([c.tag for c in sheet] == ["table", "simple-id"], "Native sheet structure mismatch")
    dep = sheet.find("./table/view/datasource-dependencies")
    instances = {f"[{dep.get('datasource')}].{i.get('name')}" for i in dep.findall("column-instance")}
    require({sheet.findtext("./table/rows"), sheet.findtext("./table/cols")} == instances,
            "Unresolved shelf reference")
    columns = root.findall("./datasources/datasource/connection/relation/columns/column")
    require([col.get("name") for col in columns] == list(frame.columns), "CSV schema mismatch")
    require(root.find(".//connection[@class='textscan']").get("filename") == DATASETS["actual"]+".csv",
            "Expected the local monthly CSV")
    require(not root.findall(".//repository-location"), "Unexpected remote repository reference")


def run(root=ROOT):
    root = Path(root)
    stem = DATASETS["actual"]
    folder = root / "data" / "tableau"
    frame = pd.read_parquet(folder / (stem + ".parquet"))
    csv_path = folder / (stem + ".csv")
    with csv_path.open(newline="", encoding="utf-8") as stream:
        require(next(csv.reader(stream)) == list(frame.columns), "CSV / Parquet schema mismatch")
    xml = build(frame)
    validate(xml, frame)
    out = root / "dashboard"
    out.mkdir(exist_ok=True)
    path = out / (FILENAME + ".twbx")
    pending = path.with_suffix(".tmp")
    with zipfile.ZipFile(pending, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(FILENAME + ".twb", xml)
        archive.write(csv_path, "Data/" + csv_path.name)
    with zipfile.ZipFile(pending) as archive:
        require(archive.testzip() is None, "Corrupt workbook package")
        require(archive.read(FILENAME + ".twb") == xml, "Workbook XML read-back mismatch")
        with archive.open("Data/" + csv_path.name) as embedded, csv_path.open("rb") as original:
            require(hashlib.file_digest(embedded,"sha256").digest() ==
                    hashlib.file_digest(original,"sha256").digest(), "Embedded CSV differs from original")
    pending.replace(path)
    # The standalone workbook uses a relative folder path; the package is preferred.
    tree = ET.fromstring(xml)
    tree.find(".//connection[@class='textscan']").set("directory", "../data/tableau")
    ET.ElementTree(tree).write(out / (FILENAME + ".twb"), encoding="utf-8", xml_declaration=True)
    expected = frame.groupby("channel")["impressions"].sum().astype("int64").to_dict()
    report = {"target_build":TARGET_BUILD, "workbook_format":NATIVE_VERSION,
              "worksheets":1, "dashboards":0, "source_rows":len(frame),
              "expected_impressions_2023_and_2024":expected,
              "expected_total_impressions":int(frame["impressions"].sum()),
              "native_render_verified":False}
    print(json.dumps(report, indent=2))
    print(path)
    return path, report


if __name__ == "__main__":
    run()
