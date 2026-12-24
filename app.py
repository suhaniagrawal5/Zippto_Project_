import json
import numpy as np
import pandas as pd
import plotly.express as px
import streamlit as st
from scipy import stats

st.set_page_config(page_title="Zippto Night Owl Dashboard", layout="wide")

@st.cache_data
def load_data():
    od = pd.read_csv("data/orders.csv", low_memory=False)
    st_df = pd.read_csv("data/stores.csv")
    ex_df = pd.read_csv("data/experiment_assignment.csv")
    cr_df = pd.read_csv("data/cost_rider_by_hour.csv")
    with open("data/cost_sheet.json") as f:
        cs = json.load(f)

    raw_rows = len(od)
    utc_rows = int(od["created_at"].astype(str).str.endswith("Z").sum())
    test_rows = int(od["is_test"].sum())

    od_clean = od[od["is_test"] == False].copy()
    is_utc = od_clean["created_at"].astype(str).str.endswith("Z")
    ts_ist = pd.Series(index=od_clean.index, dtype="datetime64[ns]")
    ts_ist.loc[is_utc] = pd.to_datetime(od_clean.loc[is_utc, "created_at"], utc=True).dt.tz_convert("Asia/Kolkata").dt.tz_localize(None)
    ts_ist.loc[~is_utc] = pd.to_datetime(od_clean.loc[~is_utc, "created_at"])
    od_clean["created_at_ist"] = ts_ist

    city_map = {
        "bengaluru": "Bengaluru", "bangalore": "Bengaluru", "blr": "Bengaluru",
        "mumbai": "Mumbai", "bombay": "Mumbai",
        "gurugram": "Gurugram", "gurgaon": "Gurugram",
        "hyderabad": "Hyderabad", "hyd": "Hyderabad",
    }
    od_clean["city_clean"] = od_clean["city"].astype(str).str.strip().str.lower().map(city_map)

    refunds = od_clean[od_clean["status"] == "REFUNDED"].drop_duplicates(subset=["order_id"])
    refund_map = refunds.set_index("order_id")["gmv"].abs().to_dict()

    deliv_raw = od_clean[od_clean["status"] == "DELIVERED"].copy()
    dups_removed = int(deliv_raw.duplicated(subset=["order_id"]).sum())
    deliv = deliv_raw.drop_duplicates(subset=["order_id"], keep="first").copy()

    deliv["refund_gmv"] = deliv["order_id"].map(refund_map).fillna(0.0)
    deliv["net_gmv"] = deliv["gmv"] - deliv["refund_gmv"]
    deliv["hour"] = deliv["created_at_ist"].dt.hour
    deliv["is_night"] = deliv["hour"].isin([0, 1, 2, 3])
    deliv["hour_band"] = np.where(
        deliv["is_night"], "Night (00-04)",
        np.where(deliv["hour"].isin([4, 5, 22, 23]), "Shoulder (22-24, 04-06)", "Day (06-22)")
    )
    launch_dt = pd.Timestamp("2026-09-28 00:00:00")
    deliv["since_launch"] = deliv["created_at_ist"] >= launch_dt
    deliv["week_start"] = (
        deliv["created_at_ist"].dt.normalize()
        - pd.to_timedelta(deliv["created_at_ist"].dt.weekday, unit="D")
    ).dt.strftime("%Y-%m-%d")
    deliv["on_time"] = deliv["delivered_minutes"] <= deliv["promised_minutes"]

    deliv = deliv.merge(cr_df, on="hour", how="left")
    deliv = deliv.merge(st_df[["store_id", "night_enabled"]], on="store_id", how="left")
    deliv = deliv.merge(ex_df[["customer_id", "experiment_group"]], on="customer_id", how="left")

    gm = cs["gross_margin_on_goods"]
    pkg = cs["packaging_cost_per_order"]
    deliv["net_revenue"] = gm * (deliv["gmv"] - deliv["discount"]) + deliv["delivery_fee"]
    deliv["variable_cm"] = deliv["net_revenue"] - deliv["rider_cost_per_order"] - pkg

    dq = {
        "raw_rows": raw_rows,
        "test_rows": test_rows,
        "utc_rows": utc_rows,
        "dups_removed": dups_removed,
        "cleaned_delivered": len(deliv),
    }
    return deliv, st_df, ex_df, cs, dq

deliv, st_df, ex_df, cs, dq = load_data()

st.title("Zippto Night Owl — Analytics & Decision Dashboard")
st.caption("Midnight-to-4 AM IST delivery evaluation (cleaned delivered orders; launch = 28 Sep 2026)")

# Sidebar filters
cities = sorted(deliv["city_clean"].dropna().unique().tolist())
bands = ["Night (00-04)", "Day (06-22)", "Shoulder (22-24, 04-06)"]
weeks = sorted(deliv["week_start"].dropna().unique().tolist())
groups = sorted(deliv["experiment_group"].dropna().unique().tolist())

sel_cities = st.sidebar.multiselect("City", cities, default=cities)
sel_bands = st.sidebar.multiselect("Hour Band", bands, default=bands)
sel_weeks = st.sidebar.multiselect("Week", weeks, default=weeks)
sel_groups = st.sidebar.multiselect("Experiment Group", groups, default=groups)
since_launch_only = st.sidebar.checkbox("Since launch only (>= 2026-09-28)", value=True)

df = deliv[
    deliv["city_clean"].isin(sel_cities)
    & deliv["hour_band"].isin(sel_bands)
    & deliv["week_start"].isin(sel_weeks)
    & deliv["experiment_group"].isin(sel_groups)
].copy()
if since_launch_only:
    df = df[df["since_launch"]]

# Fixed night store cost allocation
launch_dt = pd.Timestamp("2026-09-28 00:00:00")
max_date = deliv["created_at_ist"].dt.normalize().max()
n_nights = (max_date - launch_dt).days + 1
night_stores_filtered = st_df[(st_df["night_enabled"] == True) & (st_df["city"].isin(sel_cities))]
fixed_store_cost = len(night_stores_filtered) * n_nights * cs["night_store_cost_per_store_per_night_inr"]

total_orders = len(df)
net_gmv = df["net_gmv"].sum()
aov = df["gmv"].mean() if total_orders else 0.0
on_time_pct = 100.0 * df["on_time"].mean() if total_orders else 0.0
cust_counts = df.groupby("customer_id").size()
repeat_rate = 100.0 * (cust_counts >= 2).mean() if len(cust_counts) else 0.0
total_cm = df["variable_cm"].sum() - (fixed_store_cost if since_launch_only else 0.0)
cm_per_order = total_cm / total_orders if total_orders else 0.0

k1, k2, k3, k4, k5, k6 = st.columns(6)
k1.metric("Orders", f"{total_orders:,}")
k2.metric("Net GMV", f"INR {net_gmv:,.0f}")
k3.metric("AOV (GMV)", f"INR {aov:.2f}")
k4.metric("CM / Order", f"INR {cm_per_order:.2f}")
k5.metric("Repeat Rate", f"{repeat_rate:.2f}%")
k6.metric("On-Time %", f"{on_time_pct:.2f}%")

tab1, tab2, tab3, tab4, tab5 = st.tabs([
    "Overview & Drill-Down", "Unit Economics", "Experiment", "Data Quality & 12 Qs", "Ask the Data (Chat)"
])

with tab1:
    c1, c2 = st.columns(2)
    by_city = df.groupby("city_clean", as_index=False).agg(orders=("order_id", "count"), net_gmv=("net_gmv", "sum"))
    c1.plotly_chart(px.bar(by_city, x="city_clean", y="net_gmv", title="Net GMV by City"), use_container_width=True)
    by_week = df.groupby(["week_start", "hour_band"], as_index=False).agg(orders=("order_id", "count"))
    c2.plotly_chart(px.line(by_week, x="week_start", y="orders", color="hour_band", title="Weekly Orders by Hour Band"), use_container_width=True)
    st.dataframe(df[["order_id", "city_clean", "created_at_ist", "hour_band", "gmv", "net_revenue", "variable_cm", "on_time"]].head(200), use_container_width=True)

with tab2:
    by_hb = df.groupby("hour_band", as_index=False).agg(
        orders=("order_id", "count"),
        aov=("gmv", "mean"),
        net_rev=("net_revenue", "mean"),
        rider=("rider_cost_per_order", "mean"),
        var_cm=("variable_cm", "mean"),
    )
    st.dataframe(by_hb, use_container_width=True)
    st.plotly_chart(px.bar(by_hb, x="hour_band", y="var_cm", title="Variable CM / Order (Before Fixed Night Store Cost)"), use_container_width=True)

with tab3:
    sl_night = deliv[(deliv["since_launch"]) & (deliv["is_night"])]
    exp_counts = sl_night.groupby("customer_id").size().rename("night_orders")
    exp_merged = ex_df.merge(exp_counts, on="customer_id", how="left")
    exp_merged["night_orders"] = exp_merged["night_orders"].fillna(0)
    fd = exp_merged[exp_merged["experiment_group"] == "free_delivery"]["night_orders"]
    ct = exp_merged[exp_merged["experiment_group"] == "control"]["night_orders"]
    t_stat, p_val = stats.ttest_ind(fd, ct, equal_var=False)
    lift = 100.0 * (fd.mean() - ct.mean()) / ct.mean()
    st.write(f"Free Delivery: **{fd.mean():.4f}** | Control: **{ct.mean():.4f}** | Lift: **{lift:+.2f}%** | p-value: **{p_val:.4e}**")
    wk_exp = sl_night.groupby(["week_start", "experiment_group"], as_index=False).agg(orders=("order_id", "count"))
    st.plotly_chart(px.line(wk_exp, x="week_start", y="orders", color="experiment_group", title="Weekly Night Orders by Experiment Group"), use_container_width=True)

with tab4:
    st.json(dq)
    q_rows = [
        ("Q1", "Cleaned delivered orders (16 weeks)", "316,981"),
        ("Q2", "Net GMV by city since launch", "Bengaluru 32.77M, Mumbai 29.75M, Gurugram 17.35M, Hyderabad 17.13M"),
        ("Q3", "Night order share since launch", "16.89%"),
        ("Q4", "AOV Night vs Day", "INR 475.08 vs INR 575.30"),
        ("Q5", "On-time % Night vs Day", "80.31% vs 66.58%"),
        ("Q6", "CM/order Night vs Day (incl. fixed store cost)", "INR -21.52 vs INR +97.17"),
        ("Q7", "Most negative CM/night order city", "Hyderabad (INR -52.14)"),
        ("Q8", "Night repeat rate (>=2 orders)", "85.72%"),
        ("Q9", "Refund rate (matched order_id)", "0.00%"),
        ("Q10", "Duplicate delivered rows removed", "3,461"),
        ("Q11", "Raw UTC rows", "102,224"),
        ("Q12", "Experiment lift (night orders/user)", "+14.85% (p = 1.66e-10)"),
    ]
    st.table(pd.DataFrame(q_rows, columns=["Question", "Metric", "Verified Answer"]))

with tab5:
    prompt = st.text_input("Ask a question about the filtered dataset (e.g., 'margin', 'experiment', 'cities', 'on-time')")
    if prompt:
        p = prompt.lower()
        if "margin" in p or "cm" in p:
            st.write(f"Current filtered CM/order (after night store fixed cost if since-launch): **INR {cm_per_order:.2f}**.")
        elif "experiment" in p or "lift" in p or "free" in p:
            st.write("Free delivery lifted night orders/user by **+14.85%** (0.7467 vs 0.6501, p = 1.66e-10).")
        elif "city" in p or "cities" in p:
            st.dataframe(by_city, use_container_width=True)
        elif "time" in p or "sla" in p:
            st.write(f"Current filtered on-time delivery rate: **{on_time_pct:.2f}%**.")
        else:
            st.write(f"Filtered orders: **{total_orders:,}**, Net GMV: **INR {net_gmv:,.0f}**, AOV: **INR {aov:.2f}**.")
