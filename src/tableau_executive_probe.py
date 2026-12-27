"""Stage 3 — Executive Summary on the verified native monthly extract.

Reuse the project's KPI formulas, parameter definitions and worksheet builder,
but use the native 18.1 feature manifest, source model and Hyper package.
The other nine dashboard views and full draft are not modified.
"""
from __future__ import annotations

import argparse
import copy
import json
import re
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZIP_DEFLATED, ZipFile

import pandas as pd

from .analytical_layer import ADDITIVE, kpi
from .dimensions import ROOT
from .tableau_extract_probe import BUILD, EXTRACT, STEM, VERSION, reference_data
from .tableau_workbook import (BG, BORDER, DATASETS, EXEC_KPIS, INK, MUTED,
                               PALETTE, RATE_NAMES, WHITE, MONEY, Workbook, el, txt,
                               uid, zone_style)
from .validation import require

NAME = "Executive Summary"
FILENAME = "VERTEX_Compatibility_03_Executive"
FILTERS = ("Start Month","End Month","Channel","Data Source","Campaign","Region","Ad Set")
COMPACT_METRICS = {"Spend":"Spend (USD M)","Video Views":"Video Views (B)",
                   "Impressions":"Impressions (B)","Conversions":"Conversions (M)"}
CANVAS_W, CANVAS_H = 1600, 1050
TABLES = (("channel","Channel Performance"),("source_name","Data Source Performance"),
          ("campaign_family","Campaign Performance"))


def attach_native_source(builder, source, features):
    """Replace only the actual source; preserve the existing formula definitions."""
    actual=builder.sources["actual"]
    native=copy.deepcopy(source)
    original_fields={c.get("name"):c for c in native.findall("column")}
    extract=native.find("extract")
    for key,node in actual.fields.items():
        if node.find("calculation") is not None:
            node=copy.deepcopy(node)
            native.insert(list(native).index(extract),node)
            actual.fields[key]=node
        else:
            raw=original_fields.get(node.get("name"))
            require(raw is not None,f"Missing native field: {key}")
            actual.fields[key]=raw
    actual.ds=native
    actual.n=native.get("name")
    actual.caption=native.get("caption")
    sources=builder.root.find("datasources")
    builder.param_ds.set("version",VERSION)
    sources[:]=[builder.param_ds,native]
    builder.root.set("version",VERSION)
    builder.root.set("original-version",VERSION)
    builder.root.set("source-build",BUILD)
    manifest=builder.root.find("document-format-change-manifest")
    manifest.clear()
    for feature in features:
        el(manifest,feature)


def display_field(source, key, original, caption, fmt, divisor=1000000):
    """Create a display-only scaled measure, retaining the raw calculation."""
    source.add(key,caption,formula=f"{source.q(original)} / {divisor}",agg=True,fmt=fmt)
    column=source.fields[key]
    source.ds.remove(column)
    source.ds.insert(list(source.ds).index(source.ds.find("extract")),column)


def create_worksheets(builder):
    source=builder.sources["actual"]
    names=[]
    for metric,title in COMPACT_METRICS.items():
        display_field(source,metric+"_display",metric+"_2024",title,
                      MONEY if metric=="Spend" else "n#,##0.00",
                      1000000000 if metric in ("Impressions","Video Views") else 1000000)
    display_field(source,"Impressions_table_display","Impressions_2024","Impr (M)","n#,##0.00")
    display_field(source,"trend_display","trend_2024","Selected metric 2024 (M)","n#,##0.0")
    # Short headings and two-decimal rate display; all source KPIs are unchanged.
    source.fields["Impressions_yoy"].set("caption","Impr YoY")
    source.fields["CTR_2024"].set("caption","CTR")
    source.fields["CTR_yoy"].set("caption","CTR YoY")
    for field in ("CTR_2024","CVR_2024","CTR_yoy","Impressions_yoy"):
        source.fields[field].set("default-format","p0.00%")
    for metric in EXEC_KPIS:
        name=f"{NAME} / KPI {metric}"
        key=metric+"_display" if metric in COMPACT_METRICS else metric+"_2024"
        delta=metric+"_yoy" if metric in COMPACT_METRICS else metric+"_delta"
        label="YoY" if metric in COMPACT_METRICS else "Δ vs 2023 (pp)" if metric in RATE_NAMES else "Δ vs 2023"
        title=COMPACT_METRICS.get(metric,metric)
        builder.operational_sheet(name,title,cross=True,mark="Text",text=key,
                                  card=(["",label],[key,delta]))
        # A whitespace-only run was normalized away by ET.indent. Keep a
        # newline together with its following label text, so Tableau receives it.
        sheet=builder.worksheets[-1]
        formatted=sheet.find(".//customized-label/formatted-text")
        formatted.clear()
        txt(formatted,"run",f"<{source.ref(key)[0]}>",fontalignment=1,
            bold="true",fontcolor=INK,fontsize=17)
        txt(formatted,"run","\n"+label+" ",fontalignment=1,fontcolor=MUTED,fontsize=10)
        txt(formatted,"run",f"<{source.ref(delta)[0]}>",fontalignment=1,
            fontcolor=MUTED,fontsize=10)
        names.append(name)
    trend=f"{NAME} / Monthly trend"
    builder.operational_sheet(trend,"Monthly selected metric by channel · 2024 (M)",
                              cross=True,segment=True,mark="Line",col="month_label",
                              row="trend_display",color="channel",color_map=PALETTE)
    names.append(trend)
    for dim,title in TABLES:
        name=f"{NAME} / {title}"
        builder.operational_sheet(name,title,cross=True,row=dim,
                                  measures=["Impressions_table_display","Impressions_yoy",
                                            "CTR_2024","CTR_yoy"],mark="Text",fit="fit-width")
        names.append(name)
    # Native 18.1 uses the legacy sort/class syntax instead of 26.3 manual-sort.
    for sort in builder.worksheets.findall(".//manual-sort"):
        sort.tag="sort"
        sort.set("class","manual")
    for window in builder.windows:
        window.attrib.pop("hidden",None)
    return names


class Layout:
    """Build nested tiled layout-flow zones using normalized coordinates."""
    def __init__(self,builder):
        self.builder=builder
        self.number=0

    def node(self,parent,rect,**attrs):
        self.number+=1
        x,y,w,h=rect
        return el(parent,"zone",id=self.number,x=x,y=y,w=w,h=h,**attrs)

    def split(self,parent,rect,axis,weights,contents):
        x,y,w,h=rect
        flow=self.node(parent,rect,type_v2="layout-flow",param=axis)
        total=sum(weights)
        start=0
        length=w if axis=="horz" else h
        for i,(weight,content) in enumerate(zip(weights,contents)):
            end=start+weight
            lo=round(start*length/total)
            hi=round(end*length/total)
            child=(x+lo,y,hi-lo,h) if axis=="horz" else (x,y+lo,w,hi-lo)
            content(flow,child)
            # Native Tableau uses fixed-size along the parent flow axis.
            # Leave the final child flexible to absorb margins/rounding.
            if i < len(contents)-1:
                item=flow[-1]
                canvas=CANVAS_W if axis=="horz" else CANVAS_H
                item.set("fixed-size",str(max(1,round((hi-lo)*canvas/100000)-8)))
                item.set("is-fixed","true")
            start=end
        zone_style(flow,BG,None,2)
        return flow

    def group(self,axis,weights,contents):
        return lambda parent,rect: self.split(parent,rect,axis,weights,contents)

    def sheet(self,name):
        def add(parent,rect):
            z=self.node(parent,rect,name=name,show_title="true")
            zone_style(z,WHITE,BORDER,4)
        return add

    def parameter(self,name):
        def add(parent,rect):
            z=self.node(parent,rect,type_v2="paramctrl",mode="compact",param=self.builder.p(name))
            zone_style(z,WHITE,BORDER,3)
        return add

    def text(self,label,fontsize=12,color=INK,bg=BG,bold=False):
        def add(parent,rect):
            z=self.node(parent,rect,type_v2="text")
            t=el(z,"formatted-text")
            txt(t,"run",label,fontsize=fontsize,fontcolor=color,bold=str(bold).lower())
            zone_style(z,bg,None,3)
        return add


def add_dashboard(builder,names):
    dash=el(builder.dashboards,"dashboard",name=NAME,enable_sort_zone_taborder="true")
    el(dash,"style")
    el(dash,"size",maxheight=CANVAS_H,maxwidth=CANVAS_W,minheight=CANVAS_H,minwidth=CANVAS_W)
    el(el(dash,"datasources"),"datasource",name="Parameters")
    dep=el(dash,"datasource-dependencies",datasource="Parameters")
    for p in (*FILTERS,"Trend Metric"):
        dep.append(copy.deepcopy(builder.params[p]))
    zones=el(dash,"zones")
    l=Layout(builder)
    rect=(0,0,100000,100000)
    base=l.node(zones,rect,type_v2="layout-basic")
    header=l.text("VERTEX SPORTS   |   Executive Summary   ·   2024 vs matching 2023 months",
                  fontsize=22,bold=True)
    filters=l.group("horz",[1,1,1.1,1.2,1.3,1,1.8],[l.parameter(p) for p in FILTERS])
    kpi_rows=[l.group("horz",[1]*4,[l.sheet(n) for n in names[i:i+4]]) for i in (0,4)]
    trend_controls=l.group("horz",[2,3],[l.parameter("Trend Metric"),
                                       l.text("All trend values in millions",fontsize=12,color=MUTED)])
    left=l.group("vert",[8,92],[trend_controls,l.sheet(names[8])])
    right=l.group("vert",[23,34,43],[l.sheet(n) for n in names[9:]])
    body=l.group("horz",[42,58],[left,right])
    l.split(base,rect,"vert",[5,6,11,11,67],[header,filters,*kpi_rows,body])
    zone_style(base,BG,None,4)
    # Same desktop canvas in both the default and device-specific layouts.
    device=el(el(dash,"devicelayouts"),"devicelayout",name="Desktop")
    device.append(copy.deepcopy(dash.find("size")))
    device.append(copy.deepcopy(zones))
    el(dash,"simple-id",uuid=uid("executive-probe/dashboard"))
    win=el(builder.windows,"window",name=NAME,maximized="true")
    win.set("class","dashboard")
    viewpoints=el(win,"viewpoints")
    for name in names:
        el(el(viewpoints,"viewpoint",name=name),"zoom",type=builder.sheet_info[name]["fit"])
    el(win,"active",id=2)
    el(win,"simple-id",uuid=uid("executive-probe/window"))


def build(frames,source,features):
    builder=Workbook(frames)
    attach_native_source(builder,source,features)
    names=create_worksheets(builder)
    add_dashboard(builder,names)
    ET.indent(builder.root,space="  ")
    return ET.tostring(builder.root,encoding="utf-8",xml_declaration=True)


def validate(xml):
    root=ET.fromstring(xml)
    require(root.get("version")==VERSION,"Wrong native format")
    ds=root.findall("./datasources/datasource")
    require(len(ds)==2 and ds[0].get("name")=="Parameters","Executive uses one data extract")
    require(ds[1].find("./extract/connection").get("dbname")==EXTRACT,"Missing Hyper reference")
    raw={c.get("name") for c in ds[1].findall("column")}
    params={c.get("name") for c in ds[0].findall("column")}
    for c in ds[1].findall("column/calculation"):
        for ref in re.findall(r"\[[^\]]+\]",c.get("formula","")):
            require(ref in raw or ref in params or ref=="[Parameters]",f"Unresolved formula reference: {ref}")
    sheets={s.get("name") for s in root.findall("./worksheets/worksheet")}
    expected={f"{NAME} / KPI {m}" for m in EXEC_KPIS}
    expected|={f"{NAME} / Monthly trend",*[f"{NAME} / {t}" for _,t in TABLES]}
    require(sheets==expected,"Executive sheet list mismatch")
    dashboards=root.findall("./dashboards/dashboard")
    require(len(dashboards)==1 and dashboards[0].get("name")==NAME,"Executive dashboard mismatch")
    for z in (dashboards[0].find("zones"),dashboards[0].find("./devicelayouts/devicelayout/zones")):
        zones=list(z.iter("zone"))
        require({n.get("name") for n in zones if n.get("name")}==sheets,"Missing dashboard view")
        require(len({n.get("id") for n in zones})==len(zones),"Duplicate zone ID")
        for n in zones:
            x,y,w,h=[int(n.get(k)) for k in ("x","y","w","h")]
            require(min(x,y,w,h)>=0 and x+w<=100000 and y+h<=100000,"Out-of-bounds zone")
        visible={n.get("param") for n in zones if n.get("type-v2")=="paramctrl"}
        expected_parameters={"[Parameters]."+c.get("name") for c in ds[0].findall("column")
                             if c.get("caption") in (*FILTERS,"Trend Metric")}
        require(visible==expected_parameters,"Parameter controls mismatch")
    for s in root.findall("./worksheets/worksheet"):
        deps=s.findall("./table/view/datasource-dependencies")
        dep=next(d for d in deps if d.get("datasource")==ds[1].get("name"))
        refs={f"[{dep.get('datasource')}].{i.get('name')}" for i in dep.findall("column-instance")}
        refs|={f"[{dep.get('datasource')}].[:Measure Names]",f"[{dep.get('datasource')}].[Multiple Values]"}
        for axis in ("rows","cols"):
            expr=s.findtext("./table/"+axis) or ""
            for ref in re.findall(r"\[[^\]]+\]\.\[[^\]]+\]",expr):
                require(ref in refs,"Unresolved worksheet shelf")
    require(not root.findall(".//manual-sort"),"Wrong native sort syntax")


def run(reference,root=ROOT):
    root=Path(root)
    folder=root/"data"/"tableau"
    frames={key:pd.read_parquet(folder/(stem+".parquet")) for key,stem in DATASETS.items()}
    source,hyper,features=reference_data(Path(reference),list(frames["actual"].columns))
    xml=build(frames,source,features)
    validate(xml)
    path=root/"dashboard"/(FILENAME+".twbx")
    tmp=path.with_suffix(".tmp")
    with ZipFile(tmp,"w",compression=ZIP_DEFLATED) as z:
        z.writestr(FILENAME+".twb",xml)
        z.writestr(EXTRACT,hyper)
        z.write(folder/(STEM+".csv"),"Data/"+STEM+".csv")
    with ZipFile(tmp) as z:
        require(z.testzip() is None and z.read(EXTRACT)==hyper and z.read(FILENAME+".twb")==xml,
                "Package integrity check failed")
    tmp.replace(path)
    actual=frames["actual"]
    totals=actual.groupby("year")[ADDITIVE].sum(min_count=1)
    expected={str(year):{metric:kpi(totals.loc[year],metric) for metric in EXEC_KPIS}
              for year in (2023,2024)}
    report={"dashboards":1,"worksheets":12,"kpis":8,"breakdown_tables":3,
            "expected_full_year_kpis":expected,"native_render_verified":False}
    print(json.dumps(report,indent=2))
    print(path)
    return path,report


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference",type=Path)
    args=parser.parse_args()
    run(args.reference)
