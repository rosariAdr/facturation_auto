"""Outils partagés des tests de bout en bout (F-33, ADR023 recentré par ADR040).

Les tests `e2e` ouvrent la page de suivi en vrai navigateur (Chromium, par Playwright Python), sur
données fictives seulement. Sans Playwright installé (`python -m pip install -e ".[e2e]"`), chaque
module est sauté à la collecte (`pytest.importorskip`) ; sans navigateur Chromium
(`python -m playwright install chromium`), le test est sauté avec la commande à lancer.

Règles (CONTRIBUTING.md §7) : aucune attente fixe, les vérifications attendent l'élément
(`expect(locator)`) ; sélecteurs par rôle ARIA, `id` ou attribut `data-*`, jamais par classe CSS.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from facturation import pcf_format as fmt

LARGEUR_TELEPHONE = 390


@pytest.fixture(autouse=True)
def _racine_pcf_retablie(monkeypatch):
    """Les commandes changent la racine de `pcf_format` et son cache : on les remet après le test."""
    monkeypatch.delenv("PCF_DATA_ROOT", raising=False)
    ancienne = fmt._DATA_ROOT
    yield
    fmt._DATA_ROOT = ancienne
    fmt._MASTER_DATA_CACHE.clear()


@pytest.fixture(scope="session")
def navigateur() -> Iterator[object]:
    """Chromium sans interface, lancé une fois pour la session de tests."""
    from playwright.sync_api import Error, sync_playwright

    with sync_playwright() as pw:
        try:
            chromium = pw.chromium.launch()
        except Error as exc:
            pytest.skip(f"navigateur Chromium absent pour Playwright ({exc.message.splitlines()[0]}) : "
                        "lancez `python -m playwright install chromium`")
        yield chromium
        chromium.close()


@dataclass
class PageOuverte:
    """Une page chargée et les erreurs que le navigateur a signalées pendant son chargement."""

    page: object
    erreurs: list[str] = field(default_factory=list)


@pytest.fixture
def ouvrir(navigateur):
    """`ouvrir(chemin, largeur=…)` : ouvre un fichier HTML local (file://) dans un contexte neuf et
    relève les erreurs de console et les exceptions de la page."""
    contextes = []

    def _ouvrir(chemin: Path, *, largeur: int = 1280, hauteur: int = 900) -> PageOuverte:
        contexte = navigateur.new_context(viewport={"width": largeur, "height": hauteur}, locale="fr-FR")
        contextes.append(contexte)
        page = contexte.new_page()
        ouverte = PageOuverte(page)
        page.on("console", lambda m: ouverte.erreurs.append(f"console : {m.text}") if m.type == "error" else None)
        page.on("pageerror", lambda e: ouverte.erreurs.append(f"exception : {e}"))
        page.goto(Path(chemin).resolve().as_uri(), wait_until="load")
        return ouverte

    yield _ouvrir
    for contexte in contextes:
        contexte.close()
