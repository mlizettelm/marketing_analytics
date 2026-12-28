"""Generate all ten VERTEX Sports dashboards using native Tableau Public extracts.

The final workbook uses the tested native 18.1 document format. Provide one
or more local .twbx reference packages saved from the four current Tableau
CSV marts. Native source-model metadata and Hyper bytes are preserved;
the dashboard XML, calculations and navigation are generated from Python.
"""
from __future__ import annotations

import argparse
import copy
import csv
import hashlib
import json
import re
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZIP_DEFLATED, ZipFile

import pandas as pd

from .analytical_layer import ADDITIVE, DIRECT, RATIOS, kpi
from .dimensions import ROOT
from .tableau_extract_probe import BUILD, VERSION
from .tableau_executive_probe import Layout, create_worksheets, display_field
from .tableau_workbook import (BG, DATASETS, EXEC_KPIS, INK, MONEY, MUTED, RATE_NAMES,
                               SIDEBAR, VIEWS, WHITE, PALETTE, STATUS, Workbook, el, txt, uid, zone_style)
from .validation import require

FILENAME = "VERTEX_Sports_Marketing_Analytics"
PERIOD = ("Start Month","End Month")
OPERATIONAL = ("Data Source","Campaign","Region","Ad Set")
STRATEGIC = {"Marketing Insights","Channel Performance"}
MILLION = 1000000
COUNT_METRICS = set(DIRECT)-{"Spend"}


def extract_path(key):
    return "Data/"+DATASETS[key]+".hyper"


def load_native_references(paths, frames):
    """Match each embedded extract to its exact CSV schema, reject missing inputs."""
    sources, extracts, flags = {}, {}, []
    for path in paths:
        with ZipFile(path) as archive:
            require(archive.testzip() is None,f"Corrupt reference: {path}")
            names=[n for n in archive.namelist() if n.lower().endswith(".twb")]
            require(len(names)==1,f"Expected one TWB: {path}")
            root=ET.fromstring(archive.read(names[0]))
            require(root.get("version")==VERSION,f"Use Tableau Public native 18.1 references: {path}")
            for child in root.find("document-format-change-manifest"):
                if "Fingerprint" not in child.tag and child.tag not in flags:
                    flags.append(child.tag)
            for source in root.findall("./datasources/datasource"):
                leaf=source.find(".//connection[@class='textscan']")
                if leaf is None:
                    continue
                key=next((k for k,s in DATASETS.items() if leaf.get("filename")==s+".csv"),None)
                if key is None:
                    continue
                require(key not in sources,f"Duplicate reference source: {DATASETS[key]}")
                native=copy.deepcopy(source)
                native.find(".//connection[@class='textscan']").set("directory","Data")
                ext=native.find("extract")
                require(ext is not None and ext.get("enabled")=="true",f"Extract not enabled: {DATASETS[key]}")
                conn=ext.find("connection")
                require(conn is not None and conn.get("class")=="hyper",f"Expected Hyper: {DATASETS[key]}")
                member=conn.get("dbname")
                require(member in archive.namelist() and member.lower().endswith(".hyper"),
                        f"Missing packaged Hyper: {DATASETS[key]}")
                columns=[m.findtext("remote-name") for m in conn.findall("./metadata-records/metadata-record")]
                require(len(columns)==len(frames[key].columns) and set(columns)==set(frames[key].columns),f"Extract schema mismatch: {DATASETS[key]}")
                conn.set("dbname",extract_path(key))
                sources[key]=native
                extracts[key]=archive.read(member)
                require(bool(extracts[key]),f"Empty Hyper: {DATASETS[key]}")
    missing=set(DATASETS)-set(sources)
    require(not missing,"Missing native extracts: "+", ".join(DATASETS[k] for k in sorted(missing)))
    require(len({s.get("name") for s in sources.values()})==len(DATASETS),"Duplicate datasource IDs")
    require({"SheetIdentifierTracking","WindowsPersistSimpleIdentifiers"}<=set(flags),
            "Missing native feature flags")
    return sources,extracts,flags


def attach_sources(builder, native_sources, flags):
    for key,old in builder.sources.items():
        native=copy.deepcopy(native_sources[key])
        raw={c.get("name"):c for c in native.findall("column")}
        ext=native.find("extract")
        numeric_text = {}
        for field,node in list(old.fields.items()):
            if node.find("calculation") is not None:
                node=copy.deepcopy(node)
                native.insert(list(native).index(ext),node)
            else:
                existing=raw.get(node.get("name"))
                require(existing is not None,f"Missing native column: {DATASETS[key]} / {field}")
                # Hyper may infer sparsely populated numeric CSV fields as
                # text. Never pretend that the physical text column is numeric.
                # Preserve it and add a typed calculation instead.
                if existing.get("datatype")=="string" and node.get("datatype") in ("integer","real"):
                    numeric_text[field]=(node,existing)
                    existing.set("role","dimension")
                    existing.set("type","nominal")
                    existing.set("caption",node.get("caption")+" (source text)")
                    existing.attrib.pop("default-format",None)
                    old.fields[field]=existing
                    continue
                require(existing.get("datatype") == node.get("datatype"),
                        f"Unexpected native datatype: {DATASETS[key]} / {field}")
                existing.set("role",node.get("role"))
                existing.set("type",node.get("type"))
                if node.get("default-format"):
                    existing.set("default-format",node.get("default-format"))
                node=existing
            old.fields[field]=node
        old.ds=native
        old.n=native.get("name")
        old.caption=native.get("caption")
        # Use FLOAT rather than INT to avoid 32-bit overflow in numeric text.
        # The source strings contain unformatted numbers; missing or invalid
        # strings stay null, rather than being silently replaced with zero.
        replacements = {}
        for field,(expected,existing) in numeric_text.items():
            alias="__native_text_"+field
            old.fields[alias]=existing
            old.aggregate[alias]=False
            derived(old,field,expected.get("caption"),f"FLOAT({existing.get('name')})",
                    typ="real",dim=expected.get("role")=="dimension",
                    fmt=expected.get("default-format"))
            replacements[existing.get("name")]=old.q(field)
        proxy_names=set(replacements.values())
        for col in native.findall("column"):
            calc=col.find("calculation")
            if calc is None or col.get("name") in proxy_names:
                continue
            formula=calc.get("formula","")
            calc.set("formula",re.sub(r"\[[^\]]+\]",lambda m: replacements.get(m.group(),m.group()),formula))
    builder.param_ds.set("version",VERSION)
    builder.root.find("datasources")[:]=[builder.param_ds]+[builder.sources[k].ds for k in DATASETS]
    builder.root.set("version",VERSION)
    builder.root.set("original-version",VERSION)
    builder.root.set("source-build",BUILD)
    manifest=builder.root.find("document-format-change-manifest")
    manifest.clear()
    for flag in flags:
        el(manifest,flag)


def derived(source,key,caption,formula,typ="real",dim=False,fmt=None):
    source.add(key,caption,typ,dim,formula,False,fmt)
    node=source.fields[key]
    source.ds.remove(node)
    source.ds.insert(list(source.ds).index(source.ds.find("extract")),node)


def make_objective_units(source):
    # Mixed KPI magnitudes are displayed with explicit units; raw targets and
    # attainment scores remain untouched. Primary KPIs are count metrics.
    for kind in ("primary","secondary"):
        kpi=f"[{kind}_kpi]"
        is_count=f'{kpi} IN ("Impressions","Clicks","Conversions","Interactions","Video Views")'
        is_cost=f'{kpi} IN ("CPM","CPC","CPA","CPE")'
        derived(source,kind+"_label",kind.title()+" KPI",
                f'IF {is_count} THEN {kpi} + " (M)" ELSEIF {is_cost} THEN {kpi} + " (USD)" ELSE {kpi} + " (%)" END',
                "string",True)
        for suffix in ("target","actual"):
            key=f"{kind}_{suffix}"
            derived(source,key+"_display",kind.title()+" "+suffix.title(),
                    f"IF {is_count} THEN [{key}] / 1000000 ELSEIF {is_cost} THEN [{key}] ELSE [{key}] * 100 END",
                    fmt="n#,##0.00")


class NativeWorkbook(Workbook):
    def __init__(self,frames,native_sources,flags):
        super().__init__(frames)
        attach_sources(self,native_sources,flags)
        lifetime=self.sources["campaign"].fields["selected_lifetime"].find("calculation")
        lifetime.set("formula",lifetime.get("formula").replace("[start_date]","DATE([start_date])").replace("[end_date]","DATE([end_date])"))
        for key in ("channel","campaign"):
            make_objective_units(self.sources[key])
        for key in ("channel","marketing"):
            s=self.sources[key]
            for amount in ("planned_budget_cents","actual_spend_cents","budget_variance_cents"):
                caption={"planned_budget_cents":"Plan","actual_spend_cents":"Actual","budget_variance_cents":"Variance"}[amount]
                display_field(s,amount+"_millions",amount+"_usd",caption+" (USD M)",MONEY)
        for metric in RATE_NAMES:
            for year in (2023,2024):
                self.sources["actual"].fields[f"{metric}_{year}"].set("default-format","p0.00%")

    def compact(self,source,item):
        if item is None:
            return None
        key,mode=item if isinstance(item,tuple) else (item,None)
        if source=="actual":
            if key in ("trend_2024","trend_2023"):
                dest=key+"_millions"
                if dest not in self.sources[source].fields:
                    display_field(self.sources[source],dest,key,key[-4:]+" (M)","n#,##0.00")
                key=dest
            elif key.endswith(("_2024","_2023")):
                metric=key[:-5]
                if metric in COUNT_METRICS or metric=="Spend":
                    dest=key+"_millions"
                    if dest not in self.sources[source].fields:
                        caption=metric+" (USD M)" if metric=="Spend" else metric+" (M)"
                        # The two-year segment table needs distinct headings.
                        if key.endswith("_2023"):
                            caption+=" 2023"
                        display_field(self.sources[source],dest,key,caption,
                                      MONEY if metric=="Spend" else "n#,##0.00")
                    key=dest
        elif source in ("channel","marketing"):
            if key.endswith("_cents_usd"):
                key=key.removesuffix("_usd")+"_millions"
        if source in ("channel","campaign"):
            if key in ("primary_target","primary_actual","secondary_target","secondary_actual"):
                key+="_display"
            elif key in ("primary_kpi","secondary_kpi"):
                key=key.replace("_kpi","_label")
        return (key,mode) if isinstance(item,tuple) else key

    def add_sheet(self,name,source,title,**kwargs):
        # Executive uses its own verified compact fields. Other detail and
        # strategic sheets receive display-scaled fields, not altered formulas.
        for role in ("row","col","text"):
            if role in kwargs and not name.startswith("Executive Summary /"):
                kwargs[role]=self.compact(source,kwargs[role])
        if kwargs.get("measures") and not name.startswith("Executive Summary /"):
            kwargs["measures"]=[self.compact(source,m) for m in kwargs["measures"]]
        if kwargs.get("extra_rows"):
            kwargs["extra_rows"]=tuple(self.compact(source,m) for m in kwargs["extra_rows"])
        if name=="Channel Performance / Objectives":
            title="Primary & secondary objective attainment · units shown per KPI"
        elif name=="Channel Performance / Budget":
            title="Budget by channel · USD M"
        result=super().add_sheet(name,source,title,**kwargs)
        sheet=self.worksheets[-1]
        # Ensure line breaks in labels survive ET.indent.
        f=sheet.find(".//customized-label/formatted-text")
        if f is not None:
            children=list(f)
            for i,run in enumerate(children[:-1]):
                if run.text=="\n":
                    children[i+1].text="\n"+(children[i+1].text or "")
                    f.remove(run)
        for node in sheet.findall(".//manual-sort"):
            node.tag="sort"
            node.set("class","manual")
        return result

    def operational_card(self,d,metric,x,y,w,h,scope=None,cross=False,tag=""):
        source=self.sources["actual"]
        key=metric+"_2024"
        delta=metric+"_delta"
        title=metric
        label="Δ vs 2023 (pp)" if metric in RATE_NAMES else "Δ vs 2023"
        if metric in COUNT_METRICS or metric=="Spend":
            key=self.compact("actual",key)
            delta=metric+"_yoy"
            title=metric+" (USD M)" if metric=="Spend" else metric+" (M)"
            label="YoY"
        name=f"{d} / KPI {metric}{tag}"
        self.operational_sheet(name,title,scope,cross,mark="Text",text=key,card=(["",label],[key,delta]))
        self.sheet_zone(d,name,x,y,w,h)

    def strategy_card(self,d,source,key,title,x,y,w,h,color=None,secondary=None):
        if key.endswith("_cents_usd"):
            key=self.compact(source,key)
            title+=" (USD M)"
        super().strategy_card(d,source,key,title,x,y,w,h,color,secondary)

    def executive(self):
        d=self.dashboard("Executive Summary","2024 versus matching 2023 months",cross=True)
        names=create_worksheets(self)
        # The final dashboard is rebuilt as a responsive nested tile tree.
        self.dash_info[d]["sheets"]=names
        self.dash_info[d]["parameters"].add("Trend Metric")

    def build_native(self):
        # Reuse the approved ten view definitions and campaign diagnostic.
        super().build()
        for name in VIEWS:
            self.rebuild_dashboard(name)
        # Only dashboard tabs are advertised; the diagnostic remains editable.
        for window in self.windows:
            if window.get("class")=="worksheet" and window.get("name")!="Campaign lifetime diagnostic":
                window.set("hidden","true")
            if window.get("class")=="dashboard":
                if window.get("name")==VIEWS[0]:
                    window.set("maximized","true")
                else:
                    window.attrib.pop("maximized",None)
        ET.indent(self.root,space="  ")
        return ET.tostring(self.root,encoding="utf-8",xml_declaration=True)

    def rebuild_dashboard(self,name):
        info=self.dash_info[name]
        dash=info["dashboard"]
        sheets=info["sheets"]
        params=info["parameters"]
        dash[:]=[]
        dash.set("enable-sort-zone-taborder","true")
        el(dash,"style")
        el(dash,"size",sizing_mode="automatic")
        el(el(dash,"datasources"),"datasource",name="Parameters")
        dep=el(dash,"datasource-dependencies",datasource="Parameters")
        for p in self.params:
            if p in params:
                dep.append(copy.deepcopy(self.params[p]))
        zones=el(dash,"zones")
        layout=PublicLayout(self)
        rect=(0,0,100000,100000)
        base=layout.node(zones,rect,type_v2="layout-basic")
        subtitle={"Executive Summary":"2024 vs matching 2023 months",
                  "Paid Ads x Google Analytics":"Simulated paid web traffic · no live GA connector",
                  "Search Engine Optimization":"Simplified organic search measurement",
                  "Marketing Insights":"Strategic objectives · selected months",
                  "Channel Performance":"Actuals vs official channel objectives"}.get(name,"2024 performance")
        title=layout.text("VERTEX SPORTS  |  "+name+"  ·  "+subtitle,fontsize=17,bold=True)
        nav=[layout.group("horz",[1]*5,[layout.button(name,t) for t in VIEWS[i:i+5]])
             for i in (0,5)]
        filter_names=[p for p in (*PERIOD,"Channel",*OPERATIONAL) if p in params]
        controls=layout.group("horz",[1]*len(filter_names),[layout.parameter(p) for p in filter_names])
        pieces=[title,*nav,controls]
        weights=[5,4,4,6]
        if name=="Executive Summary":
            pieces.extend(layout.group("horz",[1]*4,[layout.sheet(s) for s in sheets[i:i+4]]) for i in (0,4))
            weights.extend([11,11])
            trend_controls=layout.group("horz",[2,3],[layout.parameter("Trend Metric"),layout.text("Trend values in millions",color=MUTED)])
            left=layout.group("vert",[8,92],[trend_controls,layout.chart(sheets[8])])
            right=layout.group("vert",[22,34,44],[layout.sheet(s) for s in sheets[9:]])
            pieces.append(layout.group("horz",[42,58],[left,right]))
            weights.append(59)
        elif name=="Marketing Insights":
            pieces.append(layout.group("horz",[1]*4,[layout.sheet(s) for s in sheets[:4]]))
            pieces.append(layout.group("horz",[46,54],[layout.chart(sheets[4]),layout.sheet(sheets[5])]))
            pieces.append(layout.sheet(sheets[6]))
            weights.extend([14,34,33])
        elif name=="Channel Performance":
            pieces.append(layout.group("horz",[46,54],[layout.chart(sheets[0]),layout.sheet(sheets[1])]))
            pieces.append(layout.sheet(sheets[2]))
            weights.extend([34,47])
        elif name=="Channel Segments & Trends":
            pieces.append(layout.group("horz",[1,1,3],[layout.parameter("Trend Metric"),layout.parameter("Segment"),
                                                              layout.text("Selected metric in millions",color=MUTED)]))
            pieces.append(layout.chart(sheets[0]))
            pieces.append(layout.group("horz",[1,1],[layout.sheet(sheets[1]),layout.sheet(sheets[2])]))
            weights.extend([6,37,38])
        else:
            cards=sheets[:-3]
            pieces.append(layout.group("horz",[1]*len(cards),[layout.sheet(s) for s in cards]))
            pieces.append(layout.sheet(sheets[-3]))
            pieces.append(layout.group("horz",[59,41],[layout.sheet(sheets[-2]),layout.sheet(sheets[-1])]))
            weights.extend([14,31,36])
        layout.split(base,rect,"vert",weights,pieces)
        zone_style(base,BG,None,4)
        device=el(el(dash,"devicelayouts"),"devicelayout",name="Desktop")
        device.append(copy.deepcopy(dash.find("size")))
        device.append(copy.deepcopy(zones))
        el(dash,"simple-id",uuid=uid("dashboard/"+name))
        win=next(w for w in self.windows if w.get("name")==name)
        views=win.find("viewpoints")
        views.clear()
        for sheet in sheets:
            el(el(views,"viewpoint",name=sheet),"zoom",type=self.sheet_info[sheet]["fit"])
        win.find("active").set("id","2")


class PublicLayout(Layout):
    """Responsive tiles: fixed-height controls and headers, fluid widths."""
    def split(self,parent,rect,axis,weights,contents):
        flow=super().split(parent,rect,axis,weights,contents)
        for child in flow.findall("zone"):
            # The user selected Automatic. Do not force desktop-width objects.
            if axis=="horz" or int(child.get("h","0"))>15000:
                child.attrib.pop("fixed-size",None)
                child.attrib.pop("is-fixed",None)
        return flow

    def button(self,current,target):
        def add(parent,rect):
            zone=self.node(parent,rect,type_v2="dashboard-object")
            button=el(zone,"button",action=f'tabdoc:goto-sheet window-id="{self.builder.dashboard_ids[target]}"',
                      button_type="text")
            state=el(button,"button-visual-state")
            txt(state,"caption",target)
            el(state,"button-caption-font-style",fontcolor=WHITE,fontname="Tableau Medium",fontsize=10)
            el(state,"format",attr="background-color",value="#37687A" if current==target else SIDEBAR)
            zone_style(zone,SIDEBAR,None,2)
        return add

    def chart(self,name):
        sheet=next(s for s in self.builder.worksheets if s.get("name")==name)
        color=sheet.find(".//encodings/color")
        if color is None:
            return self.sheet(name)
        palette=STATUS if name.startswith(("Marketing Insights /","Channel Performance /")) else PALETTE
        labels=[self.text("● "+label,fontsize=9,color=hue,bg=WHITE,bold=True) for label,hue in palette.items()]
        return self.group("vert",[9,91],[self.group("horz",[1]*len(labels),labels),self.sheet(name)])


def build(frames,sources,flags):
    return NativeWorkbook(frames,sources,flags).build_native()


def validate(xml,frames):
    root=ET.fromstring(xml)
    require(root.get("version")==VERSION,"Native document version mismatch")
    ds=root.findall("./datasources/datasource")
    require(len(ds)==5,"Expected four extracts and Parameters")
    params={c.get("name") for c in ds[0].findall("column")}
    for key,source in zip(DATASETS,ds[1:]):
        conn=source.find("./extract/connection")
        require(source.find("extract").get("enabled")=="true" and conn.get("dbname")==extract_path(key),
                f"Missing enabled native extract: {key}")
        columns=[m.findtext("remote-name") for m in conn.findall("./metadata-records/metadata-record")]
        require(len(columns)==len(frames[key].columns) and set(columns)==set(frames[key].columns),f"Native schema mismatch: {key}")
        require(not any(c.get("datatype")=="string" and c.get("role")=="measure"
                        and c.get("type")=="quantitative" for c in source.findall("column")),
                f"Text field declared as numeric measure: {key}")
        raw={c.get("name") for c in source.findall("column")}
        for formula in source.findall("column/calculation"):
            for ref in re.findall(r"\[[^\]]+\]",formula.get("formula","")):
                require(ref in raw or ref in params or ref=="[Parameters]",f"Unresolved formula: {ref}")
    sheets={s.get("name"):s for s in root.findall("./worksheets/worksheet")}
    dashboards=root.findall("./dashboards/dashboard")
    require([d.get("name") for d in dashboards]==VIEWS,"Dashboard order mismatch")
    windows={w.get("name"):w for w in root.findall("./windows/window")}
    require(set(windows)==set(sheets)|set(VIEWS),"Window references mismatch")
    target_ids={windows[n].find("simple-id").get("uuid") for n in VIEWS}
    for d in dashboards:
        name=d.get("name")
        require(d.find("size").get("sizing-mode")=="automatic","Expected automatic sizing")
        for zones in (d.find("zones"),d.find("./devicelayouts/devicelayout/zones")):
            z=list(zones.iter("zone"))
            require(len({n.get("id") for n in z})==len(z),"Duplicate zone IDs")
            names={n.get("name") for n in z if n.get("name") and n.get("type-v2")!="color"}
            require(names=={n for n in sheets if n.startswith(name+" /")},"Missing or unexpected view sheets")
            for n in z:
                x,y,w,h=[int(n.get(k)) for k in ("x","y","w","h")]
                require(min(x,y,w,h)>=0 and x+w<=100000 and y+h<=100000,"Out-of-bounds zone")
            actions=[b.get("action") for b in zones.findall(".//button")]
            require(len(actions)==10 and {re.search(r'window-id="([^"]+)"',a).group(1) for a in actions}==target_ids,
                    "Invalid navigation targets")
            visible={n.get("param").split("].",1)[1] for n in z if n.get("type-v2")=="paramctrl"}
            require(visible<=params,"Invalid parameter reference")
            if name in STRATEGIC:
                require(len(visible)==2,"Strategic filters must be period-only")
    require(len(sheets)==75,"Expected 75 worksheets including campaign diagnostic")
    require(not root.findall(".//manual-sort"),"Legacy native sort syntax mismatch")
    return {"dashboards":10,"worksheets":len(sheets),"extracts":4,"automatic_size":True}


def run(references,root=ROOT,theme="light"):
    require(theme in ("light","dark"),"Unknown workbook theme")
    root=Path(root)
    folder=root/"data"/"tableau"
    frames={key:pd.read_parquet(folder/(stem+".parquet")) for key,stem in DATASETS.items()}
    for key,stem in DATASETS.items():
        with (folder/(stem+".csv")).open(newline="",encoding="utf-8") as stream:
            require(next(csv.reader(stream))==list(frames[key].columns),f"CSV/Parquet schema mismatch: {stem}")
    sources,extracts,flags=load_native_references(references,frames)
    filename=FILENAME if theme=="light" else FILENAME+"_dark"
    if theme=="dark":
        from .tableau_dark import build_dark, validate_dark
        xml=build_dark(frames,sources,flags)
        report=validate_dark(xml,frames)
    else:
        xml=build(frames,sources,flags)
        report=validate(xml,frames)
    out=root/"dashboard"
    out.mkdir(exist_ok=True)
    path=out/(filename+".twbx")
    tmp=path.with_suffix(".tmp")
    with ZipFile(tmp,"w",compression=ZIP_DEFLATED) as archive:
        archive.writestr(filename+".twb",xml)
        for key,stem in DATASETS.items():
            archive.writestr(extract_path(key),extracts[key])
            archive.write(folder/(stem+".csv"),"Data/"+stem+".csv")
    with ZipFile(tmp) as archive:
        require(archive.testzip() is None and archive.read(filename+".twb")==xml,"Package integrity failure")
        for key in DATASETS:
            require(archive.read(extract_path(key))==extracts[key],"Native Hyper bytes changed")
    tmp.replace(path)
    actual=frames["actual"].groupby("year")[ADDITIVE].sum(min_count=1)
    report["expected_full_year_kpis"]={str(y):{m:kpi(actual.loc[y],m) for m in EXEC_KPIS} for y in (2023,2024)}
    report["hyper_sha256"]={DATASETS[k]:hashlib.sha256(v).hexdigest() for k,v in extracts.items()}
    report["source_rows"]={DATASETS[k]:len(f) for k,f in frames.items()}
    report["hyper_rows_verified"]=False
    report["native_render_verified"]=False
    (out/("workbook_validation.json" if theme=="light" else "workbook_validation_dark.json")).write_text(json.dumps(report,indent=2)+"\n")
    print(json.dumps(report,indent=2))
    print(path)
    return path,report


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("references",nargs="+",type=Path,help="Local native TWBX reference(s) containing the four extracts")
    parser.add_argument("--theme",choices=("light","dark"),default="light")
    args=parser.parse_args()
    run(args.references,theme=args.theme)
