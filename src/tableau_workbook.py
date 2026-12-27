"""Generate an editable Tableau workbook draft and portable local package.

The workbook XML is authored directly; Tableau Desktop is required for the
final rendering/compatibility smoke test. No Tableau Server or Public upload.
"""
from __future__ import annotations

import copy
import csv
import hashlib
import json
import re
import uuid
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

import pandas as pd
from .analytical_layer import DIRECT, RATIOS
from .dimensions import ROOT
from .validation import require

VERSION = "26.3"
# Tableau documents recommend this placeholder for directly authored TWBs.
SOURCE_BUILD = "0.0.0 (0000.0.0.0)"
USER_NS = "http://www.tableausoftware.com/xml/user"
ET.register_namespace("user", USER_NS)
DATASETS = {
    "actual": "marketing_actual_monthly",
    "channel": "strategy_channel_period",
    "marketing": "strategy_marketing_period",
    "campaign": "campaign_diagnostics_2024",
}
VIEWS = [
    "Marketing Insights", "Executive Summary", "Channel Performance",
    "Channel Segments & Trends", "Paid Ads x Google Analytics", "Paid Search",
    "Paid Social", "Search Engine Optimization", "Organic Social", "Programmatic",
]
W, H = 1600, 1050
LEFT, CONTENT = 222, 1360
PALETTE = {"Programmatic":"#287D9E","Paid Search":"#CB8737",
           "Paid Social":"#8868B1","Organic":"#418980"}
STATUS = {"On Target":"#25805D","At Risk":"#C58B24","Below Target":"#BB454B","Not Available":"#82909E"}
BG, INK, MUTED, WHITE, BORDER = "#F1F5F7", "#183144", "#587081", "#FFFFFF", "#DCE5E9"
SIDEBAR = "#173449"
PERCENT = "p0.0%"
NUMBER = "n#,##0"
MONEY = 'c"$"#,##0.00;-"$"#,##0.00'
RATE_NAMES = {"CTR","CVR","Video Completion Rate","Social Engagement Rate",
              "Viewability Rate","Session Engagement Rate","Click to Session Rate"}
MONEY_NAMES = {"Spend","CPM","CPC","CPA","CPE","Cost per Session"}
EXEC_KPIS = ["Spend","CPM","CTR","CPC","Video Views","Impressions","Conversions","CVR"]


def el(p, tag, **attrs):
    return ET.SubElement(p, tag, {k.replace("_","-"):str(v) for k,v in attrs.items()})


def txt(p, tag, text, **attrs):
    x=el(p,tag,**attrs)
    x.text=str(text)
    return x


def uid(name):
    return "{"+str(uuid.uuid5(uuid.NAMESPACE_URL,"vertex-sports/tableau/"+name)).upper()+"}"


def literal(value):
    return '"' + str(value).replace('"','""') + '"' if isinstance(value,str) else str(value).lower()


def titlecase(name):
    return name.replace("_"," ").title()


def datatype(series, name):
    if name in ("planned_budget","actual_spend"):
        return "real"
    if pd.api.types.is_datetime64_any_dtype(series.dtype):
        return "date"
    if pd.api.types.is_bool_dtype(series.dtype):
        return "boolean"
    if pd.api.types.is_integer_dtype(series.dtype):
        return "integer"
    if pd.api.types.is_numeric_dtype(series.dtype):
        return "real"
    return "string"


def style_rule(parent, element, **formats):
    rule=el(parent,"style-rule",element=element)
    for attr,value in formats.items():
        el(rule,"format",attr=attr.replace("_","-"),value=value)
    return rule


def zone_style(zone,color=WHITE,border=BORDER,margin=5):
    s=el(zone,"zone-style")
    for attr,value in (("background-color",color),("border-style","solid" if border else "none"),
                       ("border-width","1" if border else "0"),("border-color",border or color),
                       ("margin",str(margin))):
        el(s,"format",attr=attr,value=value)


class Source:
    def __init__(self,parent,key,frame):
        self.key=key
        self.caption=titlecase(DATASETS[key])
        self.n="federated."+hashlib.sha1(key.encode()).hexdigest()[:24]
        self.fields={}
        self.aggregate={}
        self.ds=el(parent,"datasource",caption=self.caption,inline="true",name=self.n,version=VERSION)
        c=el(self.ds,"connection");c.set("class","federated")
        nc=el(el(c,"named-connections"),"named-connection",caption=self.caption,name="textscan."+self.n.split(".")[1])
        filename=DATASETS[key]+".csv"
        leaf=el(nc,"connection",directory="Data",filename=filename,password="",server="")
        leaf.set("class","textscan")
        r=el(c,"relation",connection=nc.get("name"),name=filename,table="["+DATASETS[key]+"#csv]",type="table")
        cols=el(r,"columns",character_set="UTF-8",header="yes",locale="en_US",separator=",",text_qualifier='"')
        meta=el(c,"metadata-records")
        for i,col in enumerate(frame.columns):
            typ=datatype(frame[col],col)
            el(cols,"column",datatype=typ,name=col,ordinal=i)
            m=el(meta,"metadata-record");m.set("class","column")
            for name,value in (("remote-name",col),("remote-type",{"string":129,"integer":20,"real":5,"date":133,"boolean":11}[typ]),
                               ("local-name","["+col+"]"),("parent-name","["+filename+"]"),
                               ("remote-alias",col),("ordinal",i),("local-type",typ),
                               ("aggregation","Sum" if typ in ("integer","real") else "Count"),
                               ("contains-null","true")):
                txt(m,name,value)
        el(self.ds,"aliases",enabled="yes")
        for col in frame.columns:
            typ=datatype(frame[col],col)
            dim=typ in ("string","date","boolean") or col.endswith("_id") or col in ("year","month","quarter","start_month","end_month")
            format_=PERCENT if col.endswith("_score") or col in ("channel_score","marketing_performance_index","weight_coverage","budget_utilization","strategic_weight") else None
            self.add(col,titlecase(col),typ,dim,None,False,format_)

    def add(self,key,caption,typ="real",dim=False,formula=None,agg=False,fmt=None):
        raw=key if formula is None else "Calculation_"+str(int(hashlib.sha1((self.key+key).encode()).hexdigest()[:15],16))
        args=dict(caption=caption,datatype=typ,name="["+raw+"]",
                  role="dimension" if dim else "measure",
                  type=("ordinal" if typ in ("date","integer") else "nominal") if dim else "quantitative")
        if typ=="string": args["type"]="nominal"
        if fmt: args["default-format"]=fmt
        node=el(self.ds,"column",**args)
        if formula is not None:
            calc=el(node,"calculation",formula=formula)
            calc.set("class","tableau")
        self.fields[key]=node
        self.aggregate[key]=agg
        return key

    def ref(self,key,mode=None):
        node=self.fields[key]
        raw=node.get("name")[1:-1]
        mode=mode or ("User" if self.aggregate[key] else "None" if node.get("role")=="dimension" else "Sum")
        kind="quantitative" if mode in ("Sum","Avg","Min","Max","User") and node.get("type")!="nominal" else node.get("type")
        if kind=="quantitative" and node.get("datatype")=="string":
            kind="nominal"
        prefix={"Sum":"sum","Avg":"avg","Min":"min","Max":"max","User":"usr","None":"none"}[mode]
        name=f"[{prefix}:{raw}:{dict(quantitative='qk',ordinal='ok',nominal='nk')[kind]}]"
        return f"[{self.n}].{name}",name,mode,kind

    def q(self,key):
        return self.fields[key].get("name")


class Workbook:
    def __init__(self,frames):
        self.frames=frames
        self.root=ET.Element("workbook",{"original-version":VERSION,"version":VERSION,
                                         "source-platform":"mac","source-build":SOURCE_BUILD})
        manifest=el(self.root,"document-format-change-manifest")
        # Use the official version-based manifest, not legacy feature flags.
        el(manifest,"ManifestByVersion")
        prefs=el(self.root,"preferences")
        el(prefs,"preference",name="ui.encoding.shelf.height",value=24)
        sources=el(self.root,"datasources")
        self.params={}
        params=el(sources,"datasource",hasconnection="false",inline="true",name="Parameters",version=VERSION)
        el(params,"aliases",enabled="yes")
        self.param_ds=params
        self.add_param("Start Month",list(range(1,13)),1)
        self.add_param("End Month",list(range(1,13)),12)
        a=frames["actual"]
        for p,c in [("Channel","channel"),("Data Source","source_name"),("Campaign","campaign_family"),
                    ("Region","region_name"),("Ad Set","ad_set_filter")]:
            self.add_param(p,["All"]+sorted(a[c].dropna().unique().tolist()),"All")
        self.add_param("Trend Metric",["Impressions","Clicks","Conversions","Spend"],"Impressions")
        self.add_param("Segment",["Region","Device","Format","Campaign Type"],"Region")
        self.sources={k:Source(sources,k,f) for k,f in frames.items()}
        self.configure_calculations()
        self.worksheets=el(self.root,"worksheets")
        self.dashboards=el(self.root,"dashboards")
        self.windows=el(self.root,"windows",source_height=30)
        self.sheet_info={}
        self.zid=0
        self.dashboard_ids={d:uid("window/"+d) for d in VIEWS}
        self.dash_info={}
        self.sheet_count=0

    def add_param(self,name,members,default):
        typ="integer" if isinstance(default,int) else "string"
        node=el(self.param_ds,"column",caption=name,datatype=typ,name=f"[Parameter {len(self.params)+1}]",
                param_domain_type="list",role="measure",type="quantitative" if typ=="integer" else "nominal",
                value=literal(default))
        calc=el(node,"calculation",formula=literal(default));calc.set("class","tableau")
        m=el(node,"members")
        for v in members: el(m,"member",value=literal(v))
        self.params[name]=node

    def p(self,name):
        return "[Parameters]."+self.params[name].get("name")

    def configure_calculations(self):
        a=self.sources["actual"]
        base=f"[month] >= {self.p('Start Month')} AND [month] <= {self.p('End Month')}"
        filters=[("Data Source","source_name"),("Campaign","campaign_family"),("Region","region_name"),("Ad Set","ad_set_filter")]
        scope=" AND ".join(f"({self.p(p)} = \"All\" OR [{f}] = {self.p(p)})" for p,f in filters)
        a.add("selected_operational","Selected operational scope","boolean",True,base+" AND "+scope)
        a.add("selected_cross_channel","Selected cross-channel scope","boolean",True,
              base+" AND "+scope+f" AND ({self.p('Channel')} = \"All\" OR [channel] = {self.p('Channel')})")
        scopes={"paid":"[media_type] = \"Paid\" AND NOT ISNULL([attributed_sessions])",
                "search":"[channel] = \"Paid Search\"","social":"[channel] = \"Paid Social\"",
                "seo":"[subchannel] = \"Organic Search\"","organic":"[subchannel] = \"Organic Social\"",
                "programmatic":"[channel] = \"Programmatic\""}
        for key,formula in scopes.items():
            a.add("scope_"+key,"Scope "+key,"boolean",True,formula)
        def sum_year(col,year):
            return f"SUM(IF [year] = {year} THEN [{col}] END)"
        for metric,col in DIRECT.items():
            for year in (2023,2024):
                formula=sum_year(col,year)+(" / 100" if metric=="Spend" else "")
                a.add(f"{metric}_{year}",metric+f" {year}",formula=formula,agg=True,
                      fmt=MONEY if metric in MONEY_NAMES else NUMBER)
        for metric,(num,den,factor) in RATIOS.items():
            for year in (2023,2024):
                n,d=sum_year(num,year),sum_year(den,year)
                formula=f"IF {d} > 0 THEN {factor} * {n} / {d} END"
                a.add(f"{metric}_{year}",metric+f" {year}",formula=formula,agg=True,
                      fmt=PERCENT if metric in RATE_NAMES else MONEY)
        for metric in {*DIRECT,*RATIOS}:
            f24,f23=a.q(metric+"_2024"),a.q(metric+"_2023")
            a.add(metric+"_yoy",metric+" Δ YoY %",formula=f"IF {f23} > 0 THEN {f24} / {f23} - 1 END",
                  agg=True,fmt=PERCENT)
            pp=" * 100" if metric in RATE_NAMES else ""
            a.add(metric+"_delta",metric+(" Δ pp" if pp else " Δ"),formula=f"({f24} - {f23}){pp}",
                  agg=True,fmt=MONEY if metric in MONEY_NAMES else "n#,##0.00" if pp else NUMBER)
        for year in (2023,2024):
            formula="CASE "+self.p("Trend Metric")+" "+" ".join(
                f'WHEN "{m}" THEN {a.q(m+"_"+str(year))}' for m in ["Impressions","Clicks","Conversions","Spend"])+" END"
            a.add("trend_"+str(year),"Selected metric "+str(year),formula=formula,agg=True,fmt="n#,##0")
        a.add("segment","Selected segment","string",True,
              "CASE "+self.p("Segment")+' WHEN "Region" THEN [region_name] WHEN "Device" THEN [device_type]'
              +' WHEN "Format" THEN [format_name] WHEN "Campaign Type" THEN [campaign_type] END')
        a.add("month_label","Month","string",True,"RIGHT('0' + STR([month]),2)")
        period=f"[start_month] = {self.p('Start Month')} AND [end_month] = {self.p('End Month')}"
        for key in ("channel","marketing"):
            s=self.sources[key]
            s.add("selected_period","Selected strategy period","boolean",True,period)
            for col,caption in [("actual_spend_cents","Actual Spend"),("planned_budget_cents","Planned Budget"),("budget_variance_cents","Budget Variance")]:
                s.add(col+"_usd",caption,formula=f"SUM([{col}])/100",agg=True,fmt=MONEY)
        # Campaign-lifetime comparison is enabled only when a complete active
        # window is covered; no operational filters modify its official targets.
        s=self.sources["campaign"]
        s.add("selected_lifetime","Complete campaign window","boolean",True,
              f"DATEPART('month',[start_date]) >= {self.p('Start Month')} AND DATEPART('month',[end_date]) <= {self.p('End Month')}")

    @staticmethod
    def dep_columns(source,keys,dep):
        # Include only referenced fields and recursively resolve formula inputs.
        # Keeping all calculations in every worksheet introduces irrelevant
        # parameters and makes the XML unnecessarily large.
        by_raw={node.get("name"):key for key,node in source.fields.items()}
        needed=set()
        def visit(key):
            if key in needed: return
            needed.add(key)
            calc=source.fields[key].find("calculation")
            if calc is not None:
                for raw in re.findall(r"\[[^\]]+\]",calc.get("formula","")):
                    if raw in by_raw: visit(by_raw[raw])
        for key,_ in keys: visit(key)
        for key,node in source.fields.items():
            if key in needed: dep.append(copy.deepcopy(node))
        refs={}
        for key,mode in list(dict.fromkeys(keys)):
            full,name,deriv,kind=source.ref(key,mode)
            el(dep,"column-instance",column=source.q(key),derivation=deriv,name=name,pivot="key",type=kind)
            refs[(key,mode)]=full
        return refs

    def add_sheet(self,name,source,title,*,row=None,col=None,color=None,text=None,measures=None,filters=(),
                  mark="Automatic",card=None,parameter_names=(),color_map=None,sort=None,fit="entire-view",
                  extra_rows=()):
        require(name not in self.sheet_info,"Duplicate worksheet")
        s=self.sources[source]; fields=[]
        def use(item):
            if item is None: return ""
            k,m=item if isinstance(item,tuple) else (item,None)
            fields.append((k,m));return s.ref(k,m)[0]
        row_ref,col_ref,color_ref=use(row),use(col),use(color)
        row_refs=[r for r in [row_ref,*[use(x) for x in extra_rows]] if r]
        text_ref=use(text)
        measure_refs=[use(m) for m in measures or []]
        label_refs=[]
        if card:
            label_refs=[use(x) for x in card[1]]
        filter_refs=[(use((f,"None")),value) for f,value in filters]
        sheet=el(self.worksheets,"worksheet",name=name)
        layout=el(sheet,"layout-options")
        t=el(el(layout,"title"),"formatted-text")
        txt(t,"run",title,bold="true",fontcolor=INK,fontsize=11)
        table=el(sheet,"table")
        view=el(table,"view")
        dss=el(view,"datasources")
        el(dss,"datasource",caption=s.caption,name=s.n)
        if parameter_names:
            el(dss,"datasource",name="Parameters")
            dep=el(view,"datasource-dependencies",datasource="Parameters")
            for p in parameter_names: dep.append(copy.deepcopy(self.params[p]))
        dep=el(view,"datasource-dependencies",datasource=s.n)
        self.dep_columns(s,fields,dep)
        filter_cols=[]
        for full,value in filter_refs:
            f=el(view,"filter",column=full);f.set("class","categorical")
            # For boolean member selection Tableau represents literal true without quotes.
            el(f,"groupfilter",function="member",level=full.split("].",1)[1],member=literal(value),
               **{f"{{{USER_NS}}}ui-domain":"relevant",f"{{{USER_NS}}}ui-enumeration":"inclusive",f"{{{USER_NS}}}ui-marker":"enumerate"})
            filter_cols.append(full)
        if measures:
            mn=f"[{s.n}].[:Measure Names]"
            f=el(view,"filter",column=mn);f.set("class","categorical")
            union=el(f,"groupfilter",function="union",**{f"{{{USER_NS}}}op":"manual"})
            for m in measure_refs: el(union,"groupfilter",function="member",level="[:Measure Names]",member=literal(m))
            sort_node=el(view,"manual-sort",column=mn,direction="ASC")
            dictionary=el(sort_node,"dictionary")
            for m in measure_refs: txt(dictionary,"bucket",literal(m))
            filter_cols.append(mn)
            col_ref=mn
            text_ref=f"[{s.n}].[Multiple Values]"
        if filter_cols:
            slices=el(view,"slices")
            for full in filter_cols: txt(slices,"column",full)
        el(view,"aggregation",value="true")
        style=el(table,"style")
        style_rule(style,"worksheet",display_field_labels="false")
        style_rule(style,"cell",font_family="Tableau Book",font_size=10,color=INK)
        style_rule(style,"header",font_family="Tableau Medium",font_size=10,color=MUTED)
        if color_map and color_ref:
            rule=el(style,"style-rule",element="mark")
            encoding=el(rule,"encoding",attr="color",field=color_ref.split("].",1)[1],type="palette")
            for member,hue in color_map.items(): txt(el(encoding,"map",to=hue),"bucket",literal(member))
        panes=el(table,"panes")
        pane=el(panes,"pane",selection_relaxation_option="selection-relaxation-allow")
        el(el(pane,"view"),"breakdown",value="auto")
        m=el(pane,"mark");m.set("class",mark)
        enc=el(pane,"encodings")
        if color_ref: el(enc,"color",column=color_ref)
        if text_ref: el(enc,"text",column=text_ref)
        if card:
            for ref in label_refs:
                if ref!=text_ref: el(enc,"text",column=ref)
            label=el(el(pane,"customized-label"),"formatted-text")
            for i,(ref,label_text) in enumerate(zip(label_refs,card[0])):
                if i: txt(label,"run","\n",fontalignment=1)
                if label_text: txt(label,"run",label_text+" ",fontalignment=1,fontcolor=MUTED,fontsize=10)
                txt(label,"run",f"<{ref}>",fontalignment=1,bold="true" if not i else "false",
                    fontcolor=INK if not i else MUTED,fontsize=17 if not i else 10)
        st=el(pane,"style")
        formats={"mark_labels_show":"true" if mark=="Text" or measures or card else "false","mark_labels_cull":"false"}
        if not color_ref: formats["mark_color"]="#287D9E"
        style_rule(st,"mark",**formats)
        if card: style_rule(st,"datalabel",font_size=20,color=INK)
        def shelf(refs):
            if not refs: return ""
            if len(refs)==1: return refs[0]
            return "(" + refs[0] + " / " + shelf(refs[1:]) + ")"
        txt(table,"rows",shelf(row_refs))
        txt(table,"cols",col_ref)
        el(sheet,"simple-id",uuid=uid("worksheet/"+name))
        win=el(self.windows,"window",name=name,hidden="true")
        win.set("class","worksheet")
        cards=el(win,"cards")
        edge=el(cards,"edge",name="left")
        strip=el(edge,"strip",size=160)
        for k in ("pages","filters","marks"): el(strip,"card",type=k)
        edge=el(cards,"edge",name="top")
        for k in ("columns","rows"): el(el(edge,"strip",size=2147483647),"card",type=k)
        el(el(edge,"strip",size=30),"card",type="title")
        el(el(win,"viewpoint"),"zoom",type=fit)
        el(win,"simple-id",uuid=uid("window/"+name))
        self.sheet_info[name]={"title":title,"source":source,"fit":fit,"filters":list(filters),"fields":fields}
        return name

    def zone(self,d,x,y,w,h,**attrs):
        self.zid+=1
        require(x>=0 and y>=0 and x+w<=W and y+h<=H,f"Out of bounds {d}: {x,y,w,h}")
        rect={"x":round(x/W*100000),"y":round(y/H*100000),
              "w":round(w/W*100000),"h":round(h/H*100000),"id":self.zid}
        return el(self.dash_info[d]["zones"],"zone",**rect,**attrs)

    def text_zone(self,d,x,y,w,h,text,size=13,color=INK,bg=BG,bold=False):
        z=self.zone(d,x,y,w,h,type_v2="text")
        f=el(z,"formatted-text")
        txt(f,"run",text,fontsize=size,fontcolor=color,bold=str(bold).lower())
        zone_style(z,bg,None,2)
        return z

    def sheet_zone(self,d,name,x,y,w,h):
        z=self.zone(d,x,y,w,h,name=name,show_title="true")
        zone_style(z,WHITE,BORDER,4)
        self.dash_info[d]["sheets"].append(name)
        el(el(self.dash_info[d]["viewpoints"],"viewpoint",name=name),"zoom",type=self.sheet_info[name]["fit"])
        return z

    def parameter_zone(self,d,p,x,y,w,h=49):
        z=self.zone(d,x,y,w,h,type_v2="paramctrl",mode="compact",param=self.p(p))
        zone_style(z,WHITE,BORDER,3)
        self.dash_info[d]["parameters"].add(p)

    def button(self,d,target,x,y,w,h,label=None):
        z=self.zone(d,x,y,w,h,type_v2="dashboard-object")
        b=el(z,"button",action=f'tabdoc:goto-sheet window-id="{self.dashboard_ids[target]}"',button_type="text")
        state=el(b,"button-visual-state")
        txt(state,"caption",label or target)
        el(state,"button-caption-font-style",fontcolor=WHITE,fontname="Tableau Medium",fontsize=10)
        el(state,"format",attr="background-color",value="#37687A" if d==target else SIDEBAR)
        zone_style(z,SIDEBAR,None,1)

    def dashboard(self,d,subtitle,operational=True,cross=False,segment=False):
        dash=el(self.dashboards,"dashboard",name=d)
        # Desktop requires style and size BEFORE datasource declarations.
        style=el(dash,"style");style_rule(style,"dashboard",background_color=BG)
        el(dash,"size",maxheight=H,maxwidth=W,minheight=H,minwidth=W,sizing_mode="fixed")
        params=el(dash,"datasources");el(params,"datasource",name="Parameters")
        dep=el(dash,"datasource-dependencies",datasource="Parameters")
        # Parameter dependency definitions are present for all visible controls.
        for p in self.params.values(): dep.append(copy.deepcopy(p))
        zones=el(dash,"zones")
        self.dash_info[d]={"zones":zones,"sheets":[],"parameters":set(),"dashboard":dash,"param_dep":dep}
        root=self.zone(d,0,0,W,H,type_v2="layout-basic")
        # A tiled empty root provides the canvas; subsequent sibling zones are
        # floating positions. All zones use Tableau normalized coordinates.
        empty=el(root,"zone",id=self.zid+1,x=0,y=0,w=100000,h=100000,type_v2="empty")
        self.zid+=1;zone_style(empty,BG,None,0);zone_style(root,BG,None,0)
        self.text_zone(d,0,0,208,H,"",bg=SIDEBAR)
        self.text_zone(d,12,16,184,67,"VERTEX\nSPORTS",size=22,color=WHITE,bg=SIDEBAR,bold=True)
        self.text_zone(d,12,90,184,34,"MARKETING ANALYTICS",size=10,color="#C3D5DF",bg=SIDEBAR)
        y=138
        for i,target in enumerate(VIEWS):
            if i==1:
                self.text_zone(d,14,y,182,27,"CROSS CHANNEL",size=10,color="#A9C6D2",bg=SIDEBAR,bold=True);y+=30
            if i==4:
                self.text_zone(d,14,y,182,27,"CHANNEL DETAIL",size=10,color="#A9C6D2",bg=SIDEBAR,bold=True);y+=30
            self.button(d,target,9,y,190,52)
            y+=55
        self.text_zone(d,13,949,181,77,"2024 PERFORMANCE\n2023 COMPARISON\nSynthetic data · USD",size=10,color="#D6E4EA",bg=SIDEBAR)
        self.text_zone(d,LEFT,15,CONTENT,41,d,size=23,bold=True)
        self.text_zone(d,LEFT,61,CONTENT,31,subtitle,size=11,color=MUTED)
        self.parameter_zone(d,"Start Month",LEFT,100,125)
        self.parameter_zone(d,"End Month",LEFT+129,100,125)
        if operational:
            names=(["Channel"] if cross else [])+["Data Source","Campaign","Region","Ad Set"]
            x=LEFT+262; available=CONTENT-262
            for i,p in enumerate(names):
                w=available//len(names)-4
                self.parameter_zone(d,p,x+i*(w+4),100,w)
            if segment:
                self.parameter_zone(d,"Trend Metric",LEFT,156,220)
                self.parameter_zone(d,"Segment",LEFT+228,156,220)
        else:
            self.text_zone(d,LEFT+269,104,CONTENT-269,42,
                           "Official objectives · Full-channel scope · Complete months only",size=11,color=MUTED)
        # Finalize the desktop device layout after all worksheet zones are added.
        el(dash,"devicelayouts")
        el(dash,"simple-id",uuid=uid("dashboard/"+d))
        win=el(self.windows,"window",name=d);win.set("class","dashboard")
        if d==VIEWS[0]: win.set("maximized","true")
        viewpoints=el(win,"viewpoints")
        self.dash_info[d]["viewpoints"]=viewpoints
        el(win,"active",id="-1")
        el(win,"simple-id",uuid=self.dashboard_ids[d])
        return d

    def operational_sheet(self,name,title,scope=None,cross=False,**kwargs):
        filters=[("selected_cross_channel" if cross else "selected_operational",True)]
        if scope: filters.append(("scope_"+scope,True))
        names=["Start Month","End Month","Data Source","Campaign","Region","Ad Set"]
        if cross: names+=["Channel"]
        if kwargs.pop("segment",False): names+=["Trend Metric","Segment"]
        return self.add_sheet(name,"actual",title,filters=filters,parameter_names=names,**kwargs)

    def operational_card(self,d,metric,x,y,w,h,scope=None,cross=False,tag=""):
        key=metric+"_2024";delta=metric+"_delta"
        label="Δ vs 2023 (pp)" if metric in RATE_NAMES else "Δ vs 2023"
        name=f"{d} / KPI {metric}{tag}"
        self.operational_sheet(name,metric,scope,cross,mark="Text",text=key,card=(["",label],[key,delta]))
        self.sheet_zone(d,name,x,y,w,h)

    def strategy_card(self,d,source,key,title,x,y,w,h,color=None,secondary=None):
        fields=[(key,"Min") if not self.sources[source].aggregate[key] else key]
        labels=[""]
        if secondary: fields.append((secondary,"None"));labels.append("")
        name=f"{d} / {title}"
        self.add_sheet(name,source,title,mark="Text",text=fields[0],color=color,
                       card=(labels,fields),filters=[("selected_period",True)],
                       parameter_names=["Start Month","End Month"],color_map=STATUS if color else None)
        self.sheet_zone(d,name,x,y,w,h)

    def strategy_chart(self,d,name,title,x,y,w,h,**kwargs):
        self.add_sheet(name,"channel",title,filters=[("selected_period",True)],
                       parameter_names=["Start Month","End Month"],**kwargs)
        self.sheet_zone(d,name,x,y,w,h)

    def channel_legend(self,d,x,y,w):
        for i,(channel,hue) in enumerate(PALETTE.items()):
            self.text_zone(d,x+i*(w//4),y,w//4,28,channel,size=9,color=hue,bold=True)

    def executive(self):
        d=self.dashboard("Executive Summary","Cross-channel results · 2024 versus matching 2023 months",cross=True)
        # Reference functionality retained: eight cards, trend, and three
        # simultaneous breakdowns. Own palette, typography and layout.
        lw=752;rx=LEFT+lw+12;rw=CONTENT-lw-12
        card_w=(lw-24)//4
        for i,m in enumerate(EXEC_KPIS):
            self.operational_card(d,m,LEFT+(i%4)*(card_w+8),166+(i//4)*130,card_w,122,cross=True)
        name=d+" / Monthly trend"
        self.parameter_zone(d,"Trend Metric",LEFT,434,220,49)
        self.channel_legend(d,LEFT+228,443,lw-228)
        self.operational_sheet(name,"Monthly selected metric by channel · 2024",cross=True,segment=True,mark="Line",
                               col="month_label",row="trend_2024",color="channel",color_map=PALETTE)
        self.sheet_zone(d,name,LEFT,489,lw,529)
        for i,(dim,title,height) in enumerate([("channel","Channel Performance",243),
                                               ("source_name","Data Source Performance",286),
                                               ("campaign_family","Campaign Performance",300)]):
            y=[166,417,711][i];name=d+" / "+title
            self.operational_sheet(name,title,cross=True,row=dim,
                                   measures=["Impressions_2024","Impressions_yoy","CTR_2024","CTR_yoy"],mark="Text",fit="fit-width")
            self.sheet_zone(d,name,rx,y,rw,height)

    def insights(self):
        d=self.dashboard("Marketing Insights","Strategic direction · Weighted attainment, budget and critical exceptions",operational=False)
        for i,(key,title,secondary,color) in enumerate([
            ("marketing_performance_index","Marketing Performance Index","marketing_status","marketing_status"),
            ("budget_utilization","Budget Utilization",None,None),
            ("actual_spend_cents_usd","Actual Spend",None,None),
            ("critical_channel_count","Critical Channels","critical_channels",None)]):
            self.strategy_card(d,"marketing",key,title,LEFT+i*342,165,334,155,color,secondary)
        self.strategy_chart(d,d+" / Channel Scores","Channel performance score",LEFT,336,650,354,
                            row="channel",col=("channel_score","Min"),color="channel_status",mark="Bar",color_map=STATUS)
        self.strategy_chart(d,d+" / Budget","Planned budget and actual spend",LEFT+662,336,698,354,
                            row="channel",measures=["planned_budget_cents_usd","actual_spend_cents_usd","budget_variance_cents_usd"],mark="Text",fit="fit-width")
        self.strategy_chart(d,d+" / Attention","Objective attainment · inspect priority channels",LEFT,705,CONTENT,303,
                            row="channel",extra_rows=("primary_kpi","secondary_kpi","channel_status"),
                            measures=[("primary_score","Min"),("secondary_score","Min"),("channel_score","Min")],
                            mark="Text",fit="fit-width")

    def channel_performance(self):
        d=self.dashboard("Channel Performance","Planned versus executed · Each channel evaluated on its own objectives",operational=False)
        self.strategy_chart(d,d+" / Achievement","Strategic attainment",LEFT,165,660,333,
                            row="channel",col=("channel_score","Min"),color="channel_status",mark="Bar",color_map=STATUS)
        self.strategy_chart(d,d+" / Budget","Budget by channel · USD",LEFT+672,165,688,333,
                            row="channel",measures=["planned_budget_cents_usd","actual_spend_cents_usd",
                                                   "budget_variance_cents_usd",("budget_utilization","Min")],mark="Text",fit="fit-width")
        self.strategy_chart(d,d+" / Objectives","Primary & secondary objectives · rates as fractions, costs in USD",LEFT,510,CONTENT,500,
                            row="channel",extra_rows=("primary_kpi","secondary_kpi","channel_status"),
                            measures=[("primary_target","Min"),("primary_actual","Min"),("primary_score","Min"),
                                      ("secondary_target","Min"),("secondary_actual","Min"),("secondary_score","Min"),
                                      ("channel_score","Min")],mark="Text",fit="fit-width")

    def segments(self):
        d=self.dashboard("Channel Segments & Trends","Compare time, geography, device, format and campaign type",cross=True,segment=True)
        name=d+" / Trends"
        self.operational_sheet(name,"Selected metric by month · 2024",cross=True,segment=True,
                               row="trend_2024",col="month_label",color="channel",color_map=PALETTE,mark="Line")
        self.channel_legend(d,LEFT+460,165,600)
        self.sheet_zone(d,name,LEFT,214,CONTENT,350)
        name=d+" / Selected Segment"
        self.operational_sheet(name,"Selected metric by segment · 2024",cross=True,segment=True,
                               row="segment",col="trend_2024",mark="Bar")
        self.sheet_zone(d,name,LEFT,578,660,435)
        name=d+" / Segment Comparison"
        self.operational_sheet(name,"Selected metric by segment · 2023 vs 2024",cross=True,segment=True,
                               row="segment",measures=["trend_2024","trend_2023"],mark="Text",fit="fit-width")
        self.sheet_zone(d,name,LEFT+672,578,688,435)

    def detail(self,d,scope,subtitle,kpis,trend,bar_metric,breakdown,dim="source_name",bar_dim="campaign_family"):
        self.dashboard(d,subtitle)
        count=len(kpis);card_w=(CONTENT-(count-1)*8)//count
        for i,m in enumerate(kpis): self.operational_card(d,m,LEFT+i*(card_w+8),166,card_w,145,scope)
        name=d+" / Trend"
        self.operational_sheet(name,f"Monthly {trend.lower()} · 2024",scope,
                               row=trend+"_2024",col="month_label",mark="Line")
        self.sheet_zone(d,name,LEFT,325,CONTENT,305)
        name=d+" / Breakdown"
        table_metrics=[m if m.endswith("_yoy") else m+"_2024" for m in breakdown]
        self.operational_sheet(name,f"{titlecase(dim)} performance · 2024",scope,
                               row=dim,measures=table_metrics,mark="Text",fit="fit-width")
        self.sheet_zone(d,name,LEFT,645,790,376)
        name=d+" / Drilldown"
        self.operational_sheet(name,f"{bar_metric} by {titlecase(bar_dim)} · 2024",scope,
                               row=bar_dim,col=bar_metric+"_2024",mark="Bar")
        self.sheet_zone(d,name,LEFT+802,645,558,376)

    def build(self):
        self.insights();self.executive();self.channel_performance();self.segments()
        self.detail("Paid Ads x Google Analytics","paid",
                    "Simulated eligible paid web traffic · Not an independent Google Analytics connector",
                    ["Clicks","Attributed Sessions","Engaged Sessions","Session Engagement Rate","Cost per Session"],
                    "Attributed Sessions","Engaged Sessions",["Attributed Sessions","Engaged Sessions","Session Engagement Rate","Cost per Session"])
        self.detail("Paid Search","search","Search advertising · Traffic and acquisition efficiency",
                    ["Spend","Clicks","CTR","CPC","Conversions","CPA"],"Conversions","CPA",
                    ["Impressions","Clicks","CTR","CVR","CPA"])
        self.detail("Paid Social","social","Social advertising · Engagement and acquisition",
                    ["Spend","Interactions","Social Engagement Rate","Video Completion Rate","CPE","CPA"],
                    "Interactions","Interactions",["Impressions","Interactions","Social Engagement Rate","CPE","CPA"])
        self.detail("Search Engine Optimization","seo","Organic search visibility · Simplified search-console measures",
                    ["Impressions","Clicks","CTR"],"Clicks","Impressions",
                    ["Impressions","Impressions_yoy","Clicks","Clicks_yoy","CTR","CTR_yoy"],dim="region_name",bar_dim="campaign_family")
        self.detail("Organic Social","organic","Unpaid social content · Reach proxies and interactions",
                    ["Impressions","Likes","Comments","Shares","Social Engagement Rate","Video Views"],
                    "Interactions","Interactions",["Impressions","Interactions","Social Engagement Rate","Video Views"])
        self.detail("Programmatic","programmatic","Automated media buying · Delivery, cost and viewability",
                    ["Spend","Impressions","CPM","Viewability Rate","Video Completion Rate"],
                    "Impressions","CPM",["Spend","Impressions","CPM","Viewability Rate"],bar_dim="format_name")
        # Lifetime campaign diagnostic remains an editable worksheet, not an
        # eleventh dashboard or another traffic-light view.
        self.add_sheet("Campaign lifetime diagnostic","campaign","Complete campaign windows",row="campaign_family",
                       extra_rows=("primary_kpi","secondary_kpi"),
                       measures=[("primary_target","Min"),("primary_actual","Min"),("secondary_target","Min"),
                                 ("secondary_actual","Min"),("campaign_score","Min")],
                       filters=[("selected_lifetime",True)],parameter_names=["Start Month","End Month"],mark="Text",fit="fit-width")
        for info in self.dash_info.values():
            dash=info["dashboard"]
            # Preserve the exact desktop canvas and all its zone identifiers.
            # Device layouts reuse IDs from the corresponding default zones.
            device=el(dash.find("devicelayouts"),"devicelayout",name="Desktop")
            device.append(copy.deepcopy(dash.find("size")))
            device.append(copy.deepcopy(info["zones"]))
            dep=info["param_dep"]
            dep[:]=[copy.deepcopy(self.params[p]) for p in self.params if p in info["parameters"]]
        # Order dashboard windows first, ensuring the landing page is accessible.
        windows=list(self.windows)
        self.windows[:]=[next(w for w in windows if w.get("name")==d) for d in VIEWS]+[w for w in windows if w.get("class")=="worksheet"]
        ET.indent(self.root,space="  ")
        return ET.tostring(self.root,encoding="utf-8",xml_declaration=True)


def validate_reported_schema(root):
    """Targeted regression checks for the Tableau 2026.3 XML dialect.

    These checks complement, but do not replace, the official XSD and
    native Tableau semantic/rendering checks.
    """
    require(root.get("version")==VERSION and root.get("original-version")==VERSION,
            "Workbook version must match the 2026.3 format")
    require(bool(root.get("source-build")), "Missing required source-build")
    manifest=root.find("document-format-change-manifest")
    require(manifest is not None and [c.tag for c in manifest]==["ManifestByVersion"],
            "Expected the version-based document manifest")
    for inst in root.findall(".//column-instance"):
        require(inst.get("derivation") in {"None","User","Sum","Avg","Min","Max"},
                "Unsupported column-instance derivation")
    for sheet in root.findall("./worksheets/worksheet"):
        tags=[c.tag for c in sheet]
        require(tags in (["table","simple-id"], ["layout-options","table","simple-id"],
                         ["repository-location","table","simple-id"]),
                "Invalid worksheet child order or missing identifier")
        require(bool(sheet.find("simple-id").get("uuid")), "Missing worksheet UUID")
        require(sheet.find(".//sort") is None,"Legacy sort element is not valid in 26.3")
    for dashboard in root.findall("./dashboards/dashboard"):
        tags=[c.tag for c in dashboard]
        if tags and tags[0] in ("layout-options","repository-location"):
            tags=tags[1:]
        require(tags and tags[0]=="style","Dashboard style must precede data sources")
        tags=tags[1:]
        if tags and tags[0]=="size":
            tags=tags[1:]
        require(tags and tags[0]=="datasources","Dashboard missing datasource declarations")
        tags=tags[1:]
        while tags and tags[0]=="datasource-dependencies":
            tags=tags[1:]
        require(tags==["zones","devicelayouts","simple-id"],
                "Invalid dashboard child order or missing device layouts/identifier")
        layouts=dashboard.find("devicelayouts")
        require(len(layouts)==1 and layouts[0].tag=="devicelayout"
                and layouts[0].get("name")=="Desktop","Missing valid desktop device layout")
        device=layouts[0]
        require([c.tag for c in device]==["size","zones"],"Incomplete desktop device layout")
        for tag in ("size","zones"):
            require(_same_xml(device.find(tag),dashboard.find(tag)),
                    "Desktop device layout does not match the default canvas")
        require(bool(dashboard.find("simple-id").get("uuid")),"Missing dashboard UUID")
    for window in root.findall("./windows/window"):
        require(window.find("simple-id") is not None, "Missing navigation window identifier")


def _same_xml(a,b):
    """Compare an XML subtree without indentation whitespace."""
    return (a.tag==b.tag and a.attrib==b.attrib and (a.text or "").strip()==(b.text or "").strip()
            and len(a)==len(b) and all(_same_xml(x,y) for x,y in zip(a,b)))


def validate_workbook(xml,frames):
    """Static validation: XML references, unique IDs, scope and layout bounds."""
    root=ET.fromstring(xml)
    validate_reported_schema(root)
    sheets={s.get("name"):s for s in root.findall("./worksheets/worksheet")}
    dashboards={d.get("name"):d for d in root.findall("./dashboards/dashboard")}
    require(list(dashboards)==VIEWS,"Dashboard menu mismatch")
    windows={w.get("name"):w for w in root.findall("./windows/window")}
    require(set(windows)==set(sheets)|set(dashboards),"Missing worksheet/dashboard window")
    ds={s.get("name"):s for s in root.findall("./datasources/datasource")}
    parameter=ds["Parameters"]
    params={c.get("name") for c in parameter.findall("column")}
    for source in ds.values():
        raw_names={c.get("name") for c in source.findall("column")}
        for column in source.findall("column"):
            calc=column.find("calculation")
            if calc is None: continue
            formula=calc.get("formula","")
            for raw in re.findall(r"\[[^\]]+\]",formula):
                require(raw in raw_names or raw in params or raw=="[Parameters]",f"Unknown formula field: {raw}")
        for table in source.findall("./connection/relation"):
            file=table.get("name").removesuffix(".csv")
            key=next(k for k,v in DATASETS.items() if v==file)
            require([c.get("name") for c in table.findall("./columns/column")]==list(frames[key].columns),"CSV schema mismatch")
    seen=set()
    for d in dashboards.values():
        view_names={v.get("name") for v in windows[d.get("name")].findall("./viewpoints/viewpoint")}
        zone_names={z.get("name") for z in d.findall("./zones//zone") if z.get("name")}
        require(view_names==zone_names,"Dashboard viewpoint mismatch")
        content=[z for z in d.findall("./zones/zone") if z.get("type-v2") not in ("layout-basic","empty")
                 and int(z.get("x"))>=round(LEFT/W*100000)]
        for i,a in enumerate(content):
            ax,ay,aw,ah=map(int,[a.get(k) for k in ("x","y","w","h")])
            for b in content[i+1:]:
                bx,by,bw,bh=map(int,[b.get(k) for k in ("x","y","w","h")])
                require(min(ax+aw,bx+bw)-max(ax,bx)<=2 or min(ay+ah,by+bh)-max(ay,by)<=2,
                        f"Overlapping content zones: {d.get('name')} {a.get('id')} {b.get('id')}")
        for z in d.findall("./zones//zone"):
            i=z.get("id");require(i not in seen,"Duplicate zone ID");seen.add(i)
            x,y,w,h=map(int,[z.get("x"),z.get("y"),z.get("w"),z.get("h")])
            require(min(x,y,w,h)>=0 and x+w<=100002 and y+h<=100002,"Zone outside dashboard")
            if z.get("name"): require(z.get("name") in sheets,"Unresolved dashboard worksheet")
            if z.get("type-v2")=="paramctrl":
                require(z.get("param").split("].",1)[1] in params,"Missing parameter")
            b=z.find("button")
            if b is not None:
                target=re.search(r'window-id="([^"]+)"',b.get("action")).group(1)
                require(target in {w.find("simple-id").get("uuid") for w in windows.values()},"Broken navigation")
    for name,sheet in sheets.items():
        deps=sheet.findall(".//datasource-dependencies")
        source_dep=next(d for d in deps if d.get("datasource")!="Parameters")
        source=source_dep.get("datasource")
        valid={f"[{source}]."+i.get("name") for i in source_dep.findall("column-instance")}
        valid |= {f"[{source}].[:Measure Names]",f"[{source}].[Multiple Values]"}
        for inst in source_dep.findall("column-instance"):
            require(inst.get("column") in {c.get("name") for c in source_dep.findall("column")},"Unresolved column instance")
        for f in sheet.findall(".//filter"):
            require(f.get("column") in valid,"Unresolved filter")
        for axis in ("rows","cols"):
            expr=sheet.findtext("./table/"+axis) or ""
            for ref in re.findall(r"\[[^\]]+\]\.\[[^\]]+\]",expr): require(ref in valid,"Unresolved shelf")
        for mark in sheet.findall(".//encodings/*"):
            require(mark.get("column") in valid,"Unresolved mark")
        if name.startswith(("Marketing Insights /","Channel Performance /")):
            require(any("selected strategy period" in c.get("caption","").lower() for c in source_dep.findall("column")),"Strategy scope missing")
    executive=dashboards["Executive Summary"]
    used={z.get("name") for z in executive.findall("./zones//zone") if z.get("name")}
    for table in ("Channel Performance","Data Source Performance","Campaign Performance"):
        require("Executive Summary / "+table in used,"Missing required executive breakdown")
    require(sum("/ KPI " in s for s in used)==8,"Wrong executive KPI count")
    return {"dashboards":len(dashboards),"worksheets":len(sheets),"zones":len(seen),"data_sources":len(ds)-1,
            "reported_desktop_schema_checks":"passed"}


def run(root=ROOT):
    root=Path(root)
    folder=root/"data"/"tableau"
    frames={key:pd.read_parquet(folder/(name+".parquet")) for key,name in DATASETS.items()}
    for key,name in DATASETS.items():
        with (folder/(name+".csv")).open(newline="",encoding="utf-8") as f:
            require(next(csv.reader(f))==list(frames[key].columns),"CSV does not match typed schema")
    builder=Workbook(frames)
    xml=builder.build()
    report=validate_workbook(xml,frames)
    out=root/"dashboard";out.mkdir(exist_ok=True)
    package=out/"VERTEX_Sports_Marketing_Analytics.twbx"
    tmp=package.with_suffix(".tmp")
    with zipfile.ZipFile(tmp,"w",compression=zipfile.ZIP_DEFLATED,compresslevel=6) as z:
        z.writestr("VERTEX_Sports_Marketing_Analytics.twb",xml)
        for name in DATASETS.values(): z.write(folder/(name+".csv"),"Data/"+name+".csv")
    with zipfile.ZipFile(tmp) as z:
        require(z.testzip() is None,"Corrupt workbook package")
        require(len(z.namelist())==5,"Wrong package contents")
        require(z.read("VERTEX_Sports_Marketing_Analytics.twb")==xml,"Workbook read-back mismatch")
    tmp.replace(package)
    # Retain a plain XML version for diagnosis, using repo-relative data paths.
    tree=ET.fromstring(xml)
    for conn in tree.findall(".//connection[@class='textscan']"): conn.set("directory","../data/tableau")
    twb=out/"VERTEX_Sports_Marketing_Analytics.twb"
    ET.ElementTree(tree).write(twb,encoding="utf-8",xml_declaration=True)
    report["package_bytes"]=package.stat().st_size
    report["native_render_verified"]=False
    (out/"workbook_validation.json").write_text(json.dumps(report,indent=2)+"\n")
    print(json.dumps(report,indent=2));print(package)
    return package,report


if __name__=="__main__":
    run()
