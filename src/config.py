"""Configuration loader for CS GovTech Radar."""

from __future__ import annotations

import json
import os
from functools import lru_cache
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parent.parent
CONFIG_DIR = ROOT_DIR / "config"
OUTPUT_DIR = ROOT_DIR / "output"

load_dotenv(ROOT_DIR / ".env")


def get_env(name: str, default: str = "") -> str:
    """Return environment variable value trimmed of surrounding whitespace."""
    return os.getenv(name, default).strip()


@lru_cache(maxsize=1)
def load_org_master() -> list[dict[str, Any]]:
    """Load seeded official CS/IT organization registry."""
    path = CONFIG_DIR / "org_master_seed.json"
    with path.open("r", encoding="utf-8") as fh:
        return json.load(fh)


@lru_cache(maxsize=1)
def load_scoring_config() -> dict[str, Any]:
    """Load customizable Opportunity Score weights and thresholds."""
    path = CONFIG_DIR / "scoring_weights.json"
    with path.open("r", encoding="utf-8") as fh:
        return json.load(fh)
