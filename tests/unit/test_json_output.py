"""Sorties `--json` : UTF-8 même quand Windows redirige la sortie dans un autre encodage (F-61)."""

from __future__ import annotations

import io
import json
import sys

import pytest

from facturation import sorties_json

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("text, expected", [("École ✓", "École ✓"), ("emoji coupé \ud83d", "emoji coupé ?")])
def test_json_is_utf8_on_cp1252_stdout(monkeypatch, text, expected):
    raw = io.BytesIO()
    monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(raw, encoding="cp1252", errors="replace"))
    sorties_json.ecrire({"ecole": text})
    sys.stdout.flush()
    assert json.loads(raw.getvalue().decode("utf-8")) == {"ecole": expected}
