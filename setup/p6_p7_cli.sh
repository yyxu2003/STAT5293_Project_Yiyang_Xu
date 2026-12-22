#!/usr/bin/env bash
# P6 saved queries + P7 cafe-dashboard, created with the AWS CLI (run in Cloud9)
set -euo pipefail
LG=apache/access
R=us-east-1

save() {  # save <folder/name> <query>
  aws logs put-query-definition --region $R --name "$1" --log-group-names $LG \
      --query-string "$2" --query queryDefinitionId --output text
}

save "non-geo-results/purchasers" 'fields @timestamp, remoteIP
| filter request = "/cafe/processOrder.php"
| stats count(remoteIP) as Visitors by @timestamp
| sort @timestamp asc'

save "non-geo-results/unique-purchasers" 'filter request = "/cafe/processOrder.php"
| stats count_distinct(remoteIP) as purchasers'

save "geo-results/daily-clicks-by-page" 'fields substr(time, 0, 10) as day
| stats count(*) as clicks by day, request
| sort day asc'

save "geo-results/daily-orders-us-jp-br" 'filter request = "/cafe/processOrder.php" and country in ["US", "JP", "BR"]
| fields substr(time, 0, 10) as day
| stats count(*) as orders by day, country
| sort day asc'

save "geo-results/orders-by-hour" 'filter request = "/cafe/processOrder.php"
| fields substr(time, 11, 2) as hour
| stats count(*) as orders by hour
| sort hour asc'

python3 - <<'PY' > /tmp/dashboard.json
import json
src = "SOURCE 'apache/access' | "
def w(x, y, title, view, q, wd=12, h=7):
    return {"type": "log", "x": x, "y": y, "width": wd, "height": h,
            "properties": {"query": src + q, "region": "us-east-1", "title": title, "view": view}}
body = {"start": "-PT12H", "widgets": [
  w(0, 0, "Cities visiting the menu the most", "pie",
    'fields remoteIP, city | filter request = "/cafe/menu.php" | stats count() as menupopular by city | sort menupopular desc | limit 10'),
  w(12, 0, "Cities placing the most orders", "table",
    'fields remoteIP, city | filter request = "/cafe/processOrder.php" | stats count() as orders by city | sort orders desc | limit 10'),
  w(0, 7, "Regions visiting the website the most", "pie",
    'fields remoteIP, region | filter request = "/cafe" | stats count() as visits by region | sort visits desc | limit 10'),
  w(12, 7, "Regions placing the most orders", "bar",
    'fields remoteIP, region | filter request = "/cafe/processOrder.php" | stats count() as orders by region | sort orders desc | limit 10'),
  w(0, 14, "Trend: daily orders (4 weeks)", "bar",
    'filter request = "/cafe/processOrder.php" | fields substr(time, 0, 10) as day | stats count(*) as orders by day | sort day asc', wd=24),
  w(0, 21, "Trend: orders by hour of day", "bar",
    'filter request = "/cafe/processOrder.php" | fields substr(time, 11, 2) as hour | stats count(*) as orders by hour | sort hour asc'),
  w(12, 21, "Trend: daily orders US / JP / BR", "table",
    'filter request = "/cafe/processOrder.php" and country in ["US", "JP", "BR"] | fields substr(time, 0, 10) as day | stats count(*) as orders by day, country | sort day asc'),
]}
print(json.dumps(body))
PY
aws cloudwatch put-dashboard --region $R --dashboard-name cafe-dashboard \
    --dashboard-body file:///tmp/dashboard.json
echo "done"
