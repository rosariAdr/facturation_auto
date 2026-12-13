"""Données et outils fictifs partagés par les tests de la validation et de l'émission (F-17 ;
banques T-VAL, T-EMI, T-PDF).

Aucune donnée réelle : le jeu de F-16a (`tests.aide_preparation`), réduit aux écoles `ABC` et `ECO`
du lot. Aucun accès réseau : l'agenda est un contenu .ics fictif injecté (`contenu_ics`), ou rendu
par un téléchargement remplacé (`agenda_fictif`). Aucun LibreOffice : le PDF est produit par un
convertisseur fictif (`faux_convertisseur`), sauf dans les tests marqués « sauté sans LibreOffice ».

Jeu d'émission (mois 2026-12, préparé le 20/12/2026 à 16 h, émis le 31/12/2026 à 18 h) :

| Brouillon | Séances | Total | N° attendu |
|---|---|---|---|
| ABC-2026-12 | 03/12, 10/12, 22/12, 9 h–12 h, 12,34 €/h | 111,06 € | R_ABC001 |
| ECO-2026-12 | 08/12, 28/12, 14 h–17 h, « 45 €/h » | 270,00 € | R_ECO001 |

Ce module n'importe ni `facturation.validation`, ni `facturation.emission`, ni `facturation.pdf` :
leur absence fait échouer les tests qui s'en servent, sans bloquer la collecte des autres.
"""

from __future__ import annotations

import hashlib
import importlib
import json
import shutil
import struct
import sys
import zipfile
import zlib
from collections.abc import Iterable, Mapping, Sequence
from datetime import date, datetime
from pathlib import Path
from typing import Any

import pytest
from openpyxl import Workbook, load_workbook

from facturation import chemins, config, journal
from facturation import pcf_format as fmt
from tests import aide_preparation as aide
from tests.aide_preparation import MAINTENANT, MOIS, PARIS, SeanceFictive, ics, standard

MAINTENANT_EMISSION = datetime(2026, 12, 31, 18, 0, tzinfo=PARIS)
DATE_LOG = "2026-12-31"  # Sessions.Date_log des lignes écrites le 31/12/2026 (texte AAAA-MM-JJ, § 15)

ABC, ECO = "ABC-2026-12", "ECO-2026-12"
N_ABC, N_ECO = "R_ABC001", "R_ECO001"
ONGLET_ABC, ONGLET_ECO = "R_ABC001 Déc 2026", "R_ECO001 Déc 2026"

SEANCES_EMISSION: tuple[SeanceFictive, ...] = tuple(
    standard(uid) for uid in ("abc-1", "abc-2", "abc-3", "eco-1", "eco-2")
)

# Colonnes de `Sessions` (ADR003), dans l'ordre de l'onglet.
COLONNES_SESSIONS = (
    "Date_log", "École", "Période_facture", "N°_Facture", "Date_séance", "Début", "Fin", "Durée_h",
    "Promotion", "Module / UE", "Taux", "Total HT", "Summary calendrier verbatim",
)

ETAPES = ("numero", "classeur", "master", "cours", "pdf", "controle", "finalisation")


# ──────────────────────────────────────────────────────────────────────
# Modules testés, importés dans le test
# ──────────────────────────────────────────────────────────────────────


def val():
    return importlib.import_module("facturation.validation")


def emi():
    return importlib.import_module("facturation.emission")


def pdf():
    return importlib.import_module("facturation.pdf")


def prp():
    return aide.prp()


# ──────────────────────────────────────────────────────────────────────
# Remplacements : partout où le nom est lié
# ──────────────────────────────────────────────────────────────────────


def patcher_partout(monkeypatch: pytest.MonkeyPatch, module: Any, nom: str, remplacement: Any) -> None:
    """Remplace `module.nom`, et ce même objet dans chaque module `facturation.*` déjà chargé qui l'a
    importé sous ce nom (`from facturation.fichiers import creer_json_exclusif`) : le test ne dépend
    pas de la façon dont le code importe ses outils."""
    original = getattr(module, nom)
    monkeypatch.setattr(module, nom, remplacement)
    for nom_module, autre in list(sys.modules.items()):
        if autre is None or autre is module or not nom_module.startswith("facturation"):
            continue
        if getattr(autre, nom, None) is original:
            monkeypatch.setattr(autre, nom, remplacement)


def _charger_modules_du_lot() -> None:
    """Charge les modules de F-17 présents, pour que `patcher_partout` voie leurs liaisons."""
    for nom in ("facturation.pdf", "facturation.emission", "facturation.validation"):
        try:
            importlib.import_module(nom)
        except ModuleNotFoundError as exc:
            if exc.name != nom:
                raise


@pytest.fixture(autouse=False)
def pcf_restaure():
    """Remet la racine de `pcf_format` et son cache après le test (les commandes les changent)."""
    ancienne = fmt._DATA_ROOT
    yield
    fmt._DATA_ROOT = ancienne
    fmt._MASTER_DATA_CACHE.clear()


# ──────────────────────────────────────────────────────────────────────
# Agenda fictif
# ──────────────────────────────────────────────────────────────────────


def contenu_emission(seances: Iterable[SeanceFictive] = SEANCES_EMISSION) -> bytes:
    return ics(seances)


def agenda_fictif(monkeypatch: pytest.MonkeyPatch, contenu: bytes | None = None, *,
                  injoignable: bool = False) -> list[int]:
    """Remplace le téléchargement de l'agenda : contenu fictif, ou `AgendaIndisponible`.

    Rend la liste des appels (un élément par téléchargement), pour compter les téléchargements.
    """
    from facturation import agenda

    appels: list[int] = []
    donnees = contenu if contenu is not None else contenu_emission()

    def telecharger(profil):
        appels.append(1)
        if injoignable:
            raise agenda.AgendaIndisponible("agenda injoignable (test fictif) : vérifiez la connexion")
        return donnees

    patcher_partout(monkeypatch, agenda, "telecharger_ics", telecharger)
    return appels


# ──────────────────────────────────────────────────────────────────────
# Convertisseur PDF fictif
# ──────────────────────────────────────────────────────────────────────


def pdf_fictif(onglet: str) -> bytes:
    """Un PDF fictif de plus de 1 Ko, qui commence par `%PDF-` et contient `%%EOF`, propre à l'onglet."""
    corps = b"".join(f"% facture fictive {onglet} - ligne {i:03d}\n".encode() for i in range(60))
    return b"%PDF-1.4\n" + corps + b"%%EOF\n"


class FauxConvertisseur:
    """Remplace `pdf.exporter_onglet_pdf` : vérifie que l'onglet existe dans le classeur, écrit un PDF
    fictif à la destination et rend son sha256. `contenu` permet de rendre un PDF abîmé ; `echec`
    lève `PdfImpossible` sans rien écrire."""

    def __init__(self, *, contenu: bytes | None = None, echec: str | None = None):
        self.contenu = contenu
        self.echec = echec
        self.appels: list[tuple[Path, str, Path]] = []

    def __call__(self, classeur, onglet, destination, *, soffice=None, delai_s=None, charge=None):
        classeur, destination = Path(classeur), Path(destination)
        self.appels.append((classeur, onglet, destination))
        if self.echec is not None:
            raise pdf().PdfImpossible(self.echec)
        wb = load_workbook(classeur, read_only=True)
        try:
            present = onglet in wb.sheetnames
        finally:
            wb.close()
        if not present:
            raise pdf().PdfImpossible(f"onglet « {onglet} » absent de {classeur.name} (convertisseur fictif)")
        contenu = self.contenu if self.contenu is not None else pdf_fictif(onglet)
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(contenu)
        return hashlib.sha256(contenu).hexdigest()


def faux_convertisseur(monkeypatch: pytest.MonkeyPatch, **options: Any) -> FauxConvertisseur:
    """Installe le convertisseur fictif à la place de `exporter_onglet_pdf`, partout où il est lié, et
    un LibreOffice « trouvé » : le test ne lance jamais LibreOffice."""
    from facturation import verification

    _charger_modules_du_lot()
    faux = FauxConvertisseur(**options)
    patcher_partout(monkeypatch, pdf(), "exporter_onglet_pdf", faux)
    monkeypatch.setattr(emi(), "exporter_onglet_pdf", faux, raising=False)
    patcher_partout(monkeypatch, verification, "trouver_libreoffice", lambda: Path("soffice-fictif"))
    return faux


def sans_libreoffice(monkeypatch: pytest.MonkeyPatch) -> None:
    """LibreOffice introuvable, partout où `trouver_libreoffice` est lié."""
    from facturation import verification

    _charger_modules_du_lot()
    patcher_partout(monkeypatch, verification, "trouver_libreoffice", lambda: None)
    monkeypatch.setattr(pdf(), "trouver_libreoffice", lambda: None, raising=False)


# ──────────────────────────────────────────────────────────────────────
# Mise en place : MASTER, préparation, validations
# ──────────────────────────────────────────────────────────────────────


def installer(tmp_path: Path, entite: str = "ROSARI", **surcharges: Any) -> config.Profil:
    return aide.installer(tmp_path, entite, **surcharges)


def preparer_mois(p: config.Profil, contenu: bytes | None = None, *, maintenant: datetime = MAINTENANT):
    """`lancer_preparation` du mois sur le contenu .ics injecté ; rend la préparation."""
    return prp().lancer_preparation(p, MOIS, contenu_ics=contenu if contenu is not None else contenu_emission(),
                                    maintenant=maintenant)


def valider_dans_le_journal(p: config.Profil, preparation, *identifiants: str, decision: str = "oui") -> None:
    """Validation écrite au journal du mois, au schéma de P-0b, pour l'empreinte courante (sans passer
    par `validation.valider` : les tests de l'émission ne dépendent pas de la validation)."""
    for identifiant in identifiants:
        aide.ecrire_validation(p, identifiant, aide.brouillon(preparation, identifiant).empreinte, decision=decision)


def scenario(tmp_path: Path, *, valides: Sequence[str] = (ABC, ECO), contenu: bytes | None = None,
             entite: str = "ROSARI", **surcharges: Any):
    """MASTER fictif, préparation du mois et validations `oui` ; rend (profil, préparation)."""
    p = installer(tmp_path, entite, **surcharges)
    prep = preparer_mois(p, contenu)
    valider_dans_le_journal(p, prep, *valides)
    return p, prep


def emettre(p: config.Profil, contenu: bytes | None = None, **options: Any):
    """`emission.emettre` du mois, avec l'agenda injecté et l'horloge du 31/12/2026 à 18 h."""
    options.setdefault("maintenant", MAINTENANT_EMISSION)
    if "contenu_ics" not in options:
        options["contenu_ics"] = contenu if contenu is not None else contenu_emission()
    return emi().emettre(p, MOIS, **options)


# ──────────────────────────────────────────────────────────────────────
# Rapport d'émission (éléments : identifiant ou N°, seuls ou en tête d'un tuple)
# ──────────────────────────────────────────────────────────────────────


def designations(elements: Iterable[Any]) -> set[str]:
    """Factures citées par une liste du rapport : l'élément, ou le premier champ d'un tuple."""
    return {str(e[0]) if isinstance(e, tuple) else str(e) for e in elements}


def cite(elements: Iterable[Any], identifiant: str, n_facture: str | None = None) -> bool:
    noms = designations(elements)
    return identifiant in noms or (n_facture is not None and n_facture in noms)


def texte_de(elements: Iterable[Any], identifiant: str, n_facture: str | None = None) -> str:
    """Tout le texte des éléments du rapport qui citent la facture (motif, étape, message)."""
    morceaux = []
    for e in elements:
        champs = e if isinstance(e, tuple) else (e,)
        if str(champs[0]) in (identifiant, n_facture):
            morceaux.append(" ".join(str(c) for c in champs))
    return "\n".join(morceaux)


def non_aboutie(rapport, identifiant: str, n_facture: str | None = None) -> str:
    """La facture est bloquée, en échec ou non conforme ; rend le texte de son motif."""
    for liste in (rapport.bloquees, rapport.en_echec, rapport.non_conformes):
        if cite(liste, identifiant, n_facture):
            return texte_de(liste, identifiant, n_facture) or identifiant
    raise AssertionError(
        f"{identifiant} ni bloquée, ni en échec, ni non conforme : émises={rapport.emises}, "
        f"bloquées={rapport.bloquees}, en échec={rapport.en_echec}, non conformes={rapport.non_conformes}"
    )


# ──────────────────────────────────────────────────────────────────────
# Lecture du disque
# ──────────────────────────────────────────────────────────────────────


def lignes_onglet(chemin: Path, onglet: str) -> list[dict[str, Any]]:
    """Lignes non vides d'un onglet, en dictionnaires {en-tête : valeur} (formules comprises)."""
    wb = load_workbook(chemin, data_only=False)
    try:
        if onglet not in wb.sheetnames:
            return []
        ws = wb[onglet]
        entetes = [c.value for c in ws[1]]
        lignes = []
        for valeurs in ws.iter_rows(min_row=2, values_only=True):
            if all(v is None for v in valeurs):
                continue
            lignes.append(dict(zip(entetes, valeurs)))
        return lignes
    finally:
        wb.close()


def sessions_du_numero(p: config.Profil, n_facture: str) -> list[dict[str, Any]]:
    return [l for l in lignes_onglet(p.master, "Sessions") if str(l.get("N°_Facture") or "").upper() == n_facture.upper()]


def factures_du_numero(p: config.Profil, n_facture: str) -> list[dict[str, Any]]:
    return [l for l in lignes_onglet(p.master, "Factures") if str(l.get("N° facture") or "").upper() == n_facture.upper()]


def cellules(chemin: Path) -> dict[tuple[str, str], Any]:
    """Toutes les cellules non vides de tous les onglets (formules comprises), pour une comparaison
    cellule à cellule."""
    wb = load_workbook(chemin, data_only=False)
    try:
        return {
            (ws.title, cellule.coordinate): cellule.value
            for ws in wb.worksheets
            for ligne in ws.iter_rows()
            for cellule in ligne
            if cellule.value is not None
        }
    finally:
        wb.close()


def onglets(chemin: Path) -> list[str]:
    if not chemin.is_file():
        return []
    wb = load_workbook(chemin, read_only=True)
    try:
        return list(wb.sheetnames)
    finally:
        wb.close()


def classeur_abc(p: config.Profil) -> Path:
    return chemins.classeur_ecole(p, "ABC")


def classeur_eco(p: config.Profil) -> Path:
    return chemins.classeur_ecole(p, "ECO")


def pdf_final(p: config.Profil, ecole: str, onglet: str) -> Path:
    return chemins.pdf_facture(p, ecole, onglet)


def piece(p: config.Profil, n_facture: str) -> dict[str, Any]:
    return json.loads(chemins.piece_emission(p, n_facture).read_text(encoding="utf-8"))


def pieces_du_dossier(p: config.Profil) -> list[str]:
    """Noms des pièces `<N°>.json` de `emissions/` (hors `.final.json`), triés."""
    dossier = chemins.dossier_emissions(p)
    if not dossier.is_dir():
        return []
    return sorted(f.name for f in dossier.glob("*.json") if not f.name.endswith(".final.json"))


def evenements_ecritures(p: config.Profil, *types: str) -> list[dict[str, Any]]:
    return journal.lire_evenements(chemins.journal_ecritures(p), types=types or None)


def sauvegardes(p: config.Profil) -> list[str]:
    """Toutes les sauvegardes de la racine de l'entité (MASTER et classeurs d'école), chemins relatifs."""
    return sorted(
        f.relative_to(p.dossier_entite).as_posix()
        for f in p.dossier_entite.rglob("*")
        if f.is_file() and "sauvegardes" in f.relative_to(p.dossier_entite).parts
    )


def arborescence(racine: Path, *, sauf: Sequence[str] = ()) -> dict[str, str]:
    """Chemin relatif → sha256 de chaque fichier sous la racine, sans les fichiers nommés dans `sauf`."""
    return {chemin: empreinte for chemin, empreinte in aide.arborescence(racine).items()
            if Path(chemin).name not in sauf}


def etat(p: config.Profil, identifiant: str):
    """`EtatFacture` du brouillon dans `etat_du_mois`."""
    for e in emi().etat_du_mois(p, MOIS):
        if e.identifiant == identifiant:
            return e
    raise AssertionError(f"{identifiant} absent de etat_du_mois")


def sha256(chemin: Path) -> str:
    return hashlib.sha256(Path(chemin).read_bytes()).hexdigest()


# ──────────────────────────────────────────────────────────────────────
# Classeurs d'école fictifs : image, graphique, dessins (§ 17)
# ──────────────────────────────────────────────────────────────────────


def creer_classeur_ecole(p: config.Profil, ecole: str = "ABC") -> Path:
    """Classeur d'école existant, avec un seul onglet « Notes » (aucune facture, aucun numéro)."""
    chemin = chemins.classeur_ecole(p, ecole)
    chemin.parent.mkdir(parents=True, exist_ok=True)
    wb = Workbook()
    wb.active.title = "Notes"
    wb.active["A1"] = "Classeur fictif de l'école"
    wb.save(chemin)
    return chemin


def png_1x1() -> bytes:
    """Une image PNG de 1 × 1 pixel, construite sans Pillow."""
    def bloc(nature: bytes, donnees: bytes) -> bytes:
        return (struct.pack(">I", len(donnees)) + nature + donnees
                + struct.pack(">I", zlib.crc32(nature + donnees) & 0xFFFFFFFF))
    entete = struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + bloc(b"IHDR", entete) + bloc(b"IDAT", zlib.compress(b"\x00\xff\x00\x00"))
            + bloc(b"IEND", b""))


_NS_DESSIN = ('xmlns:xdr="http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing" '
              'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
              'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"')
_DE = "<xdr:from><xdr:col>1</xdr:col><xdr:colOff>0</xdr:colOff><xdr:row>1</xdr:row><xdr:rowOff>0</xdr:rowOff></xdr:from>"
_A = "<xdr:to><xdr:col>3</xdr:col><xdr:colOff>0</xdr:colOff><xdr:row>4</xdr:row><xdr:rowOff>0</xdr:rowOff></xdr:to>"
DESSIN_IMAGE = (
    f'<xdr:oneCellAnchor>{_DE}<xdr:ext cx="952500" cy="952500"/>'
    '<xdr:pic><xdr:nvPicPr><xdr:cNvPr id="1" name="Logo fictif"/><xdr:cNvPicPr/></xdr:nvPicPr>'
    '<xdr:blipFill><a:blip r:embed="rIdImageFictive"/><a:stretch><a:fillRect/></a:stretch></xdr:blipFill>'
    '<xdr:spPr><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></xdr:spPr></xdr:pic>'
    '<xdr:clientData/></xdr:oneCellAnchor>'
)
DESSIN_FORME = (
    f'<xdr:twoCellAnchor>{_DE}{_A}<xdr:sp macro="" textlink="">'
    '<xdr:nvSpPr><xdr:cNvPr id="2" name="Forme fictive"/><xdr:cNvSpPr/></xdr:nvSpPr>'
    '<xdr:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="100" cy="100"/></a:xfrm>'
    '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></xdr:spPr></xdr:sp>'
    '<xdr:clientData/></xdr:twoCellAnchor>'
)


def ajouter_dessin(chemin: Path, contenu: str, *, image: bool = False, metadata: bool = False) -> None:
    """Ajoute à la première feuille un dessin (`contenu` : ancres DrawingML, vide pour un dessin sans
    ancre), avec son image si `image`, et une partie `xl/metadata.xml` si `metadata` (exports Google)."""
    temporaire = chemin.with_suffix(".tmp")
    with zipfile.ZipFile(chemin) as source, zipfile.ZipFile(temporaire, "w", zipfile.ZIP_DEFLATED) as copie:
        noms = source.namelist()
        assert "xl/worksheets/sheet1.xml" in noms and "xl/worksheets/_rels/sheet1.xml.rels" not in noms
        for info in source.infolist():
            donnees = source.read(info.filename)
            if info.filename == "xl/worksheets/sheet1.xml":
                assert donnees.count(b"</worksheet>") == 1  # la garde ne passe pas à vide
                donnees = donnees.replace(b"</worksheet>", (
                    b'<drawing xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
                    b'r:id="rIdDessinFictif"/></worksheet>'))
            elif info.filename == "[Content_Types].xml":
                ajout = (b'<Override PartName="/xl/drawings/drawing1.xml" '
                         b'ContentType="application/vnd.openxmlformats-officedocument.drawing+xml"/>')
                if image:
                    ajout += b'<Default Extension="png" ContentType="image/png"/>'
                if metadata:
                    ajout += (b'<Override PartName="/xl/metadata.xml" ContentType="application/'
                              b'vnd.openxmlformats-officedocument.spreadsheetml.sheetMetadata+xml"/>')
                donnees = donnees.replace(b"</Types>", ajout + b"</Types>")
            copie.writestr(info, donnees)
        copie.writestr("xl/worksheets/_rels/sheet1.xml.rels", (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rIdDessinFictif" Target="../drawings/drawing1.xml" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/drawing"/></Relationships>'))
        copie.writestr("xl/drawings/drawing1.xml", (
            f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><xdr:wsDr {_NS_DESSIN}>{contenu}</xdr:wsDr>'))
        if image:
            copie.writestr("xl/drawings/_rels/drawing1.xml.rels", (
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                '<Relationship Id="rIdImageFictive" Target="../media/image1.png" '
                'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image"/></Relationships>'))
            copie.writestr("xl/media/image1.png", png_1x1())
        if metadata:
            copie.writestr("xl/metadata.xml", (
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<metadata xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"/>'))
    shutil.move(temporaire, chemin)


def ajouter_graphique(chemin: Path) -> None:
    """Ajoute un onglet « Graphique fictif » qui porte un graphique en barres."""
    from openpyxl.chart import BarChart, Reference

    wb = load_workbook(chemin)
    ws = wb.create_sheet("Graphique fictif")
    for i in range(1, 5):
        ws.append([f"Mois fictif {i}", i * 10])
    graphique = BarChart()
    graphique.add_data(Reference(ws, min_col=2, min_row=1, max_row=4))
    ws.add_chart(graphique, "D2")
    wb.save(chemin)


def parties(chemin: Path) -> list[str]:
    with zipfile.ZipFile(chemin) as archive:
        return sorted(archive.namelist())


# ──────────────────────────────────────────────────────────────────────
# Divers
# ──────────────────────────────────────────────────────────────────────


def ecrire_verrou_autre_poste(p: config.Profil) -> Path:
    """Verrou d'écriture de l'entité posé par un autre poste (écriture en cours ailleurs)."""
    verrou = p.master.with_suffix(".verrou")
    verrou.write_text(
        "# Verrou d'écriture du MASTER (facturation_auto) : retiré à la fin de l'écriture.\n"
        "poste = AUTRE-POSTE-FICTIF\n"
        f"depuis = {datetime.now().isoformat(sep=' ', timespec='seconds')}\n"
        "pid = 4242\n",
        encoding="utf-8",
    )
    return verrou


def profil_avec(p: config.Profil, **champs: Any) -> config.Profil:
    """Copie du profil avec des champs remplacés (`pdf_moteur="excel"`…)."""
    from dataclasses import replace

    return replace(p, **champs)


def montant(heures: float, taux: float):
    from facturation.heures import montant as m

    return m(heures, taux)


def a_la_date(valeur: Any) -> date | None:
    """Une cellule de date relue (openpyxl rend un `datetime`) ramenée à la date."""
    if isinstance(valeur, datetime):
        return valeur.date()
    return valeur


def mapping_texte(donnees: Mapping[str, Any]) -> str:
    return json.dumps(donnees, ensure_ascii=False, default=str)
