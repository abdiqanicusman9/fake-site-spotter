from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from . import __version__, ct, measure
from .domains import to_ascii
from .score import ALARM, Verdict, load
from .watch import Alarm, Watch, defang


def explain(v: Verdict) -> str:
    head = f"{defang(v.name)}  {v.score}/100  {'ALARM' if v.alarm else 'no alarm'}, looks like {v.brand}"
    return "\n".join([head] + [f"  {p:+4d}  {text}" for p, text in v.reasons])


def show(alarm: Alarm, as_json: bool) -> None:
    if as_json:
        print(json.dumps(alarm.event(), ensure_ascii=False), flush=True)
    else:
        v = alarm.verdict
        when = datetime.fromtimestamp(alarm.ts, timezone.utc)
        print(f"{when:%Y-%m-%d %H:%M:%S}  {v.score:3d}  {v.brand:<16} {defang(v.name)}\n{'':26}{'; '.join(r for _, r in v.reasons)}", flush=True)


def note(text: str) -> None:
    print(text, file=sys.stderr, flush=True)


def hour(text: str) -> float:
    try:
        t = datetime.fromisoformat(text if ":" in text else text + ":00")
    except ValueError:
        raise argparse.ArgumentTypeError("write the hour like 2026-12-20T14, in UTC") from None
    return t.replace(tzinfo=timezone.utc).timestamp()


def check(args: argparse.Namespace) -> int:
    spotter, found = load(args.brands), False
    names = args.name or [line.split()[0] for line in sys.stdin if line.strip()]
    for name in names:
        name = name.split("://", 1)[-1].split("/", 1)[0].split(":", 1)[0].replace("[.]", ".")
        verdict = spotter.check(to_ascii(name.lower()))
        found |= bool(verdict and verdict.alarm)
        if verdict:
            print(explain(verdict))
        elif args.name:
            print(f"{defang(name)}  nothing found: no watched brand in it, or it belongs to the brand")
    return 1 if found else 0


def live(args: argparse.Namespace) -> int:
    watch = Watch(load(args.brands))
    meter = ct.Meter(args.max_mb)

    def choose() -> list[ct.Log]:
        logs = ct.logs_for(time.time(), json.loads(ct.get(ct.LIST, meter)), meter)
        note("Reading " + ", ".join(log.url.removeprefix("https://").strip("/") for log in logs))
        return logs

    count = len(watch.spotter.brands)
    note(f"Watching for {count} brand{'s' if count != 1 else ''}. Ctrl+C stops.")
    until = time.time() + args.minutes * 60 if args.minutes else None
    said = time.time()
    alarms = 0
    try:
        for alarm in watch.run(ct.follow(choose), until):
            if alarm:
                alarms += 1
                show(alarm, args.json)
            elif time.time() - said > 60:
                said = time.time()
                note(f"... {watch.names:,} new names, {alarms} alarms, {meter.used / 1e6:.1f} MB read")
    except KeyboardInterrupt:
        pass
    except RuntimeError as exc:
        note(str(exc))
    note(f"{watch.certificates:,} certificates, {watch.names:,} different names, {alarms} alarms, {meter.used / 1e6:.1f} MB read")
    return 0


def past(args: argparse.Namespace) -> int:
    meter, spotter = ct.Meter(args.max_mb), load(args.brands)
    logs = ct.logs_for(args.hour, json.loads(ct.get(ct.LIST, meter)), meter)
    logs = [log for log in logs if args.log in log.url][:1] or logs[:1]
    note(f"Reading {args.minutes} minutes from {logs[0].url}, about {args.minutes * 0.35:.0f} MB")
    table = measure.warning_list(args.list) if args.list else {}
    result = measure.compare(spotter, logs[0].between(args.hour, args.hour + args.minutes * 60), table)
    for alarm in result.alarms:
        show(alarm, args.json)
    for line in result.lines() if table else result.lines()[:1]:
        note(line)
    return 0


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    p = argparse.ArgumentParser(prog="spotter", description="Finds website names that imitate a known company, as soon as they get a certificate.")
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="command", required=True)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--brands", type=Path, help="your own watch list, in the same form as spotter/data/brands.json")

    c = sub.add_parser("check", parents=[common], help="explain the score of one or more names", description=f"An alarm needs {ALARM} points. The exit code is 1 when there is one.")
    c.add_argument("name", nargs="*", help="website names; without any, they are read from standard input")
    c.set_defaults(run=check)
    c = sub.add_parser("live", parents=[common], help="watch new certificates as they are issued")
    c.add_argument("--minutes", type=float, help="stop after this many minutes")
    c.add_argument("--json", action="store_true", help="one JSON object per line, for a SIEM")
    c.add_argument("--max-mb", type=float, default=2000, help="stop after reading this much (default 2000)")
    c.set_defaults(run=live)
    c = sub.add_parser("past", parents=[common], help="go through certificates from an earlier time")
    c.add_argument("hour", type=hour, help="start, in UTC, like 2026-12-20T14")
    c.add_argument("--minutes", type=float, default=60)
    c.add_argument("--log", default="willow", help="part of the address of the log to read (default willow)")
    c.add_argument("--list", type=Path, help="CERT Polska's domains.json, to see which alarms were confirmed and how early they came")
    c.add_argument("--json", action="store_true")
    c.add_argument("--max-mb", type=float, default=200)
    c.set_defaults(run=past)
    args = p.parse_args(argv)
    try:
        return args.run(args)
    except (OSError, ValueError) as exc:
        note(f"spotter: {exc}")
        return 2
