"""Tests unitaires du fichier de règles proposées (F-60, F-63) : forme, valeurs bancaires, citations.

Données fictives uniquement.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

import pytest

from facturation import proposed_rules as PR

pytestmark = pytest.mark.unit

SOURCE = {"type": "contrat", "reference": "contrat fictif", "date": "2026-12-02",
          "extrait": "Rémunération : 55 € HT par heure ; contact compta@ecole-n.example ; contrat CTR-FICTIF-0042"}


def _document(**proposition) -> dict:
    base = {"id": "P1", "onglet": "Tarifs", "action": "ajouter",
            "valeurs": {"École": "NOU", "Module / Matière": "Data", "Classe / Programme": "M2", "Taux HT/h": 55},
            "source": SOURCE, "confiance": 0.95, "modele": "modele-fictif-1"}
    return {"version_format": 1, "propositions": [{**base, **proposition}]}


def _motifs(donnees: dict) -> list[str]:
    with pytest.raises(PR.ProposalFileRefused) as exc:
        PR.read_document(donnees)
    return exc.value.motifs


def test_forme_valide():
    lu = PR.read_document(_document())
    (p,) = lu.proposals
    assert (p.id, p.sheet, p.action, p.values["Taux HT/h"]) == ("P1", "Tarifs", "ajouter", 55)


@pytest.mark.parametrize("champs, motif", [
    ({"source": None}, "pièce source absente"),
    ({"source": {**SOURCE, "reference": ""}}, "source.reference"),
    ({"source": {**SOURCE, "date": "02/12/2026"}}, "source.date"),
    ({"source": {**SOURCE, "type": "rumeur"}}, "type de pièce"),
    ({"source": {**SOURCE, "extrait": "x" * (PR.MAX_EXCERPT + 1)}}, "trop long"),
    ({"valeurs": {"École": "NOU", "Module / Matière": "Data", "Classe / Programme": "M2", "Taux HT/h": 60}},
     "ne se lit pas dans l'extrait"),
    ({"valeurs": {"École": "NOU", "Module / Matière": "Data", "Classe / Programme": "M2", "Taux HT/h": "55 €"}},
     "nombre strictement positif"),
    ({"valeurs": {"École": "NOU", "Module / Matière": "Data", "Classe / Programme": "M2"}}, "exigée"),
    ({"valeurs": {"École": "NOU", "Module / Matière": "=A1", "Classe / Programme": "M2", "Taux HT/h": 55}}, "formule"),
    ({"action": "modifier", "cle": {"École": "NOU"}}, "clé"),
    ({"action": "modifier", "cle": {"École": "NOU", "Module / Matière": "Data", "Classe / Programme": "M2"}},
     "colonne de clé"),
    ({"confiance": 1.2}, "confiance"),
    ({"modele": ""}, "modele"),
    ({"inconnu": 1}, "non admis"),
])
def test_forme_refusee(champs, motif):
    assert any(motif in m for m in _motifs(_document(**champs))), motif


def test_version_inconnue_refusee():
    assert "version" in _motifs({"version_format": 2, "propositions": []})[0]


@pytest.mark.parametrize("valeur, attendu", [
    ("IBAN à jour", "mot « IBAN »"),
    ("FR76 0000 0000 0000 0000 0000 000", "forme d'IBAN"),
    ("n° 000 000 000 00000", "SIRET"),
    ({"bic": "TESTFRPP"}, "mot « BIC »"),
    ("Statistiques M1", None),
    ("contrat CTR-FICTIF-0042 du 02/12/2026", None),
])
def test_valeur_bancaire(valeur, attendu):
    trouve = PR.bank_value_found(valeur)
    assert (trouve is None) if attendu is None else (attendu in trouve)


def test_coordonnee_de_l_emetteur_refusee():
    assert PR.bank_value_found("réf TESTFRPP", secrets=["TESTFRPP"]) == "coordonnée de l'émetteur"


@pytest.mark.parametrize("valeur, extrait, attendu", [
    (55, "55 € HT de l'heure", True),
    (55, "55,00 € HT", True),
    (1200.5, "montant : 1 200,50 € HT", True),
    (24, "24 heures commandées", True),
    (55, "155 € HT", False),
    ("CTR-FICTIF-0042", "le contrat  ctr-fictif-0042 signé", True),
    ("compta@ecole-n.example", "contact : autre@ecole.example", False),
])
def test_valeur_citee_dans_l_extrait(valeur, extrait, attendu):
    assert PR.quoted_in_excerpt(valeur, extrait) is attendu


@dataclass
class _Ligne:
    cle_seance: str
    heures: float
    taux: float
    montant: Decimal


@dataclass
class _Brouillon:
    identifiant: str
    ecole: str
    total_ht: Decimal
    lignes: tuple
    statut: str = "prêt"
    echeance: object = None
    contrat: object = None
    bon_commande: object = None
    blocages: tuple = ()


@dataclass
class _Preparation:
    brouillons: tuple


def test_comparaison_des_brouillons():
    a = _Brouillon("ABC-2026-12", "ABC", Decimal("37.02"), (_Ligne("s1", 3, 12.34, Decimal("37.02")),))
    b = _Brouillon("ECO-2026-12", "ECO", Decimal("135.00"), (_Ligne("s2", 3, 45, Decimal("135.00")),))
    b2 = _Brouillon("ECO-2026-12", "ECO", Decimal("135.00"), (_Ligne("s2", 3, 45, Decimal("135.00")),),
                    bon_commande="BC-FICTIF-0001")
    a2 = _Brouillon("ABC-2026-12", "ABC", Decimal("74.04"), (_Ligne("s1", 3, 12.34, Decimal("37.02")),
                                                             _Ligne("s3", 3, 12.34, Decimal("37.02"))))
    changes = {c.identifier: c for c in PR.compare_drafts(_Preparation((a, b)), _Preparation((a2, b2)))}
    assert changes["ABC-2026-12"].amount_changed is True
    assert changes["ECO-2026-12"].amount_changed is False
    assert changes["ECO-2026-12"].other_changes == ("bon de commande : None → BC-FICTIF-0001",)
    nouveau = PR.compare_drafts(_Preparation(()), _Preparation((a,)))
    assert nouveau[0].amount_changed is True and nouveau[0].other_changes == ("brouillon nouveau",)
