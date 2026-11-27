"""
GreenSupply Electronics Dashboard Dashboard
Rebuilt in Streamlit from the Power BI report PBA_PROJECT (data: Principles_of_BA.xlsx).

Pages (tabs): KPIs | Warehouses | Deliveries | Margin breakdown
Filters (sidebar): Year, Quarter, Month, Product Category  (like Power BI slicers)
"""
from pathlib import Path

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots

st.set_page_config(page_title="Supply Chain Dashboard", page_icon="📦", layout="wide")

# ----------------------------------------------------------------------------
# SETTINGS you may want to tweak
# ----------------------------------------------------------------------------
PALETTE = ["#2F6DB5", "#F2A33A", "#4FB286", "#D9534F", "#8E6BBF", "#7F8C8D"]
STATUS_COLORS = {"On time": "#4FB286", "Delayed": "#D9534F"}

# Warehouse locations, used for the map
WAREHOUSES = {
    "Barcelona": (41.3851, 2.1734),
    "Hamburg": (53.5511, 9.9937),
    "Milan": (45.4642, 9.1900),
    "Warsaw": (52.2297, 21.0122),
}


# ----------------------------------------------------------------------------
# 1. LOAD DATA
# ----------------------------------------------------------------------------
@st.cache_data
def load_data():
    df = pd.read_csv(Path(__file__).parent / "orders.csv", parse_dates=["Order Date"])
    df["Year"] = df["Order Date"].dt.year
    df["Quarter"] = "Q" + df["Order Date"].dt.quarter.astype(str)
    df["Month"] = df["Order Date"].dt.month_name()
    df["Month No"] = df["Order Date"].dt.month
    df["Year-Quarter"] = df["Year"].astype(str) + " " + df["Quarter"]
    # Same as the Power BI calculated column: Delivery_costs = Holding cost + Shipping cost
    df["Delivery costs"] = df["Holding Cost_c"].fillna(0) + df["Shipping Cost (€)"].fillna(0)
    return df


df = load_data()
ALL_YEARS = [str(y) for y in sorted(df["Year"].unique())]  # keeps year colours consistent


# ----------------------------------------------------------------------------
# 2. SIDEBAR FILTERS (Power BI slicers). Leave a filter empty = show everything.
# ----------------------------------------------------------------------------
st.sidebar.header("Filters")
st.sidebar.caption("Leave a filter empty to include everything.")


def choose(label, options):
    picked = st.sidebar.multiselect(label, options, placeholder="All")
    return picked or options


years = choose("Year", sorted(df["Year"].unique().tolist()))
quarters = choose("Quarter", ["Q1", "Q2", "Q3", "Q4"])
months = choose("Month", df.sort_values("Month No")["Month"].unique().tolist())
products = choose("Product Category", sorted(df["Product Category"].unique().tolist()))

# "base" = every filter except Year. It is used to find the best year (the KPI target).
base = df[
    df["Quarter"].isin(quarters) & df["Month"].isin(months) & df["Product Category"].isin(products)
]
data = base[base["Year"].isin(years)]

st.title("📦 GreenSupply Electronics Dashboard")

if data.empty:
    st.warning("No orders match these filters. Try clearing one of them.")
    st.stop()

st.caption(
    f"{len(data):,} orders  ·  "
    f"{data['Order Date'].min():%d %b %Y} to {data['Order Date'].max():%d %b %Y}  ·  "
    "all money values in €"
)


# ----------------------------------------------------------------------------
# 3. KPI FORMULAS (same logic as your Power BI DAX measures)
# ----------------------------------------------------------------------------
def share(part, whole):
    """Safe division (like DAX DIVIDE): returns NaN instead of crashing on 0."""
    return part / whole if whole else float("nan")


def gross_margin(d):
    # Gross_Margin_Adjusted = (Revenue - COGS - Holding cost - Shipping cost) / Revenue
    revenue = d["Revenue_c"].sum()
    return share(revenue - d["COGS_c"].sum() - d["Delivery costs"].sum(), revenue)


def kpis(d):
    high = d[d["Order Priority"] == "High"]
    return {
        "Gross margin (adjusted)": gross_margin(d),
        "On-time deliveries": share((d["Delivery status"] == "On time").sum(), len(d)),
        "Return rate": share(d["Returned Quantity"].sum(), d["Sales Quantity"].sum()),
        "High-priority late orders": share((high["Delivery status"] == "Delayed").sum(), len(high)),
    }


def margin_by(d, category):
    """Gross margin (adjusted) for each value of `category`, split by year."""
    g = d.groupby([category, "Year"], as_index=False).agg(
        Revenue=("Revenue_c", "sum"),
        COGS=("COGS_c", "sum"),
        Delivery=("Delivery costs", "sum"),
    )
    g["Gross margin"] = (g["Revenue"] - g["COGS"] - g["Delivery"]) / g["Revenue"]
    g["Year"] = g["Year"].astype(str)  # text, so each year gets its own colour
    return g


def show(fig, title, height=380, legend=True):
    """Apply a common look to a chart and display it."""
    fig.update_layout(
        title=dict(text=title, x=0),
        height=height,
        margin=dict(l=10, r=10, t=60, b=10),
        legend_title_text="",
        showlegend=legend,
    )
    st.plotly_chart(fig)


# ----------------------------------------------------------------------------
# 4. PAGES
# ----------------------------------------------------------------------------
tab_kpi, tab_wh, tab_del, tab_margin = st.tabs(
    ["📊 KPIs", "🏭 Warehouses", "🚚 Deliveries", "💶 Margin breakdown"]
)

# ============================== PAGE 1: KPIs ================================
with tab_kpi:
    now = kpis(data)
    # KPI per year (ignoring the Year filter) -> the "best year" is the target, as in Power BI
    by_year = pd.DataFrame({y: kpis(g) for y, g in base.groupby("Year")}).T

    # (card name, is a higher value better?)
    cards = [
        ("Gross margin (adjusted)", True),
        ("On-time deliveries", True),
        ("Return rate", False),
        ("High-priority late orders", False),
    ]
    for col, (name, higher_is_better) in zip(st.columns(4), cards):
        value = now[name]
        best = by_year[name].max() if higher_is_better else by_year[name].min()
        if pd.isna(value) or pd.isna(best):
            col.metric(name, "–")
            continue
        gap = round((round(value, 3) - round(best, 3)) * 100, 1)  # percentage points
        if gap == 0:
            col.metric(name, f"{value:.1%}", "Best year", delta_color="off")
        else:
            colour = "normal" if higher_is_better else "inverse"  # inverse: lower is good
            col.metric(name, f"{value:.1%}", f"{gap:+.1f} pts vs best year", delta_color=colour)

    # --- Revenue, COGS, delivery costs and adjusted profit, with margin line
    q = data.groupby("Year-Quarter", as_index=False).agg(
        Revenue=("Revenue_c", "sum"),
        COGS=("COGS_c", "sum"),
        Delivery=("Delivery costs", "sum"),
        Profit=("Profit Adjusted_c", "sum"),
    )
    q["Margin"] = (q["Revenue"] - q["COGS"] - q["Delivery"]) / q["Revenue"]
    q["COGS %"] = q["COGS"] / q["Revenue"]
    q["Delivery %"] = q["Delivery"] / q["Revenue"]

    fig = make_subplots(specs=[[{"secondary_y": True}]])
    bars = [
        ("Revenue", "Revenue", PALETTE[0]),
        ("COGS", "COGS", PALETTE[1]),
        ("Delivery", "Delivery costs", PALETTE[3]),
        ("Profit", "Adjusted profit", PALETTE[2]),
    ]
    for column, label, colour in bars:
        fig.add_trace(
            go.Bar(x=q["Year-Quarter"], y=q[column], name=label, marker_color=colour),
            secondary_y=False,
        )
    fig.add_trace(
        go.Scatter(
            x=q["Year-Quarter"],
            y=q["Margin"],
            name="Gross margin (adj.)",
            mode="lines+markers",
            line=dict(color="#222222", width=3),
            customdata=q[["COGS %", "Delivery %"]].to_numpy(),
            hovertemplate=(
                "%{x}<br>Gross margin: %{y:.1%}"
                "<br>COGS: %{customdata[0]:.1%} of revenue"
                "<br>Delivery cost: %{customdata[1]:.1%} of revenue<extra></extra>"
            ),
        ),
        secondary_y=True,
    )
    fig.update_xaxes(type="category")
    fig.update_yaxes(tickprefix="€", tickformat="~s", secondary_y=False)
    fig.update_yaxes(tickformat=".0%", showgrid=False, secondary_y=True)
    fig.update_layout(barmode="group")
    show(fig, "Revenue, COGS, delivery costs and adjusted profit (line = gross margin)", height=430)

    left, right = st.columns(2)
    with left:
        g = data.groupby(["Year-Quarter", "Product Category"], as_index=False)["Sales Quantity"].sum()
        fig = px.bar(
            g, x="Year-Quarter", y="Sales Quantity", color="Product Category",
            color_discrete_sequence=PALETTE,
        )
        show(fig, "Sales quantity by product")
    with right:
        g = margin_by(data, "Product Category")
        fig = px.bar(
            g, x="Product Category", y="Gross margin", color="Year", barmode="group",
            color_discrete_sequence=PALETTE, category_orders={"Year": ALL_YEARS},
        )
        fig.update_yaxes(tickformat=".0%")
        show(fig, "Gross margin (adjusted) by product")

# ============================ PAGE 2: WAREHOUSES ============================
with tab_wh:
    left, right = st.columns([1, 1])
    with left:
        w = data.groupby("Warehouse_c", as_index=False)["Revenue_c"].sum()
        w["lat"] = w["Warehouse_c"].map(lambda name: WAREHOUSES[name][0])
        w["lon"] = w["Warehouse_c"].map(lambda name: WAREHOUSES[name][1])
        fig = px.scatter_geo(
            w, lat="lat", lon="lon", size="Revenue_c", size_max=60,
            text="Warehouse_c", hover_name="Warehouse_c",
            hover_data={"lat": False, "lon": False, "Revenue_c": ":,.0f"},
            labels={"Revenue_c": "Revenue (€)"},
            scope="europe", color_discrete_sequence=[PALETTE[0]],
        )
        fig.update_traces(textposition="top center")
        fig.update_geos(
            lataxis_range=[34, 60], lonaxis_range=[-12, 30],
            showcountries=True, countrycolor="#999999", showland=True, landcolor="#EEF1F4",
        )
        show(fig, "Revenue by warehouse", height=620, legend=False)
    with right:
        g = data.groupby(["Customer Region", "Product Category"], as_index=False)["Revenue_c"].sum()
        fig = px.bar(
            g, y="Customer Region", x="Revenue_c", color="Product Category", orientation="h",
            labels={"Revenue_c": "Revenue (€)"}, color_discrete_sequence=PALETTE,
        )
        show(fig, "Revenue by customer region and product category", height=300)

        g = data.groupby(["Warehouse_c", "Carrier"]).size().reset_index(name="Orders")
        fig = px.bar(
            g, y="Warehouse_c", x="Orders", color="Carrier", orientation="h",
            labels={"Warehouse_c": "Warehouse"}, color_discrete_sequence=PALETTE,
        )
        show(fig, "Orders by warehouse and carrier", height=300)

# ============================ PAGE 3: DELIVERIES ============================
with tab_del:
    left, right = st.columns(2)
    with left:
        st.markdown("**Returns by reason** (units returned per year)")
        pivot = data.pivot_table(
            index="Year", columns="Return Reason", values="Returned Quantity",
            aggfunc="sum", fill_value=0, margins=True, margins_name="Total",
        )
        pivot.index = pivot.index.astype(str)
        st.dataframe(pivot)

        g = data.groupby(["Carrier", "Return Reason"]).size().reset_index(name="Orders")
        fig = px.bar(
            g, y="Carrier", x="Orders", color="Return Reason", orientation="h",
            color_discrete_sequence=PALETTE,
        )
        show(fig, "Returns by carrier (number of orders)", height=320)
    with right:
        g = data.groupby(["Carrier", "Delivery status"]).size().reset_index(name="Orders")
        fig = px.bar(
            g, y="Carrier", x="Orders", color="Delivery status", orientation="h",
            color_discrete_map=STATUS_COLORS,
        )
        show(fig, "Delivery status by carrier", height=300)

        emissions = "Estimated Transport Emissions (kg CO₂e)"
        g = data.groupby("Carrier", as_index=False)[emissions].sum()
        fig = px.bar(
            g, x="Carrier", y=emissions, labels={emissions: "kg CO₂e"},
            color_discrete_sequence=[PALETTE[2]],
        )
        show(fig, "Estimated transport emissions (kg CO₂e) by carrier", height=340, legend=False)

# ========================= PAGE 4: MARGIN BREAKDOWN =========================
with tab_margin:
    st.caption("Gross margin (adjusted) = (Revenue - COGS - holding cost - shipping cost) / Revenue")
    breakdowns = [
        ("Warehouse_c", "Gross margin (adjusted) by warehouse"),
        ("Customer Region", "Gross margin (adjusted) by region"),
        ("Delivery status", "Gross margin (adjusted) by delivery status"),
    ]
    for i, (col, (category, title)) in enumerate(zip(st.columns(3), breakdowns)):
        with col:
            g = margin_by(data, category)
            fig = px.bar(
                g, x=category, y="Gross margin", color="Year", barmode="group",
                color_discrete_sequence=PALETTE, category_orders={"Year": ALL_YEARS},
                labels={"Warehouse_c": "Warehouse"},
            )
            fig.update_yaxes(tickformat=".0%")
            show(fig, title, height=420, legend=(i == len(breakdowns) - 1))  # one shared legend

# ----------------------------------------------------------------------------
with st.expander("Show the underlying data"):
    st.dataframe(data.drop(columns=["Month No", "Year-Quarter"]))
st.caption("Source: Principles_of_BA.xlsx, Orders sheet (cleaned columns). Rebuilt from the Power BI report.")
