"""Independent VERTEX dark theme for the native Tableau Public generator."""
from __future__ import annotations

import copy
from xml.etree import ElementTree as ET

from .tableau_public_workbook import (NativeWorkbook, PublicLayout, PERIOD,
                                       OPERATIONAL, STRATEGIC, validate)
from .tableau_workbook import VIEWS, el, txt, uid, zone_style, style_rule, literal
from .validation import require

CANVAS = "#0D192B"
PANEL = "#17283D"
NAV = "#101F33"
ACTIVE = "#265979"
BORDER = "#344C66"
TEXT = "#F0F5FA"
MUTED = "#B7CADB"
TEAL = "#64C8EB"
STATUS = {"On Target": "#00C853", "At Risk": "#FFEB3B",
          "Below Target": "#FF3030", "Not Available": "#A7B6C7"}
CHANNEL = {"Programmatic": "#68C9F2", "Paid Search": "#FFA45B",
           "Paid Social": "#C29BFF", "Organic": "#A6C7FF"}
NAV_LABELS = {"Channel Segments & Trends": "Segments & Trends",
              "Paid Ads x Google Analytics": "Paid Ads × GA",
              "Search Engine Optimization": "SEO"}
SIDEBAR_PERCENT = 18

# Native Tableau has one shared caption per calculated field. Keep data and
# formulas intact; shorten headers for narrow dashboard tables.
CAPTIONS = {"source_name": "Source", "region_name": "Region",
            "campaign_family": "Campaign", "format_name": "Format",
            "channel_score": "Score", "primary_score": "Primary %",
            "secondary_score": "Secondary %", "budget_utilization": "Used %",
            "primary_target_display": "Primary plan", "primary_actual_display": "Primary actual",
            "secondary_target_display": "Secondary plan", "secondary_actual_display": "Secondary actual",
            "planned_budget_cents_millions": "Plan (USD M)",
            "actual_spend_cents_millions": "Actual (USD M)",
            "budget_variance_cents_millions": "Δ (USD M)",
            "Impressions_2024_millions": "Impr (B)",
            "Impressions_table_display": "Impr (B)",
            "Interactions_2024_millions": "Int. (M)",
            "Attributed Sessions_2024_millions": "Sess. (M)",
            "Engaged Sessions_2024_millions": "Eng. (M)",
            "Social Engagement Rate_2024": "Eng. rate",
            "Session Engagement Rate_2024": "Eng. rate",
            "Viewability Rate_2024": "View. rate",
            "Video Views_2024_millions": "Views (M)",
            "Cost per Session_2024": "Cost/sess.", "Clicks_yoy": "Clicks YoY",
            "CPM_2024": "CPM", "CPC_2024": "CPC", "CPE_2024": "CPE",
            "CPA_2024": "CPA", "CVR_2024": "CVR", "CTR_2024": "CTR"}
HEADER_CAPTIONS = {"channel_score":"Attainment", "budget_utilization":"Budget used",
                   "primary_score":"P. score", "secondary_score":"S. score",
                   "primary_target_display":"P. plan", "primary_actual_display":"P. actual",
                   "secondary_target_display":"S. plan", "secondary_actual_display":"S. actual"}


def style_format(style, element, attr, value, **kwargs):
    """Update existing formatting rather than install incompatible attributes."""
    rule = next((r for r in style.findall("style-rule")
                 if r.get("element") == element and not list(r.findall("encoding"))), None)
    if rule is None:
        rule = el(style, "style-rule", element=element)
    for f in rule.findall("format"):
        if f.get("attr") == attr and all(f.get(k) == v for k, v in kwargs.items()):
            f.set("value", str(value))
            return
    el(rule, "format", attr=attr, value=value, **kwargs)


def control_style(style):
    for element in ("parameter-ctrl","parameter-ctrl-title","legend","legend-title"):
        # The native dropdown interior is gray on Tableau Public for macOS.
        # Keep the title bright against navy, but darken dropdown value text.
        style_format(style,element,"color",CANVAS if element=="parameter-ctrl" else TEXT)
        style_format(style,element,"font-size",10)
    for element in ("parameter-ctrl","legend"):
        style_format(style,element,"background-color",PANEL)


class DarkLayout(PublicLayout):
    def split(self, parent, rect, axis, weights, contents):
        flow = super().split(parent, rect, axis, weights, contents)
        zone_style_replace(flow, CANVAS, None, 3)
        return flow

    def sheet(self, name):
        def add(parent, rect):
            z = self.node(parent, rect, name=name, show_title="true")
            zone_style(z, PANEL, BORDER, 4)
        return add

    def parameter(self, name):
        def add(parent, rect):
            z = self.node(parent, rect, type_v2="paramctrl", mode="compact",
                          param=self.builder.p(name))
            zone_style(z, PANEL, BORDER, 3)
        return add

    def text(self, label, fontsize=12, color=TEXT, bg=CANVAS, bold=False):
        return super().text(label, fontsize=fontsize, color=color, bg=bg, bold=bold)

    def button(self, current, target):
        def add(parent, rect):
            z = self.node(parent, rect, type_v2="dashboard-object")
            button = el(z, "button", action=f'tabdoc:goto-sheet window-id="{self.builder.dashboard_ids[target]}"',
                        button_type="text")
            state = el(button, "button-visual-state")
            txt(state, "caption", NAV_LABELS.get(target, target))
            el(state, "button-caption-font-style", fontcolor=TEXT,
               fontname="Tableau Medium", fontsize=10)
            el(state, "format", attr="background-color", value=ACTIVE if current == target else NAV)
            zone_style(z, NAV, None, 2)
        return add

    def legend(self, name, color):
        # Native legend is tied to the actual mark encoding, not a hand drawn
        # approximation. Its swatches always reflect Tableau's rendered colors.
        def add(parent, rect):
            z = self.node(parent, rect, name=name, type_v2="color",
                          pane_specification_id=0, param=color, show_title="false", leg_item_layout="horz")
            zone_style(z, PANEL, BORDER, 3)
        return add

    def chart(self, name):
        sheet = next(s for s in self.builder.worksheets if s.get("name") == name)
        color = sheet.find(".//encodings/color")
        if color is None:
            return self.sheet(name)
        def add(parent, rect):
            flow=self.split(parent,rect,"vert",[14,86],[self.legend(name,color.get("column")),self.sheet(name)])
            legend=flow.findall("zone")[0]
            legend.set("fixed-size","36")
            legend.set("is-fixed","true")
            return flow
        return add

    def balanced(self, weights, contents, first_pixels=None):
        """Keep adequate room for a table in the primary desktop layout."""
        def add(parent, rect):
            flow = self.split(parent, rect, "horz", weights, contents)
            if first_pixels is not None:
                first = flow.findall("zone")[0]
                first.set("fixed-size", str(first_pixels))
                first.set("is-fixed", "true")
            return flow
        return add

    def vertical(self, weights, contents, heights):
        """Explicit pixel heights prevent Tableau's auto layout clipping cards."""
        require(len(weights)==len(contents)==len(heights),"Invalid vertical layout")
        def add(parent, rect):
            flow=self.split(parent,rect,"vert",weights,contents)
            for zone,height in zip(flow.findall("zone"),heights):
                if height is None:
                    zone.attrib.pop("fixed-size",None)
                    zone.attrib.pop("is-fixed",None)
                else:
                    zone.set("fixed-size",str(height))
                    zone.set("is-fixed","true")
            return flow
        return add


def zone_style_replace(zone, bg, border, margin):
    previous = zone.find("zone-style")
    if previous is not None:
        zone.remove(previous)
    zone_style(zone, bg, border, margin)


def attach_legend_dependencies(dash, sheets, marked):
    dss = dash.find("datasources")
    grouped = {}
    for name in marked:
        sheet = next(s for s in sheets if s.get("name") == name)
        field = sheet.find(".//encodings/color").get("column")
        dsname, instance = field[1:].split("].", 1)
        dep = sheet.find(f"./table/view/datasource-dependencies[@datasource='{dsname}']")
        ref = dep.find(f"column-instance[@name='{instance}']")
        require(ref is not None, "Legend field instance not found")
        column = dep.find(f"column[@name='{ref.get('column')}']")
        require(column is not None, "Legend field column not found")
        if dsname not in grouped:
            el(dss, "datasource", name=dsname)
            grouped[dsname] = el(dash, "datasource-dependencies", datasource=dsname)
        dest = grouped[dsname]
        for item in (column, ref):
            if not any(n.tag == item.tag and n.get("name") == item.get("name") for n in dest):
                dest.append(copy.deepcopy(item))


def install_source_colors(root,sheet,color,palette):
    """Native discrete defaults live in datasource/style with local field IDs."""
    dsname,instance=color.get("column")[1:].split("].",1)
    ds=root.find(f"./datasources/datasource[@name='{dsname}']")
    dependency=sheet.find(f"./table/view/datasource-dependencies[@datasource='{dsname}']")
    local=dependency.find(f"column-instance[@name='{instance}']")
    require(local is not None,"Missing color field instance")
    if ds.find(f"column-instance[@name='{instance}']") is None:
        # Tableau 2026.3 requires datasource column instances immediately
        # after the column definitions, before extract/layout/style.
        at=max(i for i,child in enumerate(ds)
               if child.tag in ("column","column-instance"))+1
        ds.insert(at,copy.deepcopy(local))
    style=ds.find("style")
    if style is None:
        style=ET.Element("style")
        layout=ds.find("layout")
        at=list(ds).index(layout)+1 if layout is not None else len(ds)
        ds.insert(at,style)
    rule=style.find("style-rule[@element='mark']")
    if rule is None:
        rule=el(style,"style-rule",element="mark")
    encoding=rule.find(f"encoding[@attr='color'][@field='{instance}']")
    if encoding is None:
        encoding=el(rule,"encoding",attr="color",field=instance,type="palette")
    encoding[:]=[]
    for member,hue in palette.items():
        txt(el(encoding,"map",to=hue),"bucket",literal(member))


class DarkWorkbook(NativeWorkbook):
    def add_sheet(self,name,source,title,**kwargs):
        # Use aggregate display calculations rather than changing the actual
        # scores/targets or their aggregation. Tableau displays these as AGG
        # fields with the intended captions, like the operational KPIs.
        if source=="channel":
            s=self.sources[source]
            def display(item):
                if not isinstance(item,tuple) or item[1]!="Min":
                    return item
                key,_=self.compact(source,item)
                dest=key+"_header"
                if dest not in s.fields:
                    node=s.fields[key]
                    s.add(dest,HEADER_CAPTIONS.get(key,node.get("caption")),"real",False,
                          "MIN("+s.q(key)+")",True,node.get("default-format"))
                    field=s.fields[dest]
                    s.ds.remove(field)
                    s.ds.insert(list(s.ds).index(s.ds.find("extract")),field)
                return dest
            if kwargs.get("measures"):
                kwargs["measures"]=[display(m) for m in kwargs["measures"]]
            if "col" in kwargs:
                kwargs["col"]=display(kwargs["col"])
        return super().add_sheet(name,source,title,**kwargs)

    def rebuild_dashboard(self, name):
        info = self.dash_info[name]
        dash, sheets, params = info["dashboard"], info["sheets"], info["parameters"]
        dash[:] = []
        dash.set("enable-sort-zone-taborder", "true")
        style = el(dash, "style")
        style_rule(style, "dashboard", background_color=CANVAS)
        control_style(style)
        el(dash, "size", sizing_mode="automatic")
        el(el(dash, "datasources"), "datasource", name="Parameters")
        dep = el(dash, "datasource-dependencies", datasource="Parameters")
        for p in self.params:
            if p in params:
                dep.append(copy.deepcopy(self.params[p]))
        legend_index={"Marketing Insights":4,"Channel Performance":0,
                      "Executive Summary":8,"Channel Segments & Trends":0}
        marked=[sheets[legend_index[name]]] if name in legend_index else []
        attach_legend_dependencies(dash,self.worksheets,marked)
        zones = el(dash, "zones")
        l = DarkLayout(self)
        rect = (0, 0, 100000, 100000)
        base = l.node(zones, rect, type_v2="layout-basic")

        def sidebar(parent, rect):
            # Compact original VERTEX sidebar; the ten functional view names
            # remain unchanged in the workbook tabs.
            items = [l.text("VERTEX\nSPORTS", fontsize=16, bold=True, bg=NAV),
                     l.text("STRATEGIC OVERVIEW", fontsize=9, color=MUTED, bg=NAV)]
            items += [l.button(name,t) for t in VIEWS[:4]]
            items += [l.text("CHANNEL ANALYSIS", fontsize=9, color=MUTED, bg=NAV)]
            items += [l.button(name,t) for t in VIEWS[4:]]
            def spacer(parent, rect):
                z=l.node(parent,rect,type_v2="empty")
                zone_style(z,NAV,None,0)
            items.append(spacer)
            flow = l.split(parent, rect, "vert", [10,4]+[6]*4+[4]+[6]*6+[22], items)
            zone_style_replace(flow,NAV,None,3)
            return flow

        subtitle = {"Executive Summary": "2024 vs matching 2023 months",
                    "Paid Ads x Google Analytics": "Simulated paid web traffic",
                    "Search Engine Optimization": "Simplified organic search measurement",
                    "Marketing Insights": "Strategic objectives · selected months",
                    "Channel Performance": "Actuals vs official channel objectives"}.get(name, "2024 performance")
        title = l.text(name + "  ·  " + subtitle, fontsize=15, bold=True)
        filter_names = [p for p in (*PERIOD,"Channel",*OPERATIONAL) if p in params]
        controls = l.group("horz", [1]*len(filter_names), [l.parameter(p) for p in filter_names])
        pieces, weights, heights = [title, controls], [6, 7], [44,52]
        if name == "Executive Summary":
            pieces.extend(l.group("horz",[1]*4,[l.sheet(s) for s in sheets[i:i+4]]) for i in (0,4))
            weights += [12,12]
            heights += [106,106]
            trend_controls = l.group("horz",[2,3],[l.parameter("Trend Metric"),l.text("Trend values in millions",fontsize=10,color=MUTED)])
            left = l.vertical([9,91],[trend_controls,l.chart(sheets[8])],[48,None])
            right = l.vertical([29,33,38],[l.sheet(s) for s in sheets[9:]],[155,None,None])
            pieces.append(l.balanced([49,51],[left,right],520))
            weights += [63]
            heights += [None]
        elif name == "Marketing Insights":
            pieces.append(l.group("horz",[1]*4,[l.sheet(s) for s in sheets[:4]]))
            pieces.append(l.balanced([53,47],[l.chart(sheets[4]),l.sheet(sheets[5])],530))
            pieces.append(l.sheet(sheets[6]))
            weights += [15,43,29]
            heights += [112,None,165]
        elif name == "Channel Performance":
            pieces.append(l.balanced([53,47],[l.chart(sheets[0]),l.sheet(sheets[1])],530))
            pieces.append(l.sheet(sheets[2]))
            weights += [45,42]
            heights += [None,178]
        elif name == "Channel Segments & Trends":
            pieces.append(l.group("horz",[1,1,2],[l.parameter("Trend Metric"),l.parameter("Segment"),l.text("Selected metric in millions",fontsize=10,color=MUTED)]))
            pieces.append(l.chart(sheets[0]))
            pieces.append(l.balanced([52,48],[l.sheet(sheets[2]),l.sheet(sheets[1])],455))
            weights += [7,42,38]
            heights += [48,None,210]
        else:
            cards = sheets[:-3]
            pieces.append(l.group("horz",[1]*len(cards),[l.sheet(s) for s in cards]))
            if name=="Programmatic":
                pieces.append(l.sheet(sheets[-3]))
                pieces.append(l.balanced([48,52],[l.sheet(sheets[-2]),l.sheet(sheets[-1])],485))
                weights += [17,43,27]
                heights += [112,None,200]
            else:
                # Put the short source/region table above the trend, next to
                # a full-height campaign chart. No large empty table column.
                table_height=215 if name=="Paid Ads x Google Analytics" else 145 if name=="Search Engine Optimization" else 132
                left=l.vertical([35,65],[l.sheet(sheets[-2]),l.sheet(sheets[-3])],[table_height,None])
                pieces.append(l.balanced([48,52],[left,l.sheet(sheets[-1])],510))
                weights += [17,70]
                heights += [112,None]
        frame = l.split(base, rect, "horz", [SIDEBAR_PERCENT,100-SIDEBAR_PERCENT],
                        [sidebar,l.vertical(weights,pieces,heights)])
        # Logical pixels on a normal desktop; 180px is <=20% at widths >=900px.
        # Normalized coordinates are 18%; the body absorbs remaining space.
        side = frame.findall("zone")[0]
        side.set("fixed-size","180")
        side.set("is-fixed","true")
        zone_style_replace(base,CANVAS,None,2)
        device = el(el(dash,"devicelayouts"),"devicelayout",name="Desktop")
        device.append(copy.deepcopy(dash.find("size")))
        device.append(copy.deepcopy(zones))
        el(dash,"simple-id",uuid=uid("dashboard/"+name))
        win = next(w for w in self.windows if w.get("name")==name)
        views = win.find("viewpoints")
        views.clear()
        for sheet in sheets:
            el(el(views,"viewpoint",name=sheet),"zoom",type=self.sheet_info[sheet]["fit"])
        win.find("active").set("id","2")

    def build_native(self):
        super().build_native()
        self.restyle()
        ET.indent(self.root,space="  ")
        return ET.tostring(self.root,encoding="utf-8",xml_declaration=True)

    def restyle(self):
        style=self.root.find("style")
        if style is None:
            style=ET.Element("style")
            self.root.insert(list(self.root).index(self.root.find("datasources")),style)
        control_style(style)
        # Change display captions and impressions scale only, never original KPIs.
        changes={}
        for source in self.sources.values():
            for key, col in source.fields.items():
                if key in CAPTIONS or key in ("primary_label","secondary_label"):
                    changes[(source.n,col.get("name"))] = (CAPTIONS.get(key,col.get("caption")), key)
        for ds in self.root.findall("./datasources/datasource")+self.root.findall(".//datasource-dependencies"):
            source_id=ds.get("name") if ds.tag=="datasource" else ds.get("datasource")
            for col in ds.findall("column"):
                change=changes.get((source_id,col.get("name")))
                if change is None:
                    continue
                caption,key=change
                col.set("caption",caption)
                if key in ("Impressions_2024_millions","Impressions_table_display"):
                    calc=col.find("calculation")
                    calc.set("formula",calc.get("formula").replace(" / 1000000"," / 1000000000"))
                    col.set("default-format","n#,##0.00")
                if key in ("primary_label","secondary_label"):
                    kind=key.split("_")[0]
                    calc=col.find("calculation")
                    calc.set("formula",f'IF [{kind}_kpi] = "Impressions" THEN "Impressions (B)" ELSE '+calc.get("formula")+" END")
                if key in ("primary_target_display","primary_actual_display","secondary_target_display","secondary_actual_display"):
                    kind,part,_=key.split("_")
                    calc=col.find("calculation")
                    calc.set("formula",f'IF [{kind}_kpi] = "Impressions" THEN [{kind}_{part}] / 1000000000 ELSE '+calc.get("formula")+" END")
        for sheet in self.worksheets:
            name=sheet.get("name")
            for r in sheet.findall("./layout-options/title/formatted-text/run"):
                r.set("fontcolor",TEXT)
                r.text=(r.text or "").replace("Impressions (M)","Impressions (B)") \
                    .replace("Source Name performance","Source performance") \
                    .replace("Region Name performance","Region performance") \
                    .replace("Campaign Family","Campaign").replace("Format Name","Format")
                if name.endswith("/ Trend") and name.startswith("Programmatic"):
                    r.text += " (B)"
            table = sheet.find("table")
            style = table.find("style")
            control_style(style)
            for element in ("table","pane","header","worksheet"):
                style_format(style,element,"background-color",PANEL)
            for element in ("worksheet","cell","header","axis","label"):
                style_format(style,element,"color",TEXT if element in ("cell","label") else MUTED)
            for element in ("gridline","zeroline","axis"):
                style_format(style,element,"stroke-color",BORDER)
            for element in ("pane","header","table"):
                style_format(style,element,"band-color","#1D3149",scope="rows")
            color = sheet.find(".//encodings/color")
            if color is not None:
                palette = STATUS if name.startswith(("Marketing Insights /","Channel Performance /")) else CHANNEL
                encoding = style.find(".//encoding[@attr='color']")
                require(encoding is not None, "Missing color mapping")
                # Native worksheet styles use the fully qualified field and a
                # named built-in palette together with explicit member colors.
                encoding.set("field",color.get("column"))
                # Do not specify a built-in palette that could replace the
                # explicit colors. The same mapping is installed as a native
                # datasource default below.
                encoding.attrib.pop("palette",None)
                encoding[:]=[]
                for label,hue in palette.items():
                    txt(el(encoding,"map",to=hue),"bucket",literal(label))
                install_source_colors(self.root,sheet,color,palette)
            for pane in table.findall("./panes/pane"):
                ps=pane.find("style")
                mark=pane.find("mark").get("class")
                if color is None:
                    style_format(ps,"mark","mark-color",TEXT if mark=="Text" else TEAL)
                style_format(ps,"datalabel","color",TEXT)
                style_format(ps,"label","color",TEXT)
                for run in pane.findall("./customized-label/formatted-text/run"):
                    run.set("fontcolor",TEXT if run.get("bold")=="true" else MUTED)


def build_dark(frames,sources,flags):
    return DarkWorkbook(frames,sources,flags).build_native()


def validate_dark(xml,frames):
    report=validate(xml,frames)
    root=ET.fromstring(xml)
    require(not root.findall(".//format[@attr='font-color']"),
            "Unsupported Tableau format attribute: font-color")
    for ds in root.findall("./datasources/datasource"):
        tags=[child.tag for child in ds]
        instances=[i for i,tag in enumerate(tags) if tag=="column-instance"]
        if instances:
            require(max(i for i,tag in enumerate(tags) if tag=="column")<min(instances),
                    "Datasource column instances must follow columns")
            for tag in ("extract","layout","style"):
                if tag in tags:
                    require(max(instances)<tags.index(tag),
                            "Datasource column instances must precede "+tag)
    for d in root.findall("./dashboards/dashboard"):
        for zones in (d.find("zones"),d.find("./devicelayouts/devicelayout/zones")):
            buttons=[z for z in zones.iter("zone") if z.find("button") is not None]
            require(len(buttons)==10 and all(int(z.get("x"))+int(z.get("w"))<=20000 for z in buttons),
                    "Navigation must fit in left 20%")
            for legend in zones.findall(".//zone[@type-v2='color']"):
                sheet=root.find(f"./worksheets/worksheet[@name='{legend.get('name')}']")
                require(legend.get("param")==sheet.find(".//encodings/color").get("column"),
                        "Legend does not match actual color field")
            for control in zones.findall(".//zone[@type-v2='paramctrl']")+zones.findall(".//zone[@type-v2='color']"):
                require(control.find("./zone-style/format[@attr='background-color']").get("value")==PANEL,
                        "Filter or legend panel is not dark")
            for flow in zones.findall(".//zone[@type-v2='layout-flow']"):
                children=flow.findall("zone")
                if any(" / KPI " in z.get("name","") for z in children):
                    require(int(flow.get("fixed-size","0"))>=106,"KPI card row lacks reserved height")
    for sheet in root.findall("./worksheets/worksheet"):
        color=sheet.find(".//encodings/color")
        if color is None:
            continue
        encoding=sheet.find(".//encoding[@attr='color']")
        expected=STATUS if sheet.get("name").startswith(("Marketing Insights /","Channel Performance /")) else CHANNEL
        require(encoding.get("field")==color.get("column"),"Incorrect color mapping field")
        require({m.findtext("bucket").strip('"'):m.get("to") for m in encoding.findall("map")}==expected,
                "Color mapping mismatch")
        dsname,instance=color.get("column")[1:].split("].",1)
        ds=root.find(f"./datasources/datasource[@name='{dsname}']")
        default=ds.find(f"./style/style-rule/encoding[@field='{instance}']")
        require(default is not None and {m.findtext("bucket").strip('"'):m.get("to") for m in default.findall("map")}==expected,
                "Native datasource default color mapping mismatch")
    report.update(theme="dark",sidebar_percent=SIDEBAR_PERCENT,native_legends=True)
    return report
