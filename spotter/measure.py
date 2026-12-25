"""Compares alarms with a list of confirmed fakes, to see how many were caught and how early."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from statistics import median
from typing import Iterable, NamedTuple

from .ct import Entry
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


def listed(name: str, table: dict[str, float]) -> str | None:
    """The list entry that covers this name. An entry also covers everything below it."""
    labels = name.split(".")
    return next((tail for i in range(len(labels) - 1) if (tail := ".".join(labels[i:])) in table), None)


class Result(NamedTuple):
    certificates: int
    names: int
    alarms: list[Alarm]
    seen: dict[str, tuple[float, str]]          # list entry -> first certificate for it in this time, and the name in it
    caught: dict[str, tuple[Alarm, float]]      # list entry -> its alarm, and seconds from the alarm to the listing

    def lead(self) -> list[float]:
        return sorted(s for _, s in self.caught.values())

    def lines(self) -> list[str]:
        early = [s / 3600 for s in self.lead() if s > 0]
        out = [f"{self.certificates:,} certificates with {self.names:,} different names, {len(self.alarms)} alarms",
               f"{len(self.seen)} addresses from the warning list got a certificate in this time, {len(self.caught)} of them set off an alarm"]
        if early:
            out.append(f"{len(early)} alarms came before the address was on the list, half of them at least {median(early):.1f} hours before")
        return out


def compare(spotter: Spotter, entries: Iterable[Entry], table: dict[str, float]) -> Result:
    watch, alarms, seen, caught = Watch(spotter), [], {}, {}
    for entry in entries:
        for name in dict.fromkeys(n.lower().removeprefix("*.").strip(".") for n in entry.names):
            if (hit := listed(name, table)) and hit not in seen:
                seen[hit] = (entry.ts, name)
        for alarm in watch.feed(entry):
            alarms.append(alarm)
            if hit := listed(alarm.verdict.name, table):
                caught.setdefault(hit, (alarm, table[hit] - alarm.ts))
    return Result(watch.certificates, watch.names, alarms, seen, caught)
