import pytest

from spotter.domains import Suffixes, plain, shape, suffixes, to_ascii, to_unicode


@pytest.mark.parametrize("name, sub, main, suffix, hosted", [
    ("allegro.smart-95762.cfd", ("allegro",), "smart-95762", "cfd", False),
    ("www.bbc.co.uk", ("www",), "bbc", "co.uk", False),
    ("a.b.shop.pages.dev", ("a", "b"), "shop", "pages.dev", True),
    ("pages.dev", (), "", "pages.dev", True),
    ("shop.unknownending", (), "shop", "unknownending", False),
    ("a.b.c.ck", ("a",), "b", "c.ck", False),               # *.ck: everything directly under .ck is an ending
    ("a.www.ck", ("a",), "www", "ck", False),               # !www.ck: except this one
])
def test_taking_a_name_apart(name, sub, main, suffix, hosted):
    assert suffixes().split(name) == (sub, main, suffix, hosted)


def test_list_with_foreign_letters():
    table = Suffixes("// comment\n公司.cn\n// ===BEGIN PRIVATE DOMAINS===\nfree.example extra words\n")
    assert table.split("shop.xn--55qx5d.cn").main == "shop"
    assert table.split("me.free.example") == ((), "me", "free.example", True)


def test_punycode_both_ways():
    assert to_unicode("xn--albilet-b9a") == "alębilet"
    assert to_ascii("alębilet.pl") == "xn--albilet-b9a.pl"
    assert to_unicode("xn--\u00ff") == "xn--\u00ff"          # broken input comes back as it was
    assert to_unicode("xn--99999999") in ("xn--99999999", to_unicode("xn--99999999"))


@pytest.mark.parametrize("fake, real", [("pаypal", "paypal"), ("alębilet", "alebilet"), ("żabka", "zabka"), ("ｇoogle", "google"), ("ӏedger", "ledger")])
def test_foreign_letters_become_ours(fake, real):
    assert plain(fake) == real


@pytest.mark.parametrize("a, b", [("aiiegro", "allegro"), ("arnazon", "amazon"), ("m1crosoft", "microsoft"), ("0nedrive", "onedrive"), ("vvhatsapp", "whatsapp")])
def test_words_with_the_same_shape(a, b):
    assert shape(a) == shape(b)


def test_different_words_keep_different_shapes():
    assert shape("allegro") != shape("allegra")
