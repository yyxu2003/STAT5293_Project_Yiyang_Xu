"""Analyze the simulated clickstream log in Python (pandas + SQLite) and save figures.

This complements CloudWatch Logs Insights, whose query language has no joins/unions and
only string functions on our `time` field. Reading the log here lets us use full SQL and
matplotlib.

Usage:
    uv run analyze_logs.py access_log_geo.log --outdir figures
"""

from __future__ import annotations

import argparse
import sqlite3
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as mdates  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402
from scipy.stats import chi2_contingency, chisquare  # noqa: E402

# Reference palette (categorical slots 1-3 validated for all-pairs use)
BLUE, ORANGE, AQUA = "#2a78d6", "#eb6834", "#1baf7a"
INK, INK2, GRID, SURFACE = "#0b0b0b", "#52514e", "#e4e3df", "#fcfcfb"

plt.rcParams.update(
    {
        "figure.facecolor": SURFACE,
        "axes.facecolor": SURFACE,
        "axes.edgecolor": GRID,
        "axes.labelcolor": INK2,
        "axes.titlecolor": INK,
        "axes.titlesize": 13,
        "axes.titleweight": "bold",
        "axes.titlelocation": "left",
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.grid": True,
        "grid.color": GRID,
        "grid.linewidth": 0.8,
        "xtick.color": INK2,
        "ytick.color": INK2,
        "font.size": 10,
        "legend.frameon": False,
        "lines.linewidth": 2,
        "axes.axisbelow": True,
    }
)

DEVICE_SQL = """
CASE WHEN useragent LIKE '%iPhone%'  THEN 'iPhone'
     WHEN useragent LIKE '%Android%' THEN 'Android'
     WHEN useragent LIKE '%Windows%' THEN 'Windows'
     ELSE 'Mac' END
"""


def load(path: Path) -> pd.DataFrame:
    df = pd.read_json(path, lines=True, dtype=False)
    df["ts"] = pd.to_datetime(df["time"])
    df["date"] = df["ts"].dt.date.astype(str)
    df["hour"] = df["ts"].dt.hour
    df["weekday"] = df["ts"].dt.day_name()
    df["page"] = df["request"].map(
        {"/cafe": "landing", "/cafe/menu.php": "menu", "/cafe/processOrder.php": "order"}
    )
    return df


def to_sqlite(df: pd.DataFrame) -> sqlite3.Connection:
    con = sqlite3.connect(":memory:")
    cols = ["time", "date", "hour", "weekday", "remoteIP", "request", "page", "method"]
    cols += ["useragent", "country", "region", "city", "lat", "lon"]
    df[cols].to_sql("logs", con, index=False)
    return con


def q(con: sqlite3.Connection, sql: str) -> pd.DataFrame:
    return pd.read_sql_query(sql, con)


# --------------------------------------------------------------------------------------
# Tables
# --------------------------------------------------------------------------------------


def summary_tables(con: sqlite3.Connection) -> dict[str, pd.DataFrame]:
    t = {}
    t["overview"] = q(
        con,
        """SELECT COUNT(*) AS records, COUNT(DISTINCT remoteIP) AS visitors,
                  COUNT(DISTINCT country) AS countries, COUNT(DISTINCT city) AS cities,
                  MIN(time) AS first_event, MAX(time) AS last_event FROM logs""",
    )
    t["by_request"] = q(
        con,
        """SELECT request, method, COUNT(*) AS records, COUNT(DISTINCT remoteIP) AS visitors
           FROM logs GROUP BY request, method ORDER BY records DESC""",
    )
    t["funnel"] = q(
        con,
        """WITH v AS (SELECT remoteIP, SUM(page='menu') AS menu, SUM(page='order') AS orders
                      FROM logs GROUP BY remoteIP)
           SELECT 'Landed on /cafe' AS stage, COUNT(*) AS visitors FROM v
           UNION ALL SELECT 'Viewed menu',      SUM(menu>0)    FROM v
           UNION ALL SELECT 'Placed an order',  SUM(orders>0)  FROM v
           UNION ALL SELECT 'Ordered twice',    SUM(orders>1)  FROM v""",
    )
    f = t["funnel"]
    f["% of visitors"] = (100 * f["visitors"] / f["visitors"].iloc[0]).round(1)
    f["% of previous stage"] = (100 * f["visitors"] / f["visitors"].shift(1)).round(1)

    t["top_countries"] = q(
        con,
        """SELECT country, COUNT(DISTINCT remoteIP) AS visitors,
                  SUM(page='menu') AS menu_views, SUM(page='order') AS orders,
                  ROUND(1.0*SUM(page='order')/COUNT(DISTINCT remoteIP), 3) AS orders_per_visitor
           FROM logs GROUP BY country ORDER BY orders DESC LIMIT 10""",
    )
    t["top_cities_menu"] = q(
        con,
        """SELECT city, country, COUNT(*) AS menu_views FROM logs
           WHERE request='/cafe/menu.php' GROUP BY city, country
           ORDER BY menu_views DESC LIMIT 10""",
    )
    t["top_cities_orders"] = q(
        con,
        """SELECT city, country, COUNT(*) AS orders, COUNT(DISTINCT remoteIP) AS buyers
           FROM logs WHERE request='/cafe/processOrder.php' GROUP BY city, country
           ORDER BY orders DESC LIMIT 10""",
    )
    t["devices"] = q(
        con,
        f"""WITH v AS (SELECT remoteIP, {DEVICE_SQL} AS device,
                              MAX(page='order') AS bought FROM logs GROUP BY remoteIP)
            SELECT device, COUNT(*) AS visitors, SUM(bought) AS buyers,
                   ROUND(100.0*SUM(bought)/COUNT(*),1) AS conversion_pct
            FROM v GROUP BY device ORDER BY visitors DESC""",
    )
    t["weekday"] = q(
        con,
        """SELECT weekday, SUM(page='landing') AS visits, SUM(page='order') AS orders
           FROM logs GROUP BY weekday""",
    )
    order = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
    t["weekday"] = t["weekday"].set_index("weekday").loc[order].reset_index()
    t["weekly"] = q(
        con,
        """SELECT strftime('%Y-W%W', time) AS week, SUM(page='landing') AS visits,
                  SUM(page='menu') AS menu_views, SUM(page='order') AS orders
           FROM logs GROUP BY week ORDER BY week""",
    )
    # P6 (lab Tasks 1-3): records matched by each Logs Insights query, and unique visitors
    t["p6_menu_vs_purchase"] = q(
        con,
        """WITH v AS (SELECT remoteIP, MAX(page='menu') AS menu, MAX(page='order') AS bought
                      FROM logs GROUP BY remoteIP)
           SELECT (SELECT COUNT(*) FROM logs WHERE page='menu')  AS menu_records,
                  (SELECT COUNT(*) FROM logs WHERE page='order') AS purchase_records,
                  (SELECT SUM(menu) FROM v)                      AS menu_visitors,
                  (SELECT SUM(bought) FROM v)                    AS purchase_visitors,
                  (SELECT SUM(menu AND NOT bought) FROM v)       AS menu_no_purchase_visitors""",
    )
    p6 = t["p6_menu_vs_purchase"]
    p6["lab_formula_menu_minus_purchase"] = p6["menu_records"] - p6["purchase_records"]
    p6["pct_menu_visitors_who_bought"] = (
        100 * p6["purchase_visitors"] / p6["menu_visitors"]
    ).round(1)
    # P7 dashboard widgets 3-4
    t["top_regions_landing"] = q(
        con,
        """SELECT region, country, COUNT(*) AS visits FROM logs
           WHERE request='/cafe' AND region != 'None' GROUP BY region, country
           ORDER BY visits DESC LIMIT 10""",
    )
    t["top_regions_orders"] = q(
        con,
        """SELECT region, country, COUNT(*) AS orders FROM logs
           WHERE request='/cafe/processOrder.php' AND region != 'None'
           GROUP BY region, country ORDER BY orders DESC LIMIT 10""",
    )
    return t


# --------------------------------------------------------------------------------------
# Figures
# --------------------------------------------------------------------------------------


def _date_axis(ax):
    ax.xaxis.set_major_locator(mdates.WeekdayLocator(byweekday=mdates.MO))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %d"))


def _finish(fig, ax, path: Path, ylabel: str):
    ax.set_ylabel(ylabel)
    ax.set_ylim(bottom=0)
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def fig_daily_by_page(df: pd.DataFrame, out: Path):
    d = df.groupby(["date", "page"]).size().unstack("page").fillna(0)
    d = d.iloc[1:-1]  # drop partial first/last day of the 4-week window
    fig, ax = plt.subplots(figsize=(11, 4.5))
    for col, color, name in [
        ("landing", BLUE, "Landing page"),
        ("menu", ORANGE, "Menu views"),
        ("order", AQUA, "Orders"),
    ]:
        ax.plot(pd.to_datetime(d.index), d[col], color=color, marker="o", ms=4, label=name)
        ax.annotate(name, (pd.to_datetime(d.index[-1]), d[col].iloc[-1]), xytext=(6, 0),
                    textcoords="offset points", va="center", color=INK2, fontsize=9)  # fmt: skip
    ax.set_title("Daily clicks by page over four weeks")
    ax.legend(loc="upper left", ncol=3, bbox_to_anchor=(0, -0.12))
    ax.set_xmargin(0.01)
    _date_axis(ax)
    _finish(fig, ax, out / "daily_by_page.png", "Clicks per day")


def fig_country_day(df: pd.DataFrame, out: Path, countries: list[str]):
    """Same idea as the template's plot_test.py: clicks per day for three countries."""
    d = df[df["country"].isin(countries)].groupby(["date", "country"]).size().unstack()
    d = d.iloc[1:-1][countries]
    fig, ax = plt.subplots(figsize=(11, 4.5))
    for c, color in zip(countries, [BLUE, ORANGE, AQUA], strict=True):
        ax.plot(pd.to_datetime(d.index), d[c], color=color, marker="o", ms=4, label=c)
    ax.set_title(f"Clicks per day, {', '.join(countries)}")
    ax.legend(title="Country", loc="upper left", ncol=3, bbox_to_anchor=(0, -0.12))
    ax.set_xmargin(0.01)
    _date_axis(ax)
    _finish(fig, ax, out / "country_day.png", "Clicks per day")


def fig_hour(df: pd.DataFrame, out: Path):
    h = df[df["page"] == "order"].groupby("hour").size().reindex(range(24), fill_value=0)
    fig, ax = plt.subplots(figsize=(9, 4))
    ax.bar(h.index, h.values, color=BLUE, width=0.8)
    ax.set_xticks(range(0, 24, 2))
    ax.set_xlabel("Hour of day (server time)")
    ax.set_title("Orders by hour of day")
    ax.grid(axis="x", visible=False)
    _finish(fig, ax, out / "orders_by_hour.png", "Orders")


def fig_weekday(t: pd.DataFrame, out: Path):
    fig, ax = plt.subplots(figsize=(8, 4))
    ax.bar(t["weekday"].str[:3], t["orders"], color=BLUE, width=0.6)
    ax.set_title("Orders by day of week (four weeks pooled)")
    ax.grid(axis="x", visible=False)
    _finish(fig, ax, out / "orders_by_weekday.png", "Orders")


def fig_top_cities(t: pd.DataFrame, out: Path):
    t = t.iloc[::-1]
    fig, ax = plt.subplots(figsize=(8, 4.5))
    labels = t["city"] + " (" + t["country"] + ")"
    ax.barh(labels, t["orders"], color=BLUE, height=0.6)
    for y, v in enumerate(t["orders"]):
        ax.text(v + 1, y, str(v), va="center", color=INK2, fontsize=9)
    ax.set_title("Top 10 cities by orders")
    ax.set_xlabel("Orders (processOrder.php)")
    ax.grid(axis="y", visible=False)
    fig.tight_layout()
    fig.savefig(out / "top_cities_orders.png", dpi=150)
    plt.close(fig)


def fig_funnel(t: pd.DataFrame, out: Path):
    t = t.iloc[::-1]
    fig, ax = plt.subplots(figsize=(8, 3.5))
    ax.barh(t["stage"], t["visitors"], color=BLUE, height=0.6)
    for y, (v, p) in enumerate(zip(t["visitors"], t["% of visitors"], strict=True)):
        ax.text(v + 200, y, f"{v:,}  ({p:.1f}%)", va="center", color=INK2, fontsize=9)
    ax.set_title("Visitor funnel")
    ax.set_xlabel("Unique visitors (IP addresses)")
    ax.set_xlim(right=t["visitors"].max() * 1.25)
    ax.grid(axis="y", visible=False)
    fig.tight_layout()
    fig.savefig(out / "funnel.png", dpi=150)
    plt.close(fig)


def fig_map(df: pd.DataFrame, out: Path):
    o = df[df["page"] == "order"].copy()
    o["lat"], o["lon"] = o["lat"].astype(float), o["lon"].astype(float)
    g = o.groupby(["city", "lat", "lon"]).size().reset_index(name="orders")
    g = g.groupby("city").agg(lat=("lat", "mean"), lon=("lon", "mean"), orders=("orders", "sum"))
    fig, ax = plt.subplots(figsize=(11, 5.2))
    ax.scatter(g["lon"], g["lat"], s=g["orders"] * 3, color=BLUE, alpha=0.45,
               edgecolor=SURFACE, linewidth=0.6)  # fmt: skip
    placed: list[tuple[float, float]] = []
    for city, r in g.nlargest(10, "orders").iterrows():
        if any(abs(r["lon"] - x) < 6 and abs(r["lat"] - y) < 4 for x, y in placed):
            continue  # skip a label that would sit on top of a nearby, larger city
        dy = 10 if len(placed) % 2 == 0 else -14
        placed.append((r["lon"], r["lat"]))
        ax.annotate(city, (r["lon"], r["lat"]), xytext=(8, dy), textcoords="offset points",
                    fontsize=8, color=INK,
                    arrowprops={"arrowstyle": "-", "color": INK2, "lw": 0.6})  # fmt: skip
    ax.set_xlim(-180, 180)
    ax.set_ylim(-60, 80)
    ax.set_xlabel("Longitude")
    ax.set_ylabel("Latitude")
    ax.set_title("Where orders come from (bubble area = orders per city)")
    fig.tight_layout()
    fig.savefig(out / "orders_map.png", dpi=150)
    plt.close(fig)


def fig_top_regions(t: pd.DataFrame, out: Path):
    t = t.iloc[::-1]
    fig, ax = plt.subplots(figsize=(8, 4.5))
    ax.barh(t["region"] + " (" + t["country"] + ")", t["orders"], color=BLUE, height=0.6)
    for y, v in enumerate(t["orders"]):
        ax.text(v + 1, y, str(v), va="center", color=INK2, fontsize=9)
    ax.set_title("Top 10 regions by orders")
    ax.set_xlabel("Orders (processOrder.php)")
    ax.grid(axis="y", visible=False)
    fig.tight_layout()
    fig.savefig(out / "top_regions_orders.png", dpi=150)
    plt.close(fig)


def tests(df: pd.DataFrame) -> pd.DataFrame:
    """Chi-square tests: does conversion differ by country/device, are times uniform?"""
    v = df.groupby("remoteIP").agg(
        country=("country", "first"),
        device=("useragent", "first"),
        bought=("page", lambda s: (s == "order").any()),
    )
    top = v["country"].value_counts().index[:10]
    rows = []
    for name, tab in [
        (
            "conversion by country (top 10)",
            pd.crosstab(v.loc[v.country.isin(top), "country"], v.bought),
        ),
        ("conversion by device", pd.crosstab(v["device"], v["bought"])),
    ]:
        stat, p, dof, _ = chi2_contingency(tab)
        rows.append((name, round(stat, 1), dof, round(p, 3)))
    first = df[df["page"] == "order"].drop_duplicates("remoteIP")
    for name, counts in [
        (
            "hour of first order uniform",
            first["hour"].value_counts().reindex(range(24), fill_value=0),
        ),
        ("weekday of first order uniform", first["weekday"].value_counts()),
    ]:
        stat, p = chisquare(counts)
        rows.append((name, round(stat, 1), len(counts) - 1, round(p, 3)))
    return pd.DataFrame(rows, columns=["test", "chi2", "df", "p_value"])


def main(argv: list[str] | None = None) -> dict[str, pd.DataFrame]:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("log", type=Path)
    p.add_argument("--outdir", type=Path, default=Path("figures"))
    a = p.parse_args(argv)
    a.outdir.mkdir(parents=True, exist_ok=True)

    df = load(a.log)
    con = to_sqlite(df)
    t = summary_tables(con)
    t["chi_square_tests"] = tests(df)
    for name, table in t.items():
        print(f"\n== {name} ==\n{table.to_string(index=False)}")
        table.to_csv(a.outdir / f"{name}.csv", index=False)

    top3 = t["top_countries"]["country"].head(3).tolist()
    fig_daily_by_page(df, a.outdir)
    fig_country_day(df, a.outdir, top3)
    fig_hour(df, a.outdir)
    fig_weekday(t["weekday"], a.outdir)
    fig_top_cities(t["top_cities_orders"], a.outdir)
    fig_funnel(t["funnel"], a.outdir)
    fig_map(df, a.outdir)
    fig_top_regions(t["top_regions_orders"], a.outdir)
    print(f"\nFigures and CSV tables saved to {a.outdir}/")
    return t


if __name__ == "__main__":
    main()
