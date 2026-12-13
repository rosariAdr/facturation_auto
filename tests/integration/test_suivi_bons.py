"""Bons de commande sur la page de suivi (F-65) : affichage seul, sans alerte ni seuil.

Aucune donnée réelle : écoles fictives ABC et ECO du jeu de `tests.aide_preparation`, références
de devis et de bons de commande inventées (DEV-FICTIF-…, BC-FICTIF-…), heures inventées.

Critère (ROADMAP, F-65) : la page de suivi montre, par bon de commande, les heures commandées,
facturées et restantes, sans alerte.

Garde principale cassée une fois (§ 5) : dans `suivi._bons`, heures restantes calculées comme
`commandees` au lieu de `commandees - facturees` → `test_bons_restantes_atteint_et_non_renseigne`
échoue (7 h attendues, 10 h trouvées), puis rétabli. Assertion négative (aucun état « urgent » dans
le bloc) cassée une fois : un état `URGENT` ajouté à chaque ligne rendue par `suivi._bloc_bons` → le
même test échoue sur cette assertion, puis rétabli.
"""

from __future__ import annotations

import re
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

import pytest
from openpyxl import load_workbook

from facturation import pcf_format as fmt
from tests import aide_preparation as ap

pytestmark = pytest.mark.integration

MAINTENANT = datetime(2026, 12, 20, 16, 0, tzinfo=ap.PARIS)
ENTETES_DEVIS = ["École", "Module", "N° Devis", "Date émission", "Montant HT", "Statut", "PO reçu",
                 "N° Facture générée"]


@pytest.fixture(autouse=True)
def _racine_pcf_retablie(monkeypatch):
    monkeypatch.delenv("PCF_DATA_ROOT", raising=False)
    ancienne = fmt._DATA_ROOT
    yield
    fmt._DATA_ROOT = ancienne
    fmt._MASTER_DATA_CACHE.clear()


def _session(n_facture: str, ecole: str, jour: date, heures: float | None) -> dict:
    return {
        "Date_log": date(2026, 9, 1), "École": ecole, "Période_facture": "Août 2026", "N°_Facture": n_facture,
        "Date_séance": jour, "Début": "09:00", "Fin": "12:00", "Durée_h": heures, "Promotion": "M1",
        "Module / UE": "Module fictif", "Taux": 12.34, "Total HT": 37.02, "Summary calendrier verbatim": "Fictif",
    }


def _facture(n: str, ecole: str, **autres) -> dict:
    ligne = {"N° facture": n, "École": ecole, "Période": "Août 2026", "Date d'émission": date(2026, 9, 1),
             "Échéance": date(2027, 1, 31), "Total HT": 37.02, "Statut": "émise"}
    ligne.update(autres)
    return ligne


def _installer(tmp_path: Path, entetes: list[str], devis: list[list]) -> ap.config.Profil:
    p = ap.installer(
        tmp_path,
        sessions=[_session("R_ABC001", "ABC", date(2026, 8, 4), 3),
                  _session("R_ECO001", "ECO", date(2026, 8, 5), 3),
                  _session("R_ECO002", "ECO", date(2026, 8, 6), 3),
                  _session("R_ECO003", "ECO", date(2026, 8, 7), 3)],
        factures=[_facture("R_ABC001", "ABC"), _facture("R_ECO001", "ECO"), _facture("R_ECO002", "ECO"),
                  _facture("R_ECO003", "ECO", Statut="abandonnée")],
    )
    wb = load_workbook(p.master)
    del wb["Devis"]
    ws = wb.create_sheet("Devis")
    ws.append(entetes)
    for ligne in devis:
        ws.append(ligne)
    wb.save(p.master)
    return p


def _modele(p):
    from facturation import suivi

    return suivi.construire_modele(p, contenu_ics=ap.ics(), maintenant=MAINTENANT)


def _section(page: str) -> str:
    trouve = re.search(r'<section id="bons-de-commande" data-bloc="bons-de-commande">(.*?)</section>', page, re.S)
    assert trouve, "bloc bons-de-commande absent"
    return trouve.group(1)


def test_bons_restantes_atteint_et_non_renseigne(tmp_path):
    from facturation import suivi

    p = _installer(tmp_path, [*ENTETES_DEVIS, "Heures commandées (h)"], [
        ["ABC", "Statistiques", "DEV-FICTIF-1", date(2026, 7, 1), 100, "accepté", "BC-FICTIF-001", "R_ABC001", 10],
        # R_ECO003 abandonnée : exclue des heures facturées, comme dans l'audit.
        ["ECO", "Économie", "DEV-FICTIF-2", date(2026, 7, 1), 100, "accepté", "BC-FICTIF-002",
         "R_ECO001 ; R_ECO002, R_ECO003", "6 h"],
        ["ECO", "Atelier", "DEV-FICTIF-3", date(2026, 7, 1), 100, "accepté", "BC-FICTIF-003", None, None],
        [None, None, None, None, "=SUM(E2:E4)", None, None, None, None],  # ligne de total : ignorée
    ])
    modele = _modele(p)
    bons = {b.devis: b for b in modele.bons}
    assert set(bons) == {"DEV-FICTIF-1", "DEV-FICTIF-2", "DEV-FICTIF-3"}

    restant = bons["DEV-FICTIF-1"]
    assert (restant.bon, restant.commandees, restant.facturees, restant.restantes) == (
        "BC-FICTIF-001", Decimal(10), Decimal(3), Decimal(7))
    assert (restant.etat, restant.mot) == ("en cours", "sous les heures commandées")

    atteint = bons["DEV-FICTIF-2"]
    assert (atteint.commandees, atteint.facturees, atteint.restantes) == (Decimal(6), Decimal(6), Decimal(0))
    assert (atteint.etat, atteint.mot) == ("fait", "heures commandées atteintes")

    sans = bons["DEV-FICTIF-3"]
    assert (sans.commandees, sans.restantes, sans.etat, sans.mot) == (None, None, "à faire", "heures non renseignées")

    page = suivi.page_html(modele)
    bloc = _section(page)
    assert re.search(r"BC-FICTIF-001.*?10\s?h.*?3\s?h.*?7\s?h", bloc, re.S)
    assert "heures non renseignées" in bloc
    # Jamais d'alerte, jamais la couleur seule : chaque état a son mot, aucun « urgent ».
    assert 'data-etat="en cours"' in bloc and 'data-etat="fait"' in bloc and 'data-etat="à faire"' in bloc
    assert 'data-etat="urgent"' not in bloc and 'class="urgent"' not in bloc
    # Chaque chiffre avec sa source et sa date.
    assert "source : onglet « Devis »" in bloc and "Durée_h" in bloc and "généré le 20/12/2026 à 16:00" in bloc


def test_master_sans_colonne_heures_commandees_reste_valide(tmp_path):
    from facturation import suivi
    from facturation.master import lire_master

    p = _installer(tmp_path, ENTETES_DEVIS, [
        ["ABC", "Statistiques", "DEV-FICTIF-1", date(2026, 7, 1), 100, "accepté", "BC-FICTIF-001", "R_ABC001"],
    ])
    lu = lire_master(p.master)
    assert "Devis" not in lu.suivi_invalide and len(lu.devis) == 1

    modele = _modele(p)
    assert not modele.bloc_bons.bloque
    [bon] = modele.bons
    assert (bon.commandees, bon.facturees, bon.restantes, bon.mot) == (None, Decimal(3), None, "heures non renseignées")
    assert "heures non renseignées" in _section(suivi.page_html(modele))


def test_devis_illisible_bloque_sans_alerte(tmp_path):
    from facturation import suivi

    p = _installer(tmp_path, [c for c in ENTETES_DEVIS if c != "N° Facture générée"], [
        ["ABC", "Statistiques", "DEV-FICTIF-1", date(2026, 7, 1), 100, "accepté", "BC-FICTIF-001"],
    ])
    modele = _modele(p)
    assert modele.bloc_bons.bloque and "N° Facture générée" in modele.bloc_bons.raison_blocage
    assert 'data-etat="bloqué"' in _section(suivi.page_html(modele))

    # Le bloc des bons ne compte pas dans le code de sortie : aucune alerte (F-65).
    seul = suivi.ModeleSuivi(entite="ROSARI", genere_le=MAINTENANT, mois=None, nom_master="M.xlsx",
                             periode_audit=(date(2026, 9, 1), date(2026, 12, 19)),
                             bloc_bons=suivi.Bloc("onglet « Devis » ignoré"))
    assert not seul.attend_adrian
