import json

import pytest
from fakelog import URL, FakeLog

from spotter import cli, ct
from spotter.ct import Entry
from spotter.measure import Listed, compare, warning_list
from spotter.score import load
from spotter.watch import Watch, defang

FAKE = "allegro.pl-oferta00000001.sbs"


@pytest.fixture(scope="module")
def spotter():
    return load()


def test_one_alarm_per_domain(spotter):
    watch = Watch(spotter)
    alarms = list(watch.feed(Entry(5, (FAKE, "olx.pl-oferta00000001.sbs", "fine.example")))) + list(watch.feed(Entry(6, ("vinted.pl-oferta00000001.sbs",))))
    assert [a.domain for a in alarms] == ["pl-oferta00000001.sbs"]
    assert watch.told["pl-oferta00000001.sbs"] == 1 and watch.names == 4 and watch.certificates == 2


def test_one_alarm_per_campaign(spotter):
    watch = Watch(spotter)
    names = [f"www.netflix-login-example-app{i}.192-0-2-{i}.cpanel.site" for i in range(1, 6)] + ["paypal-login-example.pages.dev"]
    alarms = [a for i, n in enumerate(names) for a in watch.feed(Entry(i, (n,)))]
    assert [a.verdict.brand for a in alarms] == ["Netflix", "PayPal"] and watch.repeats == 4


def test_event_is_flat_json(spotter):
    alarm = next(Watch(spotter).feed(Entry(1798200000, (FAKE,))))
    event = json.loads(json.dumps(alarm.event()))
    assert event["time"] == "2026-12-25T12:00:00Z" and event["brand"] == "Allegro" and event["score"] == 100
    assert not any(isinstance(v, dict) for v in event.values())


def test_names_are_printed_so_nobody_clicks_them():
    assert defang("a.b.example") == "a.b[.]example"


@pytest.fixture
def warnings(tmp_path):
    rows = [{"DomainAddress": "pl-oferta00000001.sbs", "InsertDate": "1970-01-01T03:00:00+00:00", "DeleteDate": None},
            {"DomainAddress": "Unrelated.example", "InsertDate": "1970-01-01T01:00:00+00:00"},
            {"DomainAddress": "never-seen.example", "InsertDate": "1970-01-01T00:00:00"}]
    path = tmp_path / "domains.json"
    path.write_text(json.dumps(rows), encoding="utf-8")
    return path


def test_which_list_entry_belongs_to_a_name(spotter, warnings):
    table = warning_list(warnings)
    assert table["unrelated.example"] == 3600 and table["never-seen.example"] == 0
    table |= {"vinted.00000001.cfd": 50.0, "olx.00000001.cfd": 40.0, "shop.pages.dev": 60.0}
    listed = Listed(table, spotter.table)
    assert listed("a.b.unrelated.example") == "unrelated.example"
    assert listed("00000001.cfd") == listed("www.00000001.cfd") == "olx.00000001.cfd"      # the earliest one
    assert listed("shop.pages.dev") == "shop.pages.dev"
    for other in ("notunrelated.example", "mail.00000001.cfd", "pages.dev", "other.pages.dev"):
        assert listed(other) is None, other


def test_comparing_with_the_list(spotter, warnings):
    entries = [Entry(3600, (FAKE,)), Entry(3601, ("www.unrelated.example",)), Entry(3602, ("paypal-login-example.com", "fine.example"))]
    r = compare(spotter, entries, warning_list(warnings))
    assert len(r.alarms) == 2 and set(r.seen) == {"pl-oferta00000001.sbs", "unrelated.example"}
    assert r.lead() == [7200.0]
    assert "at least 2.0 hours before" in r.lines()[-1]


def test_check_command(capsys):
    assert cli.main(["check", f"https://{FAKE.replace('.sbs', '[.]sbs')}/pay?x=1", "allegro.pl"]) == 1
    out = capsys.readouterr().out
    assert "ALARM, looks like Allegro" in out and "allegro[.]pl  nothing found" in out
    assert cli.main(["check", "example.com"]) == 0


def test_past_command(capsys, monkeypatch, warnings):
    fake = FakeLog([[f"n{i}.example"] for i in range(300)] + [[FAKE]] + [["x.example"]] * 300, start=1798200000 - 300)
    real_get = ct.get
    monkeypatch.setattr(ct, "get", lambda url, *a: b"{}" if url == ct.LIST else real_get(url, *a))
    monkeypatch.setattr(ct, "logs_for", lambda *a, **k: [ct.Log(URL, fetch=fake)])
    assert cli.main(["past", "2026-12-25T12", "--minutes", "2", "--json", "--list", str(warnings)]) == 0
    out, err = capsys.readouterr()
    assert json.loads(out)["name"] == FAKE
    assert "120 certificates" in err and "1 of them set off an alarm" in err


def test_live_command_stops_in_time(capsys, monkeypatch):
    monkeypatch.setattr(ct, "get", lambda *a, **k: b"{}")
    monkeypatch.setattr(ct, "logs_for", lambda *a, **k: [ct.Log(URL)])
    monkeypatch.setattr(ct, "follow", lambda choose: iter(choose() and [Entry(1798200000, (FAKE,)), None, Entry(1798200001, ("late.example",))]))
    assert cli.main(["live", "--minutes", "-1"]) == 0
    out, err = capsys.readouterr()
    assert "Allegro" in out and "pl-oferta00000001[.]sbs" in out and "1 certificates, 1 different names, 1 alarms" in err


def test_mistakes_get_a_short_answer(capsys, tmp_path):
    assert cli.main(["check", "x.example", "--brands", str(tmp_path / "nothing.json")]) == 2
    assert capsys.readouterr().err.startswith("spotter: ")
    with pytest.raises(SystemExit):
        cli.main(["past", "yesterday"])
