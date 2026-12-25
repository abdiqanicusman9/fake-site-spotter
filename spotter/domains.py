"""Takes a website name apart, and undoes the tricks that make one name look like another."""
from __future__ import annotations

import unicodedata
from functools import lru_cache
from importlib.resources import files
from typing import NamedTuple


class Parts(NamedTuple):
    sub: tuple[str, ...]        # allegro              the owner of the domain can put anything here
    main: str                   # smart-95762          what somebody registered
    suffix: str                 # cfd
    hosted: bool                # True for pages.dev and the like, where anybody gets a free name


class Suffixes:
    """The Public Suffix List: which endings are sold or handed out to the public."""

    def __init__(self, text: str):
        self.rules: dict[str, bool] = {}
        private = False
        for line in text.splitlines():
            if "BEGIN PRIVATE" in line:
                private = True
            rule = line.strip()
            if rule and not rule.startswith("//"):
                self.rules[to_ascii(rule.split()[0])] = private
        self.split = lru_cache(200_000)(self._split)

    def _split(self, name: str) -> Parts:
        labels = name.split(".")
        size, hosted = 1, False
        for i in range(len(labels)):
            tail = ".".join(labels[i:])
            if "!" + tail in self.rules:
                size, hosted = len(labels) - i - 1, self.rules["!" + tail]
                break
            wild = "*." + ".".join(labels[i + 1:])
            rule = tail if tail in self.rules else wild if i + 1 < len(labels) and wild in self.rules else None
            if rule:
                size, hosted = len(labels) - i, self.rules[rule]
                break
        cut = len(labels) - size
        return Parts(tuple(labels[:max(0, cut - 1)]), labels[cut - 1] if cut > 0 else "", ".".join(labels[cut:]), hosted)


def to_ascii(name: str) -> str:
    return ".".join(p if p.isascii() else "xn--" + p.encode("punycode").decode() for p in name.split("."))


def to_unicode(label: str) -> str:
    """xn--albilet-b9a is what a browser may show as alębilet."""
    if label.startswith("xn--"):
        try:
            return label[4:].encode("ascii").decode("punycode")
        except (UnicodeError, ValueError):
            pass
    return label


# Letters of other alphabets that look like ours. Accents are removed separately.
TWINS = str.maketrans({
    "а": "a", "в": "b", "с": "c", "ԁ": "d", "е": "e", "ғ": "f", "ɡ": "g", "һ": "h", "н": "h", "і": "i", "ї": "i", "ј": "j", "к": "k", "ӏ": "l",
    "м": "m", "п": "n", "о": "o", "р": "p", "ԛ": "q", "г": "r", "ѕ": "s", "т": "t", "ц": "u", "ѵ": "v", "ѡ": "w", "ԝ": "w", "х": "x", "у": "y",
    "α": "a", "β": "b", "ε": "e", "η": "n", "ι": "i", "κ": "k", "ν": "v", "ο": "o", "ρ": "p", "τ": "t", "υ": "u", "χ": "x", "ω": "w",
    "ı": "i", "ł": "l", "ø": "o", "đ": "d", "ħ": "h", "ŧ": "t", "ß": "b", "ƅ": "b", "ɑ": "a", "ɩ": "i", "ʟ": "l", "ƶ": "z", "ɴ": "n", "ʀ": "r"})


def plain(text: str) -> str:
    """The same word in ordinary letters: alębilet becomes alebilet, pаypal (with a Russian а) becomes paypal."""
    if text.isascii():
        return text
    text = unicodedata.normalize("NFKD", text.translate(TWINS))
    return "".join(c for c in text if not unicodedata.combining(c)).translate(TWINS).lower()


SAME = str.maketrans({"i": "l", "1": "l", "0": "o", "5": "s", "3": "e", "4": "a", "q": "g"})


def shape(text: str) -> str:
    """How a word looks at a glance. Words with the same shape are easy to mix up: allegro and aIIegro, amazon and arnazon."""
    return plain(text).translate(SAME).replace("rn", "m").replace("vv", "w")


def squeeze(text: str) -> str:
    """Doubled letters count once: ollx becomes olx."""
    return "".join(c for i, c in enumerate(text) if not i or c != text[i - 1])


@lru_cache(1)
def suffixes() -> Suffixes:
    return Suffixes(files(__package__).joinpath("data/public_suffix_list.dat").read_text(encoding="utf-8"))
