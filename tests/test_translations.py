"""Check that all translation files match the English one."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

TRANSLATIONS = (
    Path(__file__).parent.parent / "custom_components" / "nubert_xsub" / "translations"
)
PLACEHOLDER = re.compile(r"\{(\w+)\}")


def _flatten(data: dict, prefix: str = "") -> dict[str, str]:
    flat: dict[str, str] = {}
    for key, value in data.items():
        path = f"{prefix}.{key}" if prefix else key
        if isinstance(value, dict):
            flat.update(_flatten(value, path))
        else:
            flat[path] = value
    return flat


ENGLISH = _flatten(json.loads((TRANSLATIONS / "en.json").read_text("utf-8")))


@pytest.mark.parametrize(
    "path", sorted(p for p in TRANSLATIONS.glob("*.json") if p.stem != "en"), ids=lambda p: p.stem
)
def test_translation_matches_english(path: Path) -> None:
    """Every language has the same keys and placeholders as English."""
    other = _flatten(json.loads(path.read_text("utf-8")))
    assert other.keys() == ENGLISH.keys()
    for key, text in ENGLISH.items():
        assert set(PLACEHOLDER.findall(other[key])) == set(
            PLACEHOLDER.findall(text)
        ), key
        assert other[key].strip(), key
