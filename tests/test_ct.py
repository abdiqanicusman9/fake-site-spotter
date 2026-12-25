import itertools

import pytest
from fakelog import URL, FakeLog

from spotter import ct
from spotter.ct import Entry, Fresh, Log, Meter, get, logs_for, parse, tile_path


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
    monkeypatch.setattr(ct.time, "sleep", lambda s: None)


def test_tile_paths():
    assert [tile_path(n) for n in (0, 67, 1234067, 1000)] == ["000", "067", "x001/x234/067", "x001/000"]


def test_broken_lines_are_skipped():
    good = b'{"Timestamp":1500,"DNS":["a.example"]}'
    assert parse(b"\n".join([good, b"{", b"[]", b'{"DNS":["x"]}', b'{"Timestamp":2000}'])) == [Entry(1.5, ("a.example",)), Entry(2.0, ())]


def test_reading_a_time_range():
    fake = FakeLog([[f"n{i}.example"] for i in range(256 * 12)])
    got = [e.names[0] for e in Log(URL, fetch=fake).between(1300, 2300)]
    assert got == [f"n{i}.example" for i in range(300, 1300)]


def test_finding_a_moment_needs_few_requests():
    fake = FakeLog([["x.example"]] * 256 * 64)
    assert Log(URL, fetch=fake).find(1000 + 256 * 40 + 5) == 40
    assert len(fake.requests) <= 8


def test_busy_server_is_asked_again():
    fake = FakeLog([["x.example"]] * 256)
    fake.trouble = [429, 503, OSError("cut off")]
    assert Log(URL, fetch=fake).size() == 1


def test_missing_page_is_not_asked_again():
    fake = FakeLog([])
    with pytest.raises(OSError, match="404"):
        get(URL + "nothing", fetch=fake)
    assert len(fake.requests) == 1


def test_download_limit():
    with pytest.raises(RuntimeError, match="limit"):
        get("https://x.example/", Meter(0.001), lambda url: (200, b"x" * 2000))


def test_each_name_once_and_memory_stays_limited():
    fresh = Fresh(size=3)
    assert fresh.names(Entry(1, ("*.A.example", "a.example", "b.example."))) == ["a.example", "b.example"]
    assert fresh.names(Entry(2, ("a.example",))) == []
    for i in range(20):
        fresh.names(Entry(3, (f"n{i}.example",)))
    assert len(fresh.new) + len(fresh.old) <= 8
    assert fresh.names(Entry(4, ("a.example",))) == ["a.example"]


def test_following_a_log_misses_nothing():
    fake = FakeLog([[f"n{i}.example"] for i in range(256 * 3)])
    all_rows, fake.rows = fake.rows, fake.rows[:256]
    stream = ct.follow([Log(URL, fetch=fake)], sleep=lambda s: None)
    assert next(stream) is None                         # what was there before is not repeated
    fake.rows = all_rows[:256 * 2 + 100]
    assert [e.names[0] for e in itertools.takewhile(lambda e: e, stream)] == [f"n{i}.example" for i in range(256, 512)]
    fake.trouble = [404]                                # one bad round
    assert next(stream) is None
    fake.rows = all_rows
    assert [e.names[0] for e in itertools.takewhile(lambda e: e, stream)] == [f"n{i}.example" for i in range(512, 768)]


def test_choosing_the_right_logs():
    def log(url, start, end):
        return {"monitoring_url": url, "temporal_interval": {"start_inclusive": start + "T00:00:00Z", "end_exclusive": end + "T00:00:00Z"}}
    logs = {"operators": [
        {"name": "Let's Encrypt", "tiled_logs": [log("https://a/2026h2/", "2026-07-01", "2027-01-01"), log("https://a/2027h1/", "2027-01-01", "2027-07-01"),
                                                  log("https://a/2027h2/", "2027-07-01", "2028-01-01")]},
        {"name": "IPng Networks", "tiled_logs": [log("https://halloumi/2027h1/", "2027-01-01", "2027-07-01")]},
        {"name": "Somebody else", "tiled_logs": [log("https://b/2027h1/", "2027-01-01", "2027-07-01")]}]}
    assert [x.url for x in logs_for(1798200000, logs)] == ["https://a/2027h1/"]                     # 25 December 2026
    assert [x.url for x in logs_for(1792500000, logs)] == ["https://a/2026h2/", "https://a/2027h1/"]    # 20 October 2026
