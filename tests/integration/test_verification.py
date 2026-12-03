"""Diagnostic avant lancement : `profil verifier` (F-26b, constats des recettes du 30/11 et du 01/12/2026).

Données fictives créées à la volée (`tests.aide_preparation`) : racine, MASTER et profil dans `tmp_path`.
Le Planificateur de tâches n'est jamais interrogé (`etat_tache` remplacé) : sous Windows comme sous Ubuntu, le
test ne lance aucun processus.

Critère de F-26b (`references/ROADMAP.md`) : `profil verifier` signale, sans rien écrire, une racine placée
dans un dépôt git ; un fichier de verrou Excel à côté du MASTER ou d'un classeur d'école, avec sa date ; des
onglets `Règles_facturation` ou `Correspondances` vides ; une école à cycle du lot sans date limite d'envoi ;
et il ne signale plus « sans coordonnées » une école hors facturation ou remise à plus tard.
"""

from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path

import pytest
from openpyxl import Workbook

from facturation import chemins, verification
from facturation import pcf_format as fmt
from tests import aide_preparation as aide

pytestmark = pytest.mark.integration

# Date fictive posée sur les fichiers de verrou : le message doit la redonner.
DATE_VERROU = datetime(2026, 11, 30, 9, 15)
DATE_VERROU_LUE = "30/11/2026 à 09:15"


@pytest.fixture(autouse=True)
def _sans_planificateur_ni_cache(monkeypatch):
    """`etat_tache` rend une tâche présente (aucun `schtasks`) ; racine et cache de `pcf_format` rétablis."""
    from facturation import planification

    monkeypatch.setattr(planification, "etat_tache", lambda profil, **_: {
        "tâche": "tâche fictive", "présente": "oui", "heure": "16:00", "interpréteur trouvé": "oui"})
    monkeypatch.delenv("PCF_DATA_ROOT", raising=False)
    ancienne = fmt._DATA_ROOT
    yield
    fmt._DATA_ROOT = ancienne
    fmt._MASTER_DATA_CACHE.clear()


def _constats(p, niveau: str | None = None) -> list[str]:
    return [f"{c.sujet} — {c.message}" for c in verification.verifier(p) if niveau is None or c.niveau == niveau]


def _dater(fichier: Path) -> Path:
    horodatage = DATE_VERROU.timestamp()
    os.utime(fichier, (horodatage, horodatage))
    return fichier


def _classeur_ecole(p, code: str = "ABC") -> Path:
    classeur = chemins.classeur_ecole(p, code)
    classeur.parent.mkdir(parents=True, exist_ok=True)
    Workbook().save(classeur)
    return classeur


# ──────────────────────────────────────────────────────────────────────
# Racine dans un dépôt git (D5 : Adrian retire le `.git`, l'outil le signale)
# ──────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("forme", ["dossier", "fichier"], ids=["clone", "copie-de-travail"])
def test_racine_dans_un_depot_git_signalee(tmp_path, forme):
    """Une racine placée dans un dépôt git (`.git` dossier d'un clone ou fichier d'une copie de travail) est
    une ERREUR de `profil verifier`, comme pour les commandes qui la refusent ensuite ; sans `.git`, rien."""
    p = aide.installer(tmp_path / "depot")
    assert not any("dépôt git" in c for c in _constats(p)), "garde : rien à signaler sans .git"

    git = tmp_path / "depot" / ".git"
    git.mkdir() if forme == "dossier" else git.write_text("gitdir: ailleurs\n", encoding="utf-8")

    erreurs = [c for c in _constats(p, verification.ERREUR) if "dépôt git" in c]
    assert len(erreurs) == 1, _constats(p)
    assert str(tmp_path / "depot") in erreurs[0], erreurs


# ──────────────────────────────────────────────────────────────────────
# Fichiers de verrou d'Excel et de LibreOffice, avec leur date
# ──────────────────────────────────────────────────────────────────────


def test_verrou_d_un_classeur_d_ecole_signale_avec_sa_date(tmp_path):
    """`~$<classeur>.xlsx` à côté d'un classeur d'école : ATTENTION qui nomme le classeur et le fichier, avec
    sa date ; sans lui, rien (garde cassée une fois)."""
    p = aide.installer(tmp_path)
    classeur = _classeur_ecole(p)
    assert not any(classeur.name in c for c in _constats(p)), "garde : rien à signaler sans verrou"

    verrou = classeur.parent / f"~${classeur.name}"
    verrou.write_bytes(b"")
    _dater(verrou)

    attentions = [c for c in _constats(p, verification.ATTENTION) if classeur.name in c]
    assert len(attentions) == 1, _constats(p)
    assert verrou.name in attentions[0] and DATE_VERROU_LUE in attentions[0], attentions


def test_verrou_libreoffice_d_un_classeur_d_ecole_signale(tmp_path):
    """Le fichier `.~lock.<classeur>#` de LibreOffice est signalé comme celui d'Excel."""
    p = aide.installer(tmp_path)
    classeur = _classeur_ecole(p, "ECO")
    verrou = classeur.parent / f".~lock.{classeur.name}#"
    verrou.write_bytes(b"")
    _dater(verrou)

    attentions = [c for c in _constats(p, verification.ATTENTION) if classeur.name in c]
    assert len(attentions) == 1 and "LibreOffice" in attentions[0] and DATE_VERROU_LUE in attentions[0], attentions


def test_verrou_du_master_signale_avec_son_nom_et_sa_date(tmp_path):
    """Le verrou du MASTER était signalé sans son nom ni sa date : le message les donne désormais."""
    p = aide.installer(tmp_path)
    _dater(aide.ouvrir_master(p))

    attentions = [c for c in _constats(p, verification.ATTENTION) if c.startswith("MASTER") and "ouvert" in c]
    assert len(attentions) == 1, _constats(p)
    assert f"~${p.master.name}" in attentions[0] and DATE_VERROU_LUE in attentions[0], attentions


# ──────────────────────────────────────────────────────────────────────
# Onglets Règles_facturation et Correspondances vides
# ──────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(("surcharge", "onglet"), [
    ({"regles": []}, "Règles_facturation"),
    ({"correspondances": []}, "Correspondances"),
    ({"regles": None}, "Règles_facturation"),
], ids=["regles-vides", "correspondances-vides", "regles-absentes"])
def test_onglet_de_regles_vide_signale(tmp_path, surcharge, onglet):
    """Un onglet `Règles_facturation` ou `Correspondances` vide (ou absent) : ATTENTION qui le nomme et dit
    qu'aucune facture ne sera préparée ; avec le jeu standard, rien (garde cassée une fois)."""
    standard = aide.installer(tmp_path / "standard")
    assert not any(onglet in c and "vide" in c for c in _constats(standard)), _constats(standard)

    p = aide.installer(tmp_path / "vide", **surcharge)
    attentions = [c for c in _constats(p, verification.ATTENTION) if onglet in c and "vide" in c]
    assert len(attentions) == 1, _constats(p)


def test_correspondances_vides_ne_promettent_pas_zero_facture(tmp_path):
    """Revue croisée — sans `Correspondances`, une séance classée à la main (décision « classer » du journal)
    donne encore son brouillon : le constat dit qu'il faudra tout classer, pas qu'aucune facture ne sortira.
    Sans `Règles_facturation`, aucune école n'est au lot 1 : là, « aucune facture » reste juste."""
    sans_corr = aide.installer(tmp_path / "corr", correspondances=[])
    [constat] = [c for c in _constats(sans_corr, verification.ATTENTION) if "Correspondances" in c]
    assert "aucune facture" not in constat and "facturation classer" in constat, constat

    sans_regles = aide.installer(tmp_path / "regles", regles=[])
    [constat] = [c for c in _constats(sans_regles, verification.ATTENTION) if "Règles_facturation" in c]
    assert "ne préparera aucune facture" in constat, constat


# ──────────────────────────────────────────────────────────────────────
# École à cycle du lot sans date limite d'envoi
# ──────────────────────────────────────────────────────────────────────


def _regles_cycle(**colonnes) -> list[dict]:
    return [aide.regle("ABC", **{"Rythme": "cycle", "Début de cycle": 15, **colonnes}), aide.regle("ECO")]


def test_ecole_a_cycle_sans_date_limite_signalee(tmp_path):
    """ABC, école à cycle du lot sans `Date limite d'envoi` : ATTENTION qui nomme l'école et la colonne (elle
    perdait en silence sa préparation anticipée) ; avec une date limite lisible, rien."""
    p = aide.installer(tmp_path / "sans", regles=_regles_cycle())
    attentions = [c for c in _constats(p, verification.ATTENTION) if "Date limite d'envoi" in c]
    assert len(attentions) == 1 and "ABC" in attentions[0] and "ECO" not in attentions[0], _constats(p)

    datee = aide.installer(tmp_path / "datee", regles=_regles_cycle(**{"Date limite d'envoi": "18"}))
    assert not any("Date limite d'envoi" in c for c in _constats(datee)), _constats(datee)


def test_ecole_a_cycle_dont_seule_une_autre_ligne_porte_une_date_limite_signalee(tmp_path):
    """Revue croisée — ABC a deux contrats : C1 à cycle du lot sans date limite, C2 mensuel avec « 18 ». La
    tâche ne lit la date que sur une ligne à cycle du lot : ABC n'est pas préparée en avance, et le constat
    doit le dire."""
    regles = [
        aide.regle("ABC", **{"Rythme": "cycle", "Début de cycle": 15, "N° de contrat": "C1"}),
        aide.regle("ABC", **{"N° de contrat": "C2", "Date limite d'envoi": "18"}),
        aide.regle("ECO"),
    ]
    p = aide.installer(tmp_path, regles=regles)
    attentions = [c for c in _constats(p, verification.ATTENTION) if "Date limite d'envoi" in c]
    assert len(attentions) == 1 and "ABC" in attentions[0], _constats(p)


def test_ecole_a_cycle_hors_lot_sans_date_limite_non_signalee(tmp_path):
    """Une école à cycle remise à plus tard n'est pas préparée : son absence de date limite ne dit rien."""
    regles = [aide.regle("ABC", "Plus tard", **{"Rythme": "cycle", "Début de cycle": 15}), aide.regle("ECO")]
    p = aide.installer(tmp_path, regles=regles)
    assert not any("Date limite d'envoi" in c for c in _constats(p)), _constats(p)


# ──────────────────────────────────────────────────────────────────────
# « Sans coordonnées » : plus de fausse alerte pour une école hors facturation ou remise à plus tard
# ──────────────────────────────────────────────────────────────────────


def _sans_coordonnees(p) -> list[str]:
    return [c for c in _constats(p, verification.ATTENTION) if "sans coordonnées" in c]


@pytest.mark.parametrize("statut", ["Hors facturation", "Plus tard"])
def test_ecole_hors_lot_plus_dite_sans_coordonnees(tmp_path, statut):
    """Le destinataire VIDE (aucune coordonnée) d'une école `Hors facturation` ou `Plus tard` n'est plus
    signalé « sans coordonnées » ; sans règle, ou au lot 1, il l'est toujours (garde)."""
    sans_regle = aide.installer(tmp_path / "sans_regle")
    assert any("VIDE" in c for c in _sans_coordonnees(sans_regle)), _constats(sans_regle)
    au_lot = aide.installer(tmp_path / "au_lot", regles=[*aide.regles_standard(), aide.regle("VIDE")])
    assert any("VIDE" in c for c in _sans_coordonnees(au_lot)), _constats(au_lot)

    p = aide.installer(tmp_path / "hors_lot", regles=[*aide.regles_standard(), aide.regle("VIDE", statut)])
    assert not any("VIDE" in c for c in _sans_coordonnees(p)), _constats(p)

    # Revue croisée : une ligne hors lot illisible (rythme inconnu) est écartée par `regles_par_ecole`, mais
    # son statut se lit : l'école reste hors facturation (MASTER_SCHEMA).
    ecartee = aide.regle("VIDE", statut, **{"Rythme": "trimestriel"})
    p = aide.installer(tmp_path / "ecartee", regles=[*aide.regles_standard(), ecartee])
    assert not any("VIDE" in c for c in _sans_coordonnees(p)), _constats(p)


def test_ecole_au_lot_par_un_contrat_et_plus_tard_par_un_autre_reste_sans_coordonnees(tmp_path):
    """Revue croisée — VIDE a deux contrats, C1 au lot 1 et C2 `Plus tard` : C1 sera facturé, donc VIDE reste
    « sans coordonnées » (une ligne hors lot ne suffit pas à sortir l'école du lot)."""
    regles = [*aide.regles_standard(), aide.regle("VIDE", **{"N° de contrat": "C1"}),
              aide.regle("VIDE", "Plus tard", **{"N° de contrat": "C2"})]
    p = aide.installer(tmp_path, regles=regles)
    assert any("VIDE" in c for c in _sans_coordonnees(p)), _constats(p)


def _incomplets(p) -> list[str]:
    return [c for c in _constats(p, verification.ATTENTION) if "destinataires incomplets" in c]


def test_ecole_hors_lot_au_destinataire_partiel_plus_dite_incomplete(tmp_path):
    """Revue croisée — ECO, remise à plus tard, a un nom de destinataire mais aucune adresse : elle n'est pas
    facturée, elle n'est donc pas dite « destinataire incomplet » ; au lot 1, elle l'est toujours (garde)."""
    for dossier, statut, attendu in (("au_lot", "Lot 1", True), ("plus_tard", "Plus tard", False)):
        p = aide.installer(tmp_path / dossier, regles=[aide.regle("ABC"), aide.regle("ECO", statut)])
        for colonne in ("Adresse L1", "Adresse L2"):
            aide.changer_coordonnee(p.master, "Destinataire", "ECO", colonne, None)
        assert any("ECO" in c for c in _incomplets(p)) is attendu, (statut, _constats(p))


# ──────────────────────────────────────────────────────────────────────
# Rien n'est écrit
# ──────────────────────────────────────────────────────────────────────


def test_profil_verifier_n_ecrit_rien(tmp_path):
    """Avec tous les constats ci-dessus réunis, `profil verifier` ne crée, ne modifie ni ne supprime aucun
    fichier de la racine."""
    p = aide.installer(tmp_path / "depot", regles=[*_regles_cycle(), aide.regle("VIDE", "Plus tard")],
                       correspondances=[])
    (tmp_path / "depot" / ".git").mkdir()
    classeur = _classeur_ecole(p)
    _dater(aide.ouvrir_master(p))
    verrou = classeur.parent / f"~${classeur.name}"
    verrou.write_bytes(b"")
    _dater(verrou)
    avant = aide.arborescence(p.racine)
    dates = {f: f.stat().st_mtime for f in p.racine.rglob("*") if f.is_file()}

    verification.verifier(p)

    assert aide.arborescence(p.racine) == avant
    assert {f: f.stat().st_mtime for f in p.racine.rglob("*") if f.is_file()} == dates
