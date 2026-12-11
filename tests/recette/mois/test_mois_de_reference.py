"""F-70 — Mois de référence fictifs : chaque mois est émis par l'outil, figé, puis rejoué sans écart (F-64).

Pour chaque jeu de `tests.recette.mois.jeux` : émission du mois fictif par le parcours de l'outil (sans
navigateur), `facturation rejouer figer`, puis `facturation rejouer` : zéro écart exigé, code 0, rapport
écrit sous `_recette/rapports/`. Les attendus figés reprennent les N°, séances, heures, taux et totaux émis
(le jury au forfait à 7,5 h, les tranches, une facture par ligne de bon de commande, l'échéance au 15 du mois
suivant, le cours ajouté sous le même contrat et le même bon).

Garde cassée une fois (§ 5) : la valeur attendue du forfait (7,5 h) changée en 7 h dans
`test_attendus_du_jury_et_des_tranches` → rouge, puis rétablie. La comparaison elle-même est éprouvée dans
`test_rejeu.py`.
"""

from __future__ import annotations

import json

import pytest

from tests.aide_emission import pcf_restaure  # noqa: F401 — fixture
from tests.recette.mois import jeux

pytestmark = [pytest.mark.recette, pytest.mark.usefixtures("pcf_restaure")]


@pytest.mark.parametrize("jeu", jeux.JEUX, ids=[j.nom for j in jeux.JEUX])
def test_mois_de_reference_rejoue_sans_ecart(tmp_path, jeu):
    m = jeux.emettre_mois(tmp_path, jeu)
    mois = ("--mois", jeu.mois)

    code, sortie = jeux.commande("rejouer", "figer", *mois, "--json", *m.commun)
    assert code == 0, sortie
    fige = json.loads(sortie)
    assert {f["n_facture"]: f["total_ht"] for f in fige["factures"]} == {n: t for n, (_, t) in jeu.attendus.items()}

    code, sortie = jeux.commande("rejouer", *mois, "--fichier", str(m.agenda), "--json", *m.commun)
    rapport = json.loads(sortie)
    assert code == 0, json.dumps(rapport["ecarts"], ensure_ascii=False, indent=1)
    assert rapport["identique"] is True and rapport["nb_ecarts"] == 0
    assert {f["n_facture"]: (f["statut"], f["numero_probable"]) for f in rapport["factures"]} == {
        n: ("identique", n) for n in jeu.attendus}
    assert rapport["valide_ou_emis"] is False
    rapports = list((m.profil.dossier_entite / "_recette" / "rapports").glob(f"{jeu.mois}_*.json"))
    assert len(rapports) == 1


def test_attendus_du_jury_et_des_tranches(tmp_path):
    """Le jury au forfait est figé à 7,5 h pour 7 h d'agenda ; les tranches comptent 2 h et 4 h."""
    m = jeux.emettre_mois(tmp_path, jeux.JURY_TRANCHES)
    code, sortie = jeux.commande("rejouer", "figer", "--mois", "2026-09", *m.commun)
    assert code == 0, sortie
    attendus = json.loads((m.profil.dossier_entite / "_recette" / "attendus" / "2026-09.json").read_text("utf-8"))
    par_n = {f["n_facture"]: f for f in attendus["factures"]}
    assert [(s["debut"], s["fin"], s["heures"]) for s in par_n["R_JUR001"]["seances"]] == [("09:00", "16:00", 7.5)]
    assert [s["heures"] for s in par_n["R_TRA001"]["seances"]] == [2.0, 4.0]
    assert par_n["R_ABC001"]["echeance"] == "2026-11-30"
