"""Mode d'heures « tranches » de bout en bout (F-13b, ADR037 D3, ADR039 ; banque : T-TRA-17, 18 et 20).

Préparation du mois, recontrôle après émission et deux MASTER (ROSARI et KAUR) sur une racine de
données fictive créée dans `tmp_path` ; agenda .ics fictif injecté, aucun accès réseau. Les tests
unitaires du mode (lecture de la colonne, couverture, file à classer) sont dans
`tests/unit/test_tranches.py`.

La colonne « Tranches », facultative, est ajoutée à l'onglet `Règles_facturation` du MASTER fictif
après sa création (`tests.conftest.creer_master` n'écrit que les colonnes de MASTER_SCHEMA).
"""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest
from openpyxl import load_workbook

from tests import aide_preparation as aide
from tests.aide_emission import pcf_restaure  # noqa: F401 — fixture

pytestmark = [pytest.mark.integration, pytest.mark.usefixtures("pcf_restaure")]

GRILLE = "09:00-11:00=2 ; 11:15-13:15=2"
SANS_ABC = [s for s in aide.SEANCES_STANDARD if not s.uid.startswith("abc")]


def _abc(uid: str, jour: str, debut: str, fin: str) -> aide.SeanceFictive:
    return aide.SeanceFictive(uid, jour, debut, fin, "Statistiques M1", "#ABC-M1-STATS")


def _ajouter_tranches(chemin_master: Path, ecole: str, grille: str) -> None:
    """Ajoute la colonne « Tranches » à `Règles_facturation` et y écrit la grille de l'école."""
    wb = load_workbook(chemin_master)
    ws = wb["Règles_facturation"]
    colonne = ws.max_column + 1
    ws.cell(1, colonne, "Tranches")
    for rang in range(2, ws.max_row + 1):
        if ws.cell(rang, 1).value == ecole:
            ws.cell(rang, colonne, grille)
    wb.save(chemin_master)


def _installer_en_tranches(tmp_path: Path, grille: str, entite: str = "ROSARI"):
    """Jeu standard dont ABC (`#ABC-M1-STATS`, 12,34 €/h) passe au mode tranches, avec sa grille."""
    correspondances = aide.correspondances_standard()
    correspondances[0]["Mode heures"] = "tranches"
    p = aide.installer(tmp_path, entite, correspondances=correspondances)
    _ajouter_tranches(p.master, "ABC", grille)
    return p


def test_t_tra_18_preparation_du_mois_en_tranches(tmp_path):
    """T-TRA-18 — `preparer` : avec la grille « 09:00-11:00=2 ; 11:15-13:15=2 », les séances de 2 h, 2 h 15,
    4 h 15 et 4 h 30 font un brouillon ABC de 2 + 2 + 4 + 4 = 12 h à 12,34 €/h ; la séance de 14 h à 16 h
    (hors tranche) et celle de 9 h à 12 h (tranche entamée, ADR039) sont dans la file à classer, et dans
    aucun brouillon."""
    comptees = [_abc(f"abc-tr-{i}", jour, "09:00", fin)
                for i, (jour, fin) in enumerate([("2026-12-03", "11:00"), ("2026-12-08", "11:15"),
                                                 ("2026-12-10", "13:15"), ("2026-12-15", "13:30")])]
    a_classer = [_abc("abc-tr-hors", "2026-12-16", "14:00", "16:00"),
                 _abc("abc-tr-entamee", "2026-12-17", "09:00", "12:00")]
    p = _installer_en_tranches(tmp_path, GRILLE)

    preparation = aide.preparer(p, aide.ics([*comptees, *a_classer, *SANS_ABC]))
    b = aide.brouillon(preparation, "ABC-2026-12")
    assert [(ligne.uid, ligne.heures) for ligne in b.lignes] == [
        (s.uid, h) for s, h in zip(comptees, [2.0, 2.0, 4.0, 4.0])]
    assert b.total_ht == Decimal("148.08")
    assert {aide.cle(s) for s in a_classer} <= aide.cles_a_classer(preparation)
    assert not {s.uid for s in a_classer} & aide.uids_factures(preparation)


def test_t_tra_20_tranches_propres_au_master_de_chaque_utilisateur(tmp_path):
    """T-TRA-20 — les tranches se lisent dans le seul MASTER de l'utilisateur (ADR039, ADR014) : sur une
    même racine, ROSARI (grille « 09:00-11:00=2 ; 11:15-13:15=2 ») et KAUR (grille « 09:00-13:15=4,5 »)
    comptent la même séance de 9 h à 13 h 15 de l'école ABC pour 4 h et pour 4,5 h."""
    seance = _abc("abc-tr-commune", "2026-12-10", "09:00", "13:15")
    contenu = aide.ics([seance, *SANS_ABC])
    heures = {}
    for entite, grille in (("ROSARI", GRILLE), ("KAUR", "09:00-13:15=4,5")):
        p = _installer_en_tranches(tmp_path, grille, entite)
        b = aide.brouillon(aide.preparer(p, contenu), "ABC-2026-12")
        heures[entite] = [(ligne.uid, ligne.heures) for ligne in b.lignes]
    assert heures == {"ROSARI": [(seance.uid, 4.0)], "KAUR": [(seance.uid, 4.5)]}


def test_t_tra_17_recontrole_compte_en_tranches(tmp_path):
    """T-TRA-17 — le recontrôle après émission classe et compte en tranches comme la préparation :
    R_ABC007 (payée, sans pièce), deux lignes « 9h »–« 12h » de 3 h dans `Sessions` ; avec la grille
    fictive « 09:00-12:00=3 » et le mode tranches, leurs séances inchangées ne signalent rien (sans les
    tranches, elles seraient « non reconnues »)."""
    from tests import aide_signalements as sig

    p = sig.emettre_fictif(
        tmp_path, emises=(),
        sessions_en_plus=[sig.ligne_historique(sig.HIST_1, debut="9h", fin="12h"),
                          sig.ligne_historique(sig.HIST_2, debut="9h", fin="12h")],
        factures_en_plus=sig.historique("payée")["factures_en_plus"],
    )
    entrees = sig.entrees_detecter(p)
    lu = entrees["master"]
    for ligne in lu.regles_facturation:
        if ligne["École"] == "ABC":
            ligne["Tranches"] = "09:00-12:00=3"
    for ligne in lu.correspondances:
        if ligne["Clé"] == "#ABC-M1-STATS":
            ligne["Mode heures"] = "tranches"
    assert sig.detecter(p, [sig.HIST_1, sig.HIST_2], entrees=entrees) == []
