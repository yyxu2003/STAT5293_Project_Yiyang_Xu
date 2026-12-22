"""Generate simulated cafe clickstream logs with geolocation.

Modified and refactored version of the course file mylog-gen_geo.py (STAT5293, Final Project v1).

Each simulated visitor follows a small funnel:

    /cafe (landing)  ->  /cafe/menu.php (p=0.5)  ->  processOrder.php (p=0.5)
                                                 ->  second processOrder.php (p=0.5)

One JSON record per line is written, matching the "cloudwatch" LogFormat in httpd.conf plus
five geo fields (country, region, city, lat, lon) looked up in GeoLite2-City.mmdb.

Usage (inside the uv project):
    uv run mylog-gen_loc_mod.py                       # seed 2562, 30,000 visitors (~56k lines)
    uv run mylog-gen_loc_mod.py --seed 2562 --visitors 30000 --out access_log_geo.log
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import random
import socket
import sys
import time
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, TextIO

import numpy as np
from faker import Faker
from geoip2.errors import AddressNotFoundError

# --------------------------------------------------------------------------------------
# Run parameters
# --------------------------------------------------------------------------------------

SEED_VAL = "2562"  # last 4 digits of my UNI
N_VISITORS = 30_000  # ~1.875 log lines per visitor -> ~56,000 lines (> 50,000)
N_DAYS = 28  # time field spread over 4 weeks

USER_AGENTS = {
    "iPhone": "Mozilla/5.0 (iPhone; CPU iPhone OS 16_2 like Mac OS X) AppleWebKit/536.1 "
    "(KHTML, like Gecko) CriOS/13.0.848.0 Mobile/65R242 Safari/16.2",
    "Android": "Mozilla/5.0 (Android 12.0.0; Mobile; rv:53.0) Gecko/53.0 Firefox/53.0",
    "Windows": "Mozilla/5.0 (Windows NT 10.0) AppleWebKit/531.2 (KHTML, like Gecko) "
    "Chrome/111.0.553.2.0.854.0",
    "Mac": "Mozilla/5.0 (Macintosh; U; Intel Mac OS X 12.6.1; rv:1.9.3.20) Gecko/6156-07-12 "
    "Firefox/102.6.0",
}
# 40% iPhone, 30% Android (mobile bias), 20% Windows PC, 10% Mac
USER_AGENT_PROBS = [0.4, 0.3, 0.2, 0.1]

# page -> (request URI, filename, method, referer page or None)
PAGES = {
    "landing": ("/cafe", "/var/www/html/cafe", "GET", None),
    "menu": (
        "/cafe/menu.php",
        "proxy:fcgi://localhost/var/www/html/cafe/menu.php",
        "GET",
        "/cafe/index.php",
    ),
    "order": (
        "/cafe/processOrder.php",
        "proxy:fcgi://localhost/var/www/html/cafe/processOrder.php",
        "POST",
        "/cafe/menu.php",
    ),
}

FIELD_ORDER = [
    "time", "process", "filename", "remoteIP", "host", "request", "query", "method",
    "status", "useragent", "referer", "country", "region", "city", "lat", "lon",
]  # fmt: skip


# --------------------------------------------------------------------------------------
# Data structures
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Geo:
    country: str | None
    region: str | None
    city: str | None
    lat: float | None
    lon: float | None


class CityReader(Protocol):
    """Anything with a geoip2-style ``city(ip)`` method (lets tests use a fake reader)."""

    def city(self, ip: str): ...


@dataclass
class Config:
    seed: str = SEED_VAL
    visitors: int = N_VISITORS
    days: int = N_DAYS
    end: dt.datetime | None = None
    require_city: bool = True
    p_menu: float = 0.5
    p_order: float = 0.5
    p_repeat: float = 0.5
    host: str = "127.0.0.1"


# --------------------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------------------


def seed_to_int(seed: str) -> int:
    """Turn the seed string (e.g. '2562') into a stable 32-bit integer.

    Python's built-in ``hash()`` of a string changes every run, so SHA-256 is used to make the
    output reproducible across machines and sessions.
    """
    return int(hashlib.sha256(str(seed).strip().lower().encode("utf-8")).hexdigest()[:8], 16)


def get_rtime(faker: Faker, start: dt.datetime, end: dt.datetime) -> dt.datetime:
    """Random session start time, uniform over [start, end] (4 weeks by default).

    The original used ``faker.date_time_between("-1w", "now")`` for every click, i.e. one week
    and no time order within a visit.
    """
    return faker.date_time_between(start_date=start, end_date=end)


def lookup_geo(reader: CityReader, ip: str) -> Geo | None:
    """Return geolocation for ``ip`` or ``None`` when the address is not in the database.

    The original silently re-used the previous visitor's geo values when the lookup failed (and
    crashed with NameError if the very first lookup failed).
    """
    try:
        r = reader.city(ip)
    except (AddressNotFoundError, ValueError):
        return None
    return Geo(
        country=r.country.iso_code,
        region=r.subdivisions.most_specific.name,
        city=r.city.name,
        lat=r.location.latitude,
        lon=r.location.longitude,
    )


def make_record(
    page: str, when: dt.datetime, ip: str, host: str, useragent: str, geo: Geo, process: int
) -> dict:
    """Build one log record (all values strings, like Apache writes them)."""
    uri, filename, method, ref_page = PAGES[page]
    values = {
        "time": when.strftime("%Y-%m-%d %H:%M:%S"),
        "process": str(process),
        "filename": filename,
        "remoteIP": ip,
        "host": host,
        "request": uri,
        "query": "",
        "method": method,
        "status": "200",
        "useragent": useragent,
        "referer": "-" if ref_page is None else f"http://{host}{ref_page}",
        "country": str(geo.country),
        "region": str(geo.region),
        "city": str(geo.city),
        "lat": str(geo.lat),
        "lon": str(geo.lon),
    }
    return {k: values[k] for k in FIELD_ORDER}


# --------------------------------------------------------------------------------------
# Generator
# --------------------------------------------------------------------------------------


def generate_records(cfg: Config, reader: CityReader) -> Iterator[dict]:
    """Yield log records for ``cfg.visitors`` simulated visitors.

    All randomness comes from three generators seeded from ``cfg.seed`` (Faker, Python
    ``random.Random`` and NumPy ``Generator``), so the same seed always gives the same file.
    """
    seed_int = seed_to_int(cfg.seed)
    faker = Faker()
    faker.seed_instance(seed_int)
    rng = random.Random(seed_int)
    np_rng = np.random.default_rng(seed_int)

    end = cfg.end or dt.datetime.now().replace(microsecond=0)
    start = end - dt.timedelta(days=cfg.days)
    ua_names = list(USER_AGENTS)

    produced = 0
    while produced < cfg.visitors:
        ip = faker.ipv4_public()
        geo = lookup_geo(reader, ip)
        if geo is None or geo.country is None:
            continue  # IP not in the database
        if cfg.require_city and geo.city is None:
            continue  # incomplete geo information

        ua = USER_AGENTS[ua_names[np_rng.choice(len(ua_names), p=USER_AGENT_PROBS)]]
        t = get_rtime(faker, start, end)

        def proc() -> int:
            return int(rng.gauss(5000, 50))

        yield make_record("landing", t, ip, cfg.host, ua, geo, proc())
        if rng.random() < cfg.p_menu:  # opens the menu
            t += dt.timedelta(seconds=rng.randint(5, 120))
            yield make_record("menu", t, ip, cfg.host, ua, geo, proc())
            if rng.random() < cfg.p_order:  # places an order
                t += dt.timedelta(seconds=rng.randint(30, 600))
                yield make_record("order", t, ip, cfg.host, ua, geo, proc())
                if rng.random() < cfg.p_repeat:  # orders again (repeat customer)
                    t += dt.timedelta(seconds=rng.randint(30, 600))
                    yield make_record("order", t, ip, cfg.host, ua, geo, proc())
        produced += 1


def write_records(records: Iterator[dict], out: TextIO, progress_every: int = 0) -> int:
    """Write records as JSON lines; return the number of lines written."""
    n = 0
    for n, rec in enumerate(records, start=1):  # noqa: B007
        out.write(json.dumps(rec, ensure_ascii=False) + "\n")
        if progress_every and n % progress_every == 0:
            print(f"{n} lines written", file=sys.stderr)
    return n


# --------------------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------------------


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument("--seed", default=SEED_VAL, help="seed (last 4 digits of UNI)")
    p.add_argument("--visitors", type=int, default=N_VISITORS, help="number of visitors")
    p.add_argument("--days", type=int, default=N_DAYS, help="length of the time window in days")
    p.add_argument("--end", help="window end, 'YYYY-MM-DD HH:MM:SS' (default: now)")
    p.add_argument("--db", default="GeoLite2-City.mmdb", help="path to GeoLite2-City.mmdb")
    p.add_argument("--out", help="output file (default: access_log_geo_<timestamp>.log)")
    p.add_argument("--keep-missing-city", action="store_true", help="keep IPs with no city")
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> Path:
    import geoip2.database

    args = parse_args(argv)
    end = dt.datetime.strptime(args.end, "%Y-%m-%d %H:%M:%S") if args.end else None
    cfg = Config(
        seed=args.seed,
        visitors=args.visitors,
        days=args.days,
        end=end,
        require_city=not args.keep_missing_city,
        host=socket.gethostbyname(socket.gethostname()),
    )
    out = Path(args.out or f"access_log_geo_{time.strftime('%Y%m%d-%H%M%S')}.log")
    with geoip2.database.Reader(args.db) as reader, out.open("w", encoding="utf-8") as fh:
        n = write_records(generate_records(cfg, reader), fh, progress_every=10_000)
    print(f"Wrote {n} lines for {cfg.visitors} visitors to {out}")
    return out


if __name__ == "__main__":
    main()
