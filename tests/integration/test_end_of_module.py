"""Rythme « fin de module » (F-76 ; banque : T-FDM-01 à T-FDM-11).

Un module est l'ensemble des séances d'un contrat : la ligne de `Règles_facturation` porte le N° de
contrat, les lignes de Tarifs de ses séances la même « Réf. contrat ». La facture part le mois de la
dernière séance du module et couvre le module entier ; tant que le module déborde sur le mois suivant,
rien n'est facturé et le module est montré « en cours ».

Données fictives seulement : école `ABC` (jeu standard de `tests.aide_preparation`), contrats
`CTR-FICTIF-…`, agenda .ics fictif injecté, aucun accès réseau.
"""

from __future__ import annotations

from datetime import date

import pytest

from tests import aide_preparation as aide
from tests.aide_emission import pcf_restaure  # noqa: F401 — fixture

pytestmark = [pytest.mark.integration, pytest.mark.usefixtures("pcf_restaure")]

CONTRAT = "CTR-FICTIF-MOD1"
SANS_ABC = [s for s in aide.SEANCES_STANDARD if not s.uid.startswith("abc")]


def _abc(uid: str, jour: str) -> aide.SeanceFictive:
    return aide.SeanceFictive(uid, jour, "09:00", "12:00", "Statistiques M1", "#ABC-M1-STATS")


def _installer(tmp_path, *, contrat: str | None = CONTRAT, ref_tarif: str | None = CONTRAT, **surcharges):
    colonnes = {"Rythme": "fin de module"}
    if contrat is not None:
        colonnes["N° de contrat"] = contrat
    tarifs = [aide.tarif("ABC", "Statistiques", "M1", 12.34, ref_contrat=ref_tarif),
              *(t for t in aide.tarifs_standard() if t["École"] != "ABC")]
    regles = [aide.regle("ABC", **colonnes), aide.regle("ECO"), aide.regle("FUT", "Plus tard")]
    return aide.installer(tmp_path, regles=regles, tarifs=tarifs, **surcharges)


def _uids(b) -> set[str]:
    return {l.uid for l in b.lignes}


def _module(prep, school: str = "ABC"):
    return [m for m in prep.modules_in_progress if m.school == school]


def test_t_fdm_01_periode_du_module():
    """T-FDM-01 — `module_period` : du premier jour de séance au dernier jour du mois quand la
    dernière séance tombe dans le mois ; None si le module est fini avant ou pas encore fini."""
    from facturation.regles import RegleEcole, module_period

    regle = RegleEcole("ABC", rythme="fin de module", n_contrat=CONTRAT)
    jours = [date(2026, 11, 5), date(2026, 12, 3), date(2026, 12, 10)]
    assert module_period(regle, 2026, 12, jours) == (date(2026, 11, 5), date(2026, 12, 31))
    assert module_period(regle, 2026, 11, jours) is None    # pas encore fini en novembre
    assert module_period(regle, 2027, 1, jours) is None     # fini en décembre
    assert module_period(regle, 2026, 12, []) is None


def test_t_fdm_02_ligne_sans_contrat_refusee():
    """T-FDM-02 — une ligne « fin de module » sans N° de contrat lève `ValueError` qui le demande :
    rien ne sépare sinon deux modules de la même école."""
    from facturation.regles import RegleEcole, module_period

    with pytest.raises(ValueError, match=r"N° de contrat"):
        module_period(RegleEcole("ABC", rythme="fin de module"), 2026, 12, [date(2026, 12, 3)])
    with pytest.raises(ValueError, match=r"fin de module"):
        module_period(RegleEcole("ABC", rythme="mensuel", n_contrat=CONTRAT), 2026, 12, [date(2026, 12, 3)])


def test_t_fdm_03_module_fini_dans_le_mois_facture_entier(tmp_path):
    """T-FDM-03 — un module de novembre à décembre, fini le 22/12 : la facture de décembre porte les
    séances de novembre et de décembre ; en novembre, rien n'est facturé et le module est en cours."""
    p = _installer(tmp_path)
    seances = [_abc("abc-n1", "2026-11-05"), _abc("abc-n2", "2026-11-19"), *aide.SEANCES_STANDARD]
    contenu = aide.ics(seances)

    decembre = aide.preparer(p, contenu)
    b = aide.brouillon(decembre, "ABC-2026-12")
    assert _uids(b) == {"abc-n1", "abc-n2", "abc-1", "abc-2", "abc-3"}
    assert b.periode == (date(2026, 11, 5), date(2026, 12, 31))
    assert b.total_heures == 15
    assert not _module(decembre)

    novembre = aide.preparer(p, contenu, mois="2026-11")
    assert not [x for x in novembre.brouillons if x.ecole == "ABC"]
    [m] = _module(novembre)
    assert (m.contract, m.first_session, m.last_session, m.sessions) == (
        CONTRAT, date(2026, 11, 5), date(2026, 12, 22), 5)
    assert "ABC" not in novembre.ecoles_sans_seance
    assert "ABC" not in {e.ecole for e in novembre.ecoles_non_preparees}


def test_t_fdm_04_module_qui_deborde_attend_sa_fin(tmp_path):
    """T-FDM-04 — une séance du module le 07/01/2027 : décembre ne facture rien de l'école (ni hors lot,
    ni à classer), le module est en cours ; janvier facture tout le module."""
    p = _installer(tmp_path)
    contenu = aide.ics([*aide.SEANCES_STANDARD, _abc("abc-j1", "2027-01-07")])

    decembre = aide.preparer(p, contenu)
    assert "ABC-2026-12" not in aide.identifiants(decembre)
    assert "ECO-2026-12" in aide.identifiants(decembre)
    [m] = _module(decembre)
    assert m.last_session == date(2027, 1, 7) and m.sessions == 4
    assert not [c for c in decembre.hors_lot if c.ecole == "ABC"]

    janvier = aide.preparer(p, contenu, mois="2027-01")
    assert _uids(aide.brouillon(janvier, "ABC-2027-01")) == {"abc-1", "abc-2", "abc-3", "abc-j1"}


def test_t_fdm_05_module_fini_avant_le_mois_jamais_refacture(tmp_path):
    """T-FDM-05 — le mois qui suit la fin du module ne refacture rien : l'école est sans séance."""
    p = _installer(tmp_path)
    janvier = aide.preparer(p, aide.ics(aide.SEANCES_STANDARD), mois="2027-01")
    assert not [b for b in janvier.brouillons if b.ecole == "ABC"]
    assert not _module(janvier)
    assert "ABC" in janvier.ecoles_sans_seance


def test_t_fdm_06_seances_deja_facturees_d_avant_le_mois(tmp_path):
    """T-FDM-06 — une séance d'avant le mois déjà dans `Sessions` ne recule pas la période (un module
    passé, déjà facturé) ; elle n'entre pas dans le brouillon."""
    ancienne = _abc("abc-old", "2026-03-12")
    sessions = [aide.ligne_sessions(ancienne, ecole="ABC", n_facture="R_ABC000", debut_="09:00", fin_="12:00")]
    p = _installer(tmp_path, sessions=sessions)
    prep = aide.preparer(p, aide.ics([ancienne, *aide.SEANCES_STANDARD]))
    b = aide.brouillon(prep, "ABC-2026-12")
    assert b.periode == (date(2026, 12, 3), date(2026, 12, 31))
    assert _uids(b) == {"abc-1", "abc-2", "abc-3"}


def test_t_fdm_07_sans_contrat_ecole_non_preparee(tmp_path):
    """T-FDM-07 — ligne « fin de module » sans N° de contrat : école non préparée, raison qui demande
    le N° de contrat ; les autres écoles sont préparées."""
    p = _installer(tmp_path, contrat=None, ref_tarif=None)
    prep = aide.preparer(p)
    raisons = {e.ecole: e.raison for e in prep.ecoles_non_preparees}
    assert "N° de contrat" in raisons["ABC"] and "fin de module" in raisons["ABC"]
    assert "ECO-2026-12" in aide.identifiants(prep)


def test_t_fdm_08_ecole_d_une_ligne_seances_sans_reference(tmp_path):
    """T-FDM-08 — école d'une seule ligne : une séance dont la ligne de Tarifs n'a pas de « Réf. contrat »
    appartient au module de la ligne."""
    p = _installer(tmp_path, ref_tarif=None)
    prep = aide.preparer(p)
    assert _uids(aide.brouillon(prep, "ABC-2026-12")) == {"abc-1", "abc-2", "abc-3"}


def test_t_fdm_09_contrat_mensuel_et_module_dans_la_meme_ecole(tmp_path):
    """T-FDM-09 — une école à deux contrats, l'un mensuel, l'autre en fin de module qui déborde : le
    mensuel est facturé, les séances du module attendent (ni facturées, ni hors lot)."""
    regles = [aide.regle("ABC", **{"N° de contrat": "CTR-FICTIF-MENS"}),
              aide.regle("ABC", **{"N° de contrat": CONTRAT, "Rythme": "fin de module"}),
              aide.regle("ECO"), aide.regle("FUT", "Plus tard")]
    tarifs = [aide.tarif("ABC", "Statistiques", "M1", 12.34, ref_contrat="CTR-FICTIF-MENS"),
              aide.tarif("ABC", "Projet", "M2", 20, ref_contrat=CONTRAT),
              *(t for t in aide.tarifs_standard() if t["École"] != "ABC")]
    correspondances = [*aide.correspondances_standard(),
                       aide.correspondance("#ABC-M2-PROJ", "code", "ABC", "Projet", "M2")]
    p = aide.installer(tmp_path, regles=regles, tarifs=tarifs, correspondances=correspondances)
    module = [aide.SeanceFictive("abc-m1", "2026-12-14", "14:00", "17:00", "Projet M2", "#ABC-M2-PROJ"),
              aide.SeanceFictive("abc-m2", "2027-01-11", "14:00", "17:00", "Projet M2", "#ABC-M2-PROJ")]
    prep = aide.preparer(p, aide.ics([*aide.SEANCES_STANDARD, *module]))

    abc = [b for b in prep.brouillons if b.ecole == "ABC"]
    assert [sorted(_uids(b)) for b in abc] == [["abc-1", "abc-2", "abc-3"]]
    [m] = _module(prep)
    assert m.contract == CONTRAT and m.last_session == date(2027, 1, 11)
    assert not [c for c in prep.hors_lot if c.ecole == "ABC"]


def test_t_fdm_10_preparation_relue_et_apercu(tmp_path):
    """T-FDM-10 — `modules_in_progress` se relit depuis preparation.json, et l'aperçu texte le montre avec
    le mois de la facture ; sans module en cours, la section n'apparaît pas."""
    from facturation import fichiers

    P = aide.prp()
    p = _installer(tmp_path)
    prep = aide.preparer(p, aide.ics([*aide.SEANCES_STANDARD, _abc("abc-j1", "2027-01-07")]))
    relue = P._preparation_de(fichiers.en_json(prep))
    assert relue.modules_in_progress == prep.modules_in_progress

    texte = P.apercu_global(prep)
    assert "MODULES EN COURS (1)" in texte and CONTRAT in texte, texte
    assert "MODULES EN COURS" not in P.apercu_global(aide.preparer(p))


def test_t_fdm_11_page_de_suivi_heures_du_module_a_part(tmp_path):
    """T-FDM-11 — page de suivi : les heures tenues d'un module pas encore fini sont montrées à part,
    « en attente de fin de module », jamais parmi les heures non facturées à faire ; l'école d'à côté
    reste dans le tableau principal."""
    from datetime import datetime

    from facturation import suivi

    p = _installer(tmp_path)
    contenu = aide.ics([*aide.SEANCES_STANDARD, _abc("abc-j1", "2027-01-07")])
    maintenant = datetime(2026, 12, 30, 18, 0, tzinfo=aide.PARIS)
    aide.prp().lancer_preparation(p, "2026-12", contenu_ics=contenu, maintenant=maintenant)

    modele = suivi.construire_modele(p, mois="2026-12", contenu_ics=contenu, maintenant=maintenant)
    [pm] = modele.pending_modules
    assert (pm.school, pm.contract, pm.last_session, pm.sessions) == ("ABC", CONTRAT, date(2027, 1, 7), 3)
    assert pm.hours == 9
    assert "ABC" not in {h.ecole for h in modele.heures}
    assert "ECO" in {h.ecole for h in modele.heures}
    page = suivi.page_html(modele)
    assert 'id="heures-modules"' in page and "en attente de fin de module" in page
