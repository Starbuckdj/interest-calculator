#!/usr/bin/env python3
"""Append official federal weekly 1-year CMT rates to rates.json.

Source: FRED series WGS1YR (Board of Governors of the Federal Reserve System,
H.15 Selected Interest Rates). The CSV needs no API key:
https://fred.stlouisfed.org/graph/fredgraph.csv?id=WGS1YR

28 U.S.C. 1961 uses the weekly average 1-year constant-maturity Treasury yield
for the calendar week preceding the date of the judgment. This file records
that as weekEnding (Friday) with a judgment window of the following Monday
through Sunday.

This script never invents a rate. It only writes observations present in the
official CSV. It leaves rates.json unchanged and exits 0 if the latest official
week is already present. It exits 1 and writes nothing if the source is
missing, unreadable, or stale.

Usage:
  python3 scripts/update_federal_week.py [--rates rates.json] [--dry-run]
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import os
import sys
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

FRED_CSV_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv?id=WGS1YR"
FRED_SERIES_URL = "https://fred.stlouisfed.org/series/WGS1YR"
USER_AGENT = (
    "Judgment-Interest-Calculator-rate-updater "
    "(https://github.com/Starbuckdj/interest-calculator)"
)
PACIFIC = ZoneInfo("America/Los_Angeles")
# Typical H.15 / FRED weekly release is Monday ~1:15 PM PT. Treat a missing
# expected Friday as stale rather than inventing a rate.
MAX_RATE = 30
MIN_RATE = 0


def today_pt() -> date:
    return datetime.now(PACIFIC).date()


def most_recent_friday(today: date) -> date:
    # weekday(): Monday=0 ... Friday=4
    return today - timedelta(days=(today.weekday() - 4) % 7)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rates", default="rates.json", help="Path to rates.json")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print what would be added without writing the file",
    )
    return parser.parse_args()


def fail(message: str) -> None:
    print(f"ERROR: {message}", file=sys.stderr)
    raise SystemExit(1)


def write_output(**values: str) -> None:
    output_path = os.environ.get("GITHUB_OUTPUT")
    if not output_path:
        return
    with open(output_path, "a", encoding="utf-8") as handle:
        for key, value in values.items():
            if "\n" in value:
                handle.write(f"{key}<<EOF\n{value}\nEOF\n")
            else:
                handle.write(f"{key}={value}\n")


def fetch_fred_csv() -> str:
    request = urllib.request.Request(FRED_CSV_URL, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            status = getattr(response, "status", 200)
            if status != 200:
                fail(f"FRED CSV returned HTTP {status}")
            body = response.read()
    except urllib.error.URLError as exc:
        fail(f"could not fetch FRED WGS1YR CSV: {exc}")
    if not body:
        fail("FRED WGS1YR CSV was empty")
    try:
        return body.decode("utf-8")
    except UnicodeDecodeError as exc:
        fail(f"FRED WGS1YR CSV was not UTF-8 text: {exc}")


def parse_observations(csv_text: str) -> list[tuple[date, float]]:
    rows = list(csv.reader(io.StringIO(csv_text)))
    if not rows:
        fail("FRED WGS1YR CSV had no rows")
    header = [cell.strip() for cell in rows[0]]
    date_name = next((name for name in ("DATE", "observation_date") if name in header), None)
    if date_name is None or "WGS1YR" not in header:
        fail(f"FRED WGS1YR CSV header was unexpected: {header!r}")
    date_idx = header.index(date_name)
    value_idx = header.index("WGS1YR")
    observations: list[tuple[date, float]] = []
    for raw in rows[1:]:
        if len(raw) <= max(date_idx, value_idx):
            continue
        date_text = raw[date_idx].strip()
        value_text = raw[value_idx].strip()
        if not date_text or value_text in {"", "."}:
            continue
        try:
            observed = datetime.strptime(date_text, "%Y-%m-%d").date()
        except ValueError:
            fail(f"FRED WGS1YR CSV had an invalid date: {date_text!r}")
        try:
            rate = float(value_text)
        except ValueError:
            fail(f"FRED WGS1YR CSV had a non-numeric rate for {date_text}: {value_text!r}")
        if not (MIN_RATE < rate < MAX_RATE):
            fail(f"FRED WGS1YR rate for {date_text} is outside 0-30%: {rate}")
        if observed.weekday() != 4:
            fail(f"FRED WGS1YR observation {date_text} is not a Friday")
        observations.append((observed, rate))
    if not observations:
        fail("FRED WGS1YR CSV had no usable observations")
    observations.sort(key=lambda item: item[0])
    return observations


def load_rates(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        fail(f"could not read {path}: {exc}")
    if data.get("schema") != 1 or not isinstance(data.get("federalWeeks"), list):
        fail(f"{path} is not a schema 1 rates file with federalWeeks")
    return data


def format_rate(rate: float) -> float:
    # Keep two-decimal official yields as 4.58, not 4.580000000000001.
    return round(rate, 2)


def format_week_line(week_ending: date, rate: float) -> str:
    return (
        '    {{"weekEnding": "{}", "rate": {:.2f}, '
        '"judgmentStart": "{}", "judgmentEnd": "{}"}}'
    ).format(
        week_ending.isoformat(),
        format_rate(rate),
        (week_ending + timedelta(days=3)).isoformat(),
        (week_ending + timedelta(days=9)).isoformat(),
    )


def write_federal_updates(path: Path, new_weeks: list[tuple[date, float]], version: str) -> None:
    """Append federal weeks in the repo's compact style without rewriting other state data."""
    import re

    text = path.read_text(encoding="utf-8")
    updated, n = re.subn(
        r'"version": "[^"]*"',
        f'"version": "{version}"',
        text,
        count=1,
    )
    if n != 1:
        fail(f"could not update the version field in {path}")

    pattern = r'("federalWeeks": \[\n(?:[ \t]*\{[^\n]+\},\n)*[ \t]*\{[^\n]+\})\n[ \t]*\],'
    match = re.search(pattern, updated)
    if not match:
        fail(f"could not find the federalWeeks array to append to in {path}")
    lines = [format_week_line(week_ending, rate) for week_ending, rate in new_weeks]
    closing_indent = "  " if match.group(0).endswith("  ],") else " "
    replacement = match.group(1) + ",\n" + ",\n".join(lines) + "\n" + closing_indent + "],"
    updated = updated[: match.start()] + replacement + updated[match.end() :]
    try:
        data = json.loads(updated)
    except json.JSONDecodeError as exc:
        fail(f"updated rates.json was not valid JSON: {exc}")
    if data.get("schema") != 1:
        fail("updated rates.json no longer has schema 1")
    path.write_text(updated, encoding="utf-8")


def describe(new_weeks: list[tuple[date, float]]) -> tuple[str, str, str]:
    lines = []
    for week_ending, rate in new_weeks:
        start = week_ending + timedelta(days=3)
        end = week_ending + timedelta(days=9)
        lines.append(
            f"- Week ending {week_ending.isoformat()}: {format_rate(rate):.2f}% "
            f"for judgments entered {start.isoformat()} through {end.isoformat()}"
        )
    latest_ending, latest_rate = new_weeks[-1]
    title = (
        f"Add federal judgment rate for week ending {latest_ending.isoformat()} "
        f"({format_rate(latest_rate):.2f}%)"
    )
    body = "\n".join(
        [
            "Adds the official weekly average 1-year Treasury constant-maturity rate "
            "used under 28 U.S.C. 1961.",
            "",
            *lines,
            "",
            f"Source: [FRED WGS1YR]({FRED_SERIES_URL}) "
            f"(Board of Governors H.15 Selected Interest Rates).",
            "",
            "This pull request was opened by the scheduled updater. It does not merge automatically.",
        ]
    )
    summary = "; ".join(
        f"{week.isoformat()}={format_rate(rate):.2f}%" for week, rate in new_weeks
    )
    return title, body, summary


def main() -> None:
    args = parse_args()
    path = Path(args.rates)
    today = today_pt()
    expected_friday = most_recent_friday(today)
    observations = parse_observations(fetch_fred_csv())
    latest_date, _latest_rate = observations[-1]
    if latest_date < expected_friday:
        fail(
            f"FRED WGS1YR is stale or not yet posted: latest observation is "
            f"{latest_date.isoformat()}, expected week ending {expected_friday.isoformat()}"
        )

    data = load_rates(path)
    existing_dates = []
    for week in data["federalWeeks"]:
        if not isinstance(week, dict) or not week.get("weekEnding"):
            continue
        try:
            existing_dates.append(datetime.strptime(week["weekEnding"], "%Y-%m-%d").date())
        except ValueError:
            fail(f"rates.json has an invalid weekEnding: {week['weekEnding']!r}")
    if not existing_dates:
        fail(f"{path} has no federalWeeks with a weekEnding date")
    latest_existing = max(existing_dates)
    # Only append weeks after the latest entry already in the file. The FRED
    # CSV includes the full history back to 1962; rates.json is a recent window
    # and must stay strictly increasing.
    new_weeks = [
        (observed, rate)
        for observed, rate in observations
        if observed > latest_existing and observed <= expected_friday
    ]
    if not new_weeks:
        message = (
            f"already up to date: official week ending {latest_date.isoformat()} "
            "is already in rates.json"
        )
        print(message)
        write_output(added="false", reason=message)
        return

    title, body, summary = describe(new_weeks)
    print("Adding official federal weeks:")
    print(summary)
    if args.dry_run:
        write_output(added="false", reason="dry-run", title=title, body=body)
        return

    write_federal_updates(path, new_weeks, today.isoformat())
    write_output(
        added="true",
        title=title,
        body=body,
        summary=summary,
        week_ending=new_weeks[-1][0].isoformat(),
        rate=f"{format_rate(new_weeks[-1][1]):.2f}",
        branch=f"federal-rate-{new_weeks[-1][0].isoformat()}",
    )
    print(f"Wrote {path} version {today.isoformat()}")


if __name__ == "__main__":
    main()
