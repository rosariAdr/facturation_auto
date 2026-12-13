"""Mode d'heures « tranches » de bout en bout (F-13b, ADR037 D3, ADR039 ; banque : T-TRA-17, 18, 20, et T-TRA-22 à 25 pour F-77).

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


# ──────────────────────────────────────────────────────────────────────
# F-77 — séance classée à la main ou par un fichier de décisions dans une école en tranches
# ──────────────────────────────────────────────────────────────────────


def _cli_json(capsys, *arguments: str) -> tuple[int, dict]:
    import json

    from facturation import cli

    try:
        code = cli.main(list(arguments))
    except SystemExit as exc:
        code = exc.code if isinstance(exc.code, int) else 1
    return code, json.loads(capsys.readouterr().out)


def _classer_par_fichier(tmp_path, capsys, p, seance: aide.SeanceFictive, contenu: bytes):
    """Prépare le mois, lit les questions de `classer --json`, classe le créneau sur la ligne de Tarifs
    d'ABC par un fichier de décisions (confiance 0,95), puis prépare à nouveau. Rend (candidat proposé,
    code d'application, nouvelle préparation)."""
    import json

    aide.prp().lancer_preparation(p, aide.MOIS, contenu_ics=contenu, maintenant=aide.MAINTENANT)
    code, questions = _cli_json(capsys, "classer", "--json", "--mois", aide.MOIS, "--profil", str(p.chemin))
    assert code == 0
    ligne = f"tarif:{aide.CLE_TARIF_ABC}"
    assert ligne in {c["cle_seance"]: c for c in questions["creneaux"]}[aide.cle(seance)]["candidats"]
    fichier = tmp_path / "decisions.json"
    fichier.write_text(json.dumps({
        "version_format": 1, "mois": aide.MOIS, "preparation": questions["preparation"],
        "decisions": [{"nature": "classer", "cible": aide.cle(seance), "confiance": 0.95, "modele": "modele-fictif-1",
                       "source": {"piece": "agenda", "page": 1, "raisonnement": "réunion du module"},
                       "ligne": ligne}],
    }, ensure_ascii=False), encoding="utf-8")
    code_application, _ = _cli_json(capsys, "decisions", "appliquer", str(fichier), "--json", "--oui",
                                    "--profil", str(p.chemin))
    apres = aide.prp().lancer_preparation(p, aide.MOIS, contenu_ics=contenu, maintenant=aide.MAINTENANT)
    return questions["lignes"][ligne], code_application, apres


def test_t_tra_22_seance_classee_dans_une_ecole_en_tranches(tmp_path, capsys):
    """T-TRA-22 (F-77) — ABC est facturée par tranches (« 09:00-11:00=2 ; 11:15-13:15=2 ») : une « Réunion
    pédagogique » non reconnue de 9 h à 13 h 30 se voit proposer la ligne de Tarifs d'ABC au mode
    `tranches`, jamais `agenda` ; classée par un fichier de décisions, elle compte 4 h (ses deux tranches),
    et non les 4,5 h de l'agenda qui surfactureraient l'école."""
    reunion = aide.SeanceFictive("abc-reunion", "2026-12-21", "09:00", "13:30", "Réunion pédagogique")
    p = _installer_en_tranches(tmp_path, GRILLE)

    candidat, code, apres = _classer_par_fichier(tmp_path, capsys, p, reunion, aide.ics([reunion, *SANS_ABC]))

    assert candidat["mode_heures"] == "tranches"
    assert code in (0, 3)
    ligne = next(l for l in aide.brouillon(apres, "ABC-2026-12").lignes if l.uid == reunion.uid)
    assert (ligne.classee_par, ligne.heures) == ("décision", 4.0)


def test_t_tra_23_decision_hors_tranche_jamais_facturee(tmp_path, capsys):
    """T-TRA-23 (F-77) — même école en tranches : une séance de 14 h à 16 h classée par décision sur la
    ligne d'ABC ne couvre aucune tranche ; elle revient dans la file à classer avec la raison « hors
    tranche », et n'entre dans aucun brouillon (jamais facturée à zéro heure ni à la durée de l'agenda)."""
    apres_midi = aide.SeanceFictive("abc-apres-midi", "2026-12-21", "14:00", "16:00", "Réunion pédagogique")
    p = _installer_en_tranches(tmp_path, GRILLE)

    candidat, _, apres = _classer_par_fichier(tmp_path, capsys, p, apres_midi,
                                              aide.ics([apres_midi, *SANS_ABC]))

    assert candidat["mode_heures"] == "tranches"
    assert apres_midi.uid not in aide.uids_factures(apres)
    from facturation import chemins

    raisons = {chemins.cle_seance(a.seance): a.raison for a in apres.a_classer}
    assert "hors tranche" in raisons[aide.cle(apres_midi)]


def test_t_tra_24_ecole_sans_grille_garde_le_mode_agenda(tmp_path, capsys):
    """T-TRA-24 (F-77) — une école sans grille de tranches garde la proposition au mode `agenda` : la même
    réunion de 9 h à 13 h 30 classée sur la ligne d'ABC compte ses 4,5 h d'agenda."""
    reunion = aide.SeanceFictive("abc-reunion", "2026-12-21", "09:00", "13:30", "Réunion pédagogique")
    p = aide.installer(tmp_path)

    candidat, _, apres = _classer_par_fichier(tmp_path, capsys, p, reunion, aide.ics([reunion, *aide.SEANCES_STANDARD]))

    assert candidat["mode_heures"] == "agenda"
    ligne = next(l for l in aide.brouillon(apres, "ABC-2026-12").lignes if l.uid == reunion.uid)
    assert ligne.heures == 4.5


def test_t_tra_25_cle_tarif_au_coefficient_jamais_proposee_a_l_agenda(tmp_path, capsys):
    """T-TRA-25 (F-77) — ABC n'a pas de grille, mais sa règle `#ABC-M1-STATS` compte ses heures au
    coefficient 1,5 : la ligne de Tarifs d'ABC n'est pas proposée au mode `agenda` (elle compterait la
    durée de l'agenda), ni avec un coefficient deviné ; elle n'est pas candidate, et une décision qui
    la désigne est refusée : la question va à l'utilisateur."""
    import json

    correspondances = aide.correspondances_standard()
    correspondances[0]["Mode heures"], correspondances[0]["Valeur"] = "coefficient", 1.5
    p = aide.installer(tmp_path, correspondances=correspondances)
    reunion = aide.SeanceFictive("abc-reunion", "2026-12-21", "09:00", "13:30", "Réunion pédagogique")
    aide.prp().lancer_preparation(p, aide.MOIS, contenu_ics=aide.ics([reunion, *aide.SEANCES_STANDARD]),
                                  maintenant=aide.MAINTENANT)

    code, questions = _cli_json(capsys, "classer", "--json", "--mois", aide.MOIS, "--profil", str(p.chemin))

    assert code == 0
    ligne = f"tarif:{aide.CLE_TARIF_ABC}"
    assert ligne not in questions["lignes"]
    assert ligne not in {c["cle_seance"]: c for c in questions["creneaux"]}[aide.cle(reunion)]["candidats"]
    assert "tarif:ECO|Économie|L3" in questions["lignes"]   # l'école à l'agenda garde sa proposition
    fichier = tmp_path / "decisions.json"
    fichier.write_text(json.dumps({
        "version_format": 1, "mois": aide.MOIS, "preparation": questions["preparation"],
        "decisions": [{"nature": "classer", "cible": aide.cle(reunion), "confiance": 0.95, "modele": "modele-fictif-1",
                       "source": {"piece": "agenda", "page": 1, "raisonnement": "réunion du module"},
                       "ligne": ligne}],
    }, ensure_ascii=False), encoding="utf-8")
    code, _ = _cli_json(capsys, "decisions", "appliquer", str(fichier), "--json", "--oui", "--profil", str(p.chemin))
    assert code == 1
    assert aide.decisions_ecrites(p) == []
