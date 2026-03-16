"""PDF report generator for the TGFC Dashboard."""

import io
from datetime import date, datetime
from pathlib import Path

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from fpdf import FPDF

from utils import format_currency, format_pct, format_number

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
LOGO_PATH = Path(__file__).parent / "tgfc_logo.png"
MIN_ORDERS = 4

# Color palette (R, G, B)
C_DARK = (26, 54, 93)
C_PRIMARY = (44, 82, 130)
C_GREEN = (72, 187, 120)
C_RED = (229, 62, 62)
C_ORANGE = (237, 137, 54)
C_LIGHT = (247, 250, 252)
C_BORDER = (226, 232, 240)
C_WHITE = (255, 255, 255)
C_TEXT = (51, 51, 51)
C_SUB = (136, 136, 136)


# ---------------------------------------------------------------------------
# FPDF subclass
# ---------------------------------------------------------------------------
class TGFCReport(FPDF):
    def __init__(self, date_range_str: str, filter_summary: str):
        super().__init__(orientation="P", unit="mm", format="Letter")
        self.date_range_str = date_range_str
        self.filter_summary = filter_summary
        self.set_auto_page_break(auto=True, margin=20)

    def header(self):
        if self.page_no() == 1:
            return
        self.set_font("Helvetica", "B", 8)
        self.set_text_color(*C_SUB)
        self.cell(0, 5, "Third Generation Food Company", align="L")
        self.cell(0, 5, self.date_range_str, align="R", new_x="LMARGIN", new_y="NEXT")
        self.set_draw_color(*C_BORDER)
        self.line(self.l_margin, self.get_y(), self.w - self.r_margin, self.get_y())
        self.ln(3)

    def footer(self):
        self.set_y(-15)
        self.set_font("Helvetica", "I", 7)
        self.set_text_color(*C_SUB)
        self.cell(0, 10, f"Page {self.page_no()}/{{nb}}", align="C")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _check_space(pdf, needed_mm=60):
    if pdf.h - pdf.get_y() - 20 < needed_mm:
        pdf.add_page()


def _section_header(pdf, title):
    _check_space(pdf, 40)
    pdf.set_font("Helvetica", "B", 11)
    pdf.set_fill_color(*C_PRIMARY)
    pdf.set_text_color(*C_WHITE)
    pdf.cell(0, 8, f"  {title}", fill=True, new_x="LMARGIN", new_y="NEXT")
    pdf.ln(3)


def _sub_header(pdf, title):
    _check_space(pdf, 20)
    pdf.set_font("Helvetica", "B", 9)
    pdf.set_text_color(*C_DARK)
    pdf.cell(0, 6, title, new_x="LMARGIN", new_y="NEXT")
    pdf.ln(1)


def _draw_kpi_grid(pdf, kpis, cols=5):
    margin = pdf.l_margin
    usable = pdf.w - pdf.l_margin - pdf.r_margin
    box_w = usable / cols
    box_h = 18
    gap = 2
    start_y = pdf.get_y()

    for i, (label, value, sub) in enumerate(kpis):
        col = i % cols
        row = i // cols
        x = margin + col * box_w + gap / 2
        y = start_y + row * (box_h + gap)

        pdf.set_fill_color(*C_LIGHT)
        pdf.rect(x, y, box_w - gap, box_h, "F")
        pdf.set_fill_color(*C_PRIMARY)
        pdf.rect(x, y, 1.5, box_h, "F")

        pdf.set_xy(x + 4, y + 1)
        pdf.set_font("Helvetica", "", 6)
        pdf.set_text_color(*C_SUB)
        pdf.cell(box_w - 8, 4, label)

        pdf.set_xy(x + 4, y + 5)
        pdf.set_font("Helvetica", "B", 11)
        pdf.set_text_color(*C_DARK)
        pdf.cell(box_w - 8, 6, str(value))

        if sub:
            pdf.set_xy(x + 4, y + 12)
            pdf.set_font("Helvetica", "", 5)
            pdf.set_text_color(*C_SUB)
            pdf.cell(box_w - 8, 4, sub)

    total_rows = (len(kpis) + cols - 1) // cols
    pdf.set_y(start_y + total_rows * (box_h + gap) + 5)


def _draw_table(pdf, headers, rows, col_widths, alignments=None):
    row_h = 6
    _check_space(pdf, row_h * (min(len(rows), 5) + 2))

    pdf.set_font("Helvetica", "B", 7)
    pdf.set_fill_color(*C_PRIMARY)
    pdf.set_text_color(*C_WHITE)
    for i, h in enumerate(headers):
        a = alignments[i] if alignments else "L"
        pdf.cell(col_widths[i], row_h, h, border=0, fill=True, align=a)
    pdf.ln()

    pdf.set_font("Helvetica", "", 7)
    for idx, row in enumerate(rows):
        if pdf.h - pdf.get_y() - 20 < row_h:
            pdf.add_page()
            pdf.set_font("Helvetica", "B", 7)
            pdf.set_fill_color(*C_PRIMARY)
            pdf.set_text_color(*C_WHITE)
            for i, h in enumerate(headers):
                a = alignments[i] if alignments else "L"
                pdf.cell(col_widths[i], row_h, h, border=0, fill=True, align=a)
            pdf.ln()
            pdf.set_font("Helvetica", "", 7)

        pdf.set_fill_color(*(C_WHITE if idx % 2 == 0 else C_LIGHT))
        pdf.set_text_color(*C_TEXT)
        for i, val in enumerate(row):
            a = alignments[i] if alignments else "L"
            pdf.cell(col_widths[i], row_h, str(val), border=0, fill=True, align=a)
        pdf.ln()

    pdf.set_draw_color(*C_BORDER)
    pdf.line(pdf.l_margin, pdf.get_y(), pdf.l_margin + sum(col_widths), pdf.get_y())
    pdf.ln(4)


def _embed_chart(pdf, fig, width_mm=180):
    try:
        img_bytes = fig.to_image(format="png", scale=2)
        _check_space(pdf, 80)
        pdf.image(io.BytesIO(img_bytes), x=pdf.l_margin, w=width_mm)
        pdf.ln(5)
    except Exception:
        pdf.set_font("Helvetica", "I", 8)
        pdf.set_text_color(*C_SUB)
        pdf.cell(0, 6, "[Chart image unavailable]", new_x="LMARGIN", new_y="NEXT")
        pdf.ln(3)


def _embed_two_charts(pdf, fig_left, fig_right, width_mm=88):
    """Embed two charts side by side."""
    try:
        img_l = fig_left.to_image(format="png", scale=2)
        img_r = fig_right.to_image(format="png", scale=2)
        _check_space(pdf, 80)
        y = pdf.get_y()
        pdf.image(io.BytesIO(img_l), x=pdf.l_margin, y=y, w=width_mm)
        pdf.image(io.BytesIO(img_r), x=pdf.l_margin + width_mm + 4, y=y, w=width_mm)
        pdf.set_y(y + 65)
        pdf.ln(5)
    except Exception:
        if fig_left:
            _embed_chart(pdf, fig_left, width_mm * 2)
        if fig_right:
            _embed_chart(pdf, fig_right, width_mm * 2)


# ---------------------------------------------------------------------------
# Section builders
# ---------------------------------------------------------------------------
def _title_page(pdf, date_range_str, filter_summary):
    pdf.add_page()

    pdf.set_fill_color(*C_DARK)
    pdf.rect(0, 0, pdf.w, 75, "F")

    if LOGO_PATH.exists():
        pdf.image(str(LOGO_PATH), x=15, y=12, w=22)

    pdf.set_xy(42, 15)
    pdf.set_font("Helvetica", "B", 22)
    pdf.set_text_color(*C_WHITE)
    pdf.cell(0, 10, "Third Generation Food Company")

    pdf.set_xy(42, 28)
    pdf.set_font("Helvetica", "", 14)
    pdf.cell(0, 8, "Dashboard Report")

    pdf.set_xy(42, 42)
    pdf.set_font("Helvetica", "", 10)
    pdf.cell(0, 6, f"Period: {date_range_str}")

    pdf.set_xy(42, 52)
    pdf.set_font("Helvetica", "", 9)
    pdf.set_text_color(200, 210, 230)
    pdf.cell(0, 6, f"Filters: {filter_summary}")

    pdf.set_xy(42, 62)
    pdf.set_font("Helvetica", "I", 8)
    pdf.cell(0, 6, f"Generated: {datetime.now().strftime('%B %d, %Y at %I:%M %p')}")

    pdf.set_y(85)


# ---- EXECUTIVE OVERVIEW ----

def _exec_kpis(pdf, df):
    _section_header(pdf, "Executive Summary")

    total_rev = df["Total Revenue_num"].sum()
    total_cogs = df["Total COGS_num"].sum()
    total_profit = df["Profit_num"].sum()
    total_lbs = df["Pounds_num"].sum()
    total_frt = df["Freight_num"].sum()
    mgn = total_profit / total_rev if total_rev > 0 else 0
    loads = df["po_num"].nunique()

    rev_lb = total_rev / total_lbs if total_lbs > 0 else 0
    pft_lb = total_profit / total_lbs if total_lbs > 0 else 0
    frt_lb = total_frt / total_lbs if total_lbs > 0 else 0
    avg_ord = total_rev / loads if loads > 0 else 0

    cust_rev = df.groupby("customer_clean")["Total Revenue_num"].sum().sort_values(ascending=False)
    top3_c = cust_rev.head(3).sum() / total_rev if total_rev > 0 else 0
    vend_cogs = df.groupby("vendor_clean")["Total COGS_num"].sum().sort_values(ascending=False)
    top3_v = vend_cogs.head(3).sum() / total_cogs if total_cogs > 0 else 0

    kpis = [
        ("Total Revenue", format_currency(total_rev), ""),
        ("Total Profit", format_currency(total_profit), ""),
        ("Margin", format_pct(mgn), ""),
        ("Pounds Shipped", format_number(total_lbs), ""),
        ("Unique POs", format_number(loads), ""),
        ("Rev / Pound", f"${rev_lb:.4f}", ""),
        ("Profit / Pound", f"${pft_lb:.4f}", ""),
        ("Freight / Pound", f"${frt_lb:.4f}", ""),
        ("Avg Order Size", format_currency(avg_ord), ""),
        ("Total Freight", format_currency(total_frt), ""),
        ("Top 3 Customer %", format_pct(top3_c), "of revenue"),
        ("Top 3 Vendor %", format_pct(top3_v), "of COGS"),
        ("Active Customers", format_number(df["customer_clean"].nunique()), ""),
        ("Active Vendors", format_number(df["vendor_clean"].nunique()), ""),
        ("Active Carriers", format_number(df["carrier"].nunique()), ""),
    ]
    _draw_kpi_grid(pdf, kpis, cols=5)


def _monthly_charts(pdf, df):
    monthly = df.dropna(subset=["month"]).groupby(["month", "month_label"]).agg(
        revenue=("Total Revenue_num", "sum"),
        profit=("Profit_num", "sum"),
        pounds=("Pounds_num", "sum"),
        freight=("Freight_num", "sum"),
        loads=("po_num", "nunique"),
    ).reset_index().sort_values("month")

    if len(monthly) == 0:
        return

    _section_header(pdf, "Monthly Trends")

    # Revenue & Profit bar chart
    fig1 = go.Figure()
    fig1.add_trace(go.Bar(x=monthly["month_label"], y=monthly["revenue"],
                          name="Revenue", marker_color="#2c5282"))
    fig1.add_trace(go.Bar(x=monthly["month_label"], y=monthly["profit"],
                          name="Profit", marker_color="#48bb78"))
    fig1.update_layout(title="Revenue & Profit by Month", barmode="group",
                       height=300, width=750, yaxis_tickformat="$,.0f",
                       margin=dict(t=40, b=50, l=60, r=20), plot_bgcolor="white")
    _embed_chart(pdf, fig1)

    # Margin trend + Rev/Freight per pound (side by side)
    monthly["margin"] = monthly["profit"] / monthly["revenue"].where(monthly["revenue"] > 0, 1)
    monthly["rev_per_lb"] = monthly["revenue"] / monthly["pounds"].where(monthly["pounds"] > 0, 1)
    monthly["freight_per_lb"] = monthly["freight"] / monthly["pounds"].where(monthly["pounds"] > 0, 1)
    monthly["avg_order"] = monthly["revenue"] / monthly["loads"].where(monthly["loads"] > 0, 1)

    fig_margin = px.line(monthly, x="month_label", y="margin", title="Margin Trend", markers=True)
    fig_margin.update_layout(yaxis_tickformat=".1%", height=250, width=370,
                             margin=dict(t=40, b=40, l=50, r=10), plot_bgcolor="white")
    fig_margin.update_traces(line_color="#2c5282")

    fig_rpl = go.Figure()
    fig_rpl.add_trace(go.Scatter(x=monthly["month_label"], y=monthly["rev_per_lb"],
                                 name="Rev/Lb", mode="lines+markers", line=dict(color="#2c5282")))
    fig_rpl.add_trace(go.Scatter(x=monthly["month_label"], y=monthly["freight_per_lb"],
                                 name="Freight/Lb", mode="lines+markers", line=dict(color="#e53e3e")))
    fig_rpl.update_layout(title="Revenue & Freight per Pound", yaxis_tickformat="$.4f",
                          height=250, width=370,
                          margin=dict(t=40, b=40, l=50, r=10), plot_bgcolor="white")

    _embed_two_charts(pdf, fig_margin, fig_rpl)

    # Average Order Size trend
    fig_avg = px.line(monthly, x="month_label", y="avg_order",
                      title="Average Order Size Trend", markers=True)
    fig_avg.update_layout(yaxis_tickformat="$,.0f", height=250, width=750,
                          margin=dict(t=40, b=50, l=60, r=20), plot_bgcolor="white")
    fig_avg.update_traces(line_color="#48bb78")
    _embed_chart(pdf, fig_avg)


def _top5_charts(pdf, df):
    """Top 5 Customers and Vendors side by side."""
    cust_top = df.groupby("customer_clean").agg(
        revenue=("Total Revenue_num", "sum"),
    ).nlargest(5, "revenue").reset_index()
    vend_top = df.groupby("vendor_clean").agg(
        revenue=("Total Revenue_num", "sum"),
    ).nlargest(5, "revenue").reset_index()

    if len(cust_top) == 0 and len(vend_top) == 0:
        return

    fig_c = px.bar(cust_top, y="customer_clean", x="revenue", orientation="h",
                   title="Top 5 Customers by Revenue", color_discrete_sequence=["#2c5282"])
    fig_c.update_layout(yaxis=dict(autorange="reversed"), xaxis_tickformat="$,.0f",
                        height=250, width=370, margin=dict(t=40, b=20, l=80, r=10),
                        yaxis_title="", plot_bgcolor="white")

    fig_v = px.bar(vend_top, y="vendor_clean", x="revenue", orientation="h",
                   title="Top 5 Vendors by Revenue", color_discrete_sequence=["#48bb78"])
    fig_v.update_layout(yaxis=dict(autorange="reversed"), xaxis_tickformat="$,.0f",
                        height=250, width=370, margin=dict(t=40, b=20, l=80, r=10),
                        yaxis_title="", plot_bgcolor="white")

    _embed_two_charts(pdf, fig_c, fig_v)


def _product_category_chart(pdf, df):
    """Product category mix over time (stacked area)."""
    cat_monthly = df.dropna(subset=["month"]).groupby(
        ["month", "month_label", "product_category"]
    ).agg(revenue=("Total Revenue_num", "sum")).reset_index().sort_values("month")
    if len(cat_monthly) == 0:
        return

    fig = px.area(cat_monthly, x="month_label", y="revenue", color="product_category",
                  title="Product Category Mix Over Time")
    fig.update_layout(yaxis_tickformat="$,.0f", height=300, width=750,
                      margin=dict(t=40, b=50, l=60, r=20), legend_title="Category",
                      plot_bgcolor="white")
    _embed_chart(pdf, fig)


def _freight_efficiency_chart(pdf, df):
    """Freight cost per pound by carrier."""
    agg = df.groupby("carrier").agg(
        freight=("Freight_num", "sum"),
        pounds=("Pounds_num", "sum"),
        loads=("po_num", "nunique"),
    ).reset_index()
    agg["freight_per_lb"] = agg["freight"] / agg["pounds"].where(agg["pounds"] > 0, 1)
    agg = agg[(agg["pounds"] > 0) & (agg["loads"] >= MIN_ORDERS) & (agg["carrier"] != "")].sort_values("freight_per_lb")

    if len(agg) == 0:
        return

    fig = px.bar(agg, y="carrier", x="freight_per_lb", orientation="h",
                 title="Freight Cost per Pound by Carrier",
                 color_discrete_sequence=["#e53e3e"],
                 hover_data={"pounds": ":,.0f", "loads": True})
    fig.update_layout(xaxis_tickformat="$.4f", height=max(250, 30 * len(agg)),
                      width=750, margin=dict(t=40, b=20, l=80, r=20),
                      yaxis_title="", xaxis_title="Freight / Lb", plot_bgcolor="white")
    _embed_chart(pdf, fig)


def _customer_activity(pdf, df):
    """Customers inactive 60+ days."""
    dated = df.dropna(subset=["date_parsed"])
    if len(dated) == 0:
        return

    latest = dated["date_parsed"].max()
    cust_last = dated.groupby("customer_clean").agg(
        last_order=("date_parsed", "max"),
        loads=("po_num", "nunique"),
    ).reset_index()
    cust_last = cust_last[cust_last["loads"] >= MIN_ORDERS]
    cust_last["days_since"] = (latest - cust_last["last_order"]).dt.days
    inactive = cust_last[cust_last["days_since"] > 60].sort_values("days_since", ascending=False)

    if len(inactive) == 0:
        return

    _sub_header(pdf, "Customer Activity Tracker (60+ Days Inactive)")
    headers = ["Customer", "Last Order", "Days Since", "Total Orders"]
    widths = [60, 30, 25, 25]
    aligns = ["L", "R", "R", "R"]

    rows = []
    for _, r in inactive.iterrows():
        rows.append([
            str(r["customer_clean"])[:30],
            r["last_order"].strftime("%m/%d/%Y"),
            str(int(r["days_since"])),
            format_number(r["loads"]),
        ])
    _draw_table(pdf, headers, rows, widths, aligns)


def _concentration_tables(pdf, df):
    """Customer revenue and vendor COGS concentration."""
    _sub_header(pdf, "Customer Revenue Concentration")

    cust_conc = df.groupby("customer_clean").agg(
        revenue=("Total Revenue_num", "sum"),
        loads=("po_num", "nunique"),
    ).reset_index()
    cust_conc = cust_conc[cust_conc["loads"] >= MIN_ORDERS].sort_values("revenue", ascending=False)
    total_rev = cust_conc["revenue"].sum()
    if total_rev > 0 and len(cust_conc) > 0:
        cust_conc["cum_pct"] = cust_conc["revenue"].cumsum() / total_rev
        headers = ["Customer", "Revenue", "Cumulative %"]
        widths = [60, 30, 30]
        aligns = ["L", "R", "R"]
        rows = []
        for _, r in cust_conc.head(10).iterrows():
            rows.append([
                str(r["customer_clean"])[:30],
                format_currency(r["revenue"]),
                format_pct(r["cum_pct"]),
            ])
        _draw_table(pdf, headers, rows, widths, aligns)

    _sub_header(pdf, "Vendor COGS Concentration")

    vend_conc = df.groupby("vendor_clean").agg(
        cogs=("Total COGS_num", "sum"),
        loads=("po_num", "nunique"),
    ).reset_index()
    vend_conc = vend_conc[(vend_conc["loads"] >= MIN_ORDERS) & (vend_conc["vendor_clean"] != "")].sort_values("cogs", ascending=False)
    total_cogs = vend_conc["cogs"].sum()
    if total_cogs > 0 and len(vend_conc) > 0:
        vend_conc["cum_pct"] = vend_conc["cogs"].cumsum() / total_cogs
        headers = ["Vendor", "COGS", "Cumulative %"]
        widths = [60, 30, 30]
        aligns = ["L", "R", "R"]
        rows = []
        for _, r in vend_conc.head(10).iterrows():
            rows.append([
                str(r["vendor_clean"])[:30],
                format_currency(r["cogs"]),
                format_pct(r["cum_pct"]),
            ])
        _draw_table(pdf, headers, rows, widths, aligns)


def _seasonal_table(pdf, df):
    """Seasonal revenue heatmap as a table."""
    seasonal = df.dropna(subset=["date_parsed"]).copy()
    if len(seasonal) == 0:
        return
    seasonal["_year"] = seasonal["date_parsed"].dt.year
    seasonal["_month_num"] = seasonal["date_parsed"].dt.month
    pivot = seasonal.groupby(["_year", "_month_num"])["Total Revenue_num"].sum().reset_index()
    pivot = pivot.pivot(index="_year", columns="_month_num", values="Total Revenue_num").fillna(0)

    month_names = {1: "Jan", 2: "Feb", 3: "Mar", 4: "Apr", 5: "May", 6: "Jun",
                   7: "Jul", 8: "Aug", 9: "Sep", 10: "Oct", 11: "Nov", 12: "Dec"}

    # Build header: Year + months present
    present_months = sorted(pivot.columns)
    headers = ["Year"] + [month_names.get(m, str(m)) for m in present_months]
    widths = [20] + [15] * len(present_months)
    aligns = ["L"] + ["R"] * len(present_months)

    rows = []
    for year in sorted(pivot.index):
        row = [str(int(year))]
        for m in present_months:
            val = pivot.loc[year, m]
            row.append(format_currency(val) if val > 0 else "-")
        rows.append(row)

    _sub_header(pdf, "Seasonal Revenue Summary")
    _draw_table(pdf, headers, rows, widths, aligns)


# ---- CUSTOMER ANALYSIS ----

def _customer_analysis(pdf, df):
    _section_header(pdf, "Customer Analysis")

    agg = df.groupby("customer_clean").agg(
        revenue=("Total Revenue_num", "sum"),
        profit=("Profit_num", "sum"),
        pounds=("Pounds_num", "sum"),
        loads=("po_num", "nunique"),
        freight=("Freight_num", "sum"),
    ).reset_index()
    agg["margin"] = agg["profit"] / agg["revenue"].where(agg["revenue"] > 0, 1)
    agg["avg_rev"] = agg["revenue"] / agg["loads"].where(agg["loads"] > 0, 1)
    agg = agg[agg["loads"] >= MIN_ORDERS].sort_values("revenue", ascending=False)

    if len(agg) == 0:
        return

    headers = ["Customer", "Revenue", "Profit", "Margin", "Pounds", "Loads", "Avg Rev/Load"]
    widths = [50, 25, 25, 18, 25, 15, 25]
    aligns = ["L", "R", "R", "R", "R", "R", "R"]

    rows = []
    for _, r in agg.iterrows():
        rows.append([
            str(r["customer_clean"])[:28],
            format_currency(r["revenue"]),
            format_currency(r["profit"]),
            format_pct(r["margin"]),
            format_number(r["pounds"]),
            format_number(r["loads"]),
            format_currency(r["avg_rev"]),
        ])
    _draw_table(pdf, headers, rows, widths, aligns)


# ---- PRODUCT ANALYSIS ----

def _product_analysis(pdf, df):
    _section_header(pdf, "Product Analysis")

    agg = df.groupby("product_category").agg(
        revenue=("Total Revenue_num", "sum"),
        profit=("Profit_num", "sum"),
        pounds=("Pounds_num", "sum"),
        loads=("po_num", "nunique"),
    ).reset_index()
    agg["margin"] = agg["profit"] / agg["revenue"].where(agg["revenue"] > 0, 1)
    total_rev = agg["revenue"].sum()
    agg["pct_rev"] = agg["revenue"] / total_rev if total_rev > 0 else 0
    agg = agg[agg["loads"] >= MIN_ORDERS].sort_values("revenue", ascending=False)

    if len(agg) == 0:
        return

    # Revenue donut + Margin bar side by side
    fig_pie = px.pie(agg, values="revenue", names="product_category",
                     title="Revenue by Product Category", hole=0.45)
    fig_pie.update_layout(height=250, width=370, margin=dict(t=40, b=20, l=10, r=10))

    fig_bar = px.bar(agg.sort_values("margin", ascending=True),
                     y="product_category", x="margin", orientation="h",
                     title="Margin by Product Category",
                     color="margin", color_continuous_scale=["#fc8181", "#f6e05e", "#48bb78"])
    fig_bar.update_layout(xaxis_tickformat=".0%", height=250, width=370,
                          margin=dict(t=40, b=20, l=80, r=10),
                          yaxis_title="", coloraxis_showscale=False, plot_bgcolor="white")

    _embed_two_charts(pdf, fig_pie, fig_bar)

    # Summary table
    headers = ["Category", "Revenue", "Profit", "Margin", "Pounds", "Loads", "% of Rev"]
    widths = [45, 25, 25, 18, 25, 15, 18]
    aligns = ["L", "R", "R", "R", "R", "R", "R"]

    rows = []
    for _, r in agg.iterrows():
        rows.append([
            str(r["product_category"])[:25],
            format_currency(r["revenue"]),
            format_currency(r["profit"]),
            format_pct(r["margin"]),
            format_number(r["pounds"]),
            format_number(r["loads"]),
            format_pct(r["pct_rev"]),
        ])
    _draw_table(pdf, headers, rows, widths, aligns)


# ---- VENDOR ANALYSIS ----

def _vendor_analysis(pdf, df):
    _section_header(pdf, "Vendor Analysis")

    agg = df.groupby("vendor_clean").agg(
        revenue=("Total Revenue_num", "sum"),
        cogs=("Total COGS_num", "sum"),
        profit=("Profit_num", "sum"),
        pounds=("Pounds_num", "sum"),
        loads=("po_num", "nunique"),
    ).reset_index()
    agg["margin"] = agg["profit"] / agg["revenue"].where(agg["revenue"] > 0, 1)
    agg = agg[(agg["loads"] >= MIN_ORDERS) & (agg["vendor_clean"] != "")].sort_values(
        "revenue", ascending=False)

    if len(agg) == 0:
        return

    # Margin comparison chart
    fig = px.bar(agg.sort_values("margin", ascending=True),
                 y="vendor_clean", x="margin", orientation="h",
                 title="Margin by Vendor",
                 color="margin", color_continuous_scale=["#fc8181", "#f6e05e", "#48bb78"])
    fig.update_layout(xaxis_tickformat=".0%", height=max(250, 25 * len(agg)),
                      width=750, margin=dict(t=40, b=20, l=80, r=20),
                      yaxis_title="", coloraxis_showscale=False, plot_bgcolor="white")
    _embed_chart(pdf, fig)

    # Table
    headers = ["Vendor", "Revenue", "Profit", "Margin", "Pounds", "Loads"]
    widths = [55, 27, 27, 18, 27, 15]
    aligns = ["L", "R", "R", "R", "R", "R"]

    rows = []
    for _, r in agg.iterrows():
        rows.append([
            str(r["vendor_clean"])[:30],
            format_currency(r["revenue"]),
            format_currency(r["profit"]),
            format_pct(r["margin"]),
            format_number(r["pounds"]),
            format_number(r["loads"]),
        ])
    _draw_table(pdf, headers, rows, widths, aligns)


# ---- CARRIER ANALYSIS ----

def _carrier_analysis(pdf, df):
    _section_header(pdf, "Carrier Analysis")

    agg = df.groupby("carrier").agg(
        revenue=("Total Revenue_num", "sum"),
        profit=("Profit_num", "sum"),
        freight=("Freight_num", "sum"),
        pounds=("Pounds_num", "sum"),
        loads=("po_num", "nunique"),
    ).reset_index()
    agg["margin"] = agg["profit"] / agg["revenue"].where(agg["revenue"] > 0, 1)
    agg["freight_pct"] = agg["freight"] / agg["revenue"].where(agg["revenue"] > 0, 1)
    agg["avg_rev"] = agg["revenue"] / agg["loads"].where(agg["loads"] > 0, 1)
    agg = agg[(agg["loads"] >= MIN_ORDERS) & (agg["carrier"] != "")].sort_values(
        "revenue", ascending=False)

    if len(agg) == 0:
        return

    headers = ["Carrier", "Revenue", "Profit", "Margin", "Freight", "Freight %", "Loads"]
    widths = [45, 25, 25, 18, 25, 20, 15]
    aligns = ["L", "R", "R", "R", "R", "R", "R"]

    rows = []
    for _, r in agg.iterrows():
        rows.append([
            str(r["carrier"])[:25],
            format_currency(r["revenue"]),
            format_currency(r["profit"]),
            format_pct(r["margin"]),
            format_currency(r["freight"]),
            format_pct(r["freight_pct"]),
            format_number(r["loads"]),
        ])
    _draw_table(pdf, headers, rows, widths, aligns)


# ---- RECOMMENDATIONS ----

def _recommendations(pdf, df):
    _section_header(pdf, "Operational Recommendations")

    monthly = df.dropna(subset=["month"]).groupby(["month", "month_label"]).agg(
        revenue=("Total Revenue_num", "sum"),
        profit=("Profit_num", "sum"),
    ).reset_index().sort_values("month")

    recs = []

    # Low-margin customers
    cm = df.groupby("customer_clean").agg(
        revenue=("Total Revenue_num", "sum"),
        profit=("Profit_num", "sum"),
        loads=("po_num", "nunique"),
    ).reset_index()
    cm["margin"] = cm["profit"] / cm["revenue"].where(cm["revenue"] > 0, 1)
    cm = cm[cm["loads"] >= MIN_ORDERS]
    for _, r in cm[(cm["margin"] < 0.10) & (cm["revenue"] > 1000)].sort_values("margin").iterrows():
        recs.append(("warning", "Customer",
                      f"{r['customer_clean']} has a {format_pct(r['margin'])} margin on {format_currency(r['revenue'])} revenue. Review pricing or product mix."))

    # High freight carriers
    cc = df.groupby("carrier").agg(
        revenue=("Total Revenue_num", "sum"),
        freight=("Freight_num", "sum"),
        loads=("po_num", "nunique"),
    ).reset_index()
    cc["freight_pct"] = cc["freight"] / cc["revenue"].where(cc["revenue"] > 0, 1)
    cc = cc[cc["loads"] >= MIN_ORDERS]
    for _, r in cc[(cc["freight_pct"] > 0.15) & (cc["revenue"] > 1000)].sort_values("freight_pct", ascending=False).iterrows():
        recs.append(("warning", "Carrier",
                      f"{r['carrier']} freight is {format_pct(r['freight_pct'])} of revenue ({format_currency(r['freight'])}). Consider negotiating rates."))

    # Low-margin vendors
    vm = df.groupby("vendor_clean").agg(
        revenue=("Total Revenue_num", "sum"),
        profit=("Profit_num", "sum"),
        loads=("po_num", "nunique"),
    ).reset_index()
    vm["margin"] = vm["profit"] / vm["revenue"].where(vm["revenue"] > 0, 1)
    vm = vm[(vm["loads"] >= MIN_ORDERS) & (vm["vendor_clean"] != "")]
    for _, r in vm[(vm["margin"] < 0.08) & (vm["revenue"] > 1000)].sort_values("margin").iterrows():
        recs.append(("warning", "Vendor",
                      f"{r['vendor_clean']} has a {format_pct(r['margin'])} margin on {format_currency(r['revenue'])} revenue. Review COGS."))

    # Top performers
    for _, r in cm[(cm["margin"] > 0.20) & (cm["revenue"] > 5000)].sort_values("margin", ascending=False).head(3).iterrows():
        recs.append(("success", "Customer",
                      f"{r['customer_clean']} is a top performer at {format_pct(r['margin'])} margin on {format_currency(r['revenue'])} revenue."))

    # Month-over-month trend
    if len(monthly) >= 2:
        last = monthly.iloc[-1]
        prev = monthly.iloc[-2]
        if prev["revenue"] > 0:
            chg = (last["revenue"] - prev["revenue"]) / prev["revenue"]
            if chg < -0.15:
                recs.append(("error", "Trend",
                              f"Revenue dropped {format_pct(abs(chg))} from {prev['month_label']} to {last['month_label']}."))
            elif chg > 0.15:
                recs.append(("success", "Trend",
                              f"Revenue grew {format_pct(chg)} from {prev['month_label']} to {last['month_label']}."))

    if not recs:
        pdf.set_font("Helvetica", "", 9)
        pdf.set_text_color(*C_GREEN)
        pdf.cell(0, 6, "All metrics look healthy - no action items at this time.",
                 new_x="LMARGIN", new_y="NEXT")
        return

    for rtype, area, detail in recs:
        if rtype == "error":
            pdf.set_fill_color(*C_RED)
        elif rtype == "warning":
            pdf.set_fill_color(*C_ORANGE)
        else:
            pdf.set_fill_color(*C_GREEN)

        y = pdf.get_y()
        if pdf.h - y - 20 < 8:
            pdf.add_page()
            y = pdf.get_y()

        pdf.rect(pdf.l_margin, y + 1, 3, 3, "F")
        pdf.set_x(pdf.l_margin + 5)
        pdf.set_font("Helvetica", "B", 7)
        pdf.set_text_color(*C_DARK)
        pdf.cell(18, 5, area)
        pdf.set_font("Helvetica", "", 7)
        pdf.set_text_color(*C_TEXT)
        pdf.multi_cell(0, 5, f"- {detail}", new_x="LMARGIN", new_y="NEXT")
        pdf.ln(1)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------
def generate_report_pdf(df: pd.DataFrame, date_range, filter_summary: str) -> bytes:
    """Generate a comprehensive PDF report from filtered dashboard data."""
    if date_range:
        dr_str = f"{date_range[0].strftime('%m/%d/%Y')} - {date_range[1].strftime('%m/%d/%Y')}"
    else:
        dr_str = "All Time"

    pdf = TGFCReport(dr_str, filter_summary)
    pdf.alias_nb_pages()

    # --- Title Page ---
    _title_page(pdf, dr_str, filter_summary)

    # --- Executive Overview ---
    _exec_kpis(pdf, df)
    _monthly_charts(pdf, df)
    _top5_charts(pdf, df)
    _product_category_chart(pdf, df)
    _freight_efficiency_chart(pdf, df)
    _customer_activity(pdf, df)
    _concentration_tables(pdf, df)
    _seasonal_table(pdf, df)

    # --- Customer Analysis ---
    pdf.add_page()
    _customer_analysis(pdf, df)

    # --- Product Analysis ---
    pdf.add_page()
    _product_analysis(pdf, df)

    # --- Vendor Analysis ---
    pdf.add_page()
    _vendor_analysis(pdf, df)

    # --- Carrier Analysis ---
    pdf.add_page()
    _carrier_analysis(pdf, df)

    # --- Operational Recommendations ---
    pdf.add_page()
    _recommendations(pdf, df)

    return bytes(pdf.output())
