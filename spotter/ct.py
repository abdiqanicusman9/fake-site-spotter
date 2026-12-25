"""Reads website names from the public certificate logs.

Every certificate a browser accepts must be written to public logs first. Several logs also offer "names tiles": files with only
the website names of 256 certificates, about 6 KB each. The full certificates would be more than twenty times as large.
"""
from __future__ import annotations

import gzip
import http.client
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Callable, Iterator, NamedTuple


LIST = "https://www.gstatic.com/ct/log_list/v3/log_list.json"
TILE = 256
OPERATORS = ("Let's Encrypt", "IPng Networks")          # they serve names tiles, and together they see nearly everything
SKIP = ("halloumi",)                                    # logs of these operators that don't


class Entry(NamedTuple):
    ts: float                       # when the log took the certificate
    names: tuple[str, ...]          # all names in this one certificate


class Meter:
    """Counts what was downloaded, and stops before a limit."""

    def __init__(self, limit_mb: float = 2000):
        self.used, self.limit, self.lock = 0, limit_mb * 1e6, threading.Lock()

    def add(self, n: int) -> None:
        with self.lock:
            self.used += n
            if self.used > self.limit:
                raise RuntimeError(f"stopping at the {self.limit / 1e6:.0f} MB limit")


_open = threading.local()


def web(url: str) -> tuple[int, bytes]:
    """One GET. Connections stay open, because a new one for every 6 KB file would take most of the time."""
    host, _, path = url.removeprefix("https://").partition("/")
    pool = _open.__dict__.setdefault("pool", {})
    conn = pool.setdefault(host, http.client.HTTPSConnection(host, timeout=30))
    try:
        conn.request("GET", "/" + path, headers={"User-Agent": "ct-names-reader", "Accept-Encoding": "gzip"})
        answer = conn.getresponse()
        return answer.status, answer.read()
    except (OSError, http.client.HTTPException) as exc:
        conn.close()
        pool.pop(host, None)
        raise OSError(f"{host}: {exc!r}") from exc


def get(url: str, meter: Meter | None = None, fetch: Callable[[str], tuple[int, bytes]] = web, tries: int = 6) -> bytes:
    problem = ""
    for attempt in range(tries):
        if attempt:
            time.sleep(min(30, 1.5 ** attempt))
        try:
            status, raw = fetch(url)
        except OSError as exc:
            problem = str(exc)
            continue
        if meter:
            meter.add(len(raw))
        if status == 200:
            return gzip.decompress(raw) if raw[:2] == b"\x1f\x8b" else raw
        problem = f"answer {status}"
        if status not in (429, 500, 502, 503, 504):
            break
    raise OSError(f"{url}: {problem}")


def tile_path(n: int) -> str:
    """Tile 1234067 lives at x001/x234/067."""
    path, n = f"{n % 1000:03}", n // 1000
    while n:
        path, n = f"x{n % 1000:03}/{path}", n // 1000
    return path


def parse(data: bytes) -> list[Entry]:
    out = []
    for line in data.splitlines():
        try:
            d = json.loads(line)
            out.append(Entry(d["Timestamp"] / 1000, tuple(d.get("DNS") or ())))
        except (KeyError, TypeError, ValueError):
            continue
    return out


class Log:
    def __init__(self, url: str, meter: Meter | None = None, fetch: Callable[[str], tuple[int, bytes]] = web):
        self.url, self.meter, self.fetch = url, meter, fetch

    def size(self) -> int:
        """How many full tiles there are."""
        return int(get(self.url + "checkpoint", self.meter, self.fetch).split(b"\n")[1]) // TILE

    def tile(self, n: int) -> list[Entry]:
        return parse(get(f"{self.url}tile/names/{tile_path(n)}", self.meter, self.fetch))

    def find(self, ts: float) -> int:
        """The first tile that may hold entries from this moment."""
        low, high = 0, self.size()
        while low < high:
            middle = (low + high) // 2
            entries = self.tile(middle)
            if entries and entries[-1].ts < ts:
                low = middle + 1
            else:
                high = middle
        return low

    def between(self, begin: float, end: float, workers: int = 8) -> Iterator[Entry]:
        first, last = self.find(begin), min(self.find(end) + 1, self.size())
        with ThreadPoolExecutor(workers) as pool:
            for start in range(first, last, workers * 4):
                for entries in pool.map(self.tile, range(start, min(last, start + workers * 4))):
                    yield from (e for e in entries if begin <= e.ts < end)


def logs_for(ts: float, log_list: dict, meter: Meter | None = None, fetch: Callable[[str], tuple[int, bytes]] = web) -> list[Log]:
    """The logs that took ordinary certificates (valid for 45 to 90 days) at this moment. Logs are split by the date a certificate ends."""
    day = lambda t: time.strftime("%Y-%m-%d", time.gmtime(t))
    early, late, found = day(ts + 40 * 86400), day(ts + 95 * 86400), []
    for operator in log_list["operators"]:
        if operator["name"] in OPERATORS:
            for log in operator.get("tiled_logs", []):
                ends = log["temporal_interval"]
                if ends["start_inclusive"][:10] <= late and ends["end_exclusive"][:10] > early and not any(s in log["monitoring_url"] for s in SKIP):
                    found.append(Log(log["monitoring_url"], meter, fetch))
    return found


class Fresh:
    """Lets each name through once. The same certificate shows up in several logs, and mostly twice in each.

    Memory stays limited: when the newer half is full, the older half is forgotten.
    """

    def __init__(self, size: int = 1_000_000):
        self.size, self.new, self.old = size, set(), set()

    def names(self, entry: Entry) -> list[str]:
        out = []
        for name in dict.fromkeys(n.lower().removeprefix("*.").strip(".") for n in entry.names):
            if name and name not in self.new and name not in self.old:
                self.new.add(name)
                out.append(name)
        if len(self.new) > self.size:
            self.new, self.old = set(), self.new
        return out


def follow(choose: Callable[[], list[Log]], pause: float = 5, sleep: Callable[[float], None] = time.sleep, workers: int = 4,
           clock: Callable[[], float] = time.time) -> Iterator[Entry | None]:
    """New entries for ever, from all logs in turn. None after every round, so the caller can do its housekeeping.

    The right logs change over the year, so once a day it asks again which ones to read.
    """
    logs, position, chosen = [], {}, float("-inf")
    with ThreadPoolExecutor(workers) as pool:
        while True:
            if clock() - chosen > 86400:
                try:
                    logs, chosen = choose(), clock()
                except (OSError, ValueError):
                    if not logs:
                        raise
                    chosen += 3600                      # keep the old ones and try again in an hour
            for log in logs:
                try:
                    size = log.size()
                    position.setdefault(log.url, size)
                    while (here := position[log.url]) < size:
                        for entries in pool.map(log.tile, range(here, min(size, here + workers * 2))):
                            position[log.url] += 1
                            yield from entries
                except OSError:
                    pass                                # try again next round, nothing is skipped
            yield None
            sleep(pause)
