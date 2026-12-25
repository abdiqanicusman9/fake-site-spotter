"""Compares alarms with a list of confirmed fakes, to see how many were caught and how early."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from statistics import median
from typing import Iterable, NamedTuple

from .ct import Entry
from .domains import Suffixes
from .score import Spotter
from .watch import Alarm, Watch


def warning_list(path: str | Path) -> dict[str, float]:
    """CERT Polska's domains.json: address -> the moment it was put on the list."""
    out: dict[str, float] = {}
    for row in json.loads(Path(path).read_text(encoding="utf-8")):
        when = datetime.fromisoformat(row["InsertDate"].replace("Z", "+00:00"))
        when = when if when.tzinfo else when.replace(tzinfo=timezone.utc)
        name = row["DomainAddress"].lower().strip(".")
        out[name] = min(when.timestamp(), out.get(name, float("inf")))
    return out


class Listed:
    """Finds the list entry that belongs to a name from a certificate.

    An entry covers everything below it. The other way round counts too: a certificate for 482739105.cfd belongs to the entry
    vinted.482739105.cfd, because the whole domain is in the same hands. That is not true for hosting companies' domains.
    """

    def __init__(self, table: dict[str, float], suffixes: Suffixes):
        self.table, self.split, self.below = table, suffixes.split, {}
        for name, ts in table.items():
            parts = self.split(name)
            domain = f"{parts.main}.{parts.suffix}"
            if parts.sub and not parts.hosted and ts < table.get(self.below.get(domain, ""), float("inf")):
                self.below[domain] = name

    def __call__(self, name: str) -> str | None:
        labels = name.split(".")
        for i in range(len(labels) - 1):
            if (tail := ".".join(labels[i:])) in self.table:
                return tail
        return self.below.get(name.removeprefix("www."))


class Result(NamedTuple):
    certificates: int
    names: int
    alarms: list[Alarm]
    repeats: int                                # further names of the same domains and campaigns
    seen: dict[str, tuple[float, str]]          # list entry -> first certificate for it in this time, and the name in it
    caught: dict[str, tuple[Alarm, float]]      # list entry -> its alarm, and seconds from the alarm to the listing

    def lead(self) -> list[float]:
        return sorted(s for _, s in self.caught.values())

    def lines(self) -> list[str]:
        early = [s / 3600 for s in self.lead() if s > 0]
        out = [f"{self.certificates:,} certificates with {self.names:,} different names, {len(self.alarms)} alarms (and {self.repeats} repeats)",
               f"{len(self.seen)} addresses from the warning list got a certificate in this time, {len(self.caught)} of them set off an alarm"]
        if early:
            out.append(f"{len(early)} alarms came before the address was on the list, half of them at least {median(early):.1f} hours before")
        return out


def compare(spotter: Spotter, entries: Iterable[Entry], table: dict[str, float]) -> Result:
    watch, listed, alarms, seen, caught = Watch(spotter), Listed(table, spotter.table), [], {}, {}
    for entry in entries:
        for name in dict.fromkeys(n.lower().removeprefix("*.").strip(".") for n in entry.names):
            if (hit := listed(name)) and hit not in seen:
                seen[hit] = (entry.ts, name)
        for alarm in watch.feed(entry):
            alarms.append(alarm)
            if hit := listed(alarm.verdict.name):
                caught.setdefault(hit, (alarm, table[hit] - alarm.ts))
    return Result(watch.certificates, watch.names, alarms, watch.repeats, seen, caught)
