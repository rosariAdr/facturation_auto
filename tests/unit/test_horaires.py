"""Horaires dans la facture, côté spec (F-27b ; banque T-HOR, T-HOR-01 à T-HOR-05).

La spec porte, pour chaque séance, un horaire facultatif (« 14:00–16:15 ») que `construire_groupes` passe au
gabarit (F-27 l'imprime sous la date) et que l'aperçu montre. Une spec sans horaire, écrite avant F-27b, donne
exactement les mêmes groupes et le même aperçu qu'avant. Données fictives uniquement.
"""

from __future__ import annotations

import copy
import json
from datetime import date

import pytest

from facturation import facture

pytestmark = pytest.mark.unit

EMETTEUR = {"nom": "PERSONNE FICTIVE EI", "adresse_l1": "1 rue de l'Exemple", "adresse_l2": "00000 VILLE"}
DEST = {"nom": "ÉCOLE FICTIVE A", "adresse_l1": "2 avenue Fictive", "adresse_l2": "00000 VILLE"}

SPEC = {
    "entite": "ROSARI",
    "ecole": "ABC",
    "ecole_label": "ÉCOLE FICTIVE A",
    "fichier_sortie": "ROSARI/ABC/ROSARI_ABC.xlsx",
    "onglet": "R_ABC001 Sept 2026",
    "n_facture": "R_ABC001",
    "date_emission": "2026-09-30",
    "lignes": [
        {"promotion": "M1 S1", "libelle": "Module A",
         "seances": [{"date": "2026-09-15", "heures": 3, "taux": 12.34}]},
    ],
}


def _spec(**seance) -> dict:
    spec = copy.deepcopy(SPEC)
    spec["lignes"][0]["seances"][0].update(seance)
    return spec


def _detail(spec: dict) -> list[str]:
    texte = facture.apercu(spec, facture.construire_groupes(spec["lignes"]), DEST, emetteur=EMETTEUR)
    return [ligne for ligne in texte.splitlines() if ligne.startswith("  | ")]


def test_t_hor_01_groupes_avec_et_sans_horaire():
    """T-HOR-01 — une séance sans horaire donne (date, heures, taux), exactement comme avant F-27b ; avec un
    horaire, (date, heures, taux, horaire), la forme que `place_sessions` et `verifier_facture` acceptent."""
    assert facture.construire_groupes(SPEC["lignes"]) == [("M1 S1", "Module A", [(date(2026, 9, 15), 3.0, 12.34)])]
    assert facture.construire_groupes(_spec(horaire="14:00–16:15")["lignes"]) == [
        ("M1 S1", "Module A", [(date(2026, 9, 15), 3.0, 12.34, "14:00–16:15")])]
    assert facture.construire_groupes(_spec(horaire=None)["lignes"]) == facture.construire_groupes(SPEC["lignes"])


@pytest.mark.parametrize("horaire", [14, ["14:00–16:15"], "", "   ", True], ids=repr)
def test_t_hor_02_horaire_mal_forme_refuse(tmp_path, horaire):
    """T-HOR-02 — un horaire qui n'est pas un texte non vide est refusé à la lecture de la spec, avec la ligne,
    la séance et la valeur fautive : il s'imprimerait tel quel sous la date."""
    chemin = tmp_path / "spec.json"
    chemin.write_text(json.dumps(_spec(horaire=horaire), ensure_ascii=False), encoding="utf-8")
    with pytest.raises(ValueError, match=r"ligne 1 « Module A », séance 1 : horaire"):
        facture.charger_spec(chemin)


@pytest.mark.parametrize("seance", [{}, {"horaire": None}, {"horaire": "14:00–16:15"}], ids=["absent", "null", "texte"])
def test_t_hor_03_horaire_absent_ou_texte_accepte(tmp_path, seance):
    """T-HOR-03 — sans horaire (clé absente ou null), ou avec un texte, la spec se lit."""
    chemin = tmp_path / "spec.json"
    chemin.write_text(json.dumps(_spec(**seance), ensure_ascii=False), encoding="utf-8")
    assert facture.charger_spec(chemin)["n_facture"] == "R_ABC001"


def test_t_hor_04_apercu_sans_horaire_inchange():
    """T-HOR-04 — l'aperçu d'une spec sans horaire est celui d'avant F-27b, caractère pour caractère."""
    assert _detail(SPEC) == ["  | 15/09/2026 | M1 S1        | Module A |   3.0h |  12.34 € |     37.02 €"]


def test_t_hor_05_apercu_montre_l_horaire():
    """T-HOR-05 — l'aperçu, qu'Adrian valide, montre l'horaire après la date ; plusieurs horaires d'une même
    ligne (regroupement « jour ») sont séparés d'une virgule ; les colonnes restent alignées."""
    assert _detail(_spec(horaire="14:00–16:15")) == [
        "  | 15/09/2026 14:00–16:15 | M1 S1        | Module A |   3.0h |  12.34 € |     37.02 €"]
    spec = _spec(horaire="09:00–12:00\n13:00–16:00")
    spec["lignes"][0]["seances"].append({"date": "2026-09-16", "heures": 3, "taux": 12.34, "horaire": "09:00–12:00"})
    assert _detail(spec) == [
        "  | 15/09/2026 09:00–12:00, 13:00–16:00 | M1 S1        | Module A |   3.0h |  12.34 € |     37.02 €",
        "  | 16/09/2026 09:00–12:00              | M1 S1        | Module A |   3.0h |  12.34 € |     37.02 €",
    ]
