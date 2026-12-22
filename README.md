# STAT5293 Final Project v1 – Clickstream data pipeline (Yiyang Xu)

| File | Purpose |
|---|---|
| `mylog-gen_loc_mod.py` | Modified log generator: seed `2562` (last 4 UNI digits), 4-week window, 30,000 visitors → 56,529 lines |
| `access_log_geo_20261221.log` | Generated log (56,529 JSON lines) |
| `tests/test_generator.py` | 20 pytest unit tests (fake GeoIP reader, no database needed) |
| `analyze_logs.py` | pandas + SQLite analysis: CSV tables, PNG figures, chi-square tests |
| `plot_test.py` | Template example: clicks per day by country → `country_day.png` |
| `queries/cloudwatch_queries.md` | All CloudWatch Logs Insights queries (P6, dashboard, trends) |
| `figures/` | Output of `analyze_logs.py` |
| `STAT5293_FinalReport_Yiyang_Xu.pdf` / `.docx` | Final report (with lab screenshots) |
| `screenshots/` | Lab screenshots (P2–P7), Account ID 9109-4195-0626 |
| `setup/` | Corrected `httpd.conf`, P3 setup script, P6/P7 CLI script (saved queries + cafe-dashboard) |
| `STAT5293_Project_Yiyang_Xu.gz` | Archive: report, modified generator, generated log |

## Reproduce on Cloud9

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
cd ~/environment/MLEforStats            # this folder, with GeoLite2-City.mmdb copied in
uv sync
uv run ruff check . && uv run pytest -v
uv run mylog-gen_loc_mod.py --end "2026-12-21 18:00:00" --out access_log_geo_20261221.log
uv run analyze_logs.py access_log_geo_20261221.log --outdir figures
```

Load into CloudWatch (order matters):

```bash
sudo systemctl stop amazon-cloudwatch-agent.service
sudo cp ~/environment/MLEforStats/access_log_geo_20261221.log /var/log/www/access/access_log
cat /var/log/www/access/access_log | wc -l     # 56529
# console: Log management -> delete apache/access -> create apache/access
sudo systemctl start amazon-cloudwatch-agent.service
```
