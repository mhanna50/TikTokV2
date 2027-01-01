"""Where things live, and loading/saving the two YAML files."""
from __future__ import annotations

import os
from pathlib import Path

from ruamel.yaml import YAML

ROOT = Path(os.environ.get("PIPELINE_ROOT", Path(__file__).resolve().parent.parent))

_yaml = YAML()  # round-trip mode: keeps your comments and notes when saving
_yaml.indent(mapping=2, sequence=4, offset=2)
_yaml.width = 4096


def load_yaml(name: str):
    with open(ROOT / name, encoding="utf-8") as f:
        return _yaml.load(f)


def save_yaml(name: str, data) -> None:
    tmp = ROOT / (name + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        _yaml.dump(data, f)
    tmp.replace(ROOT / name)  # never leaves a half-written file behind


def load_env() -> None:
    """Read keys from .env without printing them or overriding real variables."""
    path = ROOT / ".env"
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        key, sep, value = line.partition("=")
        value = value.strip().strip("'\"")
        if sep and value and not key.strip().startswith("#"):
            os.environ.setdefault(key.strip(), value)
