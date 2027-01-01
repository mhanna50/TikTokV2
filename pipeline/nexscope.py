"""Nexscope client for TikTok Shop research data. Enforces the weekly spending limit.

Nexscope is asked for its own record of charges before every paid call, so the limit holds even if this
computer's database is lost. Saved answers are reused, so a stopped run resumes without paying again.
"""
from __future__ import annotations

import hashlib
import json
import os
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

BASE = "https://api.nexscope.ai/api/skill-api/v1"
BUSY = {13012, 13013}  # rate or concurrency limit; these are never charged


class BudgetReached(Exception):
    pass


class CallFailed(Exception):
    pass


def week_start(now: datetime | None = None) -> datetime:
    """Monday 00:00 UTC. Spending is counted from here."""
    now = now or datetime.now(timezone.utc)
    return (now - timedelta(days=now.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)


def rows_in(data) -> list:
    """The rows in an answer, whatever the lookup calls its list. A single record becomes one row."""
    if isinstance(data, list):
        return data
    for key in ("products", "sellers", "items"):
        if isinstance(data.get(key), list):
            return data[key]
    lists = [v for k, v in data.items() if k != "columns" and isinstance(v, list) and v and isinstance(v[0], dict)]
    return lists[0] if lists else [data] if data else []


class Nexscope:
    def __init__(self, config: dict, cache: Path, say=print, wait=time.sleep):
        key = os.environ.get("NEXSCOPE_API_KEY")
        if not key:
            raise SystemExit("Add NEXSCOPE_API_KEY to .env first.")
        self.headers = {"Authorization": f"Bearer {key}"}
        self.rules, self.cache, self.say, self.wait = config["research"], cache, say, wait
        self.limit = self.rules["weekly_limit_usd"] / self.rules["usd_per_credit"]
        self.new_calls = 0
        self.reserve = 0  # credits held back for later lookups

    def account(self, what: str, **params) -> dict:
        """Balance and usage lookups. Free."""
        r = requests.get(f"{BASE}/account/{what}", headers=self.headers, params=params, timeout=30)
        body = r.json() if r.ok else {}
        if body.get("code") != 0:
            raise CallFailed(f"Nexscope {what} check failed (HTTP {r.status_code})")
        return body["data"]

    def spent(self) -> float:
        """Credits used this week. A finished call whose charge is not confirmed counts at the worst case."""
        since, total, page = week_start().timestamp() * 1000, 0.0, 1
        while True:
            calls = self.account("usage", pageNum=page, pageSize=100)["calls"]
            for c in calls["records"]:
                if int(c["createTime"]) < since:
                    return total
                if c["chargedCredit"] is not None:
                    total += float(c["chargedCredit"])
                elif c["chargeStatus"] != "NOT_CHARGED":
                    total += self.rules["max_credits_per_call"]
            if page >= int(calls["pages"]):
                return total
            if int(calls["current"]) != page:
                raise CallFailed("Nexscope's usage pages can't be read, so spending can't be confirmed")
            page += 1

    def call(self, skill: str, body: dict) -> list:
        """Run one lookup and return its rows. Never repeats a call that may have been charged."""
        name = hashlib.sha1(json.dumps([skill, body], sort_keys=True).encode()).hexdigest()[:16]
        saved = self.cache / f"{skill}-{name}.json"
        if saved.exists():
            return rows_in(json.loads(saved.read_text(encoding="utf-8")))
        for attempt in range(6):
            spent = self.spent()
            if spent + self.rules["max_credits_per_call"] + self.reserve > self.limit:
                held = f", keeping {self.reserve:g} for shop details" if self.reserve else ""
                raise BudgetReached(f"stopped at {spent:g} of {self.limit:g} credits{held}")
            try:
                r = requests.post(f"{BASE}/skills/{skill}/run", headers=self.headers, json=body, timeout=300)
                answer = r.json()
            except (requests.RequestException, ValueError) as e:
                raise CallFailed(f"{skill}: no clear answer ({type(e).__name__}); not repeated, as it may be charged")
            if answer.get("code") in BUSY:
                self.wait(20)
                continue
            if answer.get("code") != 0 and "try again" in str(answer.get("msg")) and attempt < 2:
                self.wait(20)  # a clear failure on their side; failed calls are not charged
                continue
            if answer.get("code") != 0:
                raise CallFailed(f"{skill}: {str(answer.get('msg'))[:200]}")
            data = answer.get("data") or {}
            self.cache.mkdir(parents=True, exist_ok=True)
            # Saved whole before reading it, so a paid answer is never lost.
            saved.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            rows = rows_in(data)
            self.new_calls += 1
            self.say(f"  {skill}: {len(rows)} rows")
            return rows
        raise CallFailed(f"{skill}: Nexscope stayed busy")
