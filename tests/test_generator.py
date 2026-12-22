"""Unit tests for mylog-gen_loc_mod.py (run with: uv run pytest -v)."""

import datetime as dt
import importlib.util
import io
import json
import sys
from pathlib import Path
from types import SimpleNamespace

from geoip2.errors import AddressNotFoundError

# the required file name has a hyphen, so load it by path
_path = Path(__file__).resolve().parents[1] / "mylog-gen_loc_mod.py"
_spec = importlib.util.spec_from_file_location("gen", _path)
gen = importlib.util.module_from_spec(_spec)
sys.modules["gen"] = gen  # needed by @dataclass
_spec.loader.exec_module(gen)

END = dt.datetime(2026, 12, 21, 0, 0, 0)


class FakeReader:
    """Mimics geoip2.database.Reader.city(): misses every IP whose last octet is even."""

    def city(self, ip):
        if int(ip.split(".")[-1]) % 2 == 0:
            raise AddressNotFoundError(f"{ip} not found")
        return SimpleNamespace(
            country=SimpleNamespace(iso_code="FR"),
            subdivisions=SimpleNamespace(most_specific=SimpleNamespace(name="Ile-de-France")),
            city=SimpleNamespace(name="Paris"),
            location=SimpleNamespace(latitude=48.86, longitude=2.35),
        )


class HalfCityReader(FakeReader):
    """Like FakeReader, but IPs ending in 7 or 9 (mod 10) have no city."""

    def city(self, ip):
        r = super().city(ip)
        if int(ip.split(".")[-1]) % 10 in (7, 9):
            r.city = SimpleNamespace(name=None)
        return r


def run(seed="2562", visitors=500, reader=None, **kw):
    cfg = gen.Config(seed=seed, visitors=visitors, end=END, **kw)
    return list(gen.generate_records(cfg, reader or FakeReader()))


def visits(recs):
    out, cur = [], []
    for r in recs:
        if r["request"] == "/cafe" and cur:
            out.append(cur)
            cur = []
        cur.append(r)
    out.append(cur)
    return out


# ---- seeding -------------------------------------------------------------------------


def test_default_seed_is_uni_digits():
    assert gen.SEED_VAL == "2562" and gen.Config().seed == "2562"


def test_seed_to_int_is_stable():
    assert gen.seed_to_int("2562") == gen.seed_to_int(" 2562 ")
    assert 0 <= gen.seed_to_int("2562") < 2**32


def test_same_seed_reproduces_file():
    assert run(seed="2562") == run(seed="2562")


def test_different_seed_changes_file():
    assert run(seed="2562") != run(seed="1234")


# ---- geo lookup ----------------------------------------------------------------------


def test_lookup_geo_returns_none_when_missing():
    assert gen.lookup_geo(FakeReader(), "1.2.3.4") is None


def test_lookup_geo_fields():
    assert gen.lookup_geo(FakeReader(), "1.2.3.5") == gen.Geo(
        "FR", "Ile-de-France", "Paris", 48.86, 2.35
    )


def test_missing_ips_are_skipped_not_reused():
    assert all(int(r["remoteIP"].split(".")[-1]) % 2 == 1 for r in run())


def test_require_city_skips_cityless_ips():
    recs = run(reader=HalfCityReader())
    assert recs and all(r["city"] != "None" for r in recs)


def test_keep_missing_city_option():
    assert any(r["city"] == "None" for r in run(reader=HalfCityReader(), require_city=False))


# ---- record structure ----------------------------------------------------------------


def test_record_fields_in_order_and_strings():
    rec = run(visitors=1)[0]
    assert list(rec) == gen.FIELD_ORDER
    assert all(isinstance(v, str) for v in rec.values())


def test_every_visitor_starts_on_landing_page():
    recs = run()
    assert sum(r["request"] == "/cafe" for r in recs) == 500
    assert recs[0]["request"] == "/cafe" and recs[0]["referer"] == "-"


def test_methods_and_referers():
    for r in run():
        if r["request"] == "/cafe/processOrder.php":
            assert r["method"] == "POST" and r["referer"].endswith("/cafe/menu.php")
        else:
            assert r["method"] == "GET"
        if r["request"] == "/cafe/menu.php":
            assert r["referer"].endswith("/cafe/index.php")


def test_funnel_order_and_time_order_within_visit():
    for v in visits(run()):
        pages = [r["request"] for r in v]
        assert pages[0] == "/cafe"
        assert pages[1:2] in ([], ["/cafe/menu.php"])
        assert all(p == "/cafe/processOrder.php" for p in pages[2:]) and len(pages) <= 4
        assert len({r["remoteIP"] for r in v}) == 1
        assert [r["time"] for r in v] == sorted(r["time"] for r in v)


def test_get_rtime_within_bounds():
    f = gen.Faker()
    f.seed_instance(1)
    start = END - dt.timedelta(days=28)
    assert all(start <= gen.get_rtime(f, start, END) <= END for _ in range(500))


def test_times_spread_over_four_weeks():
    recs = run(visitors=2000)
    t = [
        dt.datetime.strptime(r["time"], "%Y-%m-%d %H:%M:%S")
        for r in recs
        if r["request"] == "/cafe"
    ]
    assert min(t) >= END - dt.timedelta(days=28) and max(t) <= END
    assert (max(t) - min(t)).days >= 26


def test_funnel_probabilities_roughly_half():
    recs = run(visitors=4000)
    n_land = sum(r["request"] == "/cafe" for r in recs)
    n_menu = sum(r["request"] == "/cafe/menu.php" for r in recs)
    assert 0.45 < n_menu / n_land < 0.55


def test_user_agent_mix():
    recs = [r for r in run(visitors=4000) if r["request"] == "/cafe"]
    assert 0.36 < sum("iPhone" in r["useragent"] for r in recs) / len(recs) < 0.44


def test_default_run_gives_more_than_50k_lines():
    # expected lines per visitor = 1 + 0.5 * (1 + 0.5 * (1 + 0.5)) = 1.875
    assert gen.N_VISITORS * 1.875 > 50_000


# ---- output --------------------------------------------------------------------------


def test_write_records_outputs_valid_json_lines():
    buf = io.StringIO()
    n = gen.write_records(iter(run(visitors=20)), buf)
    lines = buf.getvalue().splitlines()
    assert n == len(lines) and all(json.loads(x)["status"] == "200" for x in lines)


def test_parse_args_defaults():
    a = gen.parse_args([])
    assert a.seed == "2562" and a.visitors == 30_000 and a.days == 28
