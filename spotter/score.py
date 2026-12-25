"""Decides how much a website name looks like it wants to be taken for somebody else.

Points are added and taken away, and every step leaves a sentence, so an alarm can always be explained.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from functools import lru_cache
from importlib.resources import files
from pathlib import Path

from .domains import Parts, Suffixes, plain, shape, squeeze, suffixes, to_unicode

ALARM = 60
THROWAWAY = "(any shop)"                # built like a page for one fake order, without saying whose
LETTERS = "abcdefghijklmnopqrstuvwxyz0123456789"


@dataclass(frozen=True)
class Brand:
    name: str
    words: tuple[str, ...]              # how the name is written in web addresses
    real: tuple[str, ...]               # its own domains, never reported
    common: bool = False                # also an ordinary word (booking, apple), so the name alone proves nothing
    money: bool = False                 # a bank, wallet or payment service


@dataclass
class Verdict:
    name: str
    brand: str
    score: int
    reasons: list[tuple[int, str]] = field(default_factory=list)
    label: str = ""                     # the part of the name that gave it away

    @property
    def alarm(self) -> bool:
        return self.score >= ALARM


def one_edit(word: str) -> set[str]:
    """Every string one typing mistake away: a letter missing, added, changed, or two letters swapped."""
    cuts = [(word[:i], word[i:]) for i in range(len(word) + 1)]
    out = {a + b[1:] for a, b in cuts if b} | {a + b[1] + b[0] + b[2:] for a, b in cuts if len(b) > 1}
    for c in LETTERS:
        out |= {a + c + b for a, b in cuts} | {a + c + b[1:] for a, b in cuts if b}
    return out - {word}


class Spotter:
    def __init__(self, brands: list[Brand], words: dict, popular: set[str] = frozenset(), table: Suffixes | None = None):
        self.brands, self.popular, self.table = brands, popular, table or suffixes()
        self.bait, self.soft, self.order = set(words["bait"]), set(words["soft_bait"]), set(words["order_words"])
        self.cheap, self.normal, self.wild = set(words["cheap_suffixes"]), set(words["normal_words"]), set(words["wild_suffixes"])
        self.about = set(words["about_words"])
        self.glue = self.bait | self.soft | self.order | set(words["filler"])
        self.longest = max(map(len, self.glue))
        self.word: dict[str, Brand] = {}
        self.shapes: dict[str, tuple[Brand, str]] = {}
        self.typos: dict[str, tuple[Brand, str]] = {}
        self.squeezed = {squeeze(shape(w)): (b, w) for b in brands for w in b.words if len(w) < 6}
        self.order_shapes = {shape(w): w for w in self.order}
        self.owners = {d: b for b in brands for d in b.real}
        self.owners |= {w: b for b in brands for w in b.words if w in self.table.rules}     # .apple and .google are whole endings
        for b in brands:
            for w in b.words:
                self.word[w] = b
                self.shapes.setdefault(shape(w), (b, w))
        for w, b in self.word.items():
            if len(shape(w)) >= 6:
                for typo in one_edit(shape(w)):
                    self.typos.setdefault(typo, (b, w))
        by_length = sorted(self.word, key=len, reverse=True)
        self.inside = re.compile("|".join(map(re.escape, by_length)))
        fronts = sorted((d for d in self.owners if "." in d), key=len, reverse=True)
        self.front = re.compile(r"(.*?)(?<![a-z0-9-])(" + "|".join(map(re.escape, fronts)) + r")(?=[.-])")

        self.in_label = lru_cache(100_000)(self._in_label)     # www, mail and api come by all the time

    def owned(self, name: str) -> bool:
        labels = name.split(".")
        return any(".".join(labels[i:]) in self.owners for i in range(len(labels)))

    def made_of(self, text: str) -> list[str] | None:
        """Splits a remainder like 'deals' or 'ukstore' into known words, or None."""
        best: list[list[str] | None] = [[]] + [None] * len(text)
        for end in range(1, len(text) + 1):
            for start in range(max(0, end - self.longest), end):
                if best[start] is not None and (text[start:end] in self.glue or text[start:end].isdigit()):
                    best[end] = best[start] + [text[start:end]]
                    break
        return best[-1]

    def _in_label(self, label: str) -> tuple[Brand, int, str, list[str]] | None:
        """The best sign of a brand inside one label, with the other words found next to it."""
        shown = to_unicode(label)
        text = plain(shown)
        tokens = [t for t in re.split(r"[-_]", text) if t]
        found: list[tuple[int, Brand, str, list[str]]] = []

        def add(points: int, brand: Brand, reason: str, rest: list[str]) -> None:
            found.append((points, brand, reason, rest))

        foreign = not shown.isascii()
        spans = [(i, i + n) for n in (1, 2, 3) for i in range(len(tokens) - n + 1)]
        for i, j in spans:
            token, rest = "".join(tokens[i:j]), tokens[:i] + tokens[j:]
            if j - i > 1:                               # allegro-lokalnie, in-post: only when the pieces make exactly the brand
                w = token if token in self.word else self.shapes[shape(token)][1] if len(token) >= 6 and shape(token) in self.shapes else None
                if w and not any(t in self.word for t in tokens[i:j]):
                    add(45, self.word[w], f"“{'-'.join(tokens[i:j])}” is {w} with a dash in it", rest)
                continue
            bare = token.strip("0123456789")
            if token in self.word or bare in self.word:
                w = token if token in self.word else bare
                if foreign:
                    add(70, self.word[w], f"“{shown}” is {w} written with foreign letters", rest)
                else:
                    add(40, self.word[w], f"uses the name {w}", rest + ([token.replace(w, "", 1)] if token != w else []))
                continue
            if token in self.normal:
                continue
            look = shape(token)
            if len(token) >= 4 and look in self.shapes and sum(map(str.isdigit, token)) * 3 <= len(token):
                b, w = self.shapes[look]
                add(60 if len(w) > 4 else 45, b, f"“{token}” looks like {w} at a glance", rest)
            elif len(token) >= 6 and look in self.typos:
                b, w = self.typos[look]
                add(35 if b.common else 45, b, f"“{token}” is one letter away from {w}", rest)
            elif squeeze(look) in self.squeezed and len(token) == len(self.squeezed[squeeze(look)][1]) + 1:
                b, w = self.squeezed[squeeze(look)]
                add(45, b, f"“{token}” is {w} with a letter doubled", rest)
            for m in self.inside.finditer(token):
                w, before, after = m.group(), token[:m.start()], token[m.end():]
                if self.word[w].common and (before or len(w) < 4) or before and after and len(w) < 4:
                    continue                            # onlinebooking, billing and marketing are not about Booking.com or the bank ING
                a, z = self.made_of(before), self.made_of(after)
                if a is not None and z is not None and (before or after):
                    add(40, self.word[w], f"“{token}” is {w} with “{'” and “'.join(a + z)}” attached", rest + a + z)
                elif len(w) >= 8:
                    add(35, self.word[w], f"“{token}” contains {w}", rest)
                elif len(w) >= 6 and not (before and after) and not self.word[w].common:
                    add(30, self.word[w], f"“{token}” {'ends' if before else 'starts'} with {w}", rest)
        if not found:
            return None
        points, brand, reason, rest = max(found, key=lambda f: (f[0], len(f[3])))
        return brand, points, reason, rest

    def check(self, name: str, in_certificate: int = 1) -> Verdict | None:
        """None when no watched brand is involved, or when the name belongs to one."""
        name = name.lower().strip().removeprefix("*.").strip(".")
        if "." not in name or self.owned(name) and not self.table.split(name).hosted:
            return None
        parts = self.table.split(name)
        labels = [(l, True) for l in (parts.main,) if l] + [(l, False) for l in parts.sub]
        hits = [(hit, main, label) for label, main in labels if (hit := self.in_label(label))]
        if not hits:
            return self.throwaway(name, parts)
        (brand, points, reason, rest), in_main, where = max(hits, key=lambda h: (h[0][1], h[1]))
        reasons = [(points, reason + ("" if in_main else f", in front of somebody else's domain {parts.main}.{parts.suffix}"))]

        front = self.front.match(name[:len(name) - len(parts.suffix) - 1] + ".")
        front = front if front and self.owners[front[2]] is brand else None
        if front and front[1] in ("", "www.", "www-", "m.", "login.", "account.", "accounts.", "secure.", "my."):
            reasons.append((25, f"starts with the real address {front[2]}, but doesn't end there"))
        elif front:
            reasons.append((-20, f"{front[1]}{front[2]} is a machine's name: used by VPN tunnels and mistyped DNS records, not to fool people"))
        if len(parts.sub) > 2:
            reasons.append((-15, f"{len(parts.sub)} parts in front of the domain, nobody reads that far"))
        others = [t for label, _ in labels if label != where for t in re.split(r"[-_]", plain(to_unicode(label))) if t]
        bait = self.baits(rest + others, self.bait | self.order)
        soft = self.baits(rest + others, self.soft)
        about = [t for t in rest + others if t in self.about]
        if bait:
            reasons.append((25 if len(bait) > 1 else 20, "bait: " + ", ".join(bait[:4])))
        elif soft:
            reasons.append((10, "shop talk: " + ", ".join(soft[:4])))
        cheap = self.is_cheap(parts)
        if cheap:
            reasons.append((15, f"ends in .{parts.suffix}, which fakes use far more than ordinary sites"))
        if parts.hosted:
            reasons.append((10, f"free name under {parts.suffix}"))
        if brand.money and (cheap or parts.hosted):
            reasons.append((10, "a bank or payment service would use its own address"))
        if re.search(r"\d{4,}", parts.main):
            reasons.append((10, "long number in the domain") if in_main else (20, "a long number where a company name should be"))
        elif not in_main and cheap and points >= 40:
            reasons.append((5, "somebody put the brand in front of a cheap domain"))
        if parts.suffix in self.wild:
            reasons.append((-40, f"under .{parts.suffix} even names nobody registered get certificates"))
        if about:
            reasons.append((-20, "talks about the brand instead of posing as it: " + ", ".join(about[:3])))
        if brand.common and not front and not (bait if in_main else self.baits(re.split(r"[-_]", parts.main), self.bait | self.order)):
            reasons.append((-25, f"{brand.words[0]} is also an ordinary word"))
        if f"{parts.main}.{parts.suffix}" in self.popular:
            reasons.append((-30, f"{parts.main}.{parts.suffix} is one of the million most visited sites, so it isn't new"))
        if in_certificate > 40:
            reasons.append((-15, f"shares its certificate with {in_certificate - 1} other names"))
        return Verdict(name, brand.name, max(0, min(100, sum(p for p, _ in reasons))), reasons, where)

    def is_cheap(self, parts: Parts) -> bool:
        return parts.suffix in self.cheap or not parts.hosted and parts.suffix.rsplit(".", 1)[-1] in self.cheap

    def baits(self, tokens: list[str], kind: set[str]) -> list[str]:
        out: list[str] = []
        for t in tokens:
            end = t.rstrip("0123456789")                # 0ferta712341: the zero belongs to the word, the rest doesn't
            if kind is not self.soft and shape(end) in self.order_shapes:
                out.append(self.order_shapes[shape(end)])
                continue
            t = end.lstrip("0123456789")
            pieces = [t] if t in kind else self.made_of(t) or ()
            out += [p for p in pieces if p in kind]
        return list(dict.fromkeys(out))

    def throwaway(self, name: str, parts: Parts) -> Verdict | None:
        """oferta5764523.sbs: no brand, because the brand comes later, in front of it, where the logs don't always show it."""
        if parts.hosted or not self.is_cheap(parts):
            return None
        number = max(re.findall(r"\d+", parts.main), key=len, default="")
        words = self.baits(re.split(r"[-_]", plain(to_unicode(parts.main))), self.order)
        if words and len(number) >= 4 and not (len(number) == 4 and number[:2] in ("19", "20")):
            first = "an order or offer word with a long number: " + ", ".join(words[:3]) + f" and {number}"
        elif len(number) >= 8 and number == parts.main:
            first = "the domain is nothing but a long number"
        else:
            return None
        reasons = [(35, first), (25, f"ends in .{parts.suffix}, which fakes use far more than ordinary sites")]
        return Verdict(name, THROWAWAY, 60, reasons, parts.main)


def load(path: str | Path | None = None) -> Spotter:
    """The built-in watch list, or your own file in the same form."""
    data = files(__package__).joinpath("data")
    text = Path(path).read_text(encoding="utf-8") if path else data.joinpath("brands.json").read_text(encoding="utf-8")
    brands = [Brand(b["name"], tuple(b["words"]), tuple(b["real"]), b.get("common", False), b.get("money", False)) for b in json.loads(text)]
    popular = data.joinpath("popular.txt").read_text(encoding="utf-8").split("\n")
    return Spotter(brands, json.loads(data.joinpath("words.json").read_text(encoding="utf-8")), {p for p in popular if p and p[0] != "#"})
