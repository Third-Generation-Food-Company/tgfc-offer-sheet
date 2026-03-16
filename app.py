"""TGFC PO Log Dashboard - Live data from SharePoint."""

import streamlit as st
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from datetime import date
from auth import get_access_token
from data_loader import load_data
from utils import format_currency, format_pct, format_number

# ---------------------------------------------------------------------------
# Page config
# ---------------------------------------------------------------------------
st.set_page_config(
    page_title="TGFC Dashboard",
    page_icon=":chart_with_upwards_trend:",
    layout="wide",
    initial_sidebar_state="expanded",
)

# Custom CSS for KPI cards
st.markdown("""
<style>
    .kpi-card {
        background: #f7fafc;
        border-left: 4px solid #2c5282;
        padding: 12px 16px;
        border-radius: 4px;
        margin-bottom: 8px;
    }
    .kpi-label { font-size: 12px; color: #666; margin-bottom: 2px; }
    .kpi-value { font-size: 24px; font-weight: 700; color: #1a365d; }
    .kpi-sub { font-size: 11px; color: #888; }
</style>
""", unsafe_allow_html=True)


def kpi_card(label, value, sub=""):
    """Render a KPI metric card."""
    html = f"""
    <div class="kpi-card">
        <div class="kpi-label">{label}</div>
        <div class="kpi-value">{value}</div>
        <div class="kpi-sub">{sub}</div>
    </div>
    """
    st.markdown(html, unsafe_allow_html=True)


# ---------------------------------------------------------------------------
# Access Control
# ---------------------------------------------------------------------------
AUTHORIZED_EMAILS = [
    "mitch@thetgfc.com",
    "max@thetgfc.com",
    "taylor@thetgfc.com",
    "garygoldberger50@gmail.com",
]

if "authenticated" not in st.session_state:
    st.session_state.authenticated = False

if not st.session_state.authenticated:
    st.title("TGFC Dashboard")
    st.markdown("Please sign in to access the dashboard.")
    with st.form("login_form"):
        email = st.text_input("Email").strip().lower()
        password = st.text_input("Password", type="password")
        submitted = st.form_submit_button("Sign In")
    if submitted:
        try:
            dashboard_pw = st.secrets.get("DASHBOARD_PASSWORD", "")
        except Exception:
            import os
            dashboard_pw = os.getenv("DASHBOARD_PASSWORD", "")
        if email in AUTHORIZED_EMAILS and password == dashboard_pw:
            st.session_state.authenticated = True
            st.session_state.user_email = email
            st.rerun()
        else:
            st.error("Invalid email or password.")
    st.stop()

# ---------------------------------------------------------------------------
# Authentication
# ---------------------------------------------------------------------------
st.sidebar.title("TGFC Dashboard")
st.sidebar.caption(f"Signed in as {st.session_state.get('user_email', '')}")

token = get_access_token()
if not token:
    st.stop()

# ---------------------------------------------------------------------------
# Load data
# ---------------------------------------------------------------------------
df = load_data(token)
st.sidebar.success(f"Connected - {len(df)} line items loaded")

# ---------------------------------------------------------------------------
# Main page header & filters
# ---------------------------------------------------------------------------
_logo_col, _title_col = st.columns([0.15, 0.85])
with _logo_col:
    st.image("tgfc_logo.png", width=160)
with _title_col:
    st.title("TGFC Dashboard")

# Refresh button in sidebar
if st.sidebar.button("Refresh Data"):
    st.cache_data.clear()
    st.rerun()

# Filter bar on main page
with st.expander("Filters", expanded=True):
    # Row 1: Sheet/Year and Date Range
    fc1, fc2, fc3 = st.columns([1, 1, 1])
    with fc1:
        if "_sheet" in df.columns:
            sheets = sorted(df["_sheet"].unique(), reverse=True)
            sel_sheets = st.multiselect("PO Log Year (Sheet)", sheets, default=sheets)
            if sel_sheets:
                df = df[df["_sheet"].isin(sel_sheets)].copy()

    with fc2:
        from datetime import date, timedelta
        from dateutil.relativedelta import relativedelta

        dates = df["date_parsed"].dropna()
        if len(dates) > 0:
            min_date = dates.min().date()
            max_date = dates.max().date()
            today = date.today()

            quick_range = st.selectbox("Quick Date Range", [
                "All Time",
                "Last Month",
                "Last Quarter",
                "Last Year",
                "Custom",
            ], key="quick_date")

            if quick_range == "Last Month":
                first_of_this_month = today.replace(day=1)
                end_dt = first_of_this_month - timedelta(days=1)
                start_dt = end_dt.replace(day=1)
            elif quick_range == "Last Quarter":
                current_q_start_month = ((today.month - 1) // 3) * 3 + 1
                q_start = today.replace(month=current_q_start_month, day=1)
                end_dt = q_start - timedelta(days=1)
                start_dt = (end_dt.replace(day=1) - timedelta(days=60)).replace(day=1)
                # Align to quarter start
                lq_start_month = ((end_dt.month - 1) // 3) * 3 + 1
                start_dt = end_dt.replace(month=lq_start_month, day=1)
            elif quick_range == "Last Year":
                start_dt = date(today.year - 1, 1, 1)
                end_dt = date(today.year - 1, 12, 31)
            elif quick_range == "Custom":
                date_range = st.date_input(
                    "Date range",
                    value=(min_date, max(max_date, today)),
                    min_value=min_date,
                    max_value=max(max_date, today),
                    format="MM/DD/YYYY",
                )
                if isinstance(date_range, tuple) and len(date_range) == 2:
                    start_dt, end_dt = date_range
                else:
                    start_dt, end_dt = min_date, max(max_date, today)
            else:
                start_dt, end_dt = min_date, max(max_date, today)

            if quick_range != "All Time":
                st.caption(f"{start_dt.strftime('%m/%d/%Y')} - {end_dt.strftime('%m/%d/%Y')}")

            mask = df["date_parsed"].apply(
                lambda d: pd.notna(d) and start_dt <= d.date() <= end_dt
            )
            df = df[mask].copy()

    with fc3:
        customers = sorted(df["customer_clean"].unique())
        sel_customers = st.multiselect("Customer", customers, default=[])
        if sel_customers:
            df = df[df["customer_clean"].isin(sel_customers)].copy()

    # Row 2: Vendor, Product Category, Carrier
    fc4, fc5, fc6 = st.columns([1, 1, 1])
    with fc4:
        vendors = sorted(df["vendor_clean"].unique())
        sel_vendors = st.multiselect("Vendor", vendors, default=[])
        if sel_vendors:
            df = df[df["vendor_clean"].isin(sel_vendors)].copy()

    with fc5:
        categories = sorted(df["product_category"].unique())
        sel_categories = st.multiselect("Product Category", categories, default=[])
        if sel_categories:
            df = df[df["product_category"].isin(sel_categories)].copy()

    with fc6:
        carriers = sorted(c for c in df["carrier"].unique() if c)
        sel_carriers = st.multiselect("Carrier", carriers, default=[])
        if sel_carriers:
            df = df[df["carrier"].isin(sel_carriers)].copy()

st.caption(f"Showing {len(df)} line items")

# ---------------------------------------------------------------------------
# PDF Report Export (sidebar)
# ---------------------------------------------------------------------------
st.sidebar.markdown("---")
st.sidebar.markdown("**Export**")
if st.sidebar.button("Generate PDF Report", key="gen_pdf"):
    with st.spinner("Building PDF report..."):
        from report_pdf import generate_report_pdf

        _parts = []
        if "sel_customers" in dir() and sel_customers:
            _parts.append(f"Customers: {', '.join(sel_customers[:3])}" +
                          (f" +{len(sel_customers)-3} more" if len(sel_customers) > 3 else ""))
        if "sel_vendors" in dir() and sel_vendors:
            _parts.append(f"Vendors: {', '.join(sel_vendors[:3])}" +
                          (f" +{len(sel_vendors)-3} more" if len(sel_vendors) > 3 else ""))
        if "sel_categories" in dir() and sel_categories:
            _parts.append(f"Categories: {', '.join(sel_categories)}")
        if "sel_carriers" in dir() and sel_carriers:
            _parts.append(f"Carriers: {', '.join(sel_carriers)}")
        _filter_summary = "; ".join(_parts) if _parts else "No filters applied"

        try:
            _dr = (start_dt, end_dt) if quick_range != "All Time" else None
        except NameError:
            _dr = None

        st.session_state.pdf_report = generate_report_pdf(df, _dr, _filter_summary)

if st.session_state.get("pdf_report"):
    st.sidebar.download_button(
        label="Download PDF Report",
        data=st.session_state.pdf_report,
        file_name=f"TGFC_Report_{date.today().strftime('%Y%m%d')}.pdf",
        mime="application/pdf",
    )

# ---------------------------------------------------------------------------
# Compute metrics on filtered data
# ---------------------------------------------------------------------------
total_revenue = df["Total Revenue_num"].sum()
total_cogs = df["Total COGS_num"].sum()
total_profit = df["Profit_num"].sum()
total_pounds = df["Pounds_num"].sum()
total_freight = df["Freight_num"].sum()
margin = total_profit / total_revenue if total_revenue > 0 else 0
load_count = df["po_num"].nunique()
MIN_ORDERS = 4  # Minimum POs to appear in analysis tables/charts

# ---------------------------------------------------------------------------
# Tabs
# ---------------------------------------------------------------------------
tab1, tab2, tab3, tab4, tab5, tab6 = st.tabs([
    "Executive Overview",
    "Customer Analysis",
    "Product Analysis",
    "Vendor Analysis",
    "Carrier Analysis",
    "Period Comparison",
])

# ============================= TAB 1: EXECUTIVE OVERVIEW ===================
with tab1:
    st.header("Executive Overview")

    # KPI row 1 — core metrics
    c1, c2, c3, c4, c5 = st.columns(5)
    rev_per_lb = total_revenue / total_pounds if total_pounds > 0 else 0
    profit_per_lb = total_profit / total_pounds if total_pounds > 0 else 0
    freight_per_lb = total_freight / total_pounds if total_pounds > 0 else 0
    avg_order = total_revenue / load_count if load_count > 0 else 0
    with c1:
        kpi_card("Total Revenue", format_currency(total_revenue))
    with c2:
        kpi_card("Total Profit", format_currency(total_profit))
    with c3:
        kpi_card("Margin", format_pct(margin))
    with c4:
        kpi_card("Pounds Shipped", format_number(total_pounds))
    with c5:
        kpi_card("Unique POs", format_number(load_count))

    # KPI row 2 — efficiency metrics
    e1, e2, e3, e4, e5 = st.columns(5)
    with e1:
        kpi_card("Rev / Pound", f"${rev_per_lb:.4f}")
    with e2:
        kpi_card("Profit / Pound", f"${profit_per_lb:.4f}")
    with e3:
        kpi_card("Freight / Pound", f"${freight_per_lb:.4f}")
    with e4:
        kpi_card("Avg Order Size", format_currency(avg_order))
    with e5:
        kpi_card("Total Freight", format_currency(total_freight))

    # KPI row 3 — concentration risk
    cust_rev = df.groupby("customer_clean")["Total Revenue_num"].sum().sort_values(ascending=False)
    top3_cust_pct = cust_rev.head(3).sum() / total_revenue if total_revenue > 0 else 0
    vend_cogs = df.groupby("vendor_clean")["Total COGS_num"].sum().sort_values(ascending=False)
    top3_vend_pct = vend_cogs.head(3).sum() / total_cogs if total_cogs > 0 else 0
    num_customers = df["customer_clean"].nunique()
    num_vendors = df["vendor_clean"].nunique()
    num_carriers = df["carrier"].nunique()

    r1, r2, r3, r4, r5 = st.columns(5)
    with r1:
        kpi_card("Top 3 Customer %", format_pct(top3_cust_pct), "of revenue")
    with r2:
        kpi_card("Top 3 Vendor %", format_pct(top3_vend_pct), "of COGS")
    with r3:
        kpi_card("Active Customers", format_number(num_customers))
    with r4:
        kpi_card("Active Vendors", format_number(num_vendors))
    with r5:
        kpi_card("Active Carriers", format_number(num_carriers))

    st.markdown("---")

    # Monthly revenue & profit chart
    monthly = df.dropna(subset=["month"]).groupby(["month", "month_label"]).agg(
        revenue=("Total Revenue_num", "sum"),
        profit=("Profit_num", "sum"),
        pounds=("Pounds_num", "sum"),
        freight=("Freight_num", "sum"),
        loads=("po_num", "nunique"),
    ).reset_index().sort_values("month")

    if len(monthly) > 0:
        fig_monthly = go.Figure()
        fig_monthly.add_trace(go.Bar(
            x=monthly["month_label"], y=monthly["revenue"],
            name="Revenue", marker_color="#2c5282",
        ))
        fig_monthly.add_trace(go.Bar(
            x=monthly["month_label"], y=monthly["profit"],
            name="Profit", marker_color="#48bb78",
        ))
        fig_monthly.update_layout(
            title="Revenue & Profit by Month",
            barmode="group", height=350,
            yaxis_tickformat="$,.0f",
            margin=dict(t=40, b=30),
        )
        st.plotly_chart(fig_monthly, use_container_width=True)

    # Efficiency trends side by side
    if len(monthly) > 0:
        monthly["margin"] = monthly["profit"] / monthly["revenue"].where(
            monthly["revenue"] > 0, 1
        )
        monthly["rev_per_lb"] = monthly["revenue"] / monthly["pounds"].where(
            monthly["pounds"] > 0, 1
        )
        monthly["freight_per_lb"] = monthly["freight"] / monthly["pounds"].where(
            monthly["pounds"] > 0, 1
        )
        monthly["avg_order"] = monthly["revenue"] / monthly["loads"].where(
            monthly["loads"] > 0, 1
        )

        eff_left, eff_right = st.columns(2)
        with eff_left:
            fig_margin = px.line(
                monthly, x="month_label", y="margin",
                title="Margin Trend",
                markers=True,
            )
            fig_margin.update_layout(
                yaxis_tickformat=".1%", height=280,
                margin=dict(t=40, b=30),
            )
            fig_margin.update_traces(line_color="#2c5282")
            st.plotly_chart(fig_margin, use_container_width=True)

        with eff_right:
            fig_rpl = go.Figure()
            fig_rpl.add_trace(go.Scatter(
                x=monthly["month_label"], y=monthly["rev_per_lb"],
                name="Rev/Lb", mode="lines+markers", line=dict(color="#2c5282"),
            ))
            fig_rpl.add_trace(go.Scatter(
                x=monthly["month_label"], y=monthly["freight_per_lb"],
                name="Freight/Lb", mode="lines+markers", line=dict(color="#e53e3e"),
            ))
            fig_rpl.update_layout(
                title="Revenue & Freight per Pound",
                yaxis_tickformat="$.4f", height=280,
                margin=dict(t=40, b=30),
            )
            st.plotly_chart(fig_rpl, use_container_width=True)

    # Average Order Size trend
    if len(monthly) > 0:
        fig_order = px.line(
            monthly, x="month_label", y="avg_order",
            title="Average Order Size Trend",
            markers=True,
        )
        fig_order.update_layout(
            yaxis_tickformat="$,.0f", height=250,
            margin=dict(t=40, b=30),
        )
        fig_order.update_traces(line_color="#48bb78")
        st.plotly_chart(fig_order, use_container_width=True)

    # Top 5 customers and vendors side by side
    col_left, col_right = st.columns(2)
    with col_left:
        cust_top = df.groupby("customer_clean").agg(
            revenue=("Total Revenue_num", "sum"),
        ).nlargest(5, "revenue").reset_index()
        if len(cust_top) > 0:
            fig_cust = px.bar(
                cust_top, y="customer_clean", x="revenue",
                orientation="h", title="Top 5 Customers by Revenue",
                color_discrete_sequence=["#2c5282"],
            )
            fig_cust.update_layout(
                yaxis=dict(autorange="reversed"),
                xaxis_tickformat="$,.0f", height=280,
                margin=dict(t=40, b=20),
                yaxis_title="",
            )
            st.plotly_chart(fig_cust, use_container_width=True)

    with col_right:
        vend_top = df.groupby("vendor_clean").agg(
            revenue=("Total Revenue_num", "sum"),
        ).nlargest(5, "revenue").reset_index()
        if len(vend_top) > 0:
            fig_vend = px.bar(
                vend_top, y="vendor_clean", x="revenue",
                orientation="h", title="Top 5 Vendors by Revenue",
                color_discrete_sequence=["#48bb78"],
            )
            fig_vend.update_layout(
                yaxis=dict(autorange="reversed"),
                xaxis_tickformat="$,.0f", height=280,
                margin=dict(t=40, b=20),
                yaxis_title="",
            )
            st.plotly_chart(fig_vend, use_container_width=True)

    # ----- Seasonal Heatmap -----
    st.markdown("---")
    seasonal_data = df.dropna(subset=["date_parsed"]).copy()
    if len(seasonal_data) > 0:
        seasonal_data["_year"] = seasonal_data["date_parsed"].dt.year
        seasonal_data["_month_num"] = seasonal_data["date_parsed"].dt.month
        seasonal_pivot = seasonal_data.groupby(["_year", "_month_num"])["Total Revenue_num"].sum().reset_index()
        seasonal_pivot = seasonal_pivot.pivot(index="_year", columns="_month_num", values="Total Revenue_num").fillna(0)
        month_names = {1: "Jan", 2: "Feb", 3: "Mar", 4: "Apr", 5: "May", 6: "Jun",
                       7: "Jul", 8: "Aug", 9: "Sep", 10: "Oct", 11: "Nov", 12: "Dec"}
        seasonal_pivot.columns = [month_names.get(c, c) for c in seasonal_pivot.columns]
        fig_heat = go.Figure(data=go.Heatmap(
            z=seasonal_pivot.values,
            x=seasonal_pivot.columns.tolist(),
            y=[str(y) for y in seasonal_pivot.index],
            colorscale="Blues",
            text=[[format_currency(v) for v in row] for row in seasonal_pivot.values],
            texttemplate="%{text}",
            textfont={"size": 10},
        ))
        fig_heat.update_layout(
            title="Seasonal Revenue Heatmap",
            height=200 + 40 * len(seasonal_pivot),
            margin=dict(t=40, b=20),
        )
        st.plotly_chart(fig_heat, use_container_width=True)

    # ----- Product Category Trends -----
    cat_monthly = df.dropna(subset=["month"]).groupby(
        ["month", "month_label", "product_category"]
    ).agg(revenue=("Total Revenue_num", "sum")).reset_index().sort_values("month")
    if len(cat_monthly) > 0:
        fig_cat = px.area(
            cat_monthly, x="month_label", y="revenue", color="product_category",
            title="Product Category Mix Over Time",
        )
        fig_cat.update_layout(
            yaxis_tickformat="$,.0f", height=350,
            margin=dict(t=40, b=30),
            legend_title="Category",
        )
        st.plotly_chart(fig_cat, use_container_width=True)

    # ----- Freight Efficiency by Carrier -----
    carrier_eff = df.groupby("carrier").agg(
        freight=("Freight_num", "sum"),
        pounds=("Pounds_num", "sum"),
        loads=("po_num", "nunique"),
    ).reset_index()
    carrier_eff["freight_per_lb"] = carrier_eff["freight"] / carrier_eff["pounds"].where(
        carrier_eff["pounds"] > 0, 1
    )
    carrier_eff = carrier_eff[(carrier_eff["pounds"] > 0) & (carrier_eff["loads"] >= MIN_ORDERS)].sort_values("freight_per_lb")
    if len(carrier_eff) > 0:
        fig_frt = px.bar(
            carrier_eff, y="carrier", x="freight_per_lb",
            orientation="h", title="Freight Cost per Pound by Carrier",
            color_discrete_sequence=["#e53e3e"],
            hover_data={"pounds": ":,.0f", "loads": True},
        )
        fig_frt.update_layout(
            xaxis_tickformat="$.4f", height=max(250, 30 * len(carrier_eff)),
            margin=dict(t=40, b=20),
            yaxis_title="", xaxis_title="Freight / Lb",
        )
        st.plotly_chart(fig_frt, use_container_width=True)

    # ----- Customer Activity Tracker -----
    if len(df.dropna(subset=["date_parsed"])) > 0:
        latest_date = df["date_parsed"].max()
        cust_last = df.dropna(subset=["date_parsed"]).groupby("customer_clean").agg(
            last_order=("date_parsed", "max"),
            loads=("po_num", "nunique"),
        ).reset_index()
        cust_last = cust_last[cust_last["loads"] >= MIN_ORDERS]
        cust_last.columns = ["Customer", "Last Order", "Total Orders"]
        cust_last["Days Since"] = (latest_date - cust_last["Last Order"]).dt.days
        cust_last = cust_last.sort_values("Days Since", ascending=False)
        inactive = cust_last[cust_last["Days Since"] > 60]
        if len(inactive) > 0:
            st.markdown("---")
            st.subheader("Customer Activity Tracker")
            st.caption("Customers with no orders in 60+ days")
            inactive_display = inactive.copy()
            inactive_display["Last Order"] = inactive_display["Last Order"].dt.strftime("%m/%d/%Y")
            st.dataframe(inactive_display, hide_index=True, use_container_width=True)

    # ----- Vendor Dependency -----
    st.markdown("---")
    st.subheader("Concentration Risk")
    conc_left, conc_right = st.columns(2)
    with conc_left:
        cust_conc = df.groupby("customer_clean").agg(
            revenue=("Total Revenue_num", "sum"),
            loads=("po_num", "nunique"),
        ).reset_index()
        cust_conc = cust_conc[cust_conc["loads"] >= MIN_ORDERS].sort_values("revenue", ascending=False)
        cust_conc = cust_conc[["customer_clean", "revenue"]]
        cust_conc.columns = ["Customer", "Revenue"]
        cust_conc["Cumulative %"] = cust_conc["Revenue"].cumsum() / cust_conc["Revenue"].sum()
        cust_conc["Revenue"] = cust_conc["Revenue"].apply(format_currency)
        cust_conc["Cumulative %"] = cust_conc["Cumulative %"].apply(format_pct)
        st.markdown("**Customer Revenue Concentration**")
        st.dataframe(cust_conc.head(10), hide_index=True, use_container_width=True)

    with conc_right:
        vend_conc = df.groupby("vendor_clean").agg(
            cogs=("Total COGS_num", "sum"),
            loads=("po_num", "nunique"),
        ).reset_index()
        vend_conc = vend_conc[vend_conc["loads"] >= MIN_ORDERS].sort_values("cogs", ascending=False)
        vend_conc = vend_conc[["vendor_clean", "cogs"]]
        vend_conc.columns = ["Vendor", "COGS"]
        vend_conc["Cumulative %"] = vend_conc["COGS"].cumsum() / vend_conc["COGS"].sum()
        vend_conc["COGS"] = vend_conc["COGS"].apply(format_currency)
        vend_conc["Cumulative %"] = vend_conc["Cumulative %"].apply(format_pct)
        st.markdown("**Vendor COGS Concentration**")
        st.dataframe(vend_conc.head(10), hide_index=True, use_container_width=True)

    # ----- Operational Recommendations -----
    st.markdown("---")
    st.subheader("Operational Recommendations")

    recs = []

    # 1. Low-margin customers (below 10%)
    cust_margins = df.groupby("customer_clean").agg(
        revenue=("Total Revenue_num", "sum"),
        profit=("Profit_num", "sum"),
        loads=("po_num", "nunique"),
    ).reset_index()
    cust_margins["margin"] = cust_margins["profit"] / cust_margins["revenue"].where(
        cust_margins["revenue"] > 0, 1
    )
    cust_margins = cust_margins[cust_margins["loads"] >= MIN_ORDERS]
    low_margin_custs = cust_margins[
        (cust_margins["margin"] < 0.10) & (cust_margins["revenue"] > 1000)
    ].sort_values("margin")
    for _, row in low_margin_custs.iterrows():
        recs.append({
            "type": "warning",
            "area": "Customer",
            "detail": f"**{row['customer_clean']}** has a {format_pct(row['margin'])} margin on {format_currency(row['revenue'])} revenue. Review pricing or product mix.",
        })

    # 2. High freight % carriers (above 15% of revenue)
    carrier_costs = df.groupby("carrier").agg(
        revenue=("Total Revenue_num", "sum"),
        freight=("Freight_num", "sum"),
        loads=("po_num", "nunique"),
    ).reset_index()
    carrier_costs["freight_pct"] = carrier_costs["freight"] / carrier_costs["revenue"].where(
        carrier_costs["revenue"] > 0, 1
    )
    carrier_costs = carrier_costs[carrier_costs["loads"] >= MIN_ORDERS]
    high_freight = carrier_costs[
        (carrier_costs["freight_pct"] > 0.15) & (carrier_costs["revenue"] > 1000)
    ].sort_values("freight_pct", ascending=False)
    for _, row in high_freight.iterrows():
        recs.append({
            "type": "warning",
            "area": "Carrier",
            "detail": f"**{row['carrier']}** freight is {format_pct(row['freight_pct'])} of revenue ({format_currency(row['freight'])}). Consider negotiating rates or switching carriers.",
        })

    # 3. Low-margin vendors (below 8%)
    vend_margins = df.groupby("vendor_clean").agg(
        revenue=("Total Revenue_num", "sum"),
        profit=("Profit_num", "sum"),
        loads=("po_num", "nunique"),
    ).reset_index()
    vend_margins["margin"] = vend_margins["profit"] / vend_margins["revenue"].where(
        vend_margins["revenue"] > 0, 1
    )
    vend_margins = vend_margins[vend_margins["loads"] >= MIN_ORDERS]
    low_margin_vends = vend_margins[
        (vend_margins["margin"] < 0.08) & (vend_margins["revenue"] > 1000)
    ].sort_values("margin")
    for _, row in low_margin_vends.iterrows():
        recs.append({
            "type": "warning",
            "area": "Vendor",
            "detail": f"**{row['vendor_clean']}** has a {format_pct(row['margin'])} margin on {format_currency(row['revenue'])} revenue. Review COGS or negotiate better pricing.",
        })

    # 4. Top performers (highlight what's working)
    top_margin_custs = cust_margins[
        (cust_margins["margin"] > 0.20) & (cust_margins["revenue"] > 5000)
    ].sort_values("margin", ascending=False).head(3)
    for _, row in top_margin_custs.iterrows():
        recs.append({
            "type": "success",
            "area": "Customer",
            "detail": f"**{row['customer_clean']}** is a top performer at {format_pct(row['margin'])} margin on {format_currency(row['revenue'])} revenue.",
        })

    # 5. Month-over-month decline
    if len(monthly) >= 2:
        last_month = monthly.iloc[-1]
        prev_month = monthly.iloc[-2]
        if prev_month["revenue"] > 0:
            rev_change = (last_month["revenue"] - prev_month["revenue"]) / prev_month["revenue"]
            if rev_change < -0.15:
                recs.append({
                    "type": "error",
                    "area": "Trend",
                    "detail": f"Revenue dropped **{format_pct(abs(rev_change))}** from {prev_month['month_label']} to {last_month['month_label']} ({format_currency(prev_month['revenue'])} → {format_currency(last_month['revenue'])}). Investigate cause.",
                })
            elif rev_change > 0.15:
                recs.append({
                    "type": "success",
                    "area": "Trend",
                    "detail": f"Revenue grew **{format_pct(rev_change)}** from {prev_month['month_label']} to {last_month['month_label']}.",
                })

    # Display recommendations
    if recs:
        for rec in recs:
            icon = {"warning": ":orange[**!**]", "error": ":red[**!!**]", "success": ":green[**+**]"}.get(rec["type"], "")
            st.markdown(f"{icon} **{rec['area']}** — {rec['detail']}")
    else:
        st.success("All metrics look healthy — no action items at this time.")


# ============================= TAB 2: CUSTOMER ANALYSIS ====================
with tab2:
    st.header("Customer Analysis")

    # Summary table
    cust_agg = df.groupby("customer_clean").agg(
        revenue=("Total Revenue_num", "sum"),
        cogs=("Total COGS_num", "sum"),
        profit=("Profit_num", "sum"),
        pounds=("Pounds_num", "sum"),
        loads=("po_num", "nunique"),
        freight=("Freight_num", "sum"),
    ).reset_index()
    cust_agg["margin"] = cust_agg["profit"] / cust_agg["revenue"].where(
        cust_agg["revenue"] > 0, 1
    )
    cust_agg["avg_rev_per_load"] = cust_agg["revenue"] / cust_agg["loads"].where(
        cust_agg["loads"] > 0, 1
    )
    cust_agg = cust_agg[cust_agg["loads"] >= MIN_ORDERS].sort_values("revenue", ascending=False)

    # Display table
    display_df = cust_agg[["customer_clean", "revenue", "profit", "margin", "pounds", "loads", "avg_rev_per_load"]].copy()
    display_df.columns = ["Customer", "Revenue", "Profit", "Margin", "Pounds", "Loads", "Avg Rev/Load"]
    display_df["Revenue"] = display_df["Revenue"].apply(format_currency)
    display_df["Profit"] = display_df["Profit"].apply(format_currency)
    display_df["Margin"] = display_df["Margin"].apply(format_pct)
    display_df["Pounds"] = display_df["Pounds"].apply(format_number)
    display_df["Avg Rev/Load"] = display_df["Avg Rev/Load"].apply(format_currency)
    st.dataframe(display_df, hide_index=True, use_container_width=True)

    # Drill-down
    st.markdown("---")
    selected_cust = st.selectbox(
        "Select a customer for detailed view:",
        options=[""] + list(cust_agg["customer_clean"]),
        key="cust_drill",
    )

    if selected_cust:
        cust_df = df[df["customer_clean"] == selected_cust]
        st.subheader(f"Detail: {selected_cust}")

        # KPIs for selected customer
        c_rev = cust_df["Total Revenue_num"].sum()
        c_profit = cust_df["Profit_num"].sum()
        c_margin = c_profit / c_rev if c_rev > 0 else 0
        c_pounds = cust_df["Pounds_num"].sum()

        kc1, kc2, kc3, kc4 = st.columns(4)
        with kc1:
            kpi_card("Revenue", format_currency(c_rev))
        with kc2:
            kpi_card("Profit", format_currency(c_profit))
        with kc3:
            kpi_card("Margin", format_pct(c_margin))
        with kc4:
            kpi_card("Pounds", format_number(c_pounds))

        # Monthly trend for this customer
        cust_monthly = cust_df.dropna(subset=["month"]).groupby(
            ["month", "month_label"]
        ).agg(
            revenue=("Total Revenue_num", "sum"),
            profit=("Profit_num", "sum"),
        ).reset_index().sort_values("month")

        col_a, col_b = st.columns(2)
        with col_a:
            if len(cust_monthly) > 0:
                fig_cm = go.Figure()
                fig_cm.add_trace(go.Bar(
                    x=cust_monthly["month_label"], y=cust_monthly["revenue"],
                    name="Revenue", marker_color="#2c5282",
                ))
                fig_cm.add_trace(go.Bar(
                    x=cust_monthly["month_label"], y=cust_monthly["profit"],
                    name="Profit", marker_color="#48bb78",
                ))
                fig_cm.update_layout(
                    title=f"{selected_cust} - Monthly Trend",
                    barmode="group", height=300,
                    yaxis_tickformat="$,.0f",
                    margin=dict(t=40, b=30),
                )
                st.plotly_chart(fig_cm, use_container_width=True)

        with col_b:
            # Product mix donut
            prod_mix = cust_df.groupby("product_category").agg(
                revenue=("Total Revenue_num", "sum"),
            ).reset_index()
            if len(prod_mix) > 0:
                fig_donut = px.pie(
                    prod_mix, values="revenue", names="product_category",
                    title=f"{selected_cust} - Product Mix",
                    hole=0.45,
                )
                fig_donut.update_layout(height=300, margin=dict(t=40, b=20))
                st.plotly_chart(fig_donut, use_container_width=True)

        # Vendor breakdown for this customer
        vend_break = cust_df.groupby("vendor_clean").agg(
            revenue=("Total Revenue_num", "sum"),
            profit=("Profit_num", "sum"),
            loads=("po_num", "nunique"),
        ).reset_index().sort_values("revenue", ascending=False)
        vend_break["margin"] = vend_break["profit"] / vend_break["revenue"].where(
            vend_break["revenue"] > 0, 1
        )
        vb_display = vend_break.copy()
        vb_display.columns = ["Vendor", "Revenue", "Profit", "Loads", "Margin"]
        vb_display["Revenue"] = vb_display["Revenue"].apply(format_currency)
        vb_display["Profit"] = vb_display["Profit"].apply(format_currency)
        vb_display["Margin"] = vb_display["Margin"].apply(format_pct)
        st.markdown(f"**Vendor Breakdown for {selected_cust}**")
        st.dataframe(vb_display, hide_index=True, use_container_width=True)


# ============================= TAB 3: PRODUCT ANALYSIS =====================
with tab3:
    st.header("Product Analysis")

    # Product category summary
    prod_agg = df.groupby("product_category").agg(
        revenue=("Total Revenue_num", "sum"),
        profit=("Profit_num", "sum"),
        pounds=("Pounds_num", "sum"),
        loads=("po_num", "nunique"),
    ).reset_index()
    prod_agg["margin"] = prod_agg["profit"] / prod_agg["revenue"].where(
        prod_agg["revenue"] > 0, 1
    )
    prod_agg["pct_revenue"] = prod_agg["revenue"] / total_revenue if total_revenue > 0 else 0
    prod_agg = prod_agg[prod_agg["loads"] >= MIN_ORDERS].sort_values("revenue", ascending=False)

    col_l, col_r = st.columns(2)
    with col_l:
        # Revenue donut
        fig_prod_pie = px.pie(
            prod_agg, values="revenue", names="product_category",
            title="Revenue by Product Category",
            hole=0.45,
        )
        fig_prod_pie.update_layout(height=350, margin=dict(t=40, b=20))
        st.plotly_chart(fig_prod_pie, use_container_width=True)

    with col_r:
        # Margin comparison bar
        fig_prod_margin = px.bar(
            prod_agg.sort_values("margin", ascending=True),
            y="product_category", x="margin",
            orientation="h",
            title="Margin by Product Category",
            color="margin",
            color_continuous_scale=["#fc8181", "#f6e05e", "#48bb78"],
        )
        fig_prod_margin.update_layout(
            xaxis_tickformat=".0%", height=350,
            margin=dict(t=40, b=20),
            yaxis_title="",
            coloraxis_showscale=False,
        )
        st.plotly_chart(fig_prod_margin, use_container_width=True)

    # Product summary table
    pd_display = prod_agg[["product_category", "revenue", "profit", "margin", "pounds", "loads"]].copy()
    pd_display.columns = ["Category", "Revenue", "Profit", "Margin", "Pounds", "Loads"]
    pd_display["Revenue"] = pd_display["Revenue"].apply(format_currency)
    pd_display["Profit"] = pd_display["Profit"].apply(format_currency)
    pd_display["Margin"] = pd_display["Margin"].apply(format_pct)
    pd_display["Pounds"] = pd_display["Pounds"].apply(format_number)
    st.dataframe(pd_display, hide_index=True, use_container_width=True)

    # Volume by category
    fig_vol = px.bar(
        prod_agg.sort_values("pounds", ascending=True),
        y="product_category", x="pounds",
        orientation="h",
        title="Volume (Pounds) by Product Category",
        color_discrete_sequence=["#2c5282"],
    )
    fig_vol.update_layout(
        xaxis_tickformat=",.0f", height=300,
        margin=dict(t=40, b=20),
        yaxis_title="",
    )
    st.plotly_chart(fig_vol, use_container_width=True)

    # Drill-down by category
    st.markdown("---")
    selected_cat = st.selectbox(
        "Select a category for item-level detail:",
        options=[""] + list(prod_agg["product_category"]),
        key="cat_drill",
    )

    if selected_cat:
        cat_df = df[df["product_category"] == selected_cat]
        item_agg = cat_df.groupby("item_desc").agg(
            revenue=("Total Revenue_num", "sum"),
            profit=("Profit_num", "sum"),
            pounds=("Pounds_num", "sum"),
            loads=("po_num", "nunique"),
        ).reset_index()
        item_agg["margin"] = item_agg["profit"] / item_agg["revenue"].where(
            item_agg["revenue"] > 0, 1
        )
        item_agg = item_agg[item_agg["loads"] >= MIN_ORDERS].sort_values("revenue", ascending=False)
        it_display = item_agg.copy()
        it_display.columns = ["Item", "Revenue", "Profit", "Pounds", "Loads", "Margin"]
        it_display["Revenue"] = it_display["Revenue"].apply(format_currency)
        it_display["Profit"] = it_display["Profit"].apply(format_currency)
        it_display["Pounds"] = it_display["Pounds"].apply(format_number)
        it_display["Margin"] = it_display["Margin"].apply(format_pct)
        st.subheader(f"Items in: {selected_cat}")
        st.dataframe(it_display, hide_index=True, use_container_width=True)


# ============================= TAB 4: VENDOR ANALYSIS ======================
with tab4:
    st.header("Vendor Analysis")

    # Vendor summary
    vend_agg = df.groupby("vendor_clean").agg(
        revenue=("Total Revenue_num", "sum"),
        cogs=("Total COGS_num", "sum"),
        profit=("Profit_num", "sum"),
        pounds=("Pounds_num", "sum"),
        loads=("po_num", "nunique"),
    ).reset_index()
    vend_agg["margin"] = vend_agg["profit"] / vend_agg["revenue"].where(
        vend_agg["revenue"] > 0, 1
    )
    vend_agg = vend_agg[vend_agg["loads"] >= MIN_ORDERS].sort_values("revenue", ascending=False)

    # Vendor table
    vd_display = vend_agg[["vendor_clean", "revenue", "profit", "margin", "pounds", "loads"]].copy()
    vd_display.columns = ["Vendor", "Revenue", "Profit", "Margin", "Pounds", "Loads"]
    vd_display["Revenue"] = vd_display["Revenue"].apply(format_currency)
    vd_display["Profit"] = vd_display["Profit"].apply(format_currency)
    vd_display["Margin"] = vd_display["Margin"].apply(format_pct)
    vd_display["Pounds"] = vd_display["Pounds"].apply(format_number)
    st.dataframe(vd_display, hide_index=True, use_container_width=True)

    # Margin comparison
    fig_vend_margin = px.bar(
        vend_agg.sort_values("margin", ascending=True),
        y="vendor_clean", x="margin",
        orientation="h",
        title="Margin by Vendor",
        color="margin",
        color_continuous_scale=["#fc8181", "#f6e05e", "#48bb78"],
    )
    fig_vend_margin.update_layout(
        xaxis_tickformat=".0%", height=300,
        margin=dict(t=40, b=20),
        yaxis_title="",
        coloraxis_showscale=False,
    )
    st.plotly_chart(fig_vend_margin, use_container_width=True)

    # Drill-down by vendor
    st.markdown("---")
    selected_vend = st.selectbox(
        "Select a vendor for detailed view:",
        options=[""] + list(vend_agg["vendor_clean"]),
        key="vend_drill",
    )

    if selected_vend:
        vend_df = df[df["vendor_clean"] == selected_vend]
        st.subheader(f"Detail: {selected_vend}")

        # KPIs
        v_rev = vend_df["Total Revenue_num"].sum()
        v_profit = vend_df["Profit_num"].sum()
        v_margin = v_profit / v_rev if v_rev > 0 else 0
        v_pounds = vend_df["Pounds_num"].sum()

        vc1, vc2, vc3, vc4 = st.columns(4)
        with vc1:
            kpi_card("Revenue", format_currency(v_rev))
        with vc2:
            kpi_card("Profit", format_currency(v_profit))
        with vc3:
            kpi_card("Margin", format_pct(v_margin))
        with vc4:
            kpi_card("Pounds", format_number(v_pounds))

        # Customer distribution for this vendor
        cust_break = vend_df.groupby("customer_clean").agg(
            revenue=("Total Revenue_num", "sum"),
            profit=("Profit_num", "sum"),
            loads=("po_num", "nunique"),
        ).reset_index().sort_values("revenue", ascending=False)
        cust_break["margin"] = cust_break["profit"] / cust_break["revenue"].where(
            cust_break["revenue"] > 0, 1
        )

        col_va, col_vb = st.columns(2)
        with col_va:
            fig_vcust = px.pie(
                cust_break, values="revenue", names="customer_clean",
                title=f"{selected_vend} - Customer Distribution",
                hole=0.45,
            )
            fig_vcust.update_layout(height=300, margin=dict(t=40, b=20))
            st.plotly_chart(fig_vcust, use_container_width=True)

        with col_vb:
            cb_display = cust_break.copy()
            cb_display.columns = ["Customer", "Revenue", "Profit", "Loads", "Margin"]
            cb_display["Revenue"] = cb_display["Revenue"].apply(format_currency)
            cb_display["Profit"] = cb_display["Profit"].apply(format_currency)
            cb_display["Margin"] = cb_display["Margin"].apply(format_pct)
            st.dataframe(cb_display, hide_index=True, use_container_width=True)


# ============================= TAB 5: CARRIER ANALYSIS ====================
with tab5:
    st.header("Carrier Analysis")

    # Summary table
    carrier_agg = df.groupby("carrier").agg(
        revenue=("Total Revenue_num", "sum"),
        cogs=("Total COGS_num", "sum"),
        profit=("Profit_num", "sum"),
        pounds=("Pounds_num", "sum"),
        loads=("po_num", "nunique"),
        freight=("Freight_num", "sum"),
    ).reset_index()
    carrier_agg["margin"] = carrier_agg["profit"] / carrier_agg["revenue"].where(
        carrier_agg["revenue"] > 0, 1
    )
    carrier_agg["avg_rev_per_load"] = carrier_agg["revenue"] / carrier_agg["loads"].where(
        carrier_agg["loads"] > 0, 1
    )
    carrier_agg["freight_pct"] = carrier_agg["freight"] / carrier_agg["revenue"].where(
        carrier_agg["revenue"] > 0, 1
    )
    carrier_agg = carrier_agg[carrier_agg["loads"] >= MIN_ORDERS].sort_values("revenue", ascending=False)

    # Display table
    carr_display = carrier_agg[["carrier", "revenue", "profit", "margin", "pounds", "loads", "freight", "freight_pct"]].copy()
    carr_display.columns = ["Carrier", "Revenue", "Profit", "Margin", "Pounds", "Loads", "Freight", "Freight %"]
    carr_display["Revenue"] = carr_display["Revenue"].apply(format_currency)
    carr_display["Profit"] = carr_display["Profit"].apply(format_currency)
    carr_display["Margin"] = carr_display["Margin"].apply(format_pct)
    carr_display["Pounds"] = carr_display["Pounds"].apply(format_number)
    carr_display["Freight"] = carr_display["Freight"].apply(format_currency)
    carr_display["Freight %"] = carr_display["Freight %"].apply(format_pct)
    st.dataframe(carr_display, hide_index=True, use_container_width=True)

    # Drill-down
    st.markdown("---")
    selected_carrier = st.selectbox(
        "Select a carrier for detailed view:",
        options=[""] + list(carrier_agg["carrier"]),
        key="carrier_drill",
    )

    if selected_carrier:
        carr_df = df[df["carrier"] == selected_carrier]
        st.subheader(f"Detail: {selected_carrier}")

        # KPIs
        cr_rev = carr_df["Total Revenue_num"].sum()
        cr_profit = carr_df["Profit_num"].sum()
        cr_margin = cr_profit / cr_rev if cr_rev > 0 else 0
        cr_freight = carr_df["Freight_num"].sum()

        ck1, ck2, ck3, ck4 = st.columns(4)
        with ck1:
            kpi_card("Revenue", format_currency(cr_rev))
        with ck2:
            kpi_card("Profit", format_currency(cr_profit))
        with ck3:
            kpi_card("Margin", format_pct(cr_margin))
        with ck4:
            kpi_card("Freight", format_currency(cr_freight))

        # Monthly trend + Customer mix
        carr_monthly = carr_df.dropna(subset=["month"]).groupby(
            ["month", "month_label"]
        ).agg(
            revenue=("Total Revenue_num", "sum"),
            profit=("Profit_num", "sum"),
        ).reset_index().sort_values("month")

        col_a, col_b = st.columns(2)
        with col_a:
            if len(carr_monthly) > 0:
                fig_ct = go.Figure()
                fig_ct.add_trace(go.Bar(
                    x=carr_monthly["month_label"], y=carr_monthly["revenue"],
                    name="Revenue", marker_color="#2c5282",
                ))
                fig_ct.add_trace(go.Bar(
                    x=carr_monthly["month_label"], y=carr_monthly["profit"],
                    name="Profit", marker_color="#48bb78",
                ))
                fig_ct.update_layout(
                    title=f"{selected_carrier} - Monthly Trend",
                    barmode="group", height=300,
                    yaxis_tickformat="$,.0f",
                    margin=dict(t=40, b=30),
                )
                st.plotly_chart(fig_ct, use_container_width=True)

        with col_b:
            cust_mix = carr_df.groupby("customer_clean").agg(
                revenue=("Total Revenue_num", "sum"),
            ).reset_index()
            if len(cust_mix) > 0:
                fig_donut = px.pie(
                    cust_mix, values="revenue", names="customer_clean",
                    title=f"{selected_carrier} - Customer Mix",
                    hole=0.45,
                )
                fig_donut.update_layout(height=300, margin=dict(t=40, b=20))
                st.plotly_chart(fig_donut, use_container_width=True)

        # Customer breakdown
        cust_break = carr_df.groupby("customer_clean").agg(
            revenue=("Total Revenue_num", "sum"),
            profit=("Profit_num", "sum"),
            loads=("po_num", "nunique"),
        ).reset_index().sort_values("revenue", ascending=False)
        cust_break["margin"] = cust_break["profit"] / cust_break["revenue"].where(
            cust_break["revenue"] > 0, 1
        )
        cb_disp = cust_break.copy()
        cb_disp.columns = ["Customer", "Revenue", "Profit", "Loads", "Margin"]
        cb_disp["Revenue"] = cb_disp["Revenue"].apply(format_currency)
        cb_disp["Profit"] = cb_disp["Profit"].apply(format_currency)
        cb_disp["Margin"] = cb_disp["Margin"].apply(format_pct)
        st.markdown(f"**Customer Breakdown for {selected_carrier}**")
        st.dataframe(cb_disp, hide_index=True, use_container_width=True)

        # Vendor breakdown
        vend_break = carr_df.groupby("vendor_clean").agg(
            revenue=("Total Revenue_num", "sum"),
            profit=("Profit_num", "sum"),
            loads=("po_num", "nunique"),
        ).reset_index().sort_values("revenue", ascending=False)
        vend_break["margin"] = vend_break["profit"] / vend_break["revenue"].where(
            vend_break["revenue"] > 0, 1
        )
        vb_disp = vend_break.copy()
        vb_disp.columns = ["Vendor", "Revenue", "Profit", "Loads", "Margin"]
        vb_disp["Revenue"] = vb_disp["Revenue"].apply(format_currency)
        vb_disp["Profit"] = vb_disp["Profit"].apply(format_currency)
        vb_disp["Margin"] = vb_disp["Margin"].apply(format_pct)
        st.markdown(f"**Vendor Breakdown for {selected_carrier}**")
        st.dataframe(vb_disp, hide_index=True, use_container_width=True)


# ============================= TAB 6: PERIOD COMPARISON ====================
with tab6:
    st.header("Period Comparison")

    compare_by = st.radio(
        "Compare by:", ["Year", "Quarter", "Month"],
        horizontal=True, key="compare_by",
    )

    # Build period column based on selection
    if compare_by == "Year":
        period_col = "year"
        df_cmp = df.dropna(subset=["year"]).copy()
        df_cmp["_period"] = df_cmp["year"].astype(int).astype(str)
    elif compare_by == "Quarter":
        period_col = "quarter"
        df_cmp = df[df["quarter"] != "Unknown"].copy()
        df_cmp["_period"] = df_cmp["quarter"]
    else:
        period_col = "month_label"
        df_cmp = df.dropna(subset=["month"]).copy()
        df_cmp["_period"] = df_cmp["month_label"]

    # Sort periods chronologically
    if compare_by == "Year":
        periods = sorted(df_cmp["_period"].unique())
    elif compare_by == "Quarter":
        periods = sorted(
            df_cmp["_period"].unique(),
            key=lambda x: (int(x.split()[1]), int(x[1]))
        )
    else:
        periods = sorted(
            df_cmp["_period"].unique(),
            key=lambda x: df_cmp[df_cmp["_period"] == x]["month"].iloc[0]
            if len(df_cmp[df_cmp["_period"] == x]) > 0 else ""
        )

    if len(periods) == 0:
        st.info("No data available for comparison.")
    else:
        # Aggregate by period
        period_agg = df_cmp.groupby("_period").agg(
            revenue=("Total Revenue_num", "sum"),
            profit=("Profit_num", "sum"),
            cogs=("Total COGS_num", "sum"),
            pounds=("Pounds_num", "sum"),
            freight=("Freight_num", "sum"),
            loads=("po_num", "nunique"),
            line_items=("po_num", "count"),
        ).reindex(periods).reset_index()
        period_agg["margin"] = period_agg["profit"] / period_agg["revenue"].where(
            period_agg["revenue"] > 0, 1
        )
        period_agg["rev_per_load"] = period_agg["revenue"] / period_agg["loads"].where(
            period_agg["loads"] > 0, 1
        )

        # --- Side-by-side KPI cards ---
        st.subheader("Key Metrics")
        cols = st.columns(len(periods))
        for i, period in enumerate(periods):
            row = period_agg[period_agg["_period"] == period].iloc[0]
            with cols[i]:
                st.markdown(f"**{period}**")
                kpi_card("Revenue", format_currency(row["revenue"]))
                kpi_card("Profit", format_currency(row["profit"]))
                kpi_card("Margin", format_pct(row["margin"]))
                kpi_card("Pounds", format_number(row["pounds"]))
                kpi_card("Loads", format_number(row["loads"]))
                kpi_card("Avg Rev/Load", format_currency(row["rev_per_load"]))

        st.markdown("---")

        # --- Grouped bar charts ---
        col_ch1, col_ch2 = st.columns(2)
        with col_ch1:
            fig_rev = go.Figure()
            fig_rev.add_trace(go.Bar(
                x=periods, y=period_agg["revenue"],
                name="Revenue", marker_color="#2c5282",
            ))
            fig_rev.add_trace(go.Bar(
                x=periods, y=period_agg["profit"],
                name="Profit", marker_color="#48bb78",
            ))
            fig_rev.update_layout(
                title="Revenue & Profit", barmode="group", height=350,
                yaxis_tickformat="$,.0f", margin=dict(t=40, b=30),
            )
            st.plotly_chart(fig_rev, use_container_width=True)

        with col_ch2:
            fig_mgn = px.bar(
                period_agg, x="_period", y="margin",
                title="Margin Comparison",
                color="margin",
                color_continuous_scale=["#fc8181", "#f6e05e", "#48bb78"],
            )
            fig_mgn.update_layout(
                xaxis_title="", yaxis_tickformat=".1%", height=350,
                margin=dict(t=40, b=30), coloraxis_showscale=False,
            )
            st.plotly_chart(fig_mgn, use_container_width=True)

        # --- Summary table ---
        st.subheader("Summary Table")
        tbl = period_agg[["_period", "revenue", "profit", "margin", "pounds", "loads", "rev_per_load", "freight"]].copy()
        tbl.columns = ["Period", "Revenue", "Profit", "Margin", "Pounds", "Loads", "Avg Rev/Load", "Freight"]
        tbl["Revenue"] = tbl["Revenue"].apply(format_currency)
        tbl["Profit"] = tbl["Profit"].apply(format_currency)
        tbl["Margin"] = tbl["Margin"].apply(format_pct)
        tbl["Pounds"] = tbl["Pounds"].apply(format_number)
        tbl["Avg Rev/Load"] = tbl["Avg Rev/Load"].apply(format_currency)
        tbl["Freight"] = tbl["Freight"].apply(format_currency)
        st.dataframe(tbl, hide_index=True, use_container_width=True)

        # --- Top customers by period ---
        st.markdown("---")
        st.subheader("Top 5 Customers by Period")
        cust_cols = st.columns(len(periods))
        for i, period in enumerate(periods):
            p_df = df_cmp[df_cmp["_period"] == period]
            top_c = p_df.groupby("customer_clean").agg(
                revenue=("Total Revenue_num", "sum"),
                profit=("Profit_num", "sum"),
            ).nlargest(5, "revenue").reset_index()
            top_c["margin"] = top_c["profit"] / top_c["revenue"].where(
                top_c["revenue"] > 0, 1
            )
            with cust_cols[i]:
                st.markdown(f"**{period}**")
                for _, r in top_c.iterrows():
                    st.markdown(
                        f"- **{r['customer_clean']}**: {format_currency(r['revenue'])} "
                        f"({format_pct(r['margin'])})"
                    )
