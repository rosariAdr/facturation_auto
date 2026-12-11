"""`facturation registre --notion` et la clé, l'entité et l'empreinte de `registre --json` (F-68).

Données fictives seulement : MASTER du jeu standard de `tests.aide_preparation`, registre `Factures`
fictif (N° `R_ABC…`, `R_ECO…`, montants fictifs).
"""

from __future__ import annotations

import io
import json
import sys
from datetime import date, datetime

import pytest
from openpyxl import load_workbook

from facturation import registry_sync
from tests import aide_preparation as aide
from tests.aide_emission import pcf_restaure  # noqa: F401  (fixture)

pytestmark = [pytest.mark.integration, pytest.mark.usefixtures("pcf_restaure")]


@pytest.fixture
def commande(monkeypatch, capsys):
    def lancer(profil, *args: str):
        from facturation import cli

        monkeypatch.setenv("FACTURATION_PROFIL", str(profil.chemin))
        monkeypatch.setattr(sys, "stdin", io.StringIO(""))
        capsys.readouterr()
        code = cli.main(list(args))
        sortie = capsys.readouterr()
        return code, sortie.out, sortie.err

    return lancer


def _factures() -> list[dict]:
    return [
        {"N° facture": "R_ABC001", "École": "ABC", "Période": "Nov 2026", "Date d'émission": datetime(2026, 12, 1),
         "Échéance": datetime(2027, 1, 15), "Total HT": 123.4, "Statut": "émise"},
        {"N° facture": "r_eco_002", "École": "ÉCOLE FICTIVE B", "Période": datetime(2026, 10, 1), "Total HT": 10,
         "Date d'envoi": datetime(2026, 11, 2), "Statut": "envoyée"},
        {"N° facture": "R_ABC003", "École": "ABC", "Statut": "abandonnée", "Note": "numéro manquant (fictif)"},
    ]


def _notion(commande, p) -> dict:
    code, sortie, erreur = commande(p, "registre", "--notion")
    assert code == 0, erreur
    return json.loads(sortie)


def test_f68_une_ligne_par_facture_aux_colonnes_de_la_base(tmp_path, commande):
    p = aide.installer(tmp_path, factures=_factures())
    document = _notion(commande, p)
    assert document["vue"] == "notion" and document["base"] == "Registre des factures"
    assert document["colonnes"] == list(registry_sync.NOTION_COLUMNS) and document["cle"] == "N° facture"
    assert [l["cle"] for l in document["lignes"]] == ["R_ABC001", "R_ECO002", "R_ABC003"]
    for ligne in document["lignes"]:
        assert list(ligne["proprietes"]) == document["colonnes"]
        assert ligne["proprietes"]["Statut"] in document["statuts"]
        assert ligne["proprietes"]["Entité"] == "ROSARI"
    eco = document["lignes"][1]["proprietes"]
    assert eco["École"] == "ECO" and eco["Mois facturé"] == "2026-10" and eco["Statut"] == "envoyée"
    assert eco["Date d'envoi"] == "2026-11-02" and eco["Montant TTC"] == 10
    assert eco["Recopié le"] == date.today().isoformat()


def test_f68_rejouer_ne_change_ni_cle_ni_empreinte(tmp_path, commande):
    """Deux sorties de suite : mêmes clés, uniques, mêmes empreintes (rien à recréer dans Notion)."""
    p = aide.installer(tmp_path, factures=_factures())
    premiere, seconde = _notion(commande, p), _notion(commande, p)
    cles = [l["cle"] for l in premiere["lignes"]]
    assert len(cles) == len(set(cles))
    assert [(l["cle"], l["empreinte"]) for l in premiere["lignes"]] == \
           [(l["cle"], l["empreinte"]) for l in seconde["lignes"]]


def test_f68_date_d_envoi_saisie_change_seulement_sa_ligne(tmp_path, commande):
    p = aide.installer(tmp_path, factures=_factures())
    avant = {l["cle"]: l["empreinte"] for l in _notion(commande, p)["lignes"]}
    wb = load_workbook(p.master)
    ws = wb["Factures"]
    entetes = [c.value for c in ws[1]]
    ws.cell(row=2, column=entetes.index("Date d'envoi") + 1, value=datetime(2026, 12, 5))
    wb.save(p.master)
    apres = {l["cle"]: l["empreinte"] for l in _notion(commande, p)["lignes"]}
    assert set(apres) == set(avant)
    assert [cle for cle in avant if avant[cle] != apres[cle]] == ["R_ABC001"]


def test_f68_registre_json_porte_cle_entite_et_empreinte(tmp_path, commande):
    p = aide.installer(tmp_path, factures=_factures())
    _, sortie, _ = commande(p, "registre", "--json")
    tableau = {f["cle"]: f for f in json.loads(sortie)["factures"]}
    notion = {l["cle"]: l["empreinte"] for l in _notion(commande, p)["lignes"]}
    assert set(tableau) == set(notion)
    for cle, facture in tableau.items():
        assert facture["entite"] == "ROSARI" and facture["empreinte"] == notion[cle]


@pytest.mark.parametrize("options", [("--trous",), ("--ecole", "ABC"), ("--mois", "2026-11"), ("--echues",)])
def test_f68_notion_ne_se_combine_pas_avec_un_filtre(tmp_path, commande, options):
    p = aide.installer(tmp_path, factures=_factures())
    code, sortie, erreur = commande(p, "registre", "--notion", *options)
    assert code == 2 and sortie == "" and "--notion" in erreur


def test_f68_registre_illisible_code_1(tmp_path, commande):
    factures = _factures()
    factures[0] = {**factures[0], "Date d'envoi": "fin nov"}
    p = aide.installer(tmp_path, factures=factures)
    code, sortie, _ = commande(p, "registre", "--notion")
    assert code == 1 and "fin nov" in json.loads(sortie)["erreur"]
