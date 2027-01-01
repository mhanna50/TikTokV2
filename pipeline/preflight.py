"""Check tools and keys. Makes no paid calls and never prints a key."""
from __future__ import annotations

import os
import shutil

import requests

from .files import load_env, load_yaml
from .nexscope import BASE as NEXSCOPE


def get(url: str, headers: dict):
    """Returns (json, None) or (None, problem)."""
    try:
        r = requests.get(url, headers=headers, timeout=20)
    except requests.RequestException as e:
        return None, f"could not connect ({type(e).__name__})"
    if r.status_code != 200:
        return None, f"refused with HTTP {r.status_code}"
    return r.json(), None


def check_openai(model: str):
    key = os.environ.get("OPENAI_API_KEY")
    if not key:
        return False, "add OPENAI_API_KEY to .env"
    data, problem = get("https://api.openai.com/v1/models", {"Authorization": f"Bearer {key}"})
    if problem:
        return False, problem
    found = model in {m["id"] for m in data["data"]}
    return found, f"{model} is {'available' if found else 'not available to this key'}"


def check_heygen():
    key = os.environ.get("HEYGEN_API_KEY")
    if not key:
        return False, "add HEYGEN_API_KEY to .env"
    data, problem = get("https://api.heygen.com/v3/users/me", {"X-Api-Key": key})
    if problem:
        return False, problem
    wallet = (data.get("data") or {}).get("wallet") or {}
    if wallet.get("remaining_balance") is None:
        return True, "key works; no wallet balance reported"
    reload_on = (wallet.get("auto_reload") or {}).get("enabled")
    return True, f"wallet ${wallet['remaining_balance']:.2f}, auto-reload {'ON' if reload_on else 'off'}"


def check_nexscope():
    key = os.environ.get("NEXSCOPE_API_KEY")
    if not key:
        return False, "add NEXSCOPE_API_KEY to .env"
    data, problem = get(f"{NEXSCOPE}/account/credits", {"Authorization": f"Bearer {key}"})
    credit = ((data or {}).get("data") or {}).get("netCredit")
    if problem or credit is None:
        return False, problem or "no balance returned"
    return True, f"{float(credit):g} credits left"


def run() -> bool:
    load_env()
    config = load_yaml("config.yaml")
    rows = [(tool, bool(shutil.which(tool)), "installed" if shutil.which(tool) else "not installed")
            for tool in ("ffmpeg", "ffprobe")]
    rows.append(("OpenAI", *check_openai(config["openai_image_model"])))
    rows.append(("HeyGen", *check_heygen()))
    rows.append(("Nexscope", *check_nexscope()))
    for name, ok, detail in rows:
        print(f"{'PASS' if ok else 'FAIL'}  {name:<8} {detail}")
    return all(ok for _, ok, _ in rows)
