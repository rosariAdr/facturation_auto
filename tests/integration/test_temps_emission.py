"""Temps de traitement de l'émission (F-29) : chargements complets du classeur d'école et durées au journal.

Classeur d'école fictif généré par le test : 16 onglets de 1 000 lignes sur 26 colonnes, cellules mises en
forme mais vides sauf A1 (aucune donnée réelle), comme le classeur de la recette du 01/12/2026. Le PDF suit
le vrai chemin de `pdf.exporter_onglet_pdf` (copie à un onglet comprise) ; seule la conversion par
LibreOffice est remplacée par un PDF fictif.
"""

from __future__ import annotations

import re
import zipfile
from pathlib import Path

import openpyxl
import pytest
from openpyxl.styles import Border, Font, PatternFill, Side

from tests import aide_emission as aide
from tests.aide_emission import ABC, N_ABC, pcf_restaure  # noqa: F401 (fixture)

pytestmark = pytest.mark.integration

ONGLETS, LIGNES, COLONNES = 16, 1000, 26
# Relevé sur origin/dev (e1c3f50) avec ce test : 2 au recontrôle (fidélité), 1 pour la sonde, 2 pour la
# fidélité avant l'écriture, 1 pour l'écriture, 1 pour la relecture, 1 pour la copie du PDF, 1 au contrôle.
CHARGEMENTS_AVANT = 9


def _gros_classeur(chemin: Path) -> None:
    """Écrit le classeur fictif : openpyxl pour la structure et le style, puis les feuilles en XML direct
    (16 000 lignes mises en forme par openpyxl prendraient une quinzaine de secondes)."""
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for i in range(1, ONGLETS + 1):
        ws = wb.create_sheet(f"Historique{i:02d}")
        ws["A1"] = f"Historique fictif {i:02d}"
        ws["A1"].font = Font(name="Arial", size=9)
        ws["A1"].border = Border(bottom=Side(style="thin"))
        ws["A1"].fill = PatternFill("solid", fgColor="FFF2CC")
    chemin.parent.mkdir(parents=True, exist_ok=True)
    brouillon = chemin.with_suffix(".tmp.xlsx")
    wb.save(brouillon)
    lettres = [chr(ord("A") + c) for c in range(COLONNES)]
    with zipfile.ZipFile(brouillon) as source, zipfile.ZipFile(chemin, "w", zipfile.ZIP_DEFLATED) as cible:
        for info in source.infolist():
            contenu = source.read(info.filename)
            if info.filename.startswith("xl/worksheets/sheet"):
                xml = contenu.decode("utf-8")
                style = re.search(r'<c r="A1" s="(\d+)"', xml).group(1)
                lignes = []
                for r in range(1, LIGNES + 1):
                    cellules = "".join(f'<c r="{l}{r}" s="{style}"/>' for l in lettres)
                    lignes.append(f'<row r="{r}">{cellules}</row>')
                a1 = re.search(r'<c r="A1".*?</c>', xml).group(0)
                lignes[0] = lignes[0].replace(f'<c r="A1" s="{style}"/>', a1, 1)
                xml = re.sub(r"<sheetData>.*</sheetData>", "<sheetData>" + "".join(lignes) + "</sheetData>", xml,
                             flags=re.S)
                contenu = xml.encode("utf-8")
            cible.writestr(info, contenu)
    brouillon.unlink()


def _compter_chargements(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Compte les chargements complets (hors lecture seule) d'un classeur qui porte les onglets fictifs,
    où que `load_workbook` soit lié (copies temporaires de la fidélité et du PDF comprises)."""
    reel = openpyxl.load_workbook
    chargements: list[str] = []

    def compteur(*args, **kwargs):
        wb = reel(*args, **kwargs)
        if not kwargs.get("read_only") and "Historique01" in wb.sheetnames:
            chargements.append(str(args[0] if args else kwargs.get("filename")))
        return wb

    aide._charger_modules_du_lot()
    aide.patcher_partout(monkeypatch, openpyxl, "load_workbook", compteur)
    return chargements


def _pdf_sans_libreoffice(monkeypatch: pytest.MonkeyPatch) -> None:
    """Le vrai `exporter_onglet_pdf`, sauf la conversion : un PDF fictif à côté de la copie."""
    from facturation import verification

    module = aide.pdf()

    def convertir(executable, copie, profil, delai_s):
        copie.with_suffix(".pdf").write_bytes(aide.pdf_fictif(copie.stem))

    monkeypatch.setattr(module, "_convertir", convertir)
    aide.patcher_partout(monkeypatch, verification, "trouver_libreoffice", lambda: Path("soffice-fictif"))


def test_emission_divise_par_deux_les_chargements_du_classeur(tmp_path, monkeypatch, pcf_restaure):
    """F-29 — une facture dans un gros classeur d'école : au plus la moitié des chargements complets d'avant,
    brouillon validé toujours valide (empreinte inchangée), durées en millisecondes au journal."""
    p, prep = aide.scenario(tmp_path, valides=(ABC,))
    valide = aide.aide.brouillon(prep, ABC).empreinte
    _gros_classeur(aide.classeur_abc(p))
    _pdf_sans_libreoffice(monkeypatch)
    chargements = _compter_chargements(monkeypatch)

    rapport = aide.emettre(p)

    assert rapport.emises == (N_ABC,), rapport
    assert aide.piece(p, N_ABC)["empreinte"] == valide
    assert len(chargements) <= CHARGEMENTS_AVANT // 2, chargements
    evenements = [e for e in aide.evenements_ecritures(p, "emission") if e["statut"] != "début"]
    durees = {e["etape"]: e.get("duree_ms") for e in evenements}
    assert set(durees) == {"recontrole", *aide.ETAPES}, durees
    assert all(isinstance(d, int) and d >= 0 for d in durees.values()), durees
    sondes = [e.get("sonde_ms") for e in aide.evenements_ecritures(p, "emission") if e["etape"] == "classeur"]
    assert any(isinstance(d, int) and d >= 0 for d in sondes), sondes


def test_fidelite_refaite_si_le_classeur_change_avant_l_ecriture(tmp_path, monkeypatch, pcf_restaure):
    """F-29, garde du critère — le contrôle de fidélité du recontrôle ne vaut pour l'écriture que si le
    classeur n'a pas changé : un graphique ajouté entre les deux (openpyxl le perdrait) refuse l'écriture,
    sans rien modifier."""
    import openpyxl.reader.excel as lecteur

    from facturation import master

    aide.faux_convertisseur(monkeypatch)
    p, _ = aide.scenario(tmp_path, valides=(ABC,))
    classeur = aide.creer_classeur_ecole(p)
    monkeypatch.setattr(lecteur, "find_images", lambda archive, chemin: ([], []))  # graphiques perdus au chargement
    reel, appels = master.verifier_classeur_non_ouvert, []

    def verifier(chemin):
        appels.append(chemin)
        if len(appels) == 2:  # étape `classeur`, après le recontrôle
            aide.ajouter_graphique(classeur)
        return reel(chemin)

    monkeypatch.setattr(master, "verifier_classeur_non_ouvert", verifier)
    rapport = aide.emettre(p)

    assert len(appels) == 2, appels
    assert "graphique" in aide.non_aboutie(rapport, ABC, N_ABC).lower()
    assert aide.ONGLET_ABC not in aide.onglets(classeur) and "Graphique fictif" in aide.onglets(classeur)
