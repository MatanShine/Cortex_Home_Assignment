from __future__ import annotations

import json
import logging
import re
from datetime import date
from pathlib import Path
from typing import Any, Dict, List, Optional

from dotenv import load_dotenv
import pandas as pd
from langchain_openai import ChatOpenAI


logger = logging.getLogger(__name__)


# Load environment variables
load_dotenv(dotenv_path=Path(__file__).parent.parent.parent / ".env")


# -----------------------------
# Data loading
# -----------------------------
_current_dir = Path(__file__).parent
_data_path = _current_dir.parent / "data" / "cortex_db.parquet"

logger.info(f"Loading data from {_data_path}")
df = pd.read_parquet(_data_path)
logger.info(f"Loaded {len(df)} records with {len(df.columns)} columns")
logger.info(f"Data spans years: {sorted(df['year'].unique().tolist())}")


# -----------------------------
# LLM helpers
# -----------------------------
_llm_instance: Optional[ChatOpenAI] = None


def get_llm() -> ChatOpenAI:
    """Get or create LLM instance (lazy initialization)."""
    global _llm_instance
    if _llm_instance is None:
        _llm_instance = ChatOpenAI(model="gpt-4o-mini", temperature=0)
    return _llm_instance


def _extract_first_json(text: str) -> Dict[str, Any]:
    """Extract first JSON object from text."""
    try:
        obj = json.loads(text)
        if isinstance(obj, dict):
            return obj
    except Exception:
        pass

    m = re.search(r"\{[^{}]*\}", text, flags=re.DOTALL)
    if not m:
        return {}

    candidate = m.group(0)
    try:
        obj = json.loads(candidate)
        return obj if isinstance(obj, dict) else {}
    except Exception:
        return {}


def llm_json(system: str, user: str) -> Dict[str, Any]:
    """Call LLM and extract JSON response."""
    msg = f"SYSTEM:\n{system}\n\nUSER:\n{user}"
    out = get_llm().invoke(msg).content or ""
    return _extract_first_json(out)


# -----------------------------
# Dataset helpers
# -----------------------------
def get_available_entities() -> List[str]:
    """Get unique entity names from dataset."""
    return sorted(df["entity_name"].dropna().unique().tolist())


def get_available_properties() -> List[str]:
    """Get unique property names from dataset."""
    return sorted(df["property_name"].dropna().unique().tolist())


def get_available_columns() -> List[str]:
    """Get unique columns from dataset."""
    return sorted(df.columns.tolist())


def get_available_tenants() -> List[str]:
    """Get unique tenant names from dataset."""
    return sorted(df["tenant_name"].dropna().unique().tolist())


def get_available_categories() -> List[str]:
    """Get unique ledger categories from dataset."""
    return sorted(df["ledger_category"].dropna().unique().tolist())


def _resolve_from_text(
    text: str,
    current_value: Optional[str],
    available_values: List[str],
    label: str,
    errors: List[str],
    sample_limit: int = 20,
    use_building_pattern: bool = False,
) -> Optional[str]:
    """
    Generic helper to resolve a categorical value from the user text.

    - If current_value is already set, it is returned unchanged.
    - Otherwise, we optionally look for an explicit 'building N' pattern.
    - If that fails (or is not enabled), we try a simple case-insensitive
      substring match against the list of available values.
    - For the building pattern, if we find a candidate that is not in the
      available list, we add a validation error.
    """
    if current_value:
        return current_value

    # Special handling for buildings like "building 5"
    if use_building_pattern:
        m = re.search(r"\bbuilding\s+\d+\b", text, re.IGNORECASE)
        if m:
            candidate = m.group(0).strip()
            match = next(
                (v for v in available_values if v.lower() == candidate.lower()), None
            )
            if match:
                return match
            errors.append(
                f"{label} '{candidate}' not found. "
                f"Available: {', '.join(available_values[:sample_limit])}"
            )
            return None

    # Generic heuristic: see if exactly one known value appears in the text
    lowered = text.lower()
    matches = [v for v in available_values if v.lower() in lowered]
    if len(matches) == 1:
        return matches[0]

    return current_value


def parse_timeframe_hint(hint: Optional[str]) -> Dict[str, Any]:
    """Parse timeframe from user input."""
    logger.debug(f"Parsing timeframe hint: {hint}")
    today = date.today()
    year = today.year
    quarter = None
    month = None

    if hint:
        m = re.search(r"\b(19|20)\d{2}\b", hint)
        if m:
            year = int(m.group(0))
        elif "last year" in hint.lower():
            year = today.year - 1
        elif "this year" in hint.lower():
            year = today.year

        q_match = re.search(r"\bQ([1-4])\b", hint, re.IGNORECASE)
        if q_match:
            quarter = int(q_match.group(1))

        month_names = {
            "january": 1,
            "february": 2,
            "march": 3,
            "april": 4,
            "may": 5,
            "june": 6,
            "july": 7,
            "august": 8,
            "september": 9,
            "october": 10,
            "november": 11,
            "december": 12,
        }
        for name, num in month_names.items():
            if name in hint.lower():
                month = num
                break

    return {
        "year": year,
        "quarter": quarter,
        "month": month,
        "hint": hint or "this year",
    }


