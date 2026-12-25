import json

import pytest

from spotter.score import ALARM, THROWAWAY, load, one_edit


@pytest.fixture(scope="module")
def spotter():
    return load()


def score(spotter, name, **kw):
    v = spotter.check(name, **kw)
    return v.score if v else 0


# Made-up names, built the way the confirmed fakes are built
@pytest.mark.parametrize("name, brand", [
    ("allegro.pl-oferta00000001.sbs", "Allegro"),
    ("allegrolokainie.oferta-00000001.shop", "Allegro"),
    ("allegro-lokalnie.example-00001.cfd", "Allegro"),
    ("xn--albilet-b9a.example.click", "Alebilet"),
    ("aldideals.example-store.shop", "Aldi"),
    ("login-paypal.example-check.com", "PayPal"),
    ("paypal.com.example-check.com", "PayPal"),
    ("secure.mbank.pl.example-check.com", "mBank"),
    ("microsoftonllne.net", "Microsoft"),
    ("xn--pypal-4ve.com", "PayPal"),
    ("wallet-trezor-example.pages.dev", "Trezor"),
    ("in-post-paczka.example.lol", "InPost"),
    ("netfliix-payment.com", "Netflix"),
    ("ollx-polska.example.lol", "OLX"),
])
def test_fakes_set_off_an_alarm(spotter, name, brand):
    v = spotter.check(name)
    assert v and v.brand == brand and v.alarm, v


@pytest.mark.parametrize("name", [
    "allegro.pl", "login.allegro.pl", "www.paypal.com", "applepay.apple", "paypalobjects.com", "ipko.pl", "m.facebook.com",   # their own
    "hosting.com", "billing.example.com", "marketing-example.com",          # -ing is not the bank ING
    "booking.hotel-example.com", "onlinebooking-example.com",                # every hotel has one
    "energy-example.com", "finance-login.example.com", "pochta.example.ru",  # ordinary words close to a brand
    "olx.com.tr", "google.com.pl",                                           # looks like olx.com with an ending, is a national site
    "roblox-tycoon-script.pages.dev",                                        # about a brand
    "aspmx.l.google.com.example.it",                                         # a mistyped mail setting
    "cache.netflix.com.example.my.id",                                       # a VPN tunnel
    "azuregateway-64a73879-d096-a1d1.vpn.example.com",                       # a1d1 is not aldi
    "example.com", "com", "", "a..b",
])
def test_ordinary_names_stay_quiet(spotter, name):
    assert score(spotter, name) < ALARM


def test_names_under_ph_prove_little(spotter):
    assert score(spotter, "facebook-login-example.ph") < ALARM <= score(spotter, "facebook-login-example.com")


def test_popular_sites_and_shared_certificates_lose_points(spotter):
    assert "adobelogin.com" in spotter.popular and score(spotter, "adobelogin.com") < ALARM
    name = "paypal-login-example.com"
    assert score(spotter, name, in_certificate=90) == score(spotter, name) - 15


def test_every_point_has_a_reason(spotter):
    v = spotter.check("allegro.pl-oferta00000001.sbs")
    assert min(100, sum(p for p, _ in v.reasons)) == v.score == 100
    assert all(text for _, text in v.reasons)


def test_order_page_without_a_brand(spotter):
    v = spotter.check("oferta00000001.sbs")
    assert v.brand == THROWAWAY and v.alarm
    assert spotter.check("pl-0ferta00000001.cfd").alarm and spotter.check("pl-oqloszenie00000001.cfd").alarm and spotter.check("000000001.cfd").alarm
    for quiet in ("1234567.cfd", "123456789.com", "oferta2026.sbs", "oferta.sbs", "oferta00000001.com", "house00000001.sbs", "oferta00000001.pages.dev"):
        assert spotter.check(quiet) is None, quiet


def test_free_name_under_a_brand_is_not_the_brand(spotter):
    """Anybody can rent storage from Amazon, so the address must not count as Amazon's own."""
    assert spotter.check("paypal-login-example.s3.amazonaws.com").alarm
    assert spotter.check("bucket-example.s3.amazonaws.com") is None


def test_one_typing_mistake():
    typos = one_edit("abc")
    assert {"ab", "acb", "abcd", "xbc"} <= typos and "abc" not in typos and "a" not in typos


def test_own_watch_list(tmp_path):
    mine = tmp_path / "mine.json"
    mine.write_text(json.dumps([{"name": "My Bakery", "words": ["mybakery"], "real": ["mybakery.example"]}]), encoding="utf-8")
    s = load(mine)
    assert s.check("mybakery-orders.shop").alarm and s.check("www.mybakery.example") is None and s.check("paypal-login.shop") is None


def test_built_in_lists_make_sense(spotter):
    assert len({b.name for b in spotter.brands}) == len(spotter.brands) >= 90
    for b in spotter.brands:
        assert b.words and all(w == w.lower() and w.isalnum() for w in b.words), b
        assert b.real and all("." in d and d == d.lower() for d in b.real), b
        assert all(spotter.check(d) is None for d in b.real if not spotter.table.split(d).hosted), b
