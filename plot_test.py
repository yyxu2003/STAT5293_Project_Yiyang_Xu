"""Template example: clicks per day for three countries -> country_day.png.

uv add matplotlib pandas
uv run plot_test.py access_log_geo.log
"""

import sys

import matplotlib.pyplot as plt
import pandas as pd

path = sys.argv[1] if len(sys.argv) > 1 else "access_log_geo_20261221.log"
df = pd.read_json(path, lines=True, dtype=False)
df["dt"] = pd.to_datetime(df["time"]).dt.date

df2 = df.loc[df["country"].isin(["US", "JP", "BR"]), :]
df3 = df2.groupby(["country", "dt"]).count()["city"].reset_index()
df3.columns = ["country", "dt", "clicks"]
df3_wide = df3.pivot(index="dt", columns="country", values="clicks")
print(df3_wide.head())

ax = df3_wide.plot(figsize=(12, 6), marker="o")
ax.set_xlabel("Date")
ax.set_ylabel("Clicks")
ax.set_title("Clicks over Time Grouped by Country")
plt.tight_layout()
plt.grid(True)
plt.savefig("country_day.png")
plt.close()
