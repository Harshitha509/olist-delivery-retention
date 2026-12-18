"""Plotly figure builders for the dashboard. One function per chart.

Colour rules (validated with a colour-vision-deficiency checker):
  - BLUE  = on time or early, ORANGE = late. Used the same way in every tab.
  - GREY  = "everything else" when one group is highlighted.
  - The cohort heatmap uses a single-hue blue ramp (light = low, dark = high).
Orange is slightly under 3:1 contrast on white, so every chart in the app
also has a data table underneath (the "Show data" expanders).
"""

import pandas as pd
import plotly.graph_objects as go

BLUE = "#257de0"
ORANGE = "#f47230"
GREY = "#b4b4b4"
INK = "#191919"
INK_SECONDARY = "#666666"
GRID = "#ececec"
MIN_MONTHLY_DELIVERED = 100  # months with fewer deliveries give meaningless late rates
SEQUENTIAL_BLUES = ["#eef5fe", "#cce3fd", "#9dc8f7", "#6aabf1", "#338ced", "#2370cd", "#1757ac", "#0e3d7e"]

ON_TIME_LABEL = "On time or early"
LATE_LABEL = "Late"


def _style(fig: go.Figure, height: int = 380, y_title: str = "", x_title: str = "") -> go.Figure:
    """Shared look: white surface, hairline grid, thin marks, legend on top."""
    fig.update_layout(
        height=height,
        margin=dict(l=10, r=10, t=30, b=10),
        plot_bgcolor="white",
        paper_bgcolor="white",
        font=dict(color=INK, size=13),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0, title=None),
        barcornerradius=4,
        bargap=0.35,
        hoverlabel=dict(bgcolor="white", font_color=INK),
    )
    fig.update_xaxes(title=x_title, showgrid=False, linecolor=GRID, tickfont_color=INK_SECONDARY)
    fig.update_yaxes(title=y_title, gridcolor=GRID, zeroline=False, linecolor=GRID, tickfont_color=INK_SECONDARY)
    return fig


def _late_split(df: pd.DataFrame) -> list[tuple[str, str, pd.DataFrame]]:
    """Split rows into the two groups, each with its label and colour."""
    return [
        (ON_TIME_LABEL, BLUE, df[~df["is_late"]]),
        (LATE_LABEL, ORANGE, df[df["is_late"]]),
    ]


# ---------------------------------------------------------------- overview
def monthly_orders(monthly: pd.DataFrame) -> go.Figure:
    """Orders placed per month (one series, so no legend)."""
    fig = go.Figure(go.Scatter(
        x=monthly["purchase_month"], y=monthly["orders"], mode="lines+markers",
        line=dict(color=BLUE, width=2), marker=dict(size=8, color=BLUE, line=dict(color="white", width=2)),
        hovertemplate="%{x|%b %Y}<br>%{y:,} orders<extra></extra>",
    ))
    return _style(fig, height=300, y_title="Orders")


def monthly_late_rate(monthly: pd.DataFrame) -> go.Figure:
    """Share of delivered orders that arrived late, per month (separate chart: no dual axis).

    Months with fewer than MIN_MONTHLY_DELIVERED deliveries are left out: in
    Sept 2016 a single late order would show as a 100% late rate.
    """
    monthly = monthly[monthly["delivered_orders"] >= MIN_MONTHLY_DELIVERED]
    fig = go.Figure(go.Scatter(
        x=monthly["purchase_month"], y=monthly["late_rate"], mode="lines+markers",
        line=dict(color=ORANGE, width=2), marker=dict(size=8, color=ORANGE, line=dict(color="white", width=2)),
        customdata=monthly[["late_orders", "delivered_orders"]],
        hovertemplate="%{x|%b %Y}<br>%{y:.1%} late<br>%{customdata[0]:,} of %{customdata[1]:,} delivered"
                      "<extra></extra>",
    ))
    fig = _style(fig, height=300, y_title="Late rate")
    fig.update_yaxes(tickformat=".0%", rangemode="tozero")
    return fig


# ----------------------------------------------------------------- reviews
def review_by_bucket(df: pd.DataFrame) -> go.Figure:
    """Average review score per delay bucket with 95% CI error bars."""
    fig = go.Figure()
    for label, colour, part in _late_split(df):
        fig.add_trace(go.Bar(
            name=label, x=part["delay_bucket"], y=part["avg_review_score"], marker_color=colour,
            error_y=dict(type="data", symmetric=False, color=INK_SECONDARY, thickness=1.5, width=6,
                         array=part["ci_high"] - part["avg_review_score"],
                         arrayminus=part["avg_review_score"] - part["ci_low"]),
            customdata=part[["reviewed_orders", "ci_low", "ci_high"]],
            hovertemplate="%{x}<br>%{y:.2f} stars (95% CI %{customdata[1]:.2f}–%{customdata[2]:.2f})"
                          "<br>%{customdata[0]:,} reviews<extra></extra>",
        ))
    fig = _style(fig, y_title="Average review (1–5 stars)")
    fig.update_yaxes(range=[0, 5])
    fig.update_xaxes(categoryorder="array", categoryarray=df["delay_bucket"].tolist())
    return fig


def negative_share_by_bucket(df: pd.DataFrame) -> go.Figure:
    """Share of 1–2 star reviews per delay bucket."""
    fig = go.Figure()
    for label, colour, part in _late_split(df):
        fig.add_trace(go.Bar(
            name=label, x=part["delay_bucket"], y=part["share_negative"], marker_color=colour,
            customdata=part[["reviewed_orders"]],
            hovertemplate="%{x}<br>%{y:.1%} rated 1–2 stars<br>%{customdata[0]:,} reviews<extra></extra>",
        ))
    fig = _style(fig, y_title="Share of 1–2 star reviews")
    fig.update_yaxes(tickformat=".0%", range=[0, 1])
    fig.update_xaxes(categoryorder="array", categoryarray=df["delay_bucket"].tolist())
    return fig


# ------------------------------------------------------------------ repeat
def repeat_rates_with_ci(df: pd.DataFrame) -> go.Figure:
    """Repeat rate as a dot with its 95% CI whisker, so sample size is visible as width."""
    fig = go.Figure()
    for label, colour, part in _late_split(df):
        fig.add_trace(go.Scatter(
            name=label, x=part["label"], y=part["repeat_rate"], mode="markers",
            marker=dict(size=12, color=colour, line=dict(color="white", width=2)),
            error_y=dict(type="data", symmetric=False, color=colour, thickness=2, width=8,
                         array=part["ci_high"] - part["repeat_rate"],
                         arrayminus=part["repeat_rate"] - part["ci_low"]),
            customdata=part[["repeat_customers", "customers", "ci_low", "ci_high"]],
            hovertemplate="%{x}<br>%{y:.2%} bought again within 180 days"
                          "<br>95% CI %{customdata[2]:.2%}–%{customdata[3]:.2%}"
                          "<br>%{customdata[0]:,} of %{customdata[1]:,} customers<extra></extra>",
        ))
    fig = _style(fig, y_title="Repeat within 180 days")
    fig.update_yaxes(tickformat=".1%", rangemode="tozero")
    # pad half a category each side so points (and labels) are not pinned to the edges
    fig.update_xaxes(categoryorder="array", categoryarray=df["label"].tolist(), range=[-0.5, len(df) - 0.5])
    return fig


# ----------------------------------------------------------------- sellers
def seller_scatter(sellers: pd.DataFrame, flagged_ids: set, average_rate: float) -> go.Figure:
    """Late rate vs volume for tested sellers; significant outliers highlighted in orange."""
    sellers = sellers.assign(is_flagged=sellers["seller_id"].isin(flagged_ids))
    fig = go.Figure()
    groups = [("Not significantly above average", GREY, sellers[~sellers["is_flagged"]]),
              ("Significantly late", ORANGE, sellers[sellers["is_flagged"]])]
    for label, colour, part in groups:
        fig.add_trace(go.Scatter(
            name=label, x=part["delivered_orders"], y=part["late_rate"], mode="markers",
            marker=dict(size=9, color=colour, line=dict(color="white", width=2), opacity=0.9),
            customdata=part[["seller_id", "seller_state", "late_orders"]],
            hovertemplate="Seller %{customdata[0]}<br>%{customdata[1]} · %{x:,} delivered"
                          "<br>%{customdata[2]:,} late (%{y:.1%})<extra></extra>",
        ))
    fig.add_hline(y=average_rate, line=dict(color=INK_SECONDARY, width=1),
                  annotation_text=f"average {average_rate:.1%}", annotation_position="top right",
                  annotation_font_color=INK_SECONDARY)
    fig = _style(fig, height=420, y_title="Late rate", x_title="Delivered orders (log scale)")
    ticks = [50, 100, 200, 500, 1000, 2000]
    fig.update_xaxes(type="log", showgrid=True, gridcolor=GRID, tickvals=ticks, ticktext=[f"{t:,}" for t in ticks])
    fig.update_yaxes(tickformat=".0%")
    return fig


def state_late_rates(states: pd.DataFrame, average_rate: float) -> go.Figure:
    """Late rate per state, sorted, as horizontal bars (one series, one colour)."""
    states = states.sort_values("late_rate")
    fig = go.Figure(go.Bar(
        x=states["late_rate"], y=states["state"], orientation="h", marker_color=BLUE,
        customdata=states[["delivered_orders", "late_orders", "avg_review_score"]],
        hovertemplate="%{y}: %{x:.1%} late<br>%{customdata[1]:,} of %{customdata[0]:,} delivered"
                      "<br>avg review %{customdata[2]:.2f}<extra></extra>",
    ))
    fig.add_vline(x=average_rate, line=dict(color=INK_SECONDARY, width=1),
                  annotation_text=f"overall {average_rate:.1%}", annotation_position="bottom right",
                  annotation_font_color=INK_SECONDARY)
    fig = _style(fig, height=max(300, 24 * len(states)), x_title="Late rate")
    fig.update_xaxes(tickformat=".0%", showgrid=True, gridcolor=GRID)
    fig.update_yaxes(showgrid=False)
    return fig


# ----------------------------------------------------------------- cohorts
def cohort_heatmap(cohorts: pd.DataFrame, max_months: int = 12) -> go.Figure:
    """Retention heatmap: cohort month (rows) x months since first purchase (columns).

    Month 0 (always 100%) is left out so the colour scale shows the real
    differences, which are all below a few percent. Zero retention is the
    palest blue; white means the month is not observable yet.
    """
    grid = (cohorts[(cohorts["months_since_first"] >= 1) & (cohorts["months_since_first"] <= max_months)]
            .pivot(index="cohort_label", columns="months_since_first", values="retention_rate")
            .sort_index(ascending=False))
    sizes = cohorts.drop_duplicates("cohort_label").set_index("cohort_label")["cohort_size"].reindex(grid.index)
    fig = go.Figure(go.Heatmap(
        z=grid.values, x=[f"M{m}" for m in grid.columns], y=grid.index,
        colorscale=[[i / (len(SEQUENTIAL_BLUES) - 1), c] for i, c in enumerate(SEQUENTIAL_BLUES)],
        zmin=0, xgap=2, ygap=2,
        customdata=[[size] * grid.shape[1] for size in sizes],
        colorbar=dict(title="Retention", tickformat=".1%", outlinewidth=0),
        hovertemplate="Cohort %{y}, %{x}<br>%{z:.2%} active<br>cohort size %{customdata:,}<extra></extra>",
    ))
    fig = _style(fig, height=max(320, 26 * len(grid)), x_title="Months since first purchase")
    fig.update_yaxes(showgrid=False, type="category")
    return fig
