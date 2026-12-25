"""Turns a stream of certificates into alarms, one per registered domain or campaign."""
from __future__ import annotations

import re
import time
from datetime import datetime, timezone
from typing import Iterable, Iterator, NamedTuple

from .ct import Entry, Fresh
from .score import Spotter, Verdict


class Alarm(NamedTuple):
    ts: float
    domain: str                 # what somebody registered, or the free name they got
    verdict: Verdict

    def event(self) -> dict:
        """Flat, so a SIEM can take it as it is."""
        when = datetime.fromtimestamp(self.ts, timezone.utc)
        return {"time": when.isoformat(timespec="seconds").replace("+00:00", "Z"), "rule": "lookalike_certificate", "name": self.verdict.name,
                "domain": self.domain, "brand": self.verdict.brand, "score": self.verdict.score, "reasons": [r for _, r in self.verdict.reasons]}


def defang(name: str) -> str:
    """allegro.example[.]shop can't be clicked by accident."""
    return "[.]".join(name.rsplit(".", 1))


class Watch:
    def __init__(self, spotter: Spotter, fresh: Fresh | None = None):
        self.spotter, self.fresh = spotter, fresh or Fresh()
        self.told: dict[str, int] = {}                  # domain or campaign -> alarms held back after the first
        self.names = self.certificates = 0

    def feed(self, entry: Entry) -> Iterator[Alarm]:
        self.certificates += 1
        size = len(set(entry.names))
        best: dict[str, Verdict] = {}
        for name in self.fresh.names(entry):
            self.names += 1
            verdict = self.spotter.check(name, size)
            if verdict and verdict.alarm:
                parts = self.spotter.table.split(name)
                domain = f"{parts.main}.{parts.suffix}"
                if domain not in best or verdict.score > best[domain].score:
                    best[domain] = verdict
        for domain, verdict in best.items():
            key = self.campaign(domain, verdict)
            if key in self.told:
                self.told[key] += 1
            else:
                if len(self.told) > 200_000:
                    self.told.clear()
                self.told[key] = 0
                yield Alarm(entry.ts, domain, verdict)

    def campaign(self, domain: str, verdict: Verdict) -> str:
        """netflix-signin-update-payment on fifty rented servers is one story, not fifty."""
        if self.spotter.table.split(domain).hosted:
            return verdict.brand + " " + re.sub(r"\d+", "#", verdict.label)
        return domain

    @property
    def repeats(self) -> int:
        return sum(self.told.values())

    def run(self, entries: Iterable[Entry | None], until: float | None = None) -> Iterator[Alarm | None]:
        for entry in entries:
            if entry is None:
                yield None
                if until and time.time() >= until:
                    return
            else:
                yield from self.feed(entry)
