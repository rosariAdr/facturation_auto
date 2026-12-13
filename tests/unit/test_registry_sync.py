"""Lignes du registre pour la base Notion « Registre des factures » (F-68).

Registre fictif construit à la main (écoles ABC et ECO, N° `R_ABC…`, montants fictifs).
Critère vérifié côté moteur : chaque facture du registre a sa ligne, avec exactement les colonnes
de la base Notion et le statut dans son vocabulaire ; la clé (le N°) et l'empreinte sont stables,
si bien que rejouer la synchronisation ne crée pas de doublon ; un changement de date d'envoi
change l'empreinte (la ligne Notion est alors mise à jour).
"""

from __future__ import annotations

import dataclasses
from datetime import date
from decimal import Decimal

import pytest

from facturation import registre, registry_sync
from facturation.registre import LigneRegistre

pytestmark = pytest.mark.unit

AUJOURD_HUI = date(2026, 12, 11)


def _ligne(n_facture: str = "R_ABC001", **champs) -> LigneRegistre:
    valeurs = dict(rang=2, n_facture=n_facture, ecole="ABC", contrat=None, periode="Nov 2026",
                   date_emission=date(2026, 12, 1), echeance=date(2027, 1, 15), total_ht=Decimal("123.40"),
                   date_envoi=None, date_paiement=None, statut_saisi="émise", note="")
    valeurs.update(champs)
    return LigneRegistre(**valeurs)


def test_f68_proprietes_exactement_les_colonnes_de_la_base():
    proprietes = registry_sync.notion_properties(_ligne(), entite="ROSARI", aujourd_hui=AUJOURD_HUI)
    assert tuple(proprietes) == registry_sync.NOTION_COLUMNS == (
        "N° facture", "Entité", "École", "Mois facturé", "Date d'émission", "Échéance", "Montant TTC", "Statut",
        "Date d'envoi", "Date de paiement", "Recopié le", "Empreinte")
    empreinte = proprietes.pop("Empreinte")
    assert len(empreinte) == 64 and empreinte == registry_sync.row_fingerprint(proprietes)
    assert proprietes == {
        "N° facture": "R_ABC001", "Entité": "ROSARI", "École": "ABC", "Mois facturé": "2026-11",
        "Date d'émission": "2026-12-01", "Échéance": "2027-01-15", "Montant TTC": 123.4, "Statut": "émise",
        "Date d'envoi": None, "Date de paiement": None, "Recopié le": "2026-12-11",
    }


@pytest.mark.parametrize("champs, attendu", [
    ({}, "émise"),
    ({"date_envoi": date(2026, 12, 2)}, "envoyée"),
    ({"date_envoi": date(2026, 12, 2), "date_paiement": date(2026, 12, 10)}, "payée"),
    ({"date_envoi": date(2026, 11, 2), "echeance": date(2026, 12, 1)}, "échue"),
    ({"statut_saisi": "abandonnée", "date_emission": None, "echeance": None, "total_ht": None}, "abandonnée"),
    ({"statut_saisi": "en émission", "echeance": date(2026, 12, 1)}, "en émission"),
    # « à compléter » (ni date ni statut) n'existe pas dans la base : la ligne existe, la facture est émise.
    ({"statut_saisi": "", "date_emission": None, "echeance": None}, "émise"),
])
def test_f68_statut_dans_le_vocabulaire_de_la_base(champs, attendu):
    statut = registry_sync.notion_status(_ligne(**champs), aujourd_hui=AUJOURD_HUI)
    assert statut == attendu
    assert statut in registry_sync.NOTION_STATUSES


def test_f68_a_completer_devient_emise():
    ligne = _ligne(statut_saisi="", date_emission=None, echeance=None)
    assert registre.statut_affiche(ligne, aujourd_hui=AUJOURD_HUI) == registre.A_COMPLETER
    assert registry_sync.notion_status(ligne, aujourd_hui=AUJOURD_HUI) == "émise"


def test_f68_empreinte_stable_et_recopie_le_exclu():
    """Même ligne, même empreinte, quel que soit le jour de la recopie (tant que le statut ne change pas)."""
    premier = registry_sync.notion_rows([_ligne()], entite="ROSARI", aujourd_hui=AUJOURD_HUI)
    second = registry_sync.notion_rows([_ligne()], entite="ROSARI", aujourd_hui=date(2026, 12, 20))
    assert premier[0]["empreinte"] == second[0]["empreinte"]
    assert premier[0]["proprietes"]["Recopié le"] != second[0]["proprietes"]["Recopié le"]
    assert len(premier[0]["empreinte"]) == 64


@pytest.mark.parametrize("avant_envoi, apres_envoi", [
    (None, date(2026, 12, 3)),                 # première date d'envoi : le statut passe aussi à « envoyée »
    (date(2026, 12, 2), date(2026, 12, 3)),    # date corrigée (`--remplacer`) : seul le champ change
])
def test_f68_date_d_envoi_changee_change_l_empreinte(avant_envoi, apres_envoi):
    avant = registry_sync.notion_rows([_ligne(date_envoi=avant_envoi)], entite="ROSARI", aujourd_hui=AUJOURD_HUI)[0]
    apres = registry_sync.notion_rows([_ligne(date_envoi=apres_envoi)], entite="ROSARI", aujourd_hui=AUJOURD_HUI)[0]
    assert apres["cle"] == avant["cle"]
    assert apres["empreinte"] != avant["empreinte"]


@pytest.mark.parametrize("champ, valeur", [
    ("date_paiement", date(2026, 12, 9)), ("echeance", date(2027, 2, 15)), ("total_ht", Decimal("123.41")),
    ("periode", "Déc 2026"), ("ecole", "ECO"),
])
def test_f68_toute_valeur_recopiee_change_l_empreinte(champ, valeur):
    avant = registry_sync.notion_rows([_ligne()], entite="ROSARI", aujourd_hui=AUJOURD_HUI)[0]["empreinte"]
    apres = registry_sync.notion_rows([_ligne(**{champ: valeur})], entite="ROSARI",
                                      aujourd_hui=AUJOURD_HUI)[0]["empreinte"]
    assert apres != avant


def test_f68_cle_stable_quelle_que_soit_la_saisie_du_numero():
    """Le N° saisi en minuscules, avec un tiret bas avant le rang ou des espaces, garde la même clé :
    la recherche dans Notion retrouve la même ligne (pas de doublon)."""
    cles = {registry_sync.notion_rows([_ligne(n)], entite="ROSARI", aujourd_hui=AUJOURD_HUI)[0]["cle"]
            for n in ("R_ABC001", "r_abc_001", " R_ABC001 ")}
    assert cles == {"R_ABC001"}
    rangee = registry_sync.notion_rows([_ligne("r_abc_001")], entite="ROSARI", aujourd_hui=AUJOURD_HUI)[0]
    assert rangee["proprietes"]["N° facture"] == rangee["cle"]


@pytest.mark.parametrize("periode, attendu", [
    ("Nov 2026", "2026-11"), ("Novembre 2026", "2026-11"), ("11/2026", "2026-11"), ("2026-11", "2026-11"),
    ("2026-11-01 00:00:00", "2026-11"), ("Sept–Oct 2026", "Sept–Oct 2026"), ("", ""),
])
def test_f68_mois_facture(periode, attendu):
    assert registry_sync.billed_month(periode) == attendu


def test_f68_montant_arrondi_au_centime_en_nombre():
    proprietes = registry_sync.notion_properties(_ligne(total_ht=Decimal("10.005")), entite="ROSARI",
                                                 aujourd_hui=AUJOURD_HUI)
    assert proprietes["Montant TTC"] == 10.01
    vide = registry_sync.notion_properties(_ligne(total_ht=None), entite="ROSARI", aujourd_hui=AUJOURD_HUI)
    assert vide["Montant TTC"] is None


def test_f68_une_ligne_par_facture_dans_l_ordre():
    lignes = [_ligne("R_ABC001"), dataclasses.replace(_ligne("R_ECO001"), ecole="ECO", rang=3)]
    rangees = registry_sync.notion_rows(lignes, entite="KAUR", aujourd_hui=AUJOURD_HUI)
    assert [r["cle"] for r in rangees] == ["R_ABC001", "R_ECO001"]
    assert {r["proprietes"]["Entité"] for r in rangees} == {"KAUR"}


def test_f68_colonne_empreinte_egale_a_l_empreinte_de_la_ligne():
    """La propriété `Empreinte` (validée le 11/12/2026) vaut `empreinte` et n'entre pas dans son propre calcul."""
    ligne = registry_sync.notion_rows([_ligne()], entite="ROSARI", aujourd_hui=AUJOURD_HUI)[0]
    assert ligne["proprietes"]["Empreinte"] == ligne["empreinte"]
    sans = {k: v for k, v in ligne["proprietes"].items() if k != "Empreinte"}
    assert registry_sync.row_fingerprint(sans) == registry_sync.row_fingerprint(ligne["proprietes"])
    autre = registry_sync.notion_rows([_ligne(total_ht=Decimal("123.41"))], entite="ROSARI",
                                      aujourd_hui=AUJOURD_HUI)[0]
    assert autre["proprietes"]["Empreinte"] != ligne["proprietes"]["Empreinte"]
