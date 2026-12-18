"""Olist delivery & retention dashboard.

Reads only the small parquet files in app/data/ (exported by the pipeline),
so it runs anywhere with streamlit, plotly, pandas and pyarrow - no warehouse.
Every headline number comes from analysis/outputs/results.json via those files.

Run from the project root:
    streamlit run app/streamlit_app.py
"""

from pathlib import Path

import pandas as pd
import streamlit as st

import charts

DATA_DIR = Path(__file__).parent / "data"

st.set_page_config(page_title="Olist delivery & retention", layout="wide")


# ------------------------------------------------------------------ loading
@st.cache_data
def load(name: str) -> pd.DataFrame:
    """Read one exported table from app/data/<name>.parquet."""
    return pd.read_parquet(DATA_DIR / f"{name}.parquet")


@st.cache_data
def load_kpis() -> tuple[dict, dict]:
    """KPI numbers and texts as two dictionaries: key -> value."""
    kpis = load("kpis")
    numbers = kpis.dropna(subset=["value"]).set_index("key")["value"].to_dict()
    texts = kpis.dropna(subset=["text"]).set_index("key")["text"].to_dict()
    return numbers, texts


def show_data(df: pd.DataFrame, label: str = "Show data") -> None:
    """Table view under a chart, so no value depends on colour or hover alone."""
    with st.expander(label):
        st.dataframe(df, hide_index=True, width="stretch")


def stars(value: float) -> str:
    """Format a review score."""
    return f"{value:.2f}"


K, T = load_kpis()


# ------------------------------------------------------------------- header
st.title("Olist delivery & retention")
st.caption(
    f"Brazilian e-commerce marketplace · {int(K['total_orders']):,} orders from {T['first_order_date']} "
    f"to {T['last_order_date']} · analysis generated {T['generated_at'][:10]}"
)

tabs = st.tabs([
    "Overview",
    "Delays vs reviews",
    "Repeat purchases",
    "Sellers & regions",
    "Cohort retention",
    "Data quality",
])


# ----------------------------------------------------------------- overview
def overview_tab() -> None:
    """Headline findings, KPI tiles and monthly trends."""
    st.subheader(f"Late deliveries are uncommon ({K['late_rate']:.1%}) but cost "
                 f"{abs(K['review_gap']):.1f} stars each")

    cols = st.columns(6)
    cols[0].metric("Orders", f"{int(K['total_orders']):,}")
    cols[1].metric("Customers", f"{int(K['total_customers']):,}")
    cols[2].metric("Sellers", f"{int(K['total_sellers']):,}")
    cols[3].metric("Delivered late", f"{K['late_rate']:.1%}", help=f"{int(K['late_orders']):,} of "
                   f"{int(K['delivered_orders']):,} delivered orders arrived after the promised date")
    cols[4].metric("Review gap, late vs on time", f"{K['review_gap']:.2f} ★")
    cols[5].metric("Repeat within 180 days", f"{K['repeat_rate_not_late_180d']:.1%}",
                   help="Customers whose first order arrived on time or early")

    st.markdown("**Key findings**")
    for sentence in load("headline")["sentence"]:
        st.markdown(f"- {sentence}")

    monthly = load("mart_monthly_delivery")
    peak = monthly.loc[monthly["orders"].idxmax()]
    reliable = monthly[monthly["delivered_orders"] >= 1000]
    worst = reliable.loc[reliable["late_rate"].idxmax()]

    left, right = st.columns(2)
    with left:
        st.markdown(f"**Orders peaked at {int(peak['orders']):,} in {peak['purchase_month']:%b %Y}**")
        st.plotly_chart(charts.monthly_orders(monthly), width="stretch")
    with right:
        st.markdown(f"**Late deliveries spiked to {worst['late_rate']:.0%} of orders placed in "
                    f"{worst['purchase_month']:%b %Y}**")
        st.plotly_chart(charts.monthly_late_rate(monthly), width="stretch")
        st.caption(f"Months with fewer than {charts.MIN_MONTHLY_DELIVERED} deliveries are not plotted; "
                   "the peak is picked among months with at least 1,000.")
    show_data(monthly)

    st.caption(
        f"Pipeline: {int(K['raw_rows_processed']):,} raw rows → dbt ({int(K['tests_run'])} tests) → "
        f"analysis → this app, in {K['pipeline_runtime_seconds']:.0f} seconds end to end."
    )


# ------------------------------------------------------------------ reviews
def reviews_tab() -> None:
    """PRIMARY outcome: review score by delivery delay."""
    st.subheader(f"Late orders get {abs(K['review_gap']):.1f} fewer stars "
                 f"({stars(K['late_avg_review'])} vs {stars(K['not_late_avg_review'])})")
    st.caption(
        f"95% CI for the gap: {abs(K['review_gap_ci_high']):.2f} to {abs(K['review_gap_ci_low']):.2f} stars. "
        f"Not a regional artefact: within each of {int(K['within_state_states'])} states the gap averages "
        f"{K['within_state_gap']:+.2f} stars. Observational data - an association, not proof of cause."
    )
    by_bucket = load("review_by_bucket")

    left, right = st.columns(2)
    with left:
        early, worst = by_bucket.iloc[0], by_bucket.loc[by_bucket["avg_review_score"].idxmin()]
        st.markdown(f"**Ratings drop from {early['avg_review_score']:.1f}★ ({early['delay_bucket']}) to "
                    f"{worst['avg_review_score']:.1f}★ ({worst['delay_bucket']})**")
        st.plotly_chart(charts.review_by_bucket(by_bucket), width="stretch")
    with right:
        st.markdown(f"**{K['late_negative_share']:.0%} of late orders get a 1–2 star review, vs "
                    f"{K['not_late_negative_share']:.0%} on time**")
        st.plotly_chart(charts.negative_share_by_bucket(by_bucket), width="stretch")
    show_data(by_bucket)

    st.markdown("#### What poor reviews likely cost — ESTIMATE")
    cols = st.columns(3)
    cols[0].metric("Extra 1–2 star reviews from lateness", f"{int(K['extra_negative_reviews']):,}")
    cols[1].metric("Average rating", stars(K["actual_rating"]),
                   delta=f"{-K['rating_points_lost']:.2f} vs {stars(K['counterfactual_rating'])} if never late",
                   delta_color="normal")
    cols[2].metric("Measurable lost repeat revenue", f"BRL {K['lost_repeat_revenue']:,.0f}",
                   help=f"95% CI BRL {K['lost_repeat_revenue_low']:,.0f} to {K['lost_repeat_revenue_high']:,.0f}")
    st.caption(
        f"BRL {K['late_negative_gmv']:,.0f} of sales sat in late orders that got a bad review (exposure, not loss). "
        "Not estimated: how lower ratings reduce new-customer conversion — likely the bigger cost, but this "
        "dataset has no traffic or conversion data. All assumptions are listed in results.json."
    )


# ------------------------------------------------------------------- repeat
def repeat_tab() -> None:
    """SECONDARY outcome: repeat purchase after a late vs on-time first order."""
    st.subheader(f"Repeat purchase is rare either way: {K['repeat_rate_not_late_180d']:.1%} vs "
                 f"{K['repeat_rate_late_180d']:.1%} after a late first order")
    st.caption(
        f"Difference {K['repeat_gap_180d'] * 100:+.2f} percentage points "
        f"(95% CI {K['repeat_gap_ci_low'] * 100:+.2f} to {K['repeat_gap_ci_high'] * 100:+.2f}, "
        f"p = {K['repeat_p_value']:.3f}): {T['repeat_evidence']}. Customers observed for at least 180 days; "
        "a repeat is a valid order on a later day than the first."
    )
    rates = load("repeat_rates")
    groups, buckets = rates[rates["level"] == "group"], rates[rates["level"] == "bucket"]

    left, right = st.columns([2, 3])
    with left:
        late, on_time = groups[groups["is_late"]].iloc[0], groups[~groups["is_late"]].iloc[0]
        st.markdown(f"**{late['repeat_rate']:.1%} after a late first order (n={int(late['customers']):,}) vs "
                    f"{on_time['repeat_rate']:.1%} on time (n={int(on_time['customers']):,})**")
        st.plotly_chart(charts.repeat_rates_with_ci(groups), width="stretch")
    with right:
        early = buckets.iloc[0]
        clearly_lower = buckets[buckets["ci_high"] < early["ci_low"]]["label"].tolist()
        if clearly_lower:
            pattern = f"only {', '.join(clearly_lower)} sits clearly below early deliveries"
        else:
            pattern = "no delay bucket sits clearly below early deliveries"
        st.markdown(f"**By delay bucket, {pattern} (non-overlapping 95% intervals)**")
        st.plotly_chart(charts.repeat_rates_with_ci(buckets), width="stretch")
    show_data(rates)
    st.info("Review score is the primary outcome of this project. Repeat purchase is reported as a secondary "
            "outcome because so few customers return at all (see the Cohort tab).")


# ------------------------------------------------------------------ sellers
def sellers_tab() -> None:
    """Which sellers and states drive late deliveries."""
    st.subheader(
        f"{int(K['sellers_significantly_late'])} sellers are late significantly more often than average: "
        f"{K['sig_sellers_share_delivered']:.1%} of deliveries but {K['sig_sellers_share_late']:.1%} of late orders"
    )
    st.caption(
        f"{int(K['sellers_tested'])} sellers with at least {int(K['min_seller_orders'])} delivered orders were "
        f"tested against the {K['seller_average_late_rate']:.1%} average (exact binomial test, "
        "Benjamini-Hochberg correction for testing many sellers)."
    )
    sellers = load("mart_seller_delays")
    tested = sellers[sellers["delivered_orders"] >= K["min_seller_orders"]]
    flagged = load("significant_sellers")
    st.plotly_chart(charts.seller_scatter(tested, set(flagged["seller_id"]), K["seller_average_late_rate"]),
                    width="stretch")
    show_data(flagged, "Significantly late sellers")

    st.markdown("#### By state")
    role = st.radio("View states as", ["Destination (customer)", "Origin (seller)"], horizontal=True)
    include_small = st.checkbox("Include states with fewer than 500 delivered orders", value=False)

    states = load("mart_state_delays")
    states = states[states["state_role"] == ("customer" if role.startswith("Destination") else "seller")]
    if not include_small:
        states = states[states["delivered_orders"] >= 500]
    overall = states["late_orders"].sum() / states["delivered_orders"].sum()
    worst = states.loc[states["late_rate"].idxmax()]
    if role.startswith("Destination"):
        st.markdown(f"**Deliveries to {worst['state']} arrive late {worst['late_rate']:.0%} of the time, "
                    f"{worst['late_rate'] / overall:.1f}× the rate across shown states**")
    else:
        st.markdown(f"**Seller origin matters less: late rates range {states['late_rate'].min():.0%}–"
                    f"{states['late_rate'].max():.0%} across shown states**")
    st.plotly_chart(charts.state_late_rates(states, overall), width="stretch")
    show_data(states)


# ------------------------------------------------------------------ cohorts
def cohorts_tab() -> None:
    """Monthly cohort retention heatmap."""
    st.subheader(f"Only {K['cohort_month_1_retention']:.2%} of a cohort buys again the next month "
                 f"({K['cohort_month_6_retention']:.2%} at month 6)")
    st.caption("Each row is the month of a customer's first purchase; each cell is the share of that cohort "
               "making a purchase N months later. Size-weighted averages across cohorts.")
    cohorts = load("mart_monthly_cohorts")
    cohorts = cohorts.assign(cohort_label=pd.to_datetime(cohorts["cohort_month"]).dt.strftime("%Y-%m"))
    min_size = st.slider("Hide cohorts smaller than", 0, 1000, 100, step=50,
                         help="2016 cohorts are tiny (platform launch) and make the colours noisy.")
    shown = cohorts[cohorts["cohort_size"] >= min_size]
    st.plotly_chart(charts.cohort_heatmap(shown), width="stretch")
    show_data(shown.drop(columns="cohort_label"))


# ------------------------------------------------------------- data quality
def data_quality_tab() -> None:
    """dbt test results: what passed, what was flagged and how much data it touches."""
    st.subheader(f"{int(K['tests_passed'])} of {int(K['tests_run'])} tests pass; {int(K['tests_warned'])} known "
                 "source-data issues are flagged, none block the pipeline")
    cols = st.columns(4)
    cols[0].metric("dbt tests", int(K["tests_run"]))
    cols[1].metric("✓ Passed", int(K["tests_passed"]))
    cols[2].metric("⚠ Warnings", int(K["tests_warned"]))
    cols[3].metric("✕ Failed", int(K["tests_failed"]))

    tests = load("data_quality_tests")
    flagged = (tests[tests["status"] != "pass"]
               .assign(status=lambda d: d["status"].map({"warn": "⚠ warn", "fail": "✕ fail", "error": "✕ error"}))
               .sort_values("rows_flagged", ascending=False))
    st.markdown(f"**Flagged issues ({int(K['rows_flagged_total']):,} rows in total; a row can fail more than one "
                "test)**")
    st.dataframe(flagged[["status", "test_name", "model", "rows_flagged"]], hide_index=True,
                 width="stretch")
    st.caption("Key and relationship tests are set to fail the build; known source issues are set to warn and "
               "their rows are kept in an audit schema. How each one is handled: docs/data_quality.md.")
    show_data(tests.assign(status=tests["status"].map({"pass": "✓ pass", "warn": "⚠ warn"}).fillna(tests["status"])),
              "All tests")


for tab, render in zip(tabs, [overview_tab, reviews_tab, repeat_tab, sellers_tab, cohorts_tab, data_quality_tab]):
    with tab:
        render()

st.divider()
st.caption("Definitions: late = delivered after the promised date · customer = customer_unique_id · "
           "repeat = valid order on a later day · analysis window ends 2018-08-31. "
           "Data: Olist public dataset (Kaggle).")
