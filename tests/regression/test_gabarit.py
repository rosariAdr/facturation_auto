"""Fiabilisation du gabarit (F-18 ; banque de tests : T-FMT-09 à T-FMT-23), contrôles ajoutés par
F-17 (T-FMT-24 à T-FMT-28, T-PDF-05 ; T-FMT-28 vient de la revue croisée de F-17) et gabarit fidèle aux
factures envoyées (F-27 : T-FMT-29 à T-FMT-36).

Tests d'acceptation écrits avant l'implémentation, avec T-FMT-07a et 07b (`test_format.py`),
dont les marqueurs xfail sont retirés. T-FMT-19 à 23 viennent de la revue croisée de F-18
(25/11/2026). Données fictives uniquement.

F-17 (contrats des vagues 3 à 5, § 8.1 et 8.11) : `verifier_facture(…, ref_bon_commande=None)` contrôle
le bon de commande (ligne vide sans référence) et chaque ligne d'adresse du destinataire
(`_lignes_destinataire`, partagée avec l'écriture) ; `montant_total_releve(ws, *, entite)` rend Σ
`montant(heures, taux)` relus dans les lignes de cours ; une valeur parasite sous la dernière séance,
dans la plage du `=SUM` du total, est signalée avec sa ligne (T-FMT-27). Les tests de rendu qui lancent
LibreOffice passent par un profil isolé et temporaire (`-env:UserInstallation`, T-PDF-05) : avec le
profil par défaut, deux conversions lancées en même temps sur le poste peuvent échouer en silence
(code 0, aucun PDF), constat des vagues 3 et 4. Lectures retenues (validées par Adrian le 28/11/2026) : les écarts du bon
de commande, de son libellé et de l'adresse portent les clés `bon_commande`, `bon_commande_libelle` et
`destinataire_adresse` du relevé (depuis F-27, libellé et référence tiennent dans C14 et la seule clé
`bon_commande`) ; `montant_total_releve` rend la somme exacte, non arrondie ; les
rendus successifs d'une exécution des tests partagent un profil isolé temporaire, deux rendus
simultanés ont chacun le leur.

Mesures retenues, déterministes :

- **Pagination** (T-FMT-10, T-FMT-11) : la facture est rendue en PDF par LibreOffice et ses
  pages sont comptées dans le PDF. Une facture de plus d'une page ne laisse aucun saut de
  page au hasard : chaque saut est un saut manuel déclaré dans `ws.row_breaks`, ce qui se
  vérifie par « pages du PDF = sauts manuels + 1 ». On sait alors où tombe chaque saut, et
  aucun ne doit tomber dans le bloc du bas, de « Total HT » à l'indemnité forfaitaire.
  `Break(id=k)` place le saut entre les lignes k et k + 1.

- **Texte visible** (T-FMT-15, T-FMT-16) : la largeur du texte est estimée selon la police
  (Calibri : 0,62 em par majuscule, 0,52 em par autre caractère, 0,23 em par espace, +3 %
  en gras ; 1 pt = 96/72 px) et comparée à la place disponible : largeur des colonnes de la
  fusion qui contient la cellule (7 px par unité de largeur Excel), ou de sa colonne et des
  cellules vides qui la suivent si le texte, aligné à gauche, peut déborder. Une colonne sans
  largeur déclarée compte pour la largeur par défaut de la feuille, sinon 8,43, comme dans
  Excel et LibreOffice (et non les 13 qu'openpyxl prête à une dimension créée à la lecture).
  Une cellule en « réduire pour ajuster » est visible ; une cellule « renvoyer à la ligne »
  l'est si la hauteur de ses lignes couvre le nombre de lignes de texte (1,25 × corps par ligne).

- **Taille imprimée** (T-FMT-19) : corps de la police × échelle d'impression. L'estimation
  (T-FMT-19a, sans LibreOffice) prend l'échelle d'une page ajustée en largeur ; elle majore la
  taille réelle. La mesure qui fait foi (T-FMT-19b) lit le corps de chaque texte dans le PDF
  rendu par LibreOffice, qui y écrit les corps déjà réduits.
"""

from __future__ import annotations

import atexit
import importlib
import inspect
import math
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import zlib
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font
from openpyxl.utils import column_index_from_string, get_column_letter

from facturation import pcf_format as fmt
from facturation.heures import montant as montant_exact
from facturation.verification import trouver_libreoffice
from tests.conftest import NDA_FICTIF, creer_master

pytestmark = pytest.mark.regression

ENTITE = "ROSARI"
EMISSION = date(2026, 12, 1)
ECOLE = "ÉCOLE FICTIVE B"
BON = "BC-EXEMPLE-0001"
CONTRAT = "CT-EXEMPLE-0001"
IBAN = "FR76 0000 0000 0000 0000 0000 000"
BIC = "TESTFRPP"
LIGNE_TOTAL, LIGNE_INDEMNITE = 80, 94  # bloc du bas, sans décalage
COLS = fmt.LAYOUT_STANDARD["cols_table"]
SANS_LIBREOFFICE = pytest.mark.skipif(trouver_libreoffice() is None, reason="LibreOffice absent")


HORAIRES = ("09:00–12:30", "13:30–17:00")  # créneaux fictifs de 3 h 30, en alternance


def _groupes(n: int) -> list:
    """n séances fictives, en modules de 10 séances au plus, sur deux promotions en alternance ;
    chaque séance porte son horaire (F-27)."""
    seances = [(date(2026, 11, 2) + timedelta(days=i % 28), 3.5, 12.34, HORAIRES[i % 2]) for i in range(n)]
    return [
        (f"M{1 + k % 2} S1", f"Module {chr(65 + k)}", seances[debut:debut + 10])
        for k, debut in enumerate(range(0, n, 10))
    ]


def _facture(n: int, *, ref_contrat: str | None = CONTRAT, dest: dict | None = None):
    """Facture fictive complète de n séances, construite dans l'ordre du script."""
    wb = Workbook()
    wb.remove(wb.active)
    ws = fmt.clone_template(wb, f"R_ECO{n:03d} Nov 2026", entite=ENTITE)
    dest = dest or fmt.get_destinataire("ECO", entite=ENTITE)
    groupes = _groupes(n)
    fmt.apply_emetteur(ws, entite=ENTITE)
    fmt.apply_destinataire(ws, dest=dest, entite=ENTITE)
    fmt.apply_metadata(
        ws, n_facture=f"R_ECO{n:03d}", date_emission=EMISSION, entite=ENTITE,
        ref_bon_commande=BON, ref_contrat=ref_contrat,
    )
    fmt.place_sessions(ws, ecole_name=ECOLE, groups=groupes, entite=ENTITE)
    fmt.apply_mentions(ws, entite=ENTITE, date_emission=EMISSION)
    fmt.apply_rib(ws, entite=ENTITE)
    fmt.apply_print_setup(ws, entite=ENTITE)
    return wb, ws, dest, groupes


def _verifier(ws, dest, groupes, n: int, *, ref_contrat: str | None = CONTRAT) -> list:
    options = {"ref_contrat": ref_contrat}
    # `_facture` écrit le bon de commande BON. Depuis F-17 (§ 8.1), `verifier_facture` contrôle cette
    # ligne (vide attendue sans référence) : on lui passe la référence écrite. Le test de signature
    # garde la banque verte avant F-17 ; il se simplifiera une fois F-17 fusionné.
    if "ref_bon_commande" in inspect.signature(fmt.verifier_facture).parameters:
        options["ref_bon_commande"] = BON
    return fmt.verifier_facture(
        ws, entite=ENTITE, n_facture=f"R_ECO{n:03d}", date_emission=EMISSION, dest=dest,
        ecole_name=ECOLE, groups=groupes, **options,
    )


_PROFIL_PARTAGE: list[Path] = []


def _profil_isole() -> Path:
    """Profil LibreOffice isolé et temporaire, partagé par les rendus successifs de cette exécution
    des tests (T-PDF-05) ; supprimé à la fin. Un profil neuf coûte une trentaine de secondes au premier
    lancement de LibreOffice : il n'est créé qu'une fois."""
    if not _PROFIL_PARTAGE:
        dossier = Path(tempfile.mkdtemp(prefix="facturation_profil_libreoffice_"))
        atexit.register(shutil.rmtree, dossier, ignore_errors=True)
        _PROFIL_PARTAGE.append(dossier)
    return _PROFIL_PARTAGE[0]


def _commande_libreoffice(dossier: Path, xlsx: Path, profil: Path) -> list[str]:
    """Conversion en PDF par LibreOffice avec un profil isolé (`-env:UserInstallation`), comme
    `pdf.exporter_onglet_pdf` (§ 8.3) : une autre instance de LibreOffice ouverte sur le poste ne la
    fait plus échouer."""
    return [str(trouver_libreoffice()), "--headless", "--norestore", f"-env:UserInstallation={profil.as_uri()}",
            "--convert-to", "pdf", "--outdir", str(dossier), str(xlsx)]


def _convertir_en_pdf(xlsx: Path, dossier: Path, profil: Path | None = None) -> int:
    """Rend le classeur en PDF dans `dossier` (profil isolé : celui de l'exécution, ou `profil`) et
    compte les pages du PDF."""
    subprocess.run(
        _commande_libreoffice(dossier, xlsx, profil or _profil_isole()),
        check=True, capture_output=True, timeout=240,
    )
    return len(re.findall(rb"/Type\s*/Page(?!s)", (dossier / f"{xlsx.stem}.pdf").read_bytes()))


def _pages_pdf(wb: Workbook, dossier: Path, *, profil: Path | None = None) -> int:
    """Nombre de pages du PDF rendu par LibreOffice."""
    xlsx = dossier / "facture.xlsx"
    wb.save(xlsx)
    return _convertir_en_pdf(xlsx, dossier, profil)


def _sauts_manuels(ws) -> list[int]:
    """Lignes après lesquelles un saut de page manuel est déclaré."""
    return sorted(saut.id for saut in ws.row_breaks.brk)


# ──────────────────────────────────────────────────────────────────────
# Mesure de la place d'un texte (T-FMT-15, T-FMT-16)
# ──────────────────────────────────────────────────────────────────────


def _largeur_texte_px(texte, police) -> float:
    em = sum(0.23 if car == " " else 0.62 if car.isupper() else 0.52 for car in str(texte))
    if police.b:
        em *= 1.03
    return em * (police.sz or 11) * 96 / 72


def _largeur_colonne_px(ws, col: int) -> float:
    """Largeur affichée d'une colonne, en px ; 0 si elle est masquée.

    Lit les dimensions déclarées sans en créer : `ws.column_dimensions[lettre]` créerait la
    colonne avec la largeur par défaut d'openpyxl (13), alors qu'Excel et LibreOffice affichent
    une colonne non déclarée à la largeur par défaut de la feuille, sinon 8,43.
    """
    for dim in ws.column_dimensions.values():
        debut = dim.min or column_index_from_string(dim.index)
        if debut <= col <= (dim.max or debut):
            if dim.hidden:
                return 0.0
            if dim.width:
                return 7 * dim.width
            break
    return 7 * (ws.sheet_format.defaultColWidth or 8.43)


def _fusion(ws, ligne: int, col: int):
    return next((p for p in ws.merged_cells.ranges if p.min_row <= ligne <= p.max_row and p.min_col <= col <= p.max_col), None)


def _texte_visible(ws, coord: str) -> tuple[bool, str]:
    """La cellule montre-t-elle tout son texte ? Renvoie le verdict et le détail de la mesure."""
    cellule = ws[coord]
    if cellule.alignment.shrink_to_fit:
        return True, "réduire pour ajuster"
    fusion = _fusion(ws, cellule.row, cellule.column)
    cmin, cmax = (fusion.min_col, fusion.max_col) if fusion else (cellule.column, cellule.column)
    rmin, rmax = (fusion.min_row, fusion.max_row) if fusion else (cellule.row, cellule.row)
    place = sum(_largeur_colonne_px(ws, c) for c in range(cmin, cmax + 1))
    deborde = fusion is None and not cellule.alignment.wrap_text and cellule.alignment.horizontal in (None, "general", "left")
    c = cmax + 1
    while deborde and c <= COLS["total"] + 1 and ws.cell(row=cellule.row, column=c).value is None and not _fusion(ws, cellule.row, c):
        place += _largeur_colonne_px(ws, c)
        c += 1
    texte = _largeur_texte_px(cellule.value, cellule.font)
    if cellule.alignment.wrap_text:
        lignes = math.ceil(texte / place)
        besoin = lignes * (cellule.font.sz or 11) * 1.25
        hauteur = sum(ws.row_dimensions[r].height or 15 for r in range(rmin, rmax + 1))
        return hauteur >= besoin, f"{lignes} ligne(s) de texte : {besoin:.0f} pt nécessaires, {hauteur:.0f} pt disponibles"
    return texte <= place, f"texte ≈ {texte:.0f} px pour {place:.0f} px de place"


def test_mesure_du_texte_visible_temoins():
    """Témoins de la mesure : elle voit un texte coupé, un texte qui tient, un débordement et une réduction."""
    ws = Workbook().active
    ws.column_dimensions["C"].width, ws.column_dimensions["D"].width = 19.57, 12.14
    for coord, texte in (("C1", "Bon de commande :"), ("C2", "Bon de commande :"), ("C3", "BC :"), ("C4", "Bon de commande :")):
        ws[coord] = texte
        ws[coord].font = Font(name="Calibri", sz=18, b=True)
    ws["D1"] = ws["D3"] = ws["D4"] = "BC-EXEMPLE-0001"  # C2 seule peut déborder vers D2, vide
    ws["C4"].alignment = Alignment(shrink_to_fit=True)
    assert [_texte_visible(ws, c)[0] for c in ("C1", "C2", "C3", "C4")] == [False, True, True, True]


def test_mesure_largeur_par_defaut_temoin():
    """Témoin de la largeur par défaut : une colonne non déclarée mesure 8,43 (59 px), pas les 13
    d'openpyxl (91 px) ; la largeur par défaut de la feuille prime ; la mesure ne crée aucune colonne."""
    ws = Workbook().active
    ws["B1"], ws["C1"] = "Exemple ABC", "valeur"  # ≈ 86 px en Calibri 11 ; C1 empêche le débordement
    ws["B1"].font = Font(name="Calibri", sz=11)
    assert not _texte_visible(ws, "B1")[0]
    assert "B" not in ws.column_dimensions
    ws.sheet_format.defaultColWidth = 20
    assert _texte_visible(ws, "B1")[0]


# ──────────────────────────────────────────────────────────────────────
# 1. Formats de nombre
# ──────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("n", [60, 62])
def test_t_fmt_09_formats_homogenes_sur_toutes_les_lignes_de_cours(racine_fictive, n):
    """T-FMT-09 — heures, taux et totaux ont le format de la ligne 20 sur toutes les lignes de
    cours : 20 à 79 pour 60 séances, 20 à 81 avec les deux lignes insérées pour 62."""
    _, ws, _, _ = _facture(n)
    colonnes = {nom: COLS[nom] for nom in ("heures", "taux", "total")}
    reference = {nom: ws.cell(row=20, column=c).number_format for nom, c in colonnes.items()}
    assert "General" not in reference.values(), reference
    ecarts = [
        (r, nom, ws.cell(row=r, column=c).number_format)
        for r in range(20, 20 + n)
        for nom, c in colonnes.items()
        if ws.cell(row=r, column=c).number_format != reference[nom]
    ]
    assert not ecarts, f"{len(ecarts)} cellules hors format, dont {ecarts[:4]}"


# ──────────────────────────────────────────────────────────────────────
# 2. Pagination
# ──────────────────────────────────────────────────────────────────────


@SANS_LIBREOFFICE
@pytest.mark.parametrize("n", [1, 7])
def test_t_fmt_10_rendu_court_sur_une_page(racine_fictive, tmp_path, n):
    """T-FMT-10 — 1 et 7 séances : une page (17 séances : T-FMT-07b)."""
    wb, _, _, _ = _facture(n)
    assert _pages_pdf(wb, tmp_path) == 1


@SANS_LIBREOFFICE
def test_t_fmt_11_rendu_de_40_seances_bloc_du_bas_entier(racine_fictive, tmp_path):
    """T-FMT-11 — 40 séances : au plus 2 pages ; chaque saut de page est un saut manuel connu,
    et aucun ne coupe le bloc du bas (lignes 80 à 94, « Total HT » à l'indemnité)."""
    wb, ws, _, _ = _facture(40)
    pages, sauts = _pages_pdf(wb, tmp_path), _sauts_manuels(ws)
    assert pages <= 2, f"{pages} pages"
    assert pages == len(sauts) + 1, f"{pages} pages pour les sauts manuels {sauts} : un saut automatique est tombé au hasard"
    assert not [s for s in sauts if LIGNE_TOTAL <= s < LIGNE_INDEMNITE], f"saut dans le bloc du bas : {sauts}"


# ──────────────────────────────────────────────────────────────────────
# 3. Au-delà de 60 séances, tout le bas de facture suit le décalage
# ──────────────────────────────────────────────────────────────────────


def test_t_fmt_12_rib_decale(racine_fictive):
    """T-FMT-12 — 62 séances : IBAN et BIC écrits en D90 et D91, en face de leurs libellés décalés."""
    _, ws, _, _ = _facture(62)
    assert (ws["C90"].value, ws["D90"].value) == ("IBAN", IBAN)
    assert (ws["C91"].value, ws["D91"].value) == ("BIC", BIC)
    assert (ws["D88"].value, ws["D89"].value) == (None, None)


def test_t_fmt_13_post_mortem_decale(racine_fictive):
    """T-FMT-13 — 62 séances : le post-mortem relit total, RIB, échéance, NDA et contrat aux bonnes cellules."""
    _, ws, _, _ = _facture(62)
    pm = fmt.post_mortem(ws, entite=ENTITE)
    assert pm["total_formule"] == "=SUM(Q20:R81)"
    assert (pm["iban"], pm["bic"]) == (IBAN, BIC)
    assert pm["echeance"] == "Échéance : 31/12/2026"
    assert pm["nda"] == NDA_FICTIF
    assert pm["contrat"] == CONTRAT


@pytest.mark.parametrize(
    ("cellule", "valeur", "cle"),
    [
        (None, None, None),
        ("Q82", "=SUM(Q20:R79)", "total_formule"),
        ("D90", "FR76 9999", "iban"),
        ("C93", "Échéance : 01/01/2027", "echeance"),
    ],
    ids=["conforme", "total", "iban", "echeance"],
)
def test_t_fmt_14_verifier_facture_decalee(racine_fictive, cellule, valeur, cle):
    """T-FMT-14 — 62 séances : facture conforme sans écart ; une cellule décalée altérée, un seul écart."""
    _, ws, dest, groupes = _facture(62)
    if cellule is not None:
        ws[cellule] = valeur
    ecarts = _verifier(ws, dest, groupes, 62)
    if cle is None:
        assert ecarts == []
    else:
        assert len(ecarts) == 1 and ecarts[0].startswith(f"ERREUR sur cellule {cle}"), ecarts


# ──────────────────────────────────────────────────────────────────────
# 4. Rien n'est coupé à l'affichage
# ──────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("coord", "libelle"),
    [("C14", f"N° de commande : {BON}"), ("C15", "N° de contrat :"), ("C16", "N° SIRET :"), ("C17", "N° de Facture :")],
)
def test_t_fmt_15_libelles_de_reference_entiers(racine_fictive, coord, libelle):
    """T-FMT-15 — les libellés du n° de commande (avec sa référence, dans la seule C14 depuis F-27),
    du contrat, du SIRET et du n° de facture (C14 à C17) sont entièrement visibles."""
    _, ws, _, _ = _facture(1)
    assert ws[coord].value == libelle
    visible, mesure = _texte_visible(ws, coord)
    assert visible, f"{coord} « {libelle} » coupé : {mesure}"


NOM_LONG = "SOCIÉTÉ FICTIVE D'ENSEIGNEMENT SUPÉRIEUR PRIVÉ EXEMPLE SAS"


def test_t_fmt_16_denomination_longue_du_client_entiere(racine_fictive):
    """T-FMT-16 — une dénomination juridique longue reste entière en M7 : réduite ou renvoyée à la ligne."""
    dest = {**fmt.get_destinataire("ECO", entite=ENTITE), "nom": NOM_LONG}
    _, ws, _, _ = _facture(1, dest=dest)
    assert ws["M7"].value == NOM_LONG
    visible, mesure = _texte_visible(ws, "M7")
    assert visible, f"M7 coupé : {mesure}"


# ──────────────────────────────────────────────────────────────────────
# 5. Le contrôle après écriture relit les textes fixes du bas de facture
# ──────────────────────────────────────────────────────────────────────

TEXTES_ALTERES = [
    ("O", LIGNE_TOTAL, "TOTAL"),
    ("C", 83, "À payer TTC*:"),
    ("C", 85, "TVA non applicable-art. 293 B du CGI"),
    ("C", 93, "Pénalités de retard modifiées"),
    ("C", 94, "Indemnité forfaitaire modifiée"),
]


@pytest.mark.parametrize("n", [2, 62], ids=["2-seances", "62-seances"])
@pytest.mark.parametrize(
    ("col", "ligne", "valeur", "ref_contrat"),
    [*((c, r, v, CONTRAT) for c, r, v in TEXTES_ALTERES), ("C", 15, "Contrat :", CONTRAT), ("C", 15, "N° de contrat :", None)],
    ids=["total-ht", "net-a-payer", "tva", "penalites", "indemnite", "libelle-contrat", "libelle-sans-contrat"],
)
def test_t_fmt_17_verifier_facture_controle_les_textes_fixes(racine_fictive, n, col, ligne, valeur, ref_contrat):
    """T-FMT-17 — un texte fixe du bas de facture, ou le libellé de C15, modifié : un seul écart, qui le montre.

    Les lignes du bas de facture descendent de deux lignes avec 62 séances ; la ligne 15 ne bouge pas.
    """
    _, ws, dest, groupes = _facture(n, ref_contrat=ref_contrat)
    decalage = max(0, n - 60) if ligne >= LIGNE_TOTAL else 0
    ws[f"{col}{ligne + decalage}"] = valeur
    ecarts = _verifier(ws, dest, groupes, n, ref_contrat=ref_contrat)
    assert len(ecarts) == 1 and ecarts[0].startswith("ERREUR sur cellule") and repr(valeur) in ecarts[0], ecarts


@pytest.mark.parametrize(("n", "cellule", "fausse"), [(2, "E83", "=Q79"), (62, "E85", "=Q80")], ids=["2-seances", "62-seances"])
def test_t_fmt_18_verifier_facture_controle_le_net_a_payer(racine_fictive, n, cellule, fausse):
    """T-FMT-18 (proposé) — la formule du net à payer qui ne vise plus le total est signalée."""
    _, ws, dest, groupes = _facture(n)
    ws[cellule] = fausse
    ecarts = _verifier(ws, dest, groupes, n)
    assert len(ecarts) == 1 and ecarts[0].startswith("ERREUR sur cellule") and repr(fausse) in ecarts[0], ecarts


# ──────────────────────────────────────────────────────────────────────
# Lecture du PDF rendu par LibreOffice (T-FMT-19b, T-FMT-20b)
# ──────────────────────────────────────────────────────────────────────

_OBJET_PDF = re.compile(rb"(\d+)\s+0\s+obj(.*?)endobj", re.S)
_FLUX_PDF = re.compile(rb"stream\r?\n(.*?)\r?\nendstream", re.S)
_JETON_PDF = re.compile(
    rb"<[0-9A-Fa-f\s]*>|\[|\]|/[^\s/\[\]<>()]+|\((?:\\.|[^\\)])*\)|[-+]?(?:\d+\.?\d*|\.\d+)|[A-Za-z'\"*]+"
)


def _flux_pdf(corps: bytes) -> bytes | None:
    m = _FLUX_PDF.search(corps)
    if m is None:
        return None
    return zlib.decompress(m.group(1)) if b"FlateDecode" in corps[: m.start()] else m.group(1)


def _cmap_pdf(flux: bytes) -> tuple[dict, int]:
    """Table code de glyphe → texte d'une CMap ToUnicode, et longueur des codes en octets."""
    table, octets = {}, 1
    for bloc in re.findall(rb"beginbfchar(.*?)endbfchar", flux, re.S):
        for src, dst in re.findall(rb"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>", bloc):
            octets = len(src) // 2
            table[int(src, 16)] = bytes.fromhex(dst.decode()).decode("utf-16-be")
    for bloc in re.findall(rb"beginbfrange(.*?)endbfrange", flux, re.S):
        for src, fin, dst in re.findall(rb"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>", bloc):
            octets = len(src) // 2
            for k, code in enumerate(range(int(src, 16), int(fin, 16) + 1)):
                table[code] = chr(int(dst, 16) + k)
    return table, octets


def _fragments_pdf(pdf: bytes) -> list[tuple[str, float, str]]:
    """(police, corps imprimé en points, texte) de chaque texte affiché par le PDF.

    Lecture minimale, suffisante pour les PDF de LibreOffice : polices et CMap ToUnicode,
    opérateurs Tf, Tj et TJ, échelles des matrices cm et Tm (le corps imprimé est le corps
    déclaré multiplié par ces échelles).
    """
    objets = {int(m.group(1)): m.group(2) for m in _OBJET_PDF.finditer(pdf)}
    polices = {}
    for corps in objets.values():
        for nom, num in re.findall(rb"/(F\d+)\s+(\d+)\s+0\s+R", corps):
            police = objets.get(int(num), b"")
            base = re.search(rb"/BaseFont\s*/([^\s/<>\[\]]+)", police)
            uni = re.search(rb"/ToUnicode\s+(\d+)\s+0\s+R", police)
            if base:
                cmap = _cmap_pdf(_flux_pdf(objets[int(uni.group(1))]) or b"") if uni else ({}, 1)
                polices[nom.decode()] = (base.group(1).decode().split("+")[-1], *cmap)
    fragments = []
    for corps in objets.values():
        flux = _flux_pdf(corps)
        if flux is None or b"Tf" not in flux:
            continue
        pile, ctm, tm, police, taille, operandes = [], 1.0, 1.0, None, 0.0, []
        for jeton in _JETON_PDF.findall(flux):
            if not (jeton[:1].isalpha() or jeton in (b"'", b'"')):
                if jeton not in (b"[", b"]"):
                    operandes.append(jeton)
                continue
            if jeton == b"q":
                pile.append(ctm)
            elif jeton == b"Q" and pile:
                ctm = pile.pop()
            elif jeton in (b"cm", b"Tm") and len(operandes) >= 6:
                a, b, c, d = (float(x) for x in operandes[-6:-2])
                if jeton == b"cm":
                    ctm *= math.sqrt(abs(a * d - b * c))
                else:
                    tm = math.sqrt(abs(a * d - b * c))
            elif jeton == b"BT":
                tm = 1.0
            elif jeton == b"Tf" and len(operandes) >= 2:
                police, taille = operandes[-2].decode().lstrip("/"), float(operandes[-1])
            elif jeton in (b"Tj", b"TJ", b"'", b'"') and police in polices:
                nom, table, octets = polices[police]
                texte = ""
                for chaine in operandes:
                    if chaine[:1] == b"<":
                        brut = bytes.fromhex(re.sub(rb"\s", b"", chaine[1:-1]).decode())
                        texte += "".join(
                            table.get(int.from_bytes(brut[i:i + octets], "big"), "?")
                            for i in range(0, len(brut), octets)
                        )
                fragments.append((nom, taille * tm * ctm, texte))
            operandes = []
    return fragments


def test_lecture_pdf_temoin():
    """Témoin de la lecture du PDF : police, corps réduit par la matrice cm, texte décodé par la CMap."""
    cmap = b"beginbfchar\n<01> <0054>\n<02> <00C9>\nendbfchar\nbeginbfrange\n<03> <04> <0061>\nendbfrange"
    contenu = b"q 0.5 0 0 0.5 0 0 cm BT /F1 12 Tf <01020304>Tj ET Q BT /F1 10 Tf [<03> -20 <04>]TJ ET"
    pdf = (
        b"1 0 obj<</Font<</F1 2 0 R>>>>endobj\n"
        b"2 0 obj<</Type/Font/BaseFont/ABCDEF+Calibri/ToUnicode 3 0 R>>endobj\n"
        b"3 0 obj<</Length " + str(len(cmap)).encode() + b">>stream\n" + cmap + b"\nendstream endobj\n"
        b"4 0 obj<</Length " + str(len(contenu)).encode() + b">>stream\n" + contenu + b"\nendstream endobj\n"
    )
    assert _fragments_pdf(pdf) == [("Calibri", 6.0, "TÉab"), ("Calibri", 10.0, "ab")]


@pytest.fixture(scope="module")
def rendu_17(tmp_path_factory):
    """Facture fictive de 17 séances et son rendu PDF, produits une fois pour le module.

    Renvoie (onglet, pages du PDF, fragments de texte du PDF).
    """
    dossier = tmp_path_factory.mktemp("rendu_17")
    creer_master(dossier / "donnees")
    ancienne = fmt._DATA_ROOT
    fmt.set_data_root(dossier / "donnees")
    try:
        wb, ws, _, _ = _facture(17)
        pages = _pages_pdf(wb, dossier)
    finally:
        fmt._DATA_ROOT = ancienne
        fmt._MASTER_DATA_CACHE.clear()
    return ws, pages, _fragments_pdf((dossier / "facture.pdf").read_bytes())


# ──────────────────────────────────────────────────────────────────────
# 6. Mentions lisibles à l'impression
# ──────────────────────────────────────────────────────────────────────

MENTIONS_IMPRIMEES = {
    "C85": "TVA", "C86": "déclaration d'activité", "C91": "échéance",
    "C92": "escompte", "C93": "pénalités", "C94": "indemnité",
}
CORPS_IMPRIME_MIN = 6.0  # points
A4_LARGEUR_PT = 595.28


def _zone(ws) -> tuple[int, int, int, int]:
    """Colonne et ligne de début, colonne et ligne de fin de la zone d'impression."""
    col1, lig1, col2, lig2 = re.search(r"\$?([A-Z]+)\$?(\d+):\$?([A-Z]+)\$?(\d+)$", ws.print_area).groups()
    return column_index_from_string(col1), int(lig1), column_index_from_string(col2), int(lig2)


def _echelle_ajustee_en_largeur(ws) -> float:
    """Échelle d'impression d'une page A4 portrait ajustée en largeur : un majorant de l'échelle réelle.

    Largeur utile du papier divisée par la largeur des colonnes imprimées, arrondie au
    pourcentage entier inférieur comme le font Excel et LibreOffice. Majorant : une facture
    ajustée aussi en hauteur peut être réduite davantage, et LibreOffice compte des colonnes
    un peu plus larges que 7 px par unité (échelle réelle de 0,42 pour 0,44 estimée, 25/11/2026).
    """
    assert (ws.page_setup.paperSize, ws.page_setup.orientation, ws.page_setup.fitToWidth) == (9, "portrait", 1)
    cmin, _, cmax, _ = _zone(ws)
    largeur_pt = 0.75 * sum(_largeur_colonne_px(ws, c) for c in range(cmin, cmax + 1))
    utile_pt = A4_LARGEUR_PT - 72 * (ws.page_margins.left + ws.page_margins.right)
    return math.floor(100 * min(1.0, utile_pt / largeur_pt)) / 100


def test_t_fmt_19a_mentions_lisibles_estimation(racine_fictive):
    """T-FMT-19a — 17 séances, sur une page : les mentions de bas de facture (TVA, déclaration
    d'activité, échéance, escompte, pénalités, indemnité) s'impriment en 6 points au moins,
    d'après le majorant de l'échelle (page ajustée en largeur) ; joué même sans LibreOffice."""
    _, ws, _, _ = _facture(17)
    assert not _sauts_manuels(ws) and ws.page_setup.fitToHeight == 1, "la facture de 17 séances doit tenir sur une page"
    echelle = _echelle_ajustee_en_largeur(ws)
    trop_petites = [
        f"{coord} ({nom}) : {ws[coord].font.sz} pt × {echelle:.2f} = {ws[coord].font.sz * echelle:.1f} pt au plus"
        for coord, nom in MENTIONS_IMPRIMEES.items()
        if ws[coord].font.sz * echelle < CORPS_IMPRIME_MIN
    ]
    assert not trop_petites, f"mentions sous {CORPS_IMPRIME_MIN} pt imprimés : {trop_petites}"


@SANS_LIBREOFFICE
def test_t_fmt_19b_mentions_lisibles_rendu_pdf(rendu_17):
    """T-FMT-19b — même exigence, mesurée dans le PDF : la facture de 17 séances tient sur une page
    et chaque mention y est imprimée en 6 points au moins."""
    ws, pages, fragments = rendu_17
    assert pages == 1, f"{pages} pages"
    absentes, trop_petites = [], []
    for coord, nom in MENTIONS_IMPRIMEES.items():
        debut = " ".join(str(ws[coord].value).split())[:15]
        corps = [taille for _, taille, texte in fragments if debut in " ".join(texte.split())]
        if not corps:
            absentes.append(f"{coord} ({nom}) « {debut}… »")
        elif min(corps) < CORPS_IMPRIME_MIN:
            trop_petites.append(f"{coord} ({nom}) : {min(corps):.1f} pt")
    assert not absentes, f"mentions introuvables dans le PDF : {absentes}"
    assert not trop_petites, f"mentions sous {CORPS_IMPRIME_MIN} pt imprimés : {trop_petites}"


# ──────────────────────────────────────────────────────────────────────
# 7. Polices nommées
# ──────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("n", [17, 40, 62])
def test_t_fmt_20a_polices_nommees_calibri(racine_fictive, n):
    """T-FMT-20a — toute cellule stylée de la zone d'impression porte une police nommée, Calibri
    comme les en-têtes du gabarit, jamais None : 17 séances, 40 (fusions scindées au saut de
    page) et 62 (lignes insérées)."""
    _, ws, _, _ = _facture(n)
    cmin, rmin, cmax, rmax = _zone(ws)
    autres = [
        (cellule.coordinate, cellule.font.name)
        for ligne in ws.iter_rows(min_row=rmin, max_row=rmax, min_col=cmin, max_col=cmax)
        for cellule in ligne
        if cellule.has_style and cellule.font.name != "Calibri"
    ]
    assert not autres, f"{len(autres)} cellules sans police Calibri, dont {autres[:6]}"


@SANS_LIBREOFFICE
def test_t_fmt_20b_rendu_pdf_dans_la_police_des_en_tetes(rendu_17):
    """T-FMT-20b — dans le PDF, tout texte de la facture est dans la famille de police de l'en-tête
    « ECOLE » du gabarit : aucune police de substitution (Cambria sous Windows au 25/11/2026)."""
    _, _, fragments = rendu_17

    def famille(police: str) -> str:
        return police.split("-")[0]

    reference = {famille(police) for police, _, texte in fragments if texte.strip() == "ECOLE"}
    assert len(reference) == 1, reference
    autres = sorted({(famille(police), texte.strip()) for police, _, texte in fragments if famille(police) not in reference})
    assert not autres, f"{len(autres)} textes hors de la police {reference}, dont {autres[:6]}"


# ──────────────────────────────────────────────────────────────────────
# 8. Au-delà de 60 séances, le bas de facture garde ses hauteurs
# ──────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("n", [61, 75])
def test_t_fmt_21_hauteurs_du_bas_de_facture_decalees(racine_fictive, n):
    """T-FMT-21 — au-delà de 60 séances, chaque ligne du bas de facture (« Total HT » à l'indemnité)
    a la hauteur et la visibilité de la même ligne d'une facture de 60 séances, décalée."""
    _, ref, _, _ = _facture(60)
    _, ws, _, _ = _facture(n)
    decalage = n - 60

    def hauteur(feuille, r):
        return feuille.row_dimensions[r].height, bool(feuille.row_dimensions[r].hidden)

    ecarts = [
        (r, hauteur(ref, r), r + decalage, hauteur(ws, r + decalage))
        for r in range(LIGNE_TOTAL, LIGNE_INDEMNITE + 1)
        if hauteur(ref, r) != hauteur(ws, r + decalage)
    ]
    assert not ecarts, f"(ligne à 60 séances, hauteur, ligne à {n}, hauteur) : {ecarts}"


# ──────────────────────────────────────────────────────────────────────
# 9. Pagination au-delà d'une page (revue de F-18)
# ──────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("n", [22, 24, 25, 40, 55])
def test_t_fmt_22_derniere_page_garde_des_lignes_de_cours(racine_fictive, n):
    """T-FMT-22 (proposé) — au-delà d'une page, la dernière page porte au moins 3 lignes de cours
    au-dessus du total, comme l'annonce `_plan_de_pages` (MIN_LIGNES_AVEC_TOTAL).

    22 séances : le bloc du bas ne tient pas sous la page, 3 lignes partent avec lui. 24, 25 et
    55 : les lignes débordent seules, et la dernière page n'en garde qu'une ou deux.
    """
    _, ws, _, _ = _facture(n)
    sauts = _sauts_manuels(ws)
    assert sauts, f"{n} séances sur une page"
    total = LIGNE_TOTAL + max(0, n - 60)
    dernieres = [r for r in range(sauts[-1] + 1, total) if not ws.row_dimensions[r].hidden]
    assert len(dernieres) >= 3, f"{n} séances, sauts après {sauts} : {len(dernieres)} ligne(s) de cours sur la dernière page"


FRONTIERES_DU_TABLEAU = [
    (COLS["ecole"] - 1, COLS["ecole"]),  # bord gauche
    *((c - 1, c) for c in (COLS["promo"], COLS["libelle"], COLS["date"], COLS["heures"], COLS["taux"], COLS["total"])),
    (COLS["total"] + 1, COLS["total"] + 2),  # bord droit
]


@pytest.mark.parametrize("n", [17, 40])
def test_t_fmt_23_traits_verticaux_du_tableau_sur_chaque_page(racine_fictive, n):
    """T-FMT-23 (proposé) — chaque ligne de cours garde ses traits verticaux (bord gauche, séparateurs
    de colonnes, bord droit), y compris sous un saut de page, où les fusions école, promotion et
    libellé sont scindées : 17 séances (une page, témoin) et 40 (saut après la ligne 42)."""
    _, ws, _, _ = _facture(n)

    def trait(r: int, gauche: int, droite: int) -> bool:
        cotes = (ws.cell(row=r, column=gauche).border.right, ws.cell(row=r, column=droite).border.left)
        return any(cote is not None and cote.style for cote in cotes)

    manquants = [
        (r, f"{get_column_letter(g)}|{get_column_letter(d)}")
        for r in range(20, 20 + n)
        for g, d in FRONTIERES_DU_TABLEAU
        if not trait(r, g, d)
    ]
    assert not manquants, f"sauts après {_sauts_manuels(ws)} ; {len(manquants)} traits manquants, dont {manquants[:8]}"


# ──────────────────────────────────────────────────────────────────────
# 10. F-17 : bon de commande, adresse du destinataire, montant relu, valeur parasite
# ──────────────────────────────────────────────────────────────────────


def _verifier_avec_bon(ws, dest, groupes, n: int, *, ref_bon_commande: str | None = BON) -> list:
    """`verifier_facture` avec la référence du bon de commande (§ 8.1), passée explicitement."""
    return fmt.verifier_facture(
        ws, entite=ENTITE, n_facture=f"R_ECO{n:03d}", date_emission=EMISSION, dest=dest,
        ecole_name=ECOLE, groups=groupes, ref_contrat=CONTRAT, ref_bon_commande=ref_bon_commande,
    )


@pytest.mark.parametrize(
    ("cellule", "valeur", "cle"),
    [
        (None, None, None),
        ("C14", "N° de commande : BC-AUTRE-9999", "bon_commande"),
        ("C14", f"Commande : {BON}", "bon_commande"),
    ],
    ids=["conforme", "reference", "libelle"],
)
def test_t_fmt_24_bon_de_commande_altere_detecte(racine_fictive, cellule, valeur, cle):
    """T-FMT-24 — bon de commande écrit (BON) : facture conforme, aucun écart ; sa référence ou son
    libellé altérés dans C14, qui les porte tous deux depuis F-27 : un seul écart, qui nomme la clé
    (garde cassée)."""
    _, ws, dest, groupes = _facture(7)
    if cellule is not None:
        ws[cellule] = valeur
    ecarts = _verifier_avec_bon(ws, dest, groupes, 7)
    if cle is None:
        assert ecarts == []
    else:
        assert len(ecarts) == 1 and ecarts[0].startswith(f"ERREUR sur cellule {cle} :"), ecarts


def test_t_fmt_24_bon_de_commande_sans_reference_ligne_vide_attendue(racine_fictive):
    """T-FMT-24 — sans référence, la ligne du bon de commande doit être vide (comme celle du contrat) :
    un bon de commande écrit est signalé ; le relevé lit le libellé et la référence, dans C14 (F-27)."""
    _, ws, dest, groupes = _facture(7)
    pm = fmt.post_mortem(ws, entite=ENTITE)
    assert pm["bon_commande"] == f"N° de commande : {BON}"
    ecarts = _verifier_avec_bon(ws, dest, groupes, 7, ref_bon_commande=None)
    assert any(e.startswith("ERREUR sur cellule bon_commande :") for e in ecarts), ecarts
    assert all(e.startswith("ERREUR sur cellule bon_commande") for e in ecarts), ecarts


def test_t_fmt_24_verifier_onglet_controle_le_bon_de_commande(racine_fictive):
    """T-FMT-24 — `facture.verifier_onglet` passe `spec["ref_bon_commande"]` : un onglet écrit avec un
    bon de commande, puis altéré, est signalé."""
    from facturation import facture

    spec = {
        "entite": ENTITE, "ecole": "ECO", "ecole_label": ECOLE, "fichier_sortie": "ROSARI/ECO/ROSARI_ECO.xlsx",
        "onglet": "R_ECO001 Nov 2026", "n_facture": "R_ECO001", "date_emission": "2026-12-01",
        "ref_bon_commande": BON, "ref_contrat": CONTRAT,
        "lignes": [{"promotion": "L3", "libelle": "Économie", "seances": [{"date": "2026-11-03", "heures": 3.5, "taux": 12.34}]}],
    }
    wb = Workbook()
    wb.remove(wb.active)
    dest = fmt.get_destinataire("ECO", entite=ENTITE)
    ws = facture.ecrire_onglet(wb, spec, dest, entite=ENTITE)
    assert facture.verifier_onglet(ws, spec, dest, entite=ENTITE) == []
    ws["C14"] = "N° de commande : BC-AUTRE-9999"
    ecarts = facture.verifier_onglet(ws, spec, dest, entite=ENTITE)
    assert len(ecarts) == 1 and ecarts[0].startswith("ERREUR sur cellule bon_commande :"), ecarts


def test_t_fmt_25_lignes_du_destinataire(racine_fictive):
    """T-FMT-25 — `_lignes_destinataire` (partagée par l'écriture et le contrôle) : nom, adresse L1,
    ville et pays sur une ligne, email ; les lignes vides sont omises."""
    assert fmt._lignes_destinataire(fmt.get_destinataire("ECO", entite=ENTITE)) == [
        "ÉCOLE FICTIVE B", "20 rue Test", "00000 TESTVILLE", "factures@ecole-b.example"]
    assert fmt._lignes_destinataire(fmt.get_destinataire("ABC", entite=ENTITE)) == [
        "ÉCOLE FICTIVE A", "10 avenue Test", "00000 TESTVILLE, France", "compta@ecole-a.example"]


@pytest.mark.parametrize(
    ("cellule", "valeur"),
    [("M8", "99 rue Autre"), ("M9", "11111 AUTREVILLE"), ("M10", "autre@ecole-b.example"), ("M10", None)],
    ids=["adresse", "ville", "email", "email-efface"],
)
def test_t_fmt_25_ligne_d_adresse_alteree_detectee(racine_fictive, cellule, valeur):
    """T-FMT-25 — une ligne d'adresse du destinataire altérée ou effacée (sous le nom, M8 à M10) : un seul
    écart, sur `destinataire_adresse` (garde cassée : la facture intacte n'en a aucun)."""
    _, ws, dest, groupes = _facture(7)
    assert _verifier_avec_bon(ws, dest, groupes, 7) == []
    ws[cellule].value = valeur
    ecarts = _verifier_avec_bon(ws, dest, groupes, 7)
    assert len(ecarts) == 1 and ecarts[0].startswith("ERREUR sur cellule destinataire_adresse"), ecarts


@pytest.mark.parametrize("n", [1, 7, 62])
def test_t_fmt_26_montant_total_releve(racine_fictive, n):
    """T-FMT-26 — `montant_total_releve` égale Σ heures × taux (exact, `heures.montant`), y compris au-delà
    de 60 séances (lignes insérées) ; il relit les cellules : une heure modifiée change le montant."""
    _, ws, _, groupes = _facture(n)
    attendu = sum((montant_exact(h, t) for _, _, seances in groupes for _, h, t, _ in seances), Decimal(0))
    assert fmt.montant_total_releve(ws, entite=ENTITE) == attendu
    ws.cell(row=20, column=COLS["heures"]).value = 4.0  # 3,5 h → 4 h : + 0,5 × 12,34
    assert fmt.montant_total_releve(ws, entite=ENTITE) == attendu + Decimal("6.17")


def test_t_fmt_26_montant_total_releve_exact(racine_fictive):
    """T-FMT-26 — la somme rendue est exacte, sans arrondi : 1,5 h × 33,33 € + 3,5 h × 12,34 € = 93,185 €."""
    wb = Workbook()
    wb.remove(wb.active)
    ws = fmt.clone_template(wb, "R_ECO001 Nov 2026", entite=ENTITE)
    fmt.place_sessions(ws, ecole_name=ECOLE, entite=ENTITE,
                       groups=[("L3", "Économie", [(date(2026, 11, 2), 1.5, 33.33), (date(2026, 11, 3), 3.5, 12.34)])])
    assert fmt.montant_total_releve(ws, entite=ENTITE) == Decimal("93.185")


@pytest.mark.parametrize("parasite", ["heures-et-taux", "total"])
@pytest.mark.parametrize("n", [1, 7, 59])
def test_t_fmt_27_valeur_parasite_sous_la_derniere_seance(racine_fictive, n, parasite):
    """T-FMT-27 — une valeur parasite sous la dernière séance, dans la plage du `=SUM` du total (heures 5
    et taux 12,34 à `cours_first_row + n`, ou un montant dans la colonne du total) : signalée par
    `verifier_facture`, avec la ligne en cause (garde cassée : la facture intacte n'a aucun écart)."""
    _, ws, dest, groupes = _facture(n)
    assert _verifier(ws, dest, groupes, n) == []
    ligne = fmt.LAYOUT_STANDARD["cours_first_row"] + n
    if parasite == "heures-et-taux":
        ws.cell(row=ligne, column=COLS["heures"]).value = 5
        ws.cell(row=ligne, column=COLS["taux"]).value = 12.34
    else:
        ws.cell(row=ligne, column=COLS["total"]).value = 450
    ecarts = _verifier(ws, dest, groupes, n)
    assert any(re.search(rf"(?<!\d){ligne}(?!\d)", e) for e in ecarts), (ligne, ecarts)


@pytest.mark.parametrize("valeur", [9999, "=O20*M20*2"], ids=["valeur", "formule"])
def test_t_fmt_28_total_d_une_ligne_de_seance_altere(racine_fictive, valeur):
    """T-FMT-28 — le total d'une ligne de séance (colonne Q, formule `=O20*M20` écrite par `place_sessions`)
    remplacé par une valeur ou par une autre formule : signalé par `verifier_facture`, avec la cellule en
    cause (Q20) ; la facture intacte n'a aucun écart.

    Constat de revue de F-17 : seuls la date, les heures et le taux de chaque séance étaient contrôlés ;
    LibreOffice, qui recalcule (T-PDF-04), aurait imprimé un total faux sur une facture dite conforme."""
    _, ws, dest, groupes = _facture(7)
    assert _verifier(ws, dest, groupes, 7) == []
    assert ws["Q20"].value == "=O20*M20"  # garde : la formule écrite par le gabarit
    ws["Q20"] = valeur
    ecarts = _verifier(ws, dest, groupes, 7)
    assert any("Q20" in e for e in ecarts), ecarts


# ──────────────────────────────────────────────────────────────────────
# 11. T-PDF-05 : rendus LibreOffice par un profil isolé
# ──────────────────────────────────────────────────────────────────────


def test_t_pdf_05_rendu_des_tests_par_un_profil_isole(tmp_path, monkeypatch):
    """T-PDF-05 — le rendu PDF des tests (T-FMT-10, T-FMT-11, T-FMT-19b, T-FMT-20b) lance LibreOffice avec
    `--headless`, `--norestore` et un profil isolé `-env:UserInstallation=file:…` rangé dans un dossier
    temporaire, comme `exporter_onglet_pdf` ; joué même sans LibreOffice (conversion simulée)."""
    commandes: list[list[str]] = []

    def conversion_simulee(commande, **options):
        commandes.append(list(commande))
        sortie = Path(commande[commande.index("--outdir") + 1])
        (sortie / "facture.pdf").write_bytes(b"%PDF-1.4\n1 0 obj<</Type /Page>>endobj\n%%EOF\n")
        return subprocess.CompletedProcess(commande, 0)

    monkeypatch.setattr(subprocess, "run", conversion_simulee)
    monkeypatch.setattr(sys.modules[__name__], "trouver_libreoffice", lambda: Path("soffice-fictif"))

    assert _pages_pdf(Workbook(), tmp_path) == 1

    (commande,) = commandes
    assert "--headless" in commande and "--norestore" in commande
    profils = [a for a in commande if a.startswith("-env:UserInstallation=file:")]
    assert len(profils) == 1, commande
    assert Path(tempfile.gettempdir()).resolve() in _profil_isole().resolve().parents


@SANS_LIBREOFFICE
def test_t_pdf_05_deux_rendus_simultanes_reussissent(racine_fictive, tmp_path):
    """T-PDF-05 — deux rendus des tests lancés au même instant, chacun avec son profil isolé, réussissent
    tous les deux. Avec le profil par défaut, l'échec de l'un des deux (code 0, aucun PDF) dépend du
    moment : constaté une fois, puis pas sur trois essais (27/11/2026). La garde de l'isolement est donc
    le test précédent, qui lit la commande (vu rouge, profil retiré)."""
    classeurs = []
    for i, n in enumerate((1, 7)):
        dossier = tmp_path / f"rendu_{i}"
        dossier.mkdir()
        _facture(n)[0].save(dossier / "facture.xlsx")
        classeurs.append(dossier)
    depart = threading.Barrier(2)
    resultats: dict[int, object] = {}

    def rendre(i: int) -> None:
        dossier = classeurs[i]
        try:
            depart.wait(timeout=60)
            resultats[i] = _convertir_en_pdf(dossier / "facture.xlsx", dossier, dossier / "profil_libreoffice")
        except Exception as exc:  # noqa: BLE001 — l'échec est rapporté par l'assertion
            resultats[i] = exc

    fils = [threading.Thread(target=rendre, args=(i,)) for i in range(2)]
    for fil in fils:
        fil.start()
    for fil in fils:
        fil.join(timeout=300)
    assert resultats == {0: 1, 1: 1}, resultats


@SANS_LIBREOFFICE
def test_t_pdf_05_deux_exports_simultanes_reussissent(racine_fictive, tmp_path):
    """T-PDF-05 — deux `exporter_onglet_pdf` lancés au même instant réussissent tous les deux : chaque PDF
    existe et ne porte qu'une page (un profil temporaire par conversion : `tests/unit/test_pdf.py`)."""
    module = importlib.import_module("facturation.pdf")
    classeurs = []
    for i, n in enumerate((1, 7)):
        wb, ws, _, _ = _facture(n)
        chemin = tmp_path / f"classeur_{i}.xlsx"
        wb.save(chemin)
        classeurs.append((chemin, ws.title))
    depart = threading.Barrier(2)
    resultats: dict[int, object] = {}

    def exporter(i: int) -> None:
        chemin, onglet = classeurs[i]
        destination = tmp_path / f"export_{i}.pdf"
        try:
            depart.wait(timeout=60)
            module.exporter_onglet_pdf(chemin, onglet, destination)
            resultats[i] = len(re.findall(rb"/Type\s*/Page(?!s)", destination.read_bytes()))
        except Exception as exc:  # noqa: BLE001 — l'échec est rapporté par l'assertion
            resultats[i] = exc

    fils = [threading.Thread(target=exporter, args=(i,)) for i in range(2)]
    for fil in fils:
        fil.start()
    for fil in fils:
        fil.join(timeout=400)
    assert resultats == {0: 1, 1: 1}, resultats


# ──────────────────────────────────────────────────────────────────────
# 12. F-27 : gabarit fidèle aux factures envoyées le 25/11/2026 (ADR037, D1 et D2)
# ──────────────────────────────────────────────────────────────────────
#
# Valeurs relevées le 03/12/2026 sur la structure des factures retouchées et envoyées le 25/11/2026
# (largeurs, hauteurs, fusions, cadre, zone d'impression, marges), sans aucune de leurs données.

# Largeurs (unités Excel) : celles d'Adrian en B, D, F, I, J, P et S, portées par le gabarit depuis F-27.
# C garde la largeur de F-18 : à 19,57, « N° de Facture : » serait coupé (T-FMT-15). L à O : par défaut.
LARGEURS_ATTENDUES = {
    "B": 6.3, "C": 29.0, "D": 7.0, "E": 16.29, "F": 4.7, "G": 8.71, "H": 11.43, "I": 4.7, "J": 8.6, "K": 8.71,
    "P": 10.1, "Q": 9.14, "R": 8.71, "S": 5.6,
}
# Hauteurs (pt) des factures envoyées hors lignes de cours ; celles des lignes 14 à 17 sont automatiques.
HAUTEURS_ENVOYEES = {
    1: 14.25, 2: 24.0, 3: 24.0, 4: 14.25, 5: 14.25, 6: 14.25, **dict.fromkeys(range(7, 12), 22.0), 12: 14.25,
    13: 14.25, **dict.fromkeys(range(14, 18)), 18: 14.25, 19: 75.0, 80: 28.0, 81: 14.25, 82: 14.25, 83: 28.0,
    84: 18.0, 85: 18.0, 86: 14.25, 87: 28.0, 88: 28.0, 89: 28.0, 90: 14.25, 91: 22.0, 92: 18.0, 93: 30.0,
    94: 14.25, 95: 14.25,
}
# Une mention de F-24 en 15 pt (F-18) sur une ligne demande 1,25 × 15 + 2 = 20,75 pt, plus que les 18 et 14,25 pt
# des mentions en 10 pt des factures envoyées ; celle des pénalités, renvoyée sur deux lignes même sur C:R,
# 2 × 1,25 × 15 + 2 = 39,5 pt au lieu de 30 : seules ces lignes changent.
HAUTEURS_ATTENDUES = {**HAUTEURS_ENVOYEES, 85: 20.75, 86: 20.75, 92: 20.75, 93: 39.5, 94: 20.75}


@pytest.mark.parametrize("n", [4, 17, 62])
def test_t_fmt_29_zone_d_impression_et_marges_des_factures_envoyees(racine_fictive, n):
    """T-FMT-29 — zone d'impression de B1 à S95, cadre de page compris (décalée au-delà de 60 séances),
    marges de 0,25 po à gauche et à droite et de 0,5 po en haut et en bas, page centrée horizontalement."""
    _, ws, _, _ = _facture(n)
    assert _zone(ws) == (2, 1, 19, 95 + max(0, n - 60)), ws.print_area
    marges = ws.page_margins
    assert (marges.left, marges.right, marges.top, marges.bottom) == (0.25, 0.25, 0.5, 0.5)
    assert ws.print_options.horizontalCentered


@pytest.mark.parametrize("n", [4, 17, 40, 62])
def test_t_fmt_30_cadre_de_page_b_s_sur_toute_la_hauteur(racine_fictive, n):
    """T-FMT-30 — cadre de page en trait moyen : bord gauche en B et bord droit en S sur chaque ligne, de la
    ligne 2 à la dernière mention (94, décalée au-delà de 60 séances) ; haut de la ligne 2 et bas de la
    dernière mention, de B à S. 4 et 17 séances (une page), 40 (saut de page), 62 (lignes insérées)."""
    _, ws, _, _ = _facture(n)
    derniere = LIGNE_INDEMNITE + max(0, n - 60)

    def moyen(cote) -> bool:
        return cote is not None and cote.style == "medium"

    manquants = [f"B{r} gauche" for r in range(2, derniere + 1) if not moyen(ws.cell(row=r, column=2).border.left)]
    manquants += [f"S{r} droite" for r in range(2, derniere + 1) if not moyen(ws.cell(row=r, column=19).border.right)]
    for c in range(2, 20):
        lettre = get_column_letter(c)
        manquants += [f"{lettre}2 haut"] if not moyen(ws.cell(row=2, column=c).border.top) else []
        manquants += [f"{lettre}{derniere} bas"] if not moyen(ws.cell(row=derniere, column=c).border.bottom) else []
    assert not manquants, f"{len(manquants)} traits du cadre manquants, dont {manquants[:8]}"


def test_t_fmt_31_fusions_des_factures_envoyees(racine_fictive):
    """T-FMT-31 — fusions des factures envoyées : titre sur B2:S3 ; mention de TVA et pénalités sur la largeur
    de la facture (C85:R85 et C93:R93 : la mention de TVA de F-24, en 15 pt, ne tiendrait pas sur une ligne
    dans le C85:E85 d'origine), au lieu des B2:R3, C85:K85 et C93:K93 de F-18. Aucune fusion sur la ligne du
    n° de commande (plus de D14:H14 ; garde cassée une fois)."""
    _, ws, _, _ = _facture(4)
    fusions = {str(p) for p in ws.merged_cells.ranges}
    assert {"B2:S3", "C85:R85", "C93:R93"} <= fusions, sorted(f for f in fusions if f[1:3] in ("2:", "85", "93"))
    ligne_14 = [str(p) for p in ws.merged_cells.ranges if p.min_row <= 14 <= p.max_row]
    assert not ligne_14, f"fusions sur la ligne 14 : {ligne_14}"


@pytest.mark.parametrize("n", [4, 17])
def test_t_fmt_32_hauteurs_des_factures_envoyees(racine_fictive, n):
    """T-FMT-32 — hors lignes de cours, chaque ligne a la hauteur des factures envoyées, dont l'en-tête du
    tableau (ligne 19) à 75 pt, renvoyé à la ligne, et l'ancienne ligne de l'astérisque (84) à 18 pt ; seules
    les mentions en 15 pt qui dépassent leur ligne sont rehaussées (20,75 pt sur une ligne, 39,5 sur deux)."""
    _, ws, _, _ = _facture(n)
    ecarts_ = {r: (h, ws.row_dimensions[r].height) for r, h in HAUTEURS_ATTENDUES.items() if ws.row_dimensions[r].height != h}
    assert not ecarts_, f"ligne : (attendue, obtenue) : {ecarts_}"
    sans_retour = [
        get_column_letter(c) for c in range(3, 19)
        if ws.cell(row=19, column=c).value and not ws.cell(row=19, column=c).alignment.wrap_text
    ]
    assert not sans_retour, f"en-têtes du tableau sans retour à la ligne : {sans_retour}"


def test_t_fmt_33_largeurs_de_colonnes_des_factures_envoyees(racine_fictive):
    """T-FMT-33 — largeurs des colonnes imprimées B à S : celles d'Adrian (B, D, F, I, J, P, S), celles du
    gabarit ailleurs, C à la largeur de F-18 (libellés entiers, T-FMT-15) ; L à O, non déclarées, gardent
    la largeur par défaut."""
    _, ws, _, _ = _facture(4)
    defaut = 7 * (ws.sheet_format.defaultColWidth or 8.43)
    attendu = {lettre: 7 * largeur for lettre, largeur in LARGEURS_ATTENDUES.items()} | dict.fromkeys("LMNO", defaut)
    obtenu = {lettre: _largeur_colonne_px(ws, column_index_from_string(lettre)) for lettre in attendu}
    assert obtenu == pytest.approx(attendu), {k: (attendu[k], v) for k, v in obtenu.items() if v != pytest.approx(attendu[k])}


@pytest.mark.parametrize(("n", "cellule"), [(4, "D88"), (62, "D90")])
def test_t_fmt_34_iban_reduit_pour_tenir(racine_fictive, n, cellule):
    """T-FMT-34 — l'IBAN est en « réduire pour ajuster », sans retour à la ligne, comme sur les factures
    envoyées (D88, décalée au-delà de 60 séances)."""
    _, ws, _, _ = _facture(n)
    assert ws[cellule].value == IBAN
    assert ws[cellule].alignment.shrink_to_fit and not ws[cellule].alignment.wrap_text


def test_t_fmt_35_horaires_des_creneaux_sous_la_date(racine_fictive):
    """T-FMT-35 — chaque séance porte son horaire sous sa date, dans la colonne Jour (D2, « 14:00–16:15 ») :
    deux créneaux du même jour ne ressemblent plus à un doublon. Le texte est entier, et le contrôle après
    écriture le relit : un horaire altéré donne un écart sur sa cellule (garde cassée)."""
    _, ws, dest, groupes = _facture(4)
    jours = [ws.cell(row=r, column=COLS["date"]).value for r in range(20, 24)]
    assert jours == [
        "02/11/2026\n09:00–12:30", "03/11/2026\n13:30–17:00", "04/11/2026\n09:00–12:30", "05/11/2026\n13:30–17:00",
    ]
    visible, mesure = _texte_visible(ws, "K20")
    assert visible, f"K20 coupé : {mesure}"
    assert _verifier(ws, dest, groupes, 4) == []
    ws["K21"] = "03/11/2026\n13:30–16:00"
    ecarts_ = _verifier(ws, dest, groupes, 4)
    assert len(ecarts_) == 1 and "K21" in ecarts_[0], ecarts_


def _ecritures_de_l_euro(ws) -> dict[str, list[str]]:
    """Cellules de la zone d'impression qui montrent l'euro, par écriture : « préfixe » (€ 12,34) ou
    « suffixe » (12,34 €), lue dans le format de nombre d'une cellule remplie ou dans un texte."""
    cmin, rmin, cmax, rmax = _zone(ws)
    ecritures: dict[str, list[str]] = {}
    for ligne in ws.iter_rows(min_row=rmin, max_row=rmax, min_col=cmin, max_col=cmax):
        for cellule in ligne:
            if cellule.value is None:
                continue
            formule = isinstance(cellule.value, str) and cellule.value.startswith("=")
            textes = [cellule.value] if isinstance(cellule.value, str) and not formule else []
            if "€" in cellule.number_format and not textes:  # nombre ou formule : son format s'imprime
                textes.append(cellule.number_format.split(";")[0])
            for texte in textes:
                if re.search(r"€[^0#\d]*[0#\d]", texte):
                    ecritures.setdefault("préfixe", []).append(cellule.coordinate)
                if re.search(r"[0#\d][^€0#\d]*€", texte):
                    ecritures.setdefault("suffixe", []).append(cellule.coordinate)
    return ecritures


def test_t_fmt_36a_une_seule_ecriture_de_l_euro(racine_fictive):
    """T-FMT-36a — l'euro s'écrit d'une seule façon sur la page (D2) : après le nombre, comme dans la
    mention de l'indemnité forfaitaire (« 40 € », texte de l'ADR030), y compris dans les formats des taux,
    des totaux et du net à payer (garde cassée : le format comptable du gabarit écrit « € 12,34 »)."""
    _, ws, _, _ = _facture(4)
    ecritures = _ecritures_de_l_euro(ws)
    assert set(ecritures) == {"suffixe"}, ecritures
    assert {"O20", "Q20", "Q80", "E83", "C94"} <= set(ecritures["suffixe"]), ecritures


@SANS_LIBREOFFICE
def test_t_fmt_36b_une_seule_ecriture_de_l_euro_dans_le_pdf(rendu_17):
    """T-FMT-36b — dans le PDF de la facture de 17 séances, chaque « € » suit un nombre : aucun « € » isolé
    ni placé devant le montant, comme l'imprime le format comptable du gabarit."""
    _, _, fragments = rendu_17
    euros = [texte for _, _, texte in fragments if "€" in texte]
    assert euros, "aucun euro dans le PDF"
    autres = [texte for texte in euros if not re.search(r"\d\s?€", texte)]
    assert not autres, f"{len(autres)} euros hors de la forme « 12,34 € », dont {autres[:6]}"
