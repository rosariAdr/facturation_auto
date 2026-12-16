"""Tests de F-80 : `facturation interface` (JSON, page HTML, retour des clics), données fictives.

Jeu standard (`tests.aide_preparation`) : écoles `ABC`, `ECO`, agenda injecté, deux créneaux à
classer (« Réunion pédagogique » du 11/12, « Jury de soutenance » du 18/12).
Critère : la commande ne modifie ni le MASTER ni le journal ; chaque blocage porte une cause et ce
qui le lève ; la page embarque ses données sans balise possible ; un clic devient une décision ou
une validation à l'empreinte vue, jamais un montant.
"""

from __future__ import annotations

import json
import re
import urllib.request

import pytest

from facturation import chemins
from facturation import pcf_format as fmt
from tests.aide_preparation import (
    CLE_TARIF_ABC,
    MAINTENANT,
    MOIS,
    SEANCE_JURY,
    SEANCES_STANDARD,
    SeanceFictive,
    cle,
    ics,
    installer,
    prp,
    regle,
    regles_standard,
    standard,
)

pytestmark = pytest.mark.integration

AGENDA = (*SEANCES_STANDARD, SEANCE_JURY)
CLE_REUNION = cle(standard("inconnu-1"))
CLE_JURY = cle(SEANCE_JURY)
LIGNE_ABC = f"tarif:{CLE_TARIF_ABC}"


@pytest.fixture(autouse=True)
def _isolement(monkeypatch):
    def refuser(*args, **kwargs):
        raise AssertionError("accès réseau interdit dans les tests : l'agenda est injecté (contenu_ics)")

    monkeypatch.setattr(urllib.request, "urlopen", refuser)
    ancienne = fmt._DATA_ROOT
    yield
    fmt._DATA_ROOT = ancienne
    fmt._MASTER_DATA_CACHE.clear()


def _cli(capsys, *arguments: str) -> tuple[int, str]:
    from facturation import cli

    try:
        code = cli.main(list(arguments))
    except SystemExit as exc:
        code = exc.code if isinstance(exc.code, int) else 1
    return code, capsys.readouterr().out


def _preparer(p, agenda=AGENDA):
    return prp().lancer_preparation(p, MOIS, contenu_ics=ics(agenda), maintenant=MAINTENANT)


def _json(capsys, p, *options: str) -> tuple[int, dict]:
    code, sortie = _cli(capsys, "interface", "--mois", MOIS, *options, "--profil", str(p.chemin))
    return code, json.loads(sortie)


def test_t_int_01_json_lecture_seule_et_blocages_traduits(tmp_path, capsys):
    """T-INT-01 — un seul objet : bandeau, factures (empreinte, blocages traduits), créneaux et leurs
    candidats ; le MASTER et le journal restent identiques."""
    p = installer(tmp_path, regles=[regle("ABC", **{"Délai de paiement": "45 jours fin de mois",
                                                     "Bon de commande requis": "oui"}), *regles_standard()[1:]])
    preparation = _preparer(p)
    journal_mois = chemins.journal_mois(p, MOIS)
    avant = (p.master.read_bytes(), journal_mois.read_bytes() if journal_mois.exists() else b"")

    code, doc = _json(capsys, p, "--json")

    assert code == 0 and (doc["version_format"], doc["commande"], doc["mois"]) == (1, "interface", MOIS)
    assert doc["preparation"] == preparation.prepare_le.isoformat()
    assert doc["bandeau"] == {"pretes": 1, "bloquees": 1, "creneaux": 2, "questions": 0}
    factures = {f["identifiant"]: f for f in doc["factures"]}
    abc = factures["ABC-2026-12"]
    assert abc["validable"] is False
    assert [b["type"] for b in abc["blocages"]] == ["bon_commande_absent"]
    assert abc["blocages"][0]["pour_lever"] and abc["blocages"][0]["texte"].startswith("École ABC")
    eco = factures["ECO-2026-12"]
    assert eco["validable"] is True and eco["empreinte"] == prp().lire_preparation(p, MOIS).brouillons[1].empreinte
    creneaux = {c["cle_seance"]: c for c in doc["creneaux"]}
    assert set(creneaux) == {CLE_REUNION, CLE_JURY}
    assert LIGNE_ABC in [k["cle"] for k in creneaux[CLE_REUNION]["candidats"]]
    assert avant == (p.master.read_bytes(), journal_mois.read_bytes() if journal_mois.exists() else b"")


def test_t_int_02_questions_du_fichier_de_decisions(tmp_path, capsys):
    """T-INT-02 — une décision < 0,90 du fichier devient une question, sans heures ni taux."""
    p = installer(tmp_path)
    preparation = _preparer(p)
    fichier = tmp_path / "decisions.json"
    fichier.write_text(json.dumps({"version_format": 1, "mois": MOIS, "decisions": [
        {"nature": "classer", "cible": CLE_REUNION, "ligne": LIGNE_ABC, "confiance": 0.6,
         "source": "intitulé proche", "modele": "modele-fictif-1"},
        {"nature": "exclure", "cible": CLE_JURY, "raison": "jury non facturé", "confiance": 0.95,
         "source": "convention fictive", "modele": "modele-fictif-1"},
    ]}, ensure_ascii=False), encoding="utf-8")

    code, doc = _json(capsys, p, "--json", "--decisions", str(fichier))

    assert code == 0 and doc["bandeau"]["questions"] == 1
    (q,) = doc["questions"]
    assert (q["nature"], q["cible"], q["proposition"]["ligne"]) == ("classer", CLE_REUNION, LIGNE_ABC)
    assert "valeur" not in q["proposition"] and "mode_heures" not in q["proposition"]
    assert preparation.mois == MOIS


def test_t_int_03_page_html_blocs_et_echappement(tmp_path, capsys):
    """T-INT-03 — la page est écrite sous `_sorties/<mois>/`, porte ses quatre blocs et ses boutons,
    et un intitulé piégé ne peut fermer aucune balise ; Valider suit `validable`."""
    piege = SeanceFictive("piege-1", "2026-12-21", "09:00", "10:00", "</script><img src=x onerror=alert(1)>")
    p = installer(tmp_path, regles=[regle("ABC", **{"Bon de commande requis": "oui"}), *regles_standard()[1:]])
    _preparer(p, (*AGENDA, piege))

    code, sortie = _cli(capsys, "interface", "--mois", MOIS, "--html", "--profil", str(p.chemin))

    chemin = chemins.dossier_mois(p, MOIS) / "interface.html"
    assert code == 0 and str(chemin) in sortie
    page = chemin.read_text(encoding="utf-8")
    for bloc in ('id="bandeau"', 'id="factures"', 'id="creneaux"', 'id="questions"', 'id="fini"', 'id="copier"'):
        assert bloc in page
    donnees = re.search(r'<script type="application/json" id="donnees">(.*?)</script>', page, re.S)[1]
    assert "<" not in donnees and "\\u003c/script>" in donnees
    assert page.count("</script>") == 2
    doc = json.loads(donnees)
    assert {f["identifiant"]: f["validable"] for f in doc["factures"]} == {"ABC-2026-12": False, "ECO-2026-12": True}
    assert "!f.validable" in page and "textContent" in page and "innerHTML" not in page
    assert 'claude.use(\'db\')' in page


def test_t_int_04_clics_vers_decisions_et_validations(tmp_path, capsys):
    """T-INT-04 — créneau et question → fichier de décisions (confiance 1, modèle humain) ; facture →
    validation à l'empreinte vue ; empreinte changée → périmée ; aucun montant dans la sortie."""
    p = installer(tmp_path)
    preparation = _preparer(p)
    eco = next(b for b in preparation.brouillons if b.ecole == "ECO")
    commun = {"mois": MOIS, "entite": "ROSARI", "preparation": preparation.prepare_le.isoformat()}
    clics = [
        {"type": "creneau", "cible": CLE_REUNION, "choix": LIGNE_ABC, "quand": "2026-12-20T17:00:00Z", **commun},
        {"type": "question", "cible": CLE_JURY, "choix": "oui", "nature": "exclure",
         "proposition": {"raison": "jury non facturé"}, "quand": "2026-12-20T17:01:00Z", **commun},
        {"type": "facture", "cible": eco.identifiant, "choix": "valider", "empreinte": eco.empreinte,
         "quand": "2026-12-20T17:02:00Z", **commun},
        {"type": "facture", "cible": "ABC-2026-12", "choix": "valider", "empreinte": "ancienne",
         "quand": "2026-12-20T17:03:00Z", **commun},
        {"type": "fini", "cible": "fini", "choix": "fini", "quand": "2026-12-20T17:04:00Z", **commun},
    ]
    entree, sortie = tmp_path / "clics.json", tmp_path / "decisions.json"
    entree.write_text(json.dumps(clics), encoding="utf-8")

    code, texte = _cli(capsys, "interface", "clics", "--mois", MOIS, "--fichier", str(entree), "--sortie",
                       str(sortie), "--profil", str(p.chemin))

    r = json.loads(texte)
    assert code == 0 and r["fini"] is True
    decisions = json.loads(sortie.read_text(encoding="utf-8"))["decisions"]
    assert [(d["nature"], d["cible"], d["confiance"], d["modele"]) for d in decisions] == [
        ("classer", CLE_REUNION, 1.0, "humain"), ("exclure", CLE_JURY, 1.0, "humain")]
    assert decisions[0]["source"] == "clic de l'utilisateur dans l'interface, 2026-12-20T17:00:00Z"
    assert [v["identifiant"] for v in r["validations"]] == [eco.identifiant]
    assert f"--empreinte {eco.empreinte}" in r["validations"][0]["commande"]
    assert [x["cible"] for x in r["perimes"]] == ["ABC-2026-12"]
    assert not re.search(r'"(montant|taux|total_ht|heures)"', texte)

    code, rapport = _cli(capsys, "decisions", "appliquer", str(sortie), "--dry-run", "--json",
                         "--profil", str(p.chemin))
    assert code == 0 and len(json.loads(rapport)["a_appliquer"]) == 2


def test_t_int_05_clics_d_une_autre_entite_refuses(tmp_path, capsys):
    """T-INT-05 — un clic d'une autre entité refuse tout le fichier (ADR001)."""
    p = installer(tmp_path)
    _preparer(p)
    entree = tmp_path / "clics.json"
    entree.write_text(json.dumps([{"type": "fini", "cible": "fini", "choix": "fini", "mois": MOIS,
                                   "entite": "KAUR"}]), encoding="utf-8")
    code, texte = _cli(capsys, "interface", "clics", "--mois", MOIS, "--fichier", str(entree),
                       "--profil", str(p.chemin))
    assert code == 1 and "ADR001" in json.loads(texte)["erreur"]
