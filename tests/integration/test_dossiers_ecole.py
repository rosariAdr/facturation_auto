"""Dossiers d'école qui ne portent pas le code de l'école (F-28, ADR037 D4).

Constat des recettes sur copie des 30/11 et 01/12/2026 : des dossiers d'école portent le nom de l'école
(avec une ville ou un programme), pas son code ; l'outil cherchait `<ENTITE>/<CODE>/<ENTITE>_<CODE>.xlsx`,
ne trouvait rien, et l'émission créait un second classeur, et son PDF, dans un nouveau dossier au nom du
code. Le dossier d'une école se lit désormais dans la colonne « Dossier » de l'onglet `Écoles` ; aucun
dossier n'est renommé.

Racine fictive qui reproduit les deux cas de la recette :
- ABC : dossier `Ecole_Fictive_A_Lyon/`, classeur nommé d'après le dossier
  (`ROSARI_Ecole_Fictive_A_Lyon.xlsx`), qui porte déjà la facture R_ABC004 ;
- ECO : dossier `Ecole_Fictive_B_Programme/`, classeur nommé d'après le code (`ROSARI_ECO.xlsx`).

Données fictives uniquement ; aucun LibreOffice (convertisseur fictif).
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from openpyxl import Workbook, load_workbook

from facturation import chemins
from facturation.numerotation import prochain_numero
from tests import aide_preparation as aide
from tests.aide_emission import (
    ABC,
    ECO,
    MOIS,
    cite,
    emettre,
    emi,
    faux_convertisseur,
    installer,
    onglets,
    pcf_restaure,  # noqa: F401  (fixture)
    pieces_du_dossier,
    preparer_mois,
    prp,
    texte_de,
    valider_dans_le_journal,
)
from tests.aide_preparation import brouillon

pytestmark = [pytest.mark.integration, pytest.mark.usefixtures("pcf_restaure")]

DOSSIER_ABC = "Ecole_Fictive_A_Lyon"
DOSSIER_ECO = "Ecole_Fictive_B_Programme"


def poser_dossiers(chemin_master: Path, **dossiers: str) -> None:
    """Ajoute la colonne « Dossier » à l'onglet `Écoles` du MASTER fictif, remplie pour les codes donnés."""
    wb = load_workbook(chemin_master)
    ws = wb["Écoles"]
    colonne = ws.max_column + 1
    ws.cell(row=1, column=colonne, value="Dossier")
    for rang in range(2, ws.max_row + 1):
        code = ws.cell(row=rang, column=2).value
        if code in dossiers:
            ws.cell(row=rang, column=colonne, value=dossiers[code])
    wb.save(chemin_master)


def classeur_existant(racine_entite: Path, dossier: str, nom: str, *factures: str) -> Path:
    """Classeur d'école tenu à la main : un onglet « Notes », puis un onglet par facture déjà faite."""
    chemin = racine_entite / dossier / nom
    chemin.parent.mkdir(parents=True, exist_ok=True)
    wb = Workbook()
    wb.active.title = "Notes"
    for onglet in factures:
        wb.create_sheet(onglet)
    wb.save(chemin)
    return chemin


def classeurs_de_l_entite(p) -> list[str]:
    """Classeurs sous `<racine>/<ENTITE>/`, hors sauvegardes, en chemins relatifs POSIX."""
    return sorted(c.relative_to(p.dossier_entite).as_posix() for c in p.dossier_entite.rglob("*.xlsx")
                  if "sauvegardes" not in c.parts)


def _prochain(p, ecole: str) -> str:
    return prochain_numero(emi().numeros_connus(p, ecole), prefixe=p.prefixe_facture, code_ecole=ecole)


def test_f28_classeur_retrouve_pdf_et_apercu_dans_le_meme_dossier(tmp_path, monkeypatch):
    """F-28 — avec la colonne « Dossier » : la numérotation lit les onglets du classeur retrouvé (R_ABC004
    n'est que là : le suivant est R_ABC005) ; l'aperçu annonce ce classeur ; l'émission écrit l'onglet dans
    le classeur existant (nommé d'après le dossier pour ABC, d'après le code pour ECO) et dépose le PDF à
    côté ; aucun dossier au nom du code, aucun second classeur."""
    faux_convertisseur(monkeypatch)
    p = installer(tmp_path)
    poser_dossiers(p.master, ABC=DOSSIER_ABC, ECO=DOSSIER_ECO)
    abc = classeur_existant(p.dossier_entite, DOSSIER_ABC, f"ROSARI_{DOSSIER_ABC}.xlsx", "R_ABC004 Nov 2026")
    eco = classeur_existant(p.dossier_entite, DOSSIER_ECO, "ROSARI_ECO.xlsx")

    assert chemins.classeur_ecole(p, "ABC") == abc and chemins.classeur_ecole(p, "ECO") == eco
    assert chemins.pdf_facture(p, "ABC", "R_ABC005 Déc 2026") == abc.parent / "R_ABC005 Déc 2026.pdf"
    assert _prochain(p, "ABC") == "R_ABC005"

    prep = preparer_mois(p)
    attendu = f"ROSARI/{DOSSIER_ABC}/ROSARI_{DOSSIER_ABC}.xlsx"
    assert brouillon(prep, ABC).spec("R_ABC005")["fichier_sortie"] == attendu
    assert brouillon(prep, ECO).spec("R_ECO001")["fichier_sortie"] == f"ROSARI/{DOSSIER_ECO}/ROSARI_ECO.xlsx"
    apercu = (chemins.dossier_mois(p, MOIS) / prp().DOSSIER_APERCUS / f"{ABC}.txt").read_text(encoding="utf-8")
    assert f"Fichier       : {attendu}" in apercu and "probable : R_ABC005" in apercu, apercu

    valider_dans_le_journal(p, prep, ABC, ECO)
    rapport = emettre(p)

    assert cite(rapport.emises, ABC, "R_ABC005") and cite(rapport.emises, ECO, "R_ECO001"), rapport
    assert onglets(abc) == ["Notes", "R_ABC004 Nov 2026", "R_ABC005 Déc 2026"]
    assert onglets(eco) == ["Notes", "R_ECO001 Déc 2026"]
    assert (abc.parent / "R_ABC005 Déc 2026.pdf").is_file() and (eco.parent / "R_ECO001 Déc 2026.pdf").is_file()
    # Aucun second classeur, aucun dossier au nom du code (garde cassée une fois : AGENTS.md §5).
    assert not (p.dossier_entite / "ABC").exists() and not (p.dossier_entite / "ECO").exists()
    assert classeurs_de_l_entite(p) == sorted(
        ["ROSARI_MASTER.xlsx", f"{DOSSIER_ABC}/ROSARI_{DOSSIER_ABC}.xlsx", f"{DOSSIER_ECO}/ROSARI_ECO.xlsx"])


def test_f28_refus_de_creer_un_second_classeur(tmp_path, monkeypatch):
    """F-28 — sans colonne « Dossier », alors qu'un classeur de l'entité porte déjà des factures de ABC :
    l'aperçu le signale, l'émission de ABC est bloquée avant tout numéro (motif qui nomme le classeur,
    l'onglet trouvé, la colonne « Dossier » et l'onglet mal rangé), aucun classeur n'est créé ; ECO, sans
    autre classeur, est émise (ADR031)."""
    faux_convertisseur(monkeypatch)
    p = installer(tmp_path)
    abc = classeur_existant(p.dossier_entite, DOSSIER_ABC, f"ROSARI_{DOSSIER_ABC}.xlsx", "R_ABC004 Nov 2026")
    avant = abc.read_bytes()

    with pytest.raises(ValueError, match="Dossier"):
        emi().numeros_connus(p, "ABC")
    prep = preparer_mois(p)
    assert any("Dossier" in a for a in brouillon(prep, ABC).avertissements), brouillon(prep, ABC).avertissements
    valider_dans_le_journal(p, prep, ABC, ECO)
    rapport = emettre(p)

    motif = texte_de(rapport.bloquees, ABC)
    assert "Dossier" in motif and f"{DOSSIER_ABC}/{abc.name}" in motif, rapport.bloquees
    assert "« R_ABC004 Nov 2026 »" in motif and "mal rangé" in motif, rapport.bloquees
    assert cite(rapport.emises, ECO, "R_ECO001"), rapport
    assert pieces_du_dossier(p) == ["R_ECO001.json"], "aucun numéro consommé par ABC"
    # Aucun second classeur (garde cassée une fois : AGENTS.md §5).
    assert not (p.dossier_entite / "ABC").exists()
    assert classeurs_de_l_entite(p) == sorted(
        ["ROSARI_MASTER.xlsx", f"{DOSSIER_ABC}/ROSARI_{DOSSIER_ABC}.xlsx", "ECO/ROSARI_ECO.xlsx"])
    assert abc.read_bytes() == avant


def test_f28_reprise_refuse_aussi_de_creer_le_classeur(tmp_path, monkeypatch):
    """F-28 — un N° déjà réservé (émission interrompue avant le classeur), puis un classeur de l'entité qui
    porte des factures de ABC apparaît ailleurs : à la reprise, l'étape « classeur » refuse de créer
    `ABC/ROSARI_ABC.xlsx` ; le N° réservé reste à cette facture."""

    class Arret(BaseException):
        pass

    faux_convertisseur(monkeypatch)
    p = installer(tmp_path)
    prep = preparer_mois(p)
    valider_dans_le_journal(p, prep, ABC)

    def arreter(self, c, n):
        raise Arret("arrêt simulé avant le classeur")

    with monkeypatch.context() as m:
        m.setattr(emi()._Emission, "_classeur", arreter)
        with pytest.raises(Arret):
            emettre(p)
    assert pieces_du_dossier(p) == ["R_ABC001.json"]
    classeur_existant(p.dossier_entite, DOSSIER_ABC, f"ROSARI_{DOSSIER_ABC}.xlsx", "R_ABC004 Nov 2026")

    rapport = emettre(p)

    motif = texte_de(rapport.bloquees, ABC, "R_ABC001")
    assert "Dossier" in motif and f"ROSARI_{DOSSIER_ABC}.xlsx" in motif, rapport.bloquees
    assert "« R_ABC004 Nov 2026 »" in motif, rapport.bloquees
    assert not chemins.classeur_ecole(p, "ABC").exists()
    assert pieces_du_dossier(p) == ["R_ABC001.json"]


def test_f28_colonne_vide_schema_du_code(tmp_path):
    """F-28 — colonne « Dossier » présente mais vide pour une école : schéma `<ENTITE>/<CODE>/` ; l'école
    dont la colonne est remplie suit son dossier."""
    p = installer(tmp_path)
    poser_dossiers(p.master, ECO=DOSSIER_ECO)
    assert chemins.classeur_ecole(p, "ABC") == p.dossier_entite / "ABC" / "ROSARI_ABC.xlsx"
    assert chemins.pdf_facture(p, "ABC", "R_ABC001 Déc 2026") == p.dossier_entite / "ABC" / "R_ABC001 Déc 2026.pdf"
    assert chemins.classeur_ecole(p, "ECO") == p.dossier_entite / DOSSIER_ECO / "ROSARI_ECO.xlsx"


@pytest.mark.parametrize("dossier", ["Lyon/ABC", "..", "C:ABC"], ids=["sous-dossier", "parent", "lecteur"])
def test_f28_dossier_invalide_refuse_pour_cette_ecole_seulement(tmp_path, dossier):
    """F-28 — un « Dossier » qui sortirait du dossier de l'entité est refusé, message qui nomme l'école ;
    les autres écoles ne sont pas retenues."""
    p = installer(tmp_path)
    poser_dossiers(p.master, ABC=dossier, ECO=DOSSIER_ECO)
    with pytest.raises(ValueError, match="ABC"):
        chemins.classeur_ecole(p, "ABC")
    assert chemins.classeur_ecole(p, "ECO") == p.dossier_entite / DOSSIER_ECO / "ROSARI_ECO.xlsx"


def test_f28_deux_dossiers_pour_une_ecole_refuses(tmp_path):
    """F-28 — deux lignes de `Écoles` donnent deux dossiers différents au même code : refusé, jamais deviné."""
    p = installer(tmp_path, ecoles=[*aide.ecoles_standard(), {"École": "ÉCOLE FICTIVE A BIS", "Code facturation": "ABC"}])
    wb = load_workbook(p.master)
    ws = wb["Écoles"]
    ws.cell(row=1, column=ws.max_column + 1, value="Dossier")
    colonne = ws.max_column
    for rang, dossier in ((2, DOSSIER_ABC), (ws.max_row, "Autre_Dossier")):
        ws.cell(row=rang, column=colonne, value=dossier)
    wb.save(p.master)
    with pytest.raises(ValueError, match=re.escape(DOSSIER_ABC)):
        chemins.classeur_ecole(p, "ABC")


def test_f28_entites_jamais_melangees(tmp_path):
    """F-28 — le dossier se lit dans le MASTER de l'entité du profil ; un classeur de ROSARI qui porte des
    factures de ABC ne bloque pas KAUR, et la colonne « Dossier » de ROSARI ne s'applique pas à KAUR."""
    rosari = installer(tmp_path, "ROSARI")
    kaur = installer(tmp_path, "KAUR")
    poser_dossiers(rosari.master, ABC=DOSSIER_ABC)
    classeur_existant(rosari.dossier_entite, DOSSIER_ABC, "ROSARI_ABC.xlsx", "R_ABC004 Nov 2026")

    assert chemins.classeur_ecole(kaur, "ABC") == kaur.dossier_entite / "ABC" / "KAUR_ABC.xlsx"
    assert _prochain(kaur, "ABC") == "K_ABC001"
    assert _prochain(rosari, "ABC") == "R_ABC005"
