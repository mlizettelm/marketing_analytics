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
STATUS = {"On Target": "#55D6A3", "At Risk": "#F6BB55",
          "Below Target": "#FF7B82", "Not Available": "#A7B6C7"}
CHANNEL = {"Programmatic": "#68C9F2", "Paid Search": "#F6BB55",
           "Paid Social": "#C29BFF", "Organic": "#62D5B5"}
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
            "Interactions_2024_millions": "Interact. (M)",
            "Attributed Sessions_2024_millions": "Sessions (M)",
            "Engaged Sessions_2024_millions": "Engaged (M)",
            "Social Engagement Rate_2024": "Engagement %",
            "Session Engagement Rate_2024": "Engagement %",
            "Viewability Rate_2024": "Viewability %",
            "Video Views_2024_millions": "Views (M)",
            "Cost per Session_2024": "Cost/session", "Clicks_yoy": "Clicks YoY",
            "CPM_2024": "CPM", "CPC_2024": "CPC", "CPE_2024": "CPE",
            "CPA_2024": "CPA", "CVR_2024": "CVR", "CTR_2024": "CTR"}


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
        # Keep native controls readable; white control interior is intentional.
        def add(parent, rect):
            z = self.node(parent, rect, type_v2="paramctrl", mode="compact",
                          param=self.builder.p(name))
            zone_style(z, "#E5EDF5", BORDER, 3)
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
            # Native legend/control text defaults to dark: use a light inset.
            zone_style(z, "#E5EDF5", BORDER, 3)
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


class DarkWorkbook(NativeWorkbook):
    def rebuild_dashboard(self, name):
        info = self.dash_info[name]
        dash, sheets, params = info["dashboard"], info["sheets"], info["parameters"]
        dash[:] = []
        dash.set("enable-sort-zone-taborder", "true")
        style = el(dash, "style")
        style_rule(style, "dashboard", background_color=CANVAS)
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
        pieces, weights = [title, controls], [6, 7]
        if name == "Executive Summary":
            pieces.extend(l.group("horz",[1]*4,[l.sheet(s) for s in sheets[i:i+4]]) for i in (0,4))
            weights += [12,12]
            trend_controls = l.group("horz",[2,3],[l.parameter("Trend Metric"),l.text("Trend values in millions",fontsize=10,color=MUTED)])
            left = l.group("vert",[9,91],[trend_controls,l.chart(sheets[8])])
            right = l.group("vert",[25,35,40],[l.sheet(s) for s in sheets[9:]])
            pieces.append(l.balanced([43,57],[left,right],410))
            weights += [63]
        elif name == "Marketing Insights":
            pieces.append(l.group("horz",[1]*4,[l.sheet(s) for s in sheets[:4]]))
            pieces.append(l.balanced([49,51],[l.chart(sheets[4]),l.sheet(sheets[5])],470))
            pieces.append(l.sheet(sheets[6]))
            weights += [15,43,29]
        elif name == "Channel Performance":
            pieces.append(l.balanced([49,51],[l.chart(sheets[0]),l.sheet(sheets[1])],470))
            pieces.append(l.sheet(sheets[2]))
            weights += [45,42]
        elif name == "Channel Segments & Trends":
            pieces.append(l.group("horz",[1,1,2],[l.parameter("Trend Metric"),l.parameter("Segment"),l.text("Selected metric in millions",fontsize=10,color=MUTED)]))
            pieces.append(l.chart(sheets[0]))
            pieces.append(l.balanced([52,48],[l.sheet(sheets[2]),l.sheet(sheets[1])],455))
            weights += [7,42,38]
        else:
            cards = sheets[:-3]
            pieces.append(l.group("horz",[1]*len(cards),[l.sheet(s) for s in cards]))
            pieces.append(l.sheet(sheets[-3]))
            # Table receives the first, deliberately wider area. This corrects
            # the verified light workbook's tiny automatic table allocation.
            pieces.append(l.balanced([52,48],[l.sheet(sheets[-2]),l.sheet(sheets[-1])],465))
            weights += [17,27,43]
        frame = l.split(base, rect, "horz", [SIDEBAR_PERCENT,100-SIDEBAR_PERCENT],
                        [sidebar,l.group("vert",weights,pieces)])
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
                encoding.set("palette","superfishel_stone_10_0")
                encoding[:]=[]
                for label,hue in palette.items():
                    txt(el(encoding,"map",to=hue),"bucket",literal(label))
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
    for d in root.findall("./dashboards/dashboard"):
        for zones in (d.find("zones"),d.find("./devicelayouts/devicelayout/zones")):
            buttons=[z for z in zones.iter("zone") if z.find("button") is not None]
            require(len(buttons)==10 and all(int(z.get("x"))+int(z.get("w"))<=20000 for z in buttons),
                    "Navigation must fit in left 20%")
            for legend in zones.findall(".//zone[@type-v2='color']"):
                sheet=root.find(f"./worksheets/worksheet[@name='{legend.get('name')}']")
                require(legend.get("param")==sheet.find(".//encodings/color").get("column"),
                        "Legend does not match actual color field")
    for sheet in root.findall("./worksheets/worksheet"):
        color=sheet.find(".//encodings/color")
        if color is None:
            continue
        encoding=sheet.find(".//encoding[@attr='color']")
        expected=STATUS if sheet.get("name").startswith(("Marketing Insights /","Channel Performance /")) else CHANNEL
        require(encoding.get("field")==color.get("column"),"Incorrect color mapping field")
        require({m.findtext("bucket").strip('"'):m.get("to") for m in encoding.findall("map")}==expected,
                "Color mapping mismatch")
    report.update(theme="dark",sidebar_percent=SIDEBAR_PERCENT,native_legends=True)
    return report
