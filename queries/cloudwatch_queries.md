# CloudWatch Logs Insights queries (log group `apache/access`)

Run in **CloudWatch → Logs Insights**, log group `apache/access`. Set the time range to cover
when the agent *ingested* the file (e.g. "Last 1 day") — `@timestamp` is ingestion time.

## P6 – lab Tasks 1–3

### Task 1. Visitors who accessed the menu → save as `menu-visitors` (folder `non-geo-results`)
```
fields @timestamp, remoteIP
| filter request = "/cafe/menu.php"
| stats count(remoteIP) as Visitors by @timestamp
| sort @timestamp asc
```
Record "X records matched" (expected for seed 2562: 15,085).

### Task 2. Visitors who made a purchase → save as `purchasers` (folder `non-geo-results`)
```
fields @timestamp, remoteIP
| filter request = "/cafe/processOrder.php"
| stats count(remoteIP) as Visitors by @timestamp
| sort @timestamp asc
```
Expected: 11,444 records matched.

### Task 3. Menu but no purchase
Lab formula: 15,085 − 11,444 = 3,641; 11,444 / 15,085 = 75.9%.
Because a repeat customer logs two processOrder.php lines, count unique visitors instead:
```
filter request = "/cafe/processOrder.php"
| stats count_distinct(remoteIP) as purchasers
```
Expected: 7,619 purchasers → 15,085 − 7,619 = 7,466 menu visitors who did not buy;
7,619 / 15,085 = 50.5% of menu visitors bought.

## P7 – dashboard `cafe-dashboard` (4 widgets, lab Task 3)

1. **Cities visiting the menu the most** — Pie
```
fields remoteIP, city
| filter request = "/cafe/menu.php"
| stats count() as menupopular by city
| sort menupopular desc
| limit 10
```
2. **Cities placing the most orders** — Logs table
```
fields remoteIP, city
| filter request = "/cafe/processOrder.php"
| stats count() as orders by city
| sort orders desc
| limit 10
```
3. **Regions visiting the website the most** — Pie
```
fields remoteIP, region
| filter request = "/cafe"
| stats count() as visits by region
| sort visits desc
| limit 10
```
4. **Regions placing the most orders** — Bar
```
fields remoteIP, region
| filter request = "/cafe/processOrder.php"
| stats count() as orders by region
| sort orders desc
| limit 10
```

## P7 extension – trends over the 4 weeks

The event time is in the `time` string, so cut it with `substr` (0-based).

T1. Daily clicks by page
```
fields substr(time, 0, 10) as day
| stats count(*) as clicks by day, request
| sort day asc
```
T2. Daily orders, US / JP / BR
```
filter request = "/cafe/processOrder.php" and country in ["US", "JP", "BR"]
| fields substr(time, 0, 10) as day
| stats count(*) as orders by day, country
| sort day asc
```
T3. Orders by hour of day
```
filter request = "/cafe/processOrder.php"
| fields substr(time, 11, 2) as hour
| stats count(*) as orders by hour
| sort hour asc
```
T4. Ingestion time (why the trend queries use `time`)
```
stats count(*) as records by bin(1m)
```
