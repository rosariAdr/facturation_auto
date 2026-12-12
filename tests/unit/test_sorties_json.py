"""Sorties `--json` : UTF-8 même quand Windows redirige la sortie dans un autre encodage (F-61)."""

from __future__ import annotations

import io
import json
import sys

import pytest

from facturation import sorties_json

pytestmark = pytest.mark.unit


def test_json_en_utf8_sur_une_sortie_cp1252(monkeypatch):
    octets = io.BytesIO()
    monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(octets, encoding="cp1252", errors="replace"))
    sorties_json.ecrire({"ecole": "École ✓"})
    sys.stdout.flush()
    assert json.loads(octets.getvalue().decode("utf-8")) == {"ecole": "École ✓"}
