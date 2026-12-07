#!/usr/bin/env python3
"""Validate rates.json against schema 1 used by the iOS and Android apps."""

from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path

REQUIRED_TOP = ("schema", "version", "federalWeeks", "states")
FEDERAL_KEYS = ("weekEnding", "rate", "judgmentStart", "judgmentEnd")
WA_POST_KEYS = ("start", "end", "general", "tortPrivate", "tortPublic", "source")


def parse_date(value, field):
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except (TypeError, ValueError) as exc:
        raise SystemExit(f"{field}: invalid date {value!r}") from exc


def require_number(value, field):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise SystemExit(f"{field} is not a number: {value!r}")
    if not (0 < float(value) < 30):
        raise SystemExit(f"{field} is outside the expected 0-30% range: {value!r}")


def validate(path: Path) -> None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise SystemExit(f"{path} is not valid JSON: {exc}") from exc

    if not isinstance(data, dict):
        raise SystemExit(f"{path} must be a JSON object")
    if data.get("schema") != 1:
        raise SystemExit(f"schema must be 1, got {data.get('schema')!r}")
    missing = [key for key in REQUIRED_TOP if key not in data]
    if missing:
        raise SystemExit(f"missing top-level keys: {missing}")
    if not isinstance(data["version"], str) or not data["version"]:
        raise SystemExit("version must be a non-empty string")

    weeks = data["federalWeeks"]
    if not isinstance(weeks, list) or not weeks:
        raise SystemExit("federalWeeks must be a non-empty list")

    seen = set()
    previous = None
    for i, week in enumerate(weeks):
        if not isinstance(week, dict):
            raise SystemExit(f"federalWeeks[{i}] must be an object")
        for key in FEDERAL_KEYS:
            if key not in week:
                raise SystemExit(f"federalWeeks[{i}] missing {key}")
        require_number(week["rate"], f"federalWeeks[{i}].rate")
        week_ending = parse_date(week["weekEnding"], f"federalWeeks[{i}].weekEnding")
        if week_ending.weekday() != 4:
            raise SystemExit(
                f"federalWeeks[{i}].weekEnding is not a Friday: {week_ending}"
            )
        start = parse_date(week["judgmentStart"], f"federalWeeks[{i}].judgmentStart")
        end = parse_date(week["judgmentEnd"], f"federalWeeks[{i}].judgmentEnd")
        if (start - week_ending).days != 3 or (end - week_ending).days != 9:
            raise SystemExit(
                f"federalWeeks[{i}] judgment window is not the Monday-Sunday "
                f"after weekEnding {week_ending}"
            )
        if week["weekEnding"] in seen:
            raise SystemExit(f"duplicate federal weekEnding {week['weekEnding']}")
        seen.add(week["weekEnding"])
        if previous is not None and week_ending <= previous:
            raise SystemExit("federalWeeks must be strictly increasing by weekEnding")
        previous = week_ending

    states = data["states"]
    if not isinstance(states, dict):
        raise SystemExit("states must be an object")

    washington = states.get("washington")
    if washington is not None:
        if not isinstance(washington, dict) or not isinstance(washington.get("post"), list):
            raise SystemExit("states.washington.post must be a list")
        previous_end = None
        for i, entry in enumerate(washington["post"]):
            if not isinstance(entry, dict):
                raise SystemExit(f"washington.post[{i}] must be an object")
            for key in WA_POST_KEYS:
                if key not in entry:
                    raise SystemExit(f"washington.post[{i}] missing {key}")
            for key in ("general", "tortPrivate", "tortPublic"):
                require_number(entry[key], f"washington.post[{i}].{key}")
            if not isinstance(entry["source"], str) or not entry["source"].startswith(
                "http"
            ):
                raise SystemExit(f"washington.post[{i}].source must be an http(s) URL")
            start = parse_date(entry["start"], f"washington.post[{i}].start")
            end = parse_date(entry["end"], f"washington.post[{i}].end")
            if end < start:
                raise SystemExit(f"washington.post[{i}] end is before start")
            if previous_end is not None and start <= previous_end:
                raise SystemExit("washington.post periods must be in order and not overlap")
            previous_end = end

    print(
        f"OK: {path} schema 1, {len(weeks)} federal weeks, version {data['version']}"
    )


if __name__ == "__main__":
    validate(Path(sys.argv[1] if len(sys.argv) > 1 else "rates.json"))
