"""Stage 2: author a two-sheet dashboard over a native Tableau Public extract.

Use a locally saved VERTEX_Test_Extract.twbx as the source contract and copy
only its VERTEX data source and embedded Hyper database. Do not copy the
reference workbook's user/machine fingerprints, repository location,
worksheets, dashboards or thumbnails. The four analytical inputs and the
full dashboard draft are not modified. Hyper contents are copied verbatim;
the source CSV is included for portable refresh.
"""
from __future__ import annotations

import argparse
import copy
import csv
import hashlib
import json
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZIP_DEFLATED, ZipFile

import pandas as pd

from .dimensions import ROOT
from .tableau_workbook import el, txt, uid
from .validation import require

VERSION = "18.1"
BUILD = "2026.3.3 (20263.26.1214.1327)"
STEM = "marketing_actual_monthly"
EXTRACT = "Data/marketing_actual_monthly.hyper"
FILENAME = "VERTEX_Compatibility_02_Extract"
DASHBOARD = "VERTEX Channel Overview"
SHEETS = (("Impressions by Channel", "impressions"), ("Clicks by Channel", "clicks"))


def reference_data(path: Path, columns: list[str]):
    with ZipFile(path) as archive:
        require(archive.testzip() is None, "Corrupt native reference package")
        xml_files = [n for n in archive.namelist() if n.lower().endswith(".twb")]
        require(len(xml_files) == 1, "Expected one native TWB")
        root = ET.fromstring(archive.read(xml_files[0]))
        require(root.get("version") == VERSION, "Unexpected reference document format")
        sources = root.findall("./datasources/datasource")
        matches = [d for d in sources if d.find(f".//connection[@filename='{STEM}.csv']") is not None]
        require(len(matches) == 1, "Reference must contain the VERTEX monthly source")
        source = copy.deepcopy(matches[0])
        source.find(".//connection[@class='textscan']").set("directory", "Data")
        extract = source.find("extract")
        require(extract is not None and extract.get("enabled") == "true",
                "Reference must contain an enabled extract")
        conn = extract.find("connection")
        require(conn is not None and conn.get("class") == "hyper", "Expected Hyper connection")
        original = conn.get("dbname")
        require(original in archive.namelist() and original.lower().endswith(".hyper"),
                "Reference Hyper file is not embedded")
        hyper = archive.read(original)
        require(bool(hyper), "Empty Hyper file")
        conn.set("dbname", EXTRACT)
        records = conn.findall("./metadata-records/metadata-record")
        require([rec.findtext("remote-name") for rec in records] == columns,
                "Reference extract field names/order differ from monthly data")
        fields = {c.get("name"): c for c in source.findall("column")}
        for name in ("channel", "impressions", "clicks"):
            require(f"[{name}]" in fields, f"Missing reference field: {name}")
        # Preserve source-model feature flags but never workbook fingerprinting.
        features = [c.tag for c in root.find("document-format-change-manifest")
                    if "Fingerprint" not in c.tag]
        require("SheetIdentifierTracking" in features and "WindowsPersistSimpleIdentifiers" in features,
                "Missing native identification flags")
        return source, hyper, features


def worksheet(parent, name, metric, source):
    source_id, caption = source.get("name"), source.get("caption")
    fields = {c.get("name"): c for c in source.findall("column")}
    sheet = el(parent, "worksheet", name=name)
    table = el(sheet, "table")
    view = el(table, "view")
    el(el(view, "datasources"), "datasource", name=source_id, caption=caption)
    deps = el(view, "datasource-dependencies", datasource=source_id)
    for key in ("channel", metric):
        deps.append(copy.deepcopy(fields[f"[{key}]"]))
    row, col = "[none:channel:nk]", f"[sum:{metric}:qk]"
    el(deps, "column-instance", column="[channel]", derivation="None",
       name=row, pivot="key", type="nominal")
    el(deps, "column-instance", column=f"[{metric}]", derivation="Sum",
       name=col, pivot="key", type="quantitative")
    el(view, "aggregation", value="true")
    el(table, "style")
    pane = el(el(table, "panes"), "pane", selection_relaxation_option="selection-relaxation-allow")
    el(el(pane, "view"), "breakdown", value="auto")
    el(pane, "mark").set("class", "Automatic")
    txt(table, "rows", f"[{source_id}].{row}")
    txt(table, "cols", f"[{source_id}].{col}")
    el(sheet, "simple-id", uuid=uid("extract-probe/sheet/" + name))


def zone_style(parent, margin):
    style = el(parent, "zone-style")
    for key, value in (("border-color","#444444"), ("border-style","none"),
                       ("border-width","0"), ("margin",str(margin))):
        el(style, "format", attr=key, value=value)


def zone(parent, id_, x, y, w, h, **kwargs):
    return el(parent, "zone", id=id_, x=x, y=y, w=w, h=h, **kwargs)


def add_zones(parent, phone=False):
    zones = el(parent, "zones")
    base = zone(zones, 10 if phone else 1, 0, 0, 100000, 100000, type_v2="layout-basic")
    flow = zone(base, 11 if phone else 2, 1000, 1000, 98000, 98000,
                type_v2="layout-flow", param="vert" if phone else "horz")
    for i, (name, _) in enumerate(SHEETS):
        x, y, w, h = (1000,1000+i*49000,98000,49000) if phone else (1000+i*49000,1000,49000,98000)
        item = zone(flow, 3+i, x,y,w,h,name=name)
        if phone:
            item.set("fixed-size","280")
            item.set("is-fixed","true")
        zone_style(item,4)
    zone_style(flow,4)
    zone_style(base,8)


def build(source, features):
    root=ET.Element("workbook", {"version":VERSION, "original-version":VERSION,
                                  "source-build":BUILD, "source-platform":"mac"})
    manifest=el(root,"document-format-change-manifest")
    for feature in features:
        el(manifest, feature)
    el(el(root,"preferences"),"preference", name="ui.encoding.shelf.height",value=24)
    el(root,"datasources").append(copy.deepcopy(source))
    sheets=el(root,"worksheets")
    for name, metric in SHEETS:
        worksheet(sheets,name,metric,source)
    dash=el(el(root,"dashboards"),"dashboard",name=DASHBOARD,enable_sort_zone_taborder="true")
    el(dash,"style")
    el(dash,"size",maxheight=650,minheight=650,maxwidth=1200,minwidth=1200)
    add_zones(dash)
    device=el(el(dash,"devicelayouts"),"devicelayout",name="Phone",auto_generated="true")
    el(device,"size",maxheight=700,minheight=700,sizing_mode="vscroll")
    add_zones(device,phone=True)
    el(dash,"simple-id",uuid=uid("extract-probe/dashboard"))
    windows=el(root,"windows",source_height=30)
    for name, _ in SHEETS:
        win=el(windows,"window",name=name)
        win.set("class","worksheet")
        cards=el(win,"cards")
        strip=el(el(cards,"edge",name="left"),"strip",size=160)
        for card in ("pages","filters","marks"):
            el(strip,"card",type=card)
        top=el(cards,"edge",name="top")
        for card in ("columns","rows","title"):
            el(el(top,"strip",size=31 if card=="title" else 2147483647),"card",type=card)
        el(win,"simple-id",uuid=uid("extract-probe/window/"+name))
    win=el(windows,"window",name=DASHBOARD,maximized="true")
    win.set("class","dashboard")
    viewpoints=el(win,"viewpoints")
    for name,_ in SHEETS:
        el(el(viewpoints,"viewpoint",name=name),"zoom",type="entire-view")
    el(win,"active",id=2)
    el(win,"simple-id",uuid=uid("extract-probe/window/dashboard"))
    ET.indent(root,space="  ")
    return ET.tostring(root,encoding="utf-8",xml_declaration=True)


def validate(xml, frame):
    root=ET.fromstring(xml)
    source=root.find("./datasources/datasource")
    conn=source.find("./extract/connection")
    require(source.find("extract").get("enabled")=="true" and conn.get("dbname")==EXTRACT,
            "Extract not enabled or package path mismatch")
    require([rec.findtext("remote-name") for rec in conn.findall("./metadata-records/metadata-record")]
            ==list(frame.columns),"Source metadata mismatch")
    require([w.get("name") for w in root.findall("./worksheets/worksheet")]==[s[0] for s in SHEETS],
            "Unexpected sheet list")
    for sheet in root.findall("./worksheets/worksheet"):
        dep=sheet.find("./table/view/datasource-dependencies")
        refs={f"[{dep.get('datasource')}].{i.get('name')}" for i in dep.findall("column-instance")}
        require({sheet.findtext("./table/rows"),sheet.findtext("./table/cols")}==refs,"Broken shelf reference")
    dash=root.find("./dashboards/dashboard")
    for zones in (dash.find("zones"),dash.find("./devicelayouts/devicelayout/zones")):
        require({z.get("name") for z in zones.findall(".//zone") if z.get("name")}=={s[0] for s in SHEETS},
                "Dashboard zones do not match worksheets")
    require(not root.findall(".//repository-location"),"Remote repository location is not portable")
    require(all("Fingerprint" not in k for k in root.attrib),"Reference fingerprint leaked")


def run(reference, root=ROOT):
    root=Path(root)
    folder=root/"data"/"tableau"
    frame=pd.read_parquet(folder/(STEM+".parquet"))
    csv_path=folder/(STEM+".csv")
    with csv_path.open(newline="",encoding="utf-8") as f:
        require(next(csv.reader(f))==list(frame.columns),"CSV schema mismatch")
    source,hyper,features=reference_data(Path(reference),list(frame.columns))
    xml=build(source,features)
    validate(xml,frame)
    out=root/"dashboard"
    out.mkdir(exist_ok=True)
    path=out/(FILENAME+".twbx")
    tmp=path.with_suffix(".tmp")
    with ZipFile(tmp,"w",compression=ZIP_DEFLATED) as z:
        z.writestr(FILENAME+".twb",xml)
        z.writestr(EXTRACT,hyper)
        z.write(csv_path,"Data/"+csv_path.name)
    with ZipFile(tmp) as z:
        require(z.testzip() is None,"Corrupt generated package")
        require(z.read(FILENAME+".twb")==xml and z.read(EXTRACT)==hyper,"Package read-back mismatch")
    tmp.replace(path)
    report={"worksheets":2,"dashboards":1,"native_hyper_sha256":hashlib.sha256(hyper).hexdigest(),
            "expected_totals_from_parquet":frame.groupby("channel")[["impressions","clicks"]].sum().to_dict(),
            "hyper_rows_verified":False,"native_render_verified":False}
    print(json.dumps(report,indent=2))
    print(path)
    return path,report


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference",type=Path,help="Path to the native VERTEX_Test_Extract.twbx")
    args=parser.parse_args()
    run(args.reference)
