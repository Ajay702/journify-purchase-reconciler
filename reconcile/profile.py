"""Fault profile loading: a tiny YAML subset parser (stdlib only).

Supports what profiles/default.yaml uses: `# comments`, top-level sections, one level of
`key: value` under a section, numbers, strings and flow lists like `[3, 240]`.
"""

from __future__ import annotations

import copy
from pathlib import Path

DEFAULT_PATH = Path(__file__).resolve().parent.parent / "profiles" / "default.yaml"


def _scalar(text: str):
    text = text.strip()
    if text.startswith("[") and text.endswith("]"):
        inner = text[1:-1].strip()
        return [_scalar(x) for x in inner.split(",")] if inner else []
    if text.lower() in ("true", "false"):
        return text.lower() == "true"
    for cast in (int, float):
        try:
            return cast(text)
        except ValueError:
            pass
    return text.strip("\"'")


def parse_yaml(text: str) -> dict:
    out: dict = {}
    section: dict | None = None
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].rstrip()
        if not line.strip():
            continue
        indent = len(line) - len(line.lstrip(" "))
        key, sep, value = line.strip().partition(":")
        if not sep:
            raise ValueError(f"cannot parse profile line: {raw!r}")
        if indent == 0:
            if value.strip():
                out[key] = _scalar(value)
                section = None
            else:
                section = out[key] = {}
        else:
            if section is None:
                raise ValueError(f"indented key outside a section: {raw!r}")
            section[key] = _scalar(value)
    return out


def load(path: str | Path | None = None, **overrides) -> dict:
    """Load a profile; overrides look like pixel__event_id_coverage=0.3."""
    prof = parse_yaml(Path(path or DEFAULT_PATH).read_text())
    prof = copy.deepcopy(prof)
    for k, v in overrides.items():
        sec, _, key = k.partition("__")
        prof[sec][key] = v
    return prof
