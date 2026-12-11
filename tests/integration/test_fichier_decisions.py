"""Tests de F-61 : sorties JSON, fichier de décisions d'un LLM et rejeu du journal (banque T-FDL).

Données fictives du jeu standard (`tests.aide_preparation`) : écoles `ABC`, `ECO`, agenda injecté,
deux créneaux à classer (« Réunion pédagogique » du 11/12, « Jury de soutenance » du 18/12).
Critère : format documenté et versionné ; une décision qui désigne une ligne absente du MASTER, ou
qui porte un montant, est refusée ; le journal des décisions permet de rejouer un mois.
"""

from __future__ import annotations

import json
import urllib.request
from datetime import datetime

import pytest

from facturation import pcf_format as fmt
from tests.aide_preparation import (
    CLE_TARIF_ABC,
    MAINTENANT,
    MOIS,
    SEANCE_JURY,
    SEANCES_STANDARD,
    brouillon,
    cle,
    cles_a_classer,
    cles_facturees,
    decisions_ecrites,
    ecrire_validation,
    ics,
    installer,
    prp,
    standard,
)

pytestmark = pytest.mark.integration

AGENDA = (*SEANCES_STANDARD, SEANCE_JURY)
CLE_REUNION = cle(standard("inconnu-1"))
CLE_JURY = cle(SEANCE_JURY)
LIGNE_ABC = f"tarif:{CLE_TARIF_ABC}"
MODELE = "modele-fictif-1"


@pytest.fixture(autouse=True)
def _isolement(monkeypatch):
    def refuser(*args, **kwargs):
        raise AssertionError("accès réseau interdit dans les tests : l'agenda est injecté (contenu_ics)")

    monkeypatch.setattr(urllib.request, "urlopen", refuser)
    ancienne = fmt._DATA_ROOT
    yield
    fmt._DATA_ROOT = ancienne
    fmt._MASTER_DATA_CACHE.clear()


def _lancer(p):
    return prp().lancer_preparation(p, MOIS, contenu_ics=ics(AGENDA), maintenant=MAINTENANT)


def _cli(capsys, *arguments: str) -> tuple[int, str, str]:
    from facturation import cli

    try:
        code = cli.main(list(arguments))
    except SystemExit as exc:
        code = exc.code if isinstance(exc.code, int) else 1
    capture = capsys.readouterr()
    return code, capture.out, capture.err


def _json(capsys, *arguments: str) -> tuple[int, dict]:
    code, sortie, erreur = _cli(capsys, *arguments)
    return code, json.loads(sortie)


def _decision(nature: str, cible: str, confiance: float = 0.95, **champs) -> dict:
    return {"nature": nature, "cible": cible, "confiance": confiance, "modele": MODELE,
            "source": {"piece": "agenda", "page": 1, "raisonnement": "intitulé proche du module"}, **champs}


def _fichier(tmp_path, decisions, **racine) -> str:
    chemin = tmp_path / "decisions.json"
    contenu = {"version_format": 1, "mois": MOIS, "decisions": decisions, **racine}
    chemin.write_text(json.dumps(contenu, ensure_ascii=False), encoding="utf-8")
    return str(chemin)


def _appliquer(capsys, p, fichier: str, *options: str) -> tuple[int, dict]:
    return _json(capsys, "decisions", "appliquer", fichier, "--json", *(options or ("--oui",)),
                 "--profil", str(p.chemin))


# ──────────────────────────────────────────────────────────────────────
# Parcours : questions → fichier de décisions → journal → préparation
# ──────────────────────────────────────────────────────────────────────


def test_t_fdl_01_parcours_questions_decisions_journal(tmp_path, capsys):
    """T-FDL-01 — `classer --json` exporte la file à classer (clés de séance, lignes candidates par clé
    stable) ; le fichier de décisions applique seul les décisions ≥ 0,90 (journal avec source, confiance,
    modèle, ligne), rend la décision < 0,90 « à demander » (code 4), sans écrire dans le MASTER ; au
    lancement suivant, la réunion est facturée au taux de la ligne choisie et le jury est exclu."""
    p = installer(tmp_path)
    _lancer(p)
    octets = p.master.read_bytes()

    code, questions = _json(capsys, "classer", "--json", "--mois", MOIS, "--profil", str(p.chemin))
    assert code == 0
    assert (questions["version_format"], questions["commande"], questions["mois"]) == (1, "classer", MOIS)
    creneaux = {c["cle_seance"]: c for c in questions["creneaux"]}
    assert set(creneaux) == {CLE_REUNION, CLE_JURY}
    assert LIGNE_ABC in creneaux[CLE_REUNION]["candidats"]
    assert questions["lignes"][LIGNE_ABC]["cle_tarif"] == CLE_TARIF_ABC
    assert all("taux" not in ligne for ligne in questions["lignes"].values())

    fichier = _fichier(tmp_path, [
        _decision("classer", CLE_REUNION, 0.95, ligne=LIGNE_ABC),
        _decision("exclure", CLE_JURY, 0.90, raison="jury non facturé"),
        _decision("bon_commande", "ABC-2026-12", 0.6, bon_commande="BC-FICTIF-1"),
    ], preparation=questions["preparation"])
    code, rapport = _appliquer(capsys, p, fichier, "--dry-run")
    assert code == 4 and decisions_ecrites(p) == []
    code, rapport = _appliquer(capsys, p, fichier)

    assert code == 4
    assert [d["cible"] for d in rapport["a_demander"]] == ["ABC-2026-12"]
    evenements = decisions_ecrites(p)
    assert [(e["nature"], e["cible"]) for e in evenements] == [("classer", CLE_REUNION), ("exclure", CLE_JURY)]
    assert evenements[0]["valeurs"]["cle_tarif"] == CLE_TARIF_ABC
    assert (evenements[0]["confiance"], evenements[0]["modele"], evenements[0]["ligne"]) == (0.95, MODELE, LIGNE_ABC)
    assert evenements[1]["source"]["piece"] == "agenda"
    assert p.master.read_bytes() == octets

    apres = _lancer(p)
    assert CLE_REUNION in cles_facturees(apres) and not cles_a_classer(apres)
    ligne = next(l for l in brouillon(apres, "ABC-2026-12").lignes if l.cle_seance == CLE_REUNION)
    assert (ligne.classee_par, ligne.taux) == ("décision", 12.34)
    assert brouillon(apres, "ABC-2026-12").bon_commande is None   # à demander : jamais appliquée
    assert CLE_JURY in {e.cle_seance for e in apres.exclues}


# ──────────────────────────────────────────────────────────────────────
# Refus
# ──────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("decision, racine, attendu", [
    (_decision("classer", CLE_REUNION, ligne="tarif:ABC|Inconnu|M9"), {}, "absente du MASTER"),
    (_decision("classer", CLE_REUNION, ligne=LIGNE_ABC, montant="12.34"), {}, "clé interdite « decisions[0].montant »"),
    (_decision("classer", CLE_REUNION, ligne=LIGNE_ABC, source={"piece": "contrat", "taux_horaire": 60}), {},
     "clé interdite"),
    (_decision("exclure", CLE_JURY, raison="déjà payé 450 €"), {}, "porte un montant"),
    (_decision("classer", CLE_REUNION, 1.5, ligne=LIGNE_ABC), {}, "hors de [0, 1]"),
    (_decision("classer", CLE_REUNION, ligne=LIGNE_ABC), {"version_format": 2}, "version de format 2 inconnue"),
    (_decision("classer", "inconnu@2026-12-01T09:00+0100", ligne=LIGNE_ABC), {}, "absente de la préparation"),
])
def test_t_fdl_02_refus_rien_n_est_ecrit(tmp_path, capsys, decision, racine, attendu):
    """T-FDL-02 — Une ligne absente du MASTER, une clé de montant ou de taux (même dans la source), un
    « € », une confiance hors [0, 1], une version inconnue ou une cible absente : refus, code 1, rien
    au journal. Garde cassée une fois : sans le contrôle de `_valeurs` (ligne absente), la décision
    passait et s'écrivait (constaté rouge, puis rétabli)."""
    p = installer(tmp_path)
    _lancer(p)
    fichier = _fichier(tmp_path, [decision, _decision("exclure", CLE_JURY, raison="ok")])
    if racine:
        contenu = json.loads((tmp_path / "decisions.json").read_text(encoding="utf-8")) | racine
        (tmp_path / "decisions.json").write_text(json.dumps(contenu), encoding="utf-8")

    code, rapport = _appliquer(capsys, p, fichier)

    assert code == 1
    assert attendu in json.dumps(rapport, ensure_ascii=False)
    assert decisions_ecrites(p) == []


def test_t_fdl_03_confiance_sous_le_seuil_jamais_appliquee(tmp_path, capsys):
    """T-FDL-03 — Une décision valide à 0,89 n'est pas appliquée, même avec `--oui` : code 4, rien au journal."""
    p = installer(tmp_path)
    _lancer(p)
    fichier = _fichier(tmp_path, [_decision("classer", CLE_REUNION, 0.89, ligne=LIGNE_ABC)])

    code, rapport = _appliquer(capsys, p, fichier)

    assert code == 4
    assert [d["cible"] for d in rapport["a_demander"]] == [CLE_REUNION]
    assert rapport["appliquees"] == [] and decisions_ecrites(p) == []


def test_t_fdl_03b_bon_de_commande_suit_le_seuil(tmp_path, capsys):
    """T-FDL-03b — Un bon de commande suit le seuil (décision d'Adrian du 10/12/2026, 20 h 18) : à 0,99
    il est appliqué seul, à 0,80 il est « à demander » (code 4) et rien n'est écrit."""
    p = installer(tmp_path)
    _lancer(p)
    bas = _fichier(tmp_path, [_decision("bon_commande", "ABC-2026-12", 0.80, bon_commande="BC-FICTIF-1")])
    code, rapport = _appliquer(capsys, p, bas)
    assert code == 4
    assert [d["cible"] for d in rapport["a_demander"]] == ["ABC-2026-12"]
    assert rapport["appliquees"] == [] and decisions_ecrites(p) == []

    haut = _fichier(tmp_path, [_decision("bon_commande", "ABC-2026-12", 0.99, bon_commande="BC-FICTIF-1")])
    code, rapport = _appliquer(capsys, p, haut)
    assert code == 0
    assert len(rapport["appliquees"]) == 1 and rapport["a_demander"] == []
    assert len(decisions_ecrites(p)) == 1


def test_t_fdl_04_preparation_relancee_depuis_les_questions(tmp_path, capsys):
    """T-FDL-04 — Des décisions faites sur une préparation plus ancienne que la courante sont refusées."""
    p = installer(tmp_path)
    _lancer(p)
    fichier = _fichier(tmp_path, [_decision("classer", CLE_REUNION, ligne=LIGNE_ABC)],
                       preparation=datetime(2026, 12, 1, 9, 0).isoformat())
    code, rapport = _appliquer(capsys, p, fichier)
    assert code == 1 and "relancez" in rapport["erreur"] and decisions_ecrites(p) == []


# ──────────────────────────────────────────────────────────────────────
# Rejeu d'un mois
# ──────────────────────────────────────────────────────────────────────


def test_t_fdl_05_journal_rejoue_le_mois_sur_une_copie(tmp_path, capsys):
    """T-FDL-05 — `decisions journal` exporte les décisions actives (LLM et saisie d'Adrian) au format du
    fichier de décisions ; appliqué à une copie préparée sur les mêmes données, il redonne les mêmes
    brouillons (mêmes empreintes)."""
    from facturation import decisions as D
    from tests.aide_preparation import POSTE_TEST, valeurs_classer

    a = installer(tmp_path / "a")
    _lancer(a)
    fichier = _fichier(tmp_path, [_decision("classer", CLE_REUNION, ligne=LIGNE_ABC)])
    assert _appliquer(capsys, a, fichier)[0] == 0
    prep = _lancer(a)
    manuelle = D.nouvelle_decision("classer", CLE_JURY, valeurs_classer(), mois=MOIS, maintenant=MAINTENANT,
                                   poste=POSTE_TEST)   # saisie par Adrian : sans provenance
    D.enregistrer_decision(a, manuelle, preparation=prep)
    attendu = {b.identifiant: b.empreinte for b in _lancer(a).brouillons}

    code, export = _json(capsys, "decisions", "journal", "--mois", MOIS, "--profil", str(a.chemin))
    assert code == 0 and export["version_format"] == 1
    assert [(d["cible"], d["modele"]) for d in export["decisions"]] == [(CLE_REUNION, MODELE), (CLE_JURY, "humain")]
    (tmp_path / "rejeu.json").write_text(json.dumps(export, ensure_ascii=False), encoding="utf-8")

    b = installer(tmp_path / "b")
    _lancer(b)
    assert _appliquer(capsys, b, str(tmp_path / "rejeu.json"))[0] == 0
    assert {x.identifiant: x.empreinte for x in _lancer(b).brouillons} == attendu


# ──────────────────────────────────────────────────────────────────────
# Brouillon validé, sorties JSON des lectures
# ──────────────────────────────────────────────────────────────────────


def test_t_fdl_06_brouillon_valide_reste_valide(tmp_path, capsys):
    """T-FDL-06 — Une décision appliquée depuis un fichier sur une autre école laisse le brouillon ECO
    validé tel quel (empreinte inchangée, état « validée »)."""
    p = installer(tmp_path)
    eco = brouillon(_lancer(p), "ECO-2026-12")
    ecrire_validation(p, eco.identifiant, eco.empreinte)
    fichier = _fichier(tmp_path, [_decision("classer", CLE_REUNION, ligne=LIGNE_ABC)])
    assert _appliquer(capsys, p, fichier)[0] == 0

    apres = _lancer(p)
    assert brouillon(apres, "ECO-2026-12").empreinte == eco.empreinte
    assert prp().etats_de_validation(p, apres)["ECO-2026-12"] == "validée"


def test_t_fdl_07_sorties_json_des_lectures(tmp_path, capsys):
    """T-FDL-07 — `preparer`, `apercu`, `signalements` et `registre` rendent un JSON versionné, avec le
    même code que l'affichage texte ; `preparer --json` écrit les mêmes sorties que sans `--json`."""
    p = installer(tmp_path, factures=[])
    agenda = tmp_path / "agenda.ics"
    agenda.write_bytes(ics(AGENDA))
    profil = ("--profil", str(p.chemin))

    code, prep = _json(capsys, "preparer", "--mois", MOIS, "--fichier", str(agenda), "--json", *profil)
    assert (code, prep["version_format"], prep["code"]) == (3, 1, 3)
    assert {b["identifiant"] for b in prep["brouillons"]} >= {"ABC-2026-12", "ECO-2026-12"}
    assert {a["cle_seance"] for a in prep["a_classer"]} == {CLE_REUNION, CLE_JURY}
    assert prp().lire_preparation(p, MOIS) is not None   # mêmes écritures que sans --json

    code, apercu = _json(capsys, "apercu", "--mois", MOIS, "--json", *profil)
    assert code == 0 and apercu["brouillons"] == prep["brouillons"]
    code, signalements = _json(capsys, "signalements", "--json", *profil)
    assert (code, signalements["ouverts"], signalements["signalements"]) == (0, 0, [])
    code, registre = _json(capsys, "registre", "--json", *profil)
    assert (code, registre["vue"], registre["factures"]) == (0, "tableau", [])
