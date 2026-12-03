"""pcf_format.py — Module canonique de mise en forme des factures.

Source unique du format : ce module + le gabarit `facturation/assets/` > MODELE.
Toute spec visuelle ailleurs est obsolète (cf. references/FORMAT.md).

Usage : voir references/PROC00_pcf.md étape 5.2.

Gabarit (ADR015) : une mise en page unique, `PCF_facture_standard.xlsx`, vide de
toute coordonnée ; seules les informations de l'émetteur changent d'une entité à
l'autre. Une entité peut avoir son propre gabarit `PCF_facture_<ENTITE>.xlsx`,
prioritaire s'il existe.

Source des données :
- Coordonnées émetteur, destinataires : `MASTER.Coordonnées` (Type=Émetteur/Destinataire)
- SIRET, IBAN, BIC, TVA, NDA : `MASTER.Coordonnées` (Type=Info, Code=<ENTITE>)
- Aucune duplication de données dans ce module — tout est lu depuis MASTER au runtime.
  Le gabarit versionné est volontairement vide de toute coordonnée : elles sont
  injectées par apply_emetteur / apply_metadata / apply_mentions / apply_rib.

Mentions légales (ADR030) : les textes fixes du bas de facture (Total HT, Net à payer,
TVA, échéance, escompte, pénalités, indemnité de recouvrement) sont écrits par
apply_mentions, pas par le gabarit.

Où le module cherche les données (racine de données) :
1. `set_data_root(chemin)` si appelé explicitement ;
2. sinon la variable d'environnement `PCF_DATA_ROOT` ;
3. sinon le répertoire de travail courant.
La racine de données doit contenir `<ENTITE>/<ENTITE>_MASTER.xlsx`.

Entité explicite (ADR001) : toute l'API publique exige `entite=` en argument
nommé, sans valeur par défaut. Un script qui l'oublie lève une erreur au lieu
de lire en silence le MASTER d'une autre entité.
"""

import os
import re
from copy import copy as _copy
from dataclasses import dataclass
from datetime import date, time, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Optional

from openpyxl import load_workbook
from openpyxl.cell.cell import MergedCell
from openpyxl.styles import Alignment, Border, Font, Side
from openpyxl.utils import column_index_from_string, get_column_letter
from openpyxl.utils.cell import coordinate_to_tuple
from openpyxl.workbook.workbook import Workbook
from openpyxl.worksheet.page import PrintPageSetup
from openpyxl.worksheet.pagebreak import Break, RowBreak
from openpyxl.worksheet.views import SheetView
from openpyxl.worksheet.worksheet import Worksheet

try:  # API interne d'openpyxl : voir _recopier_cellules et tests/unit/test_clonage.py
    from openpyxl.styles.cell_style import StyleArray
except ImportError:  # pragma: no cover - openpyxl a déplacé la classe : copie lente mais juste
    StyleArray = None

# ──────────────────────────────────────────────────────────────────────
# Chemins
# ──────────────────────────────────────────────────────────────────────

ASSETS = Path(__file__).resolve().parent / "assets"
GABARIT_STANDARD = ASSETS / "PCF_facture_standard.xlsx"

# Code d'entité : majuscules et chiffres, 2 à 16 caractères (ex. ROSARI, KAUR).
_ENTITE_RE = re.compile(r"^[A-Z][A-Z0-9]{1,15}$")

_DATA_ROOT: Optional[Path] = None


def valider_entite(entite: str) -> str:
    """Vérifie le format d'un code d'entité et le renvoie.

    Raises:
        ValueError: si le code n'est pas en majuscules (2 à 16 caractères) ou
            s'il vaut STANDARD, réservé au gabarit commun.
    """
    if not isinstance(entite, str) or not _ENTITE_RE.match(entite):
        raise ValueError(
            f"Code d'entité invalide : {entite!r}. Attendu : majuscules et "
            "chiffres, 2 à 16 caractères (ex. ROSARI, KAUR)."
        )
    if entite == "STANDARD":
        raise ValueError("Le code d'entité STANDARD est réservé au gabarit commun.")
    return entite


def gabarit_pour(entite: str) -> Path:
    """Gabarit à utiliser pour une entité : le sien s'il existe, sinon le standard."""
    propre = ASSETS / f"PCF_facture_{valider_entite(entite)}.xlsx"
    return propre if propre.exists() else GABARIT_STANDARD


def set_data_root(chemin) -> Path:
    """Fixe la racine des données métier pour la session Python en cours.

    Args:
        chemin: dossier contenant `<ENTITE>/<ENTITE>_MASTER.xlsx`.

    Returns:
        Le chemin résolu.
    """
    global _DATA_ROOT
    _DATA_ROOT = Path(chemin).expanduser().resolve()
    _MASTER_DATA_CACHE.clear()
    return _DATA_ROOT


def get_data_root() -> Path:
    """Racine des données : set_data_root() > $PCF_DATA_ROOT > dossier courant."""
    if _DATA_ROOT is not None:
        return _DATA_ROOT
    env = os.environ.get("PCF_DATA_ROOT")
    if env:
        return Path(env).expanduser().resolve()
    return Path.cwd()

# ──────────────────────────────────────────────────────────────────────
# Cache lecture MASTER.Coordonnées (lazy loading)
# ──────────────────────────────────────────────────────────────────────

_MASTER_DATA_CACHE: dict = {}


def _master_path_for(entite: str) -> Path:
    """Retourne le chemin du MASTER de l'entité, sous la racine de données."""
    valider_entite(entite)
    return get_data_root() / entite / f"{entite}_MASTER.xlsx"


def _load_master_data(entite: str, refresh: bool = False) -> dict:
    """Charge MASTER.Coordonnées et retourne un dict structuré.

    Format :
    {
        "emetteur": {"nom": ..., "adresse_l1": ..., "adresse_l2": ..., "email": ..., "tel": ...},
        "destinataires": {
            "ABC": {...},
            "ECO": {...},
            ...
        },
        "info": {"SIRET": ..., "IBAN": ..., "BIC": ..., "TVA": ..., "NDA": ...},
    }

    Args:
        entite: "ROSARI" ou "KAUR".
        refresh: si True, force la relecture du MASTER (ignore le cache).
    """
    if not refresh and entite in _MASTER_DATA_CACHE:
        return _MASTER_DATA_CACHE[entite]

    master_path = _master_path_for(entite)
    if not master_path.exists():
        raise FileNotFoundError(
            f"MASTER introuvable : {master_path}\n"
            f"Racine de données utilisée : {get_data_root()}\n"
            "Corrige-la via set_data_root(...) ou la variable d'env PCF_DATA_ROOT."
        )

    wb = load_workbook(master_path, data_only=True)
    if "Coordonnées" not in wb.sheetnames:
        raise RuntimeError(
            f"Onglet 'Coordonnées' manquant dans {master_path.name}"
        )
    ws = wb["Coordonnées"]

    # Header attendu : Type | Code | Nom | Adresse L1 | Adresse L2 | Adresse L3 | Email | Téléphone
    data = {"emetteur": None, "destinataires": {}, "info": {}}
    for row in ws.iter_rows(min_row=2, values_only=True):
        if not row or row[0] is None:
            continue
        type_ = row[0]
        code = row[1]
        nom = row[2]
        adr_l1 = row[3]
        adr_l2 = row[4]
        adr_l3 = row[5]
        email = row[6]
        tel = row[7]

        if type_ == "Émetteur" and code == entite:
            data["emetteur"] = {
                "nom": nom or "",
                "adresse_l1": adr_l1 or "",
                "adresse_l2": adr_l2 or "",
                "email": email or "",
                "tel": tel or "",
            }
        elif type_ == "Destinataire" and code:
            # Stocker None si toutes les valeurs sont vides
            if not nom and not adr_l1 and not adr_l2 and not email:
                data["destinataires"][code] = None
            else:
                data["destinataires"][code] = {
                    "nom": nom or "",
                    "adresse_l1": adr_l1 or "",
                    "adresse_l2": adr_l2 or "",
                    "adresse_l3": adr_l3 or "",
                    "email": email or "",
                }
        elif type_ == "Info" and code == entite:
            # Info row : champ Nom contient le label (SIRET/IBAN/BIC/TVA)
            # et Adresse L1 contient la valeur
            if nom:
                data["info"][nom] = adr_l1 or ""

    if data["emetteur"] is None:
        raise RuntimeError(
            f"Pas d'émetteur '{entite}' trouvé dans {master_path.name}.Coordonnées"
        )
    required_info = {"SIRET", "IBAN", "BIC"}
    missing = required_info - set(data["info"].keys())
    if missing:
        raise RuntimeError(
            f"Info manquantes pour {entite} dans MASTER.Coordonnées : {missing}. "
            f"Attendu lignes : Type=Info, Code={entite}, Nom=SIRET/IBAN/BIC/TVA."
        )

    _MASTER_DATA_CACHE[entite] = data
    return data


# Champs sans lesquels un destinataire est incomplet : PROC00 étape 4 (raison sociale,
# adresse complète) et MASTER_SCHEMA (Adresse L1 = rue, Adresse L2 = code postal et ville).
# L'email et le pays (Adresse L3) restent facultatifs, comme dans apply_destinataire.
CHAMPS_DESTINATAIRE_OBLIGATOIRES = (
    ("nom", "Nom / Raison sociale"),
    ("adresse_l1", "Adresse L1"),
    ("adresse_l2", "Adresse L2"),
)


def champs_destinataire_manquants(dest: dict) -> list:
    """Colonnes de MASTER.Coordonnées obligatoires mais vides pour ce destinataire (FA-09).

    Returns:
        Les libellés des colonnes manquantes ; liste vide si le destinataire est complet.
    """
    return [
        libelle
        for cle, libelle in CHAMPS_DESTINATAIRE_OBLIGATOIRES
        if not str(dest.get(cle) or "").strip()
    ]


def get_destinataire(code_ecole: str, *, entite: str) -> Optional[dict]:
    """Helper public : retourne le destinataire pour une école donnée, ou None.

    Args:
        code_ecole: code école (ex. "ABC", "ECO").
        entite: "ROSARI" ou "KAUR".
    """
    data = _load_master_data(entite)
    return data["destinataires"].get(code_ecole)


def get_emetteur(*, entite: str) -> dict:
    """Helper public : retourne l'émetteur de l'entité, lu dans MASTER.Coordonnées.

    Args:
        entite: code de l'entité, obligatoire et nommé (ADR001).

    Returns:
        Une copie du dict nom, adresse_l1, adresse_l2, email, tel.
    """
    return dict(_emetteur_for(entite))


def get_nda(*, entite: str) -> str:
    """N° de déclaration d'activité de l'entité, imprimé tel quel sur la facture (ADR030).

    Lu dans `MASTER.Coordonnées`, ligne Type=Info, Code=<ENTITE>, Nom=NDA : la colonne
    Adresse L1 porte le texte complet de la mention.

    Args:
        entite: code de l'entité, obligatoire et nommé (ADR001).

    Raises:
        ValueError: si la ligne `Info` / `NDA` manque ou si son texte est vide.
    """
    nda = _load_master_data(entite)["info"].get("NDA")
    if not str(nda or "").strip():
        raise ValueError(
            f"N° de déclaration d'activité absent de MASTER.Coordonnées pour {entite} : "
            f"ajouter la ligne Info / NDA (Type=Info, Code={entite}, Nom=NDA, "
            "Adresse L1 = texte imprimé sur la facture)."
        )
    return nda


# « EI » en dernier mot du nom (ADR030) : « Prénom Nom EI », « Prénom Nom - EI ».
_EI_FINAL_RE = re.compile(r"\bEI\Z", re.IGNORECASE)


def emetteur_porte_ei(nom: str) -> bool:
    """Vrai si le nom de l'émetteur porte la mention d'entrepreneur individuel (ADR030).

    Accepté, sans tenir compte de la casse ni des espaces en début et en fin : « EI »
    comme dernier mot du nom, ou « Entrepreneur individuel » n'importe où. Refusé :
    « E.I. », « EI » collé au nom (« NOMEI ») ou placé en tête, « EIRL », « Entrepreneur » seul.
    """
    nom = str(nom or "").strip()
    return bool(_EI_FINAL_RE.search(nom)) or "entrepreneur individuel" in nom.casefold()


DELAI_ECHEANCE_PAR_DEFAUT = timedelta(days=30)


def calculer_echeance(date_emission: date, echeance: Optional[date] = None) -> date:
    """Date d'échéance imprimée sur la facture (ADR030 §4).

    Args:
        date_emission: date d'émission de la facture.
        echeance: délai du contrat ou de l'école, déjà converti en date ; None pour
            le défaut, date d'émission plus 30 jours.

    Raises:
        ValueError: si l'échéance donnée précède la date d'émission (le jour même est accepté).
    """
    if echeance is None:
        return date_emission + DELAI_ECHEANCE_PAR_DEFAUT
    if echeance < date_emission:
        raise ValueError(
            f"échéance {echeance.strftime('%d/%m/%Y')} antérieure à la date d'émission "
            f"{date_emission.strftime('%d/%m/%Y')}"
        )
    return echeance


# Plan des cellules du gabarit standard, commun à toutes les entités (ADR015).
LAYOUT_STANDARD = {
    "bandeau_row": 2,
    "emetteur_rows": (7, 11),
    "emetteur_col": 3,  # C
    "destinataire_rows": (7, 10),
    "destinataire_col": 13,  # M
    "bon_commande_row": 14,
    "bon_commande_label_col": 3,  # C
    "bon_commande_value_cols": (4, 8),  # D:H (merge)
    "contrat_row": 15,  # mêmes colonnes que le bon de commande
    "siret_label_cell": "C16",
    "siret_cell": "D16",
    "n_facture_label_cell": "C17",
    "n_facture_cell": "D17",
    "table_header_row": 19,
    "cours_first_row": 20,
    "cours_last_row": 79,  # 60 rows
    "cols_table": {
        "ecole": 3,    # C (merge C:D)
        "promo": 5,    # E (merge E:F)
        "libelle": 7,  # G (merge G:J)
        "date": 11,    # K (merge K:L)
        "heures": 13,  # M (merge M:N)
        "taux": 15,    # O (merge O:P)
        "total": 17,   # Q (merge Q:R)
    },
    "total_row": 80,
    # Mentions légales (ADR030), écrites par apply_mentions en colonne C. Au-delà de
    # 60 séances, elles descendent d'autant que les lignes insérées par place_sessions.
    "mentions_col": 3,  # C
    "mentions_fin_courte": 7,  # G : échéance, escompte (fusion C:G du gabarit)
    "mentions_fin_longue": 18,  # R : TVA, pénalités, indemnité, sur la largeur de la facture (F-27)
    "net_a_payer_row": 83,  # libellé C83:D83, montant E83:F83
    "ancienne_asterisque_row": 84,  # « *Montant non assujetti… », vidée
    "tva_row": 85,
    "nda_row": 86,
    "echeance_row": 91,
    "escompte_row": 92,
    "penalites_row": 93,
    "indemnite_row": 94,
    "rib_iban_cell": "D88",
    "rib_bic_cell": "D89",
    "derniere_ligne_utile": 94,  # dernière mention légale, bas du cadre de page
    "hauteur_ligne_cours": 46.5,  # lignes insérées au-delà de 60 séances
    # Cadre de page et zone d'impression des factures envoyées le 25/11/2026 (F-27, ADR037) : colonnes
    # B à S, de la ligne 1 à la ligne sous la dernière mention.
    "cadre_cols": (2, 19),  # B:S
}

LAYOUT_ROSARI = LAYOUT_STANDARD  # nom historique, conservé pour les scripts existants

# Plans propres à une entité dont le gabarit diffère du standard (aucun pour l'instant).
LAYOUTS: dict = {}

THIN = Side(style="thin", color="000000")

# Textes des mentions légales (ADR030), au mot près.
MENTION_TOTAL_HT = "Total HT"
MENTION_NET_A_PAYER = "Net à payer :"
MENTION_TVA = "TVA non applicable, article 293 B du Code général des impôts."
MENTION_ESCOMPTE = "Pas d'escompte en cas de paiement anticipé."
MENTION_PENALITES = (
    "Pénalités de retard : trois fois le taux d'intérêt légal, exigibles dès le "
    "lendemain de l'échéance, sans rappel préalable."
)
MENTION_INDEMNITE = (
    "Indemnité forfaitaire pour frais de recouvrement en cas de retard de paiement : 40 €."
)
LIBELLE_CONTRAT = "N° de contrat :"
# Suivi de la référence, dans la seule cellule C14, comme sur les factures envoyées (F-27, ADR037 D2).
LIBELLE_BON_COMMANDE = "N° de commande :"

# Mise en page (F-18, F-27).
# Police du gabarit, nommée sur toute police posée par le module : une police sans nom sort
# dans la police par défaut de LibreOffice (Cambria sous Windows), pas en Calibri.
POLICE = "Calibri"
# Colonne des libellés C14 à C17 : « N° de Facture : » et « N° de contrat : » tiennent en Calibri 18 pt
# gras sans déborder sur leur valeur en D (largeur du gabarit et des factures envoyées : 19,57, qui les
# coupait).
LARGEUR_COLONNE_LIBELLES = 29.0
# Largeurs d'Adrian, reprises de ses factures envoyées le 25/11/2026 (F-27) ; les autres colonnes gardent
# celles du gabarit.
LARGEURS_COLONNES = {"B": 6.3, "D": 7.0, "F": 4.7, "I": 4.7, "J": 8.6, "P": 10.1, "S": 5.6}
# En-tête du tableau (ligne 19) renvoyé à la ligne : « Taux Horaire HT » y tient sur trois lignes.
HAUTEUR_ENTETE_TABLEAU = 75.0
# Marges des factures envoyées (pouces), page centrée horizontalement.
MARGES_LATERALES, MARGES_HAUT_BAS = 0.25, 0.5
TRAIT_CADRE = Side(style="medium", color="000000")  # cadre de page B:S
# Une seule écriture de l'euro sur la page (ADR037 D2) : après le nombre, comme dans la mention de
# l'indemnité forfaitaire (« 40 € », texte de l'ADR030) ; le gabarit écrit « € 60,00 » (format comptable).
FORMAT_EUROS = '#,##0.00\\ "€"'
# Corps des mentions du bas de facture (TVA, déclaration d'activité, escompte, pénalités,
# indemnité) : 15 pt, pour 6 pt imprimés au moins (10 pt dans le gabarit, 4,2 pt imprimés).
CORPS_MENTIONS = 15
# Papier A4, portrait : sans format déclaré, LibreOffice prend celui de la machine (Letter en
# anglais américain), et la longueur d'une page changerait d'un poste à l'autre.
PAPIER_A4 = 9
A4_POINTS = (595.28, 841.89)  # largeur, hauteur
# Conversion des largeurs de colonne (police par défaut Calibri 11) : 7 px par unité, 64 px pour
# une colonne sans largeur déclarée ; 1 px = 0,75 pt.
_PX_PAR_UNITE_DE_LARGEUR = 7
_PX_COLONNE_PAR_DEFAUT = 64
# Échelle d'impression la plus petite (F-27) : celle des factures de F-18, ajustées en largeur sur
# les colonnes A à R (0,44 à 0,46) ; les mentions de 15 pt y restent à 6,6 pt imprimés. La largeur
# des factures envoyées (B à S) donne une échelle d'environ 0,6 ajustée en largeur, qui ferait passer
# la facture pilote sur deux pages.
# - Une facture qui tient sur une page à cette échelle ou plus grande est ajustée à une page, en
#   largeur et en hauteur : LibreOffice la réduit en hauteur au besoin.
# - Au-delà, elle s'imprime à cette échelle fixe, centrée, un peu plus étroite que la page :
#   ajustée en largeur, 40 séances prendraient trois pages (deux en F-18, T-FMT-11).
ECHELLE_MIN = 0.44
# Hauteur d'une page estimée par le module : elle sous-estime d'environ 5 % la page réelle de
# LibreOffice (mesuré le 25/11/2026), et les hauteurs automatiques (en-tête du tableau,
# références) ne sont qu'estimées. Au-delà d'une page, chaque page n'est remplie qu'à 95 % de
# l'estimation : une marge d'environ 10 % sur la page réelle, pour qu'aucun saut automatique ne
# s'ajoute aux sauts manuels.
REMPLISSAGE_MAX_PAGE = 0.95
# Au-delà d'une page, la dernière garde au moins ces lignes de cours au-dessus du total.
MIN_LIGNES_AVEC_TOTAL = 3

# ──────────────────────────────────────────────────────────────────────
# Helpers internes
# ──────────────────────────────────────────────────────────────────────


def _police(**attributs) -> Font:
    """Police du module, toujours nommée (POLICE)."""
    return Font(name=POLICE, **attributs)


def _set_if_not_merged(ws: Worksheet, row: int, col: int, value):
    """Écrit value si la cell n'est pas une MergedCell continuation."""
    cell = ws.cell(row=row, column=col)
    if not isinstance(cell, MergedCell):
        cell.value = value


def _unmerge_in_range(
    ws: Worksheet, rmin: int, rmax: int, cmin: int = 1, cmax: int = 30
):
    """Démerge toutes les plages incluses dans la zone."""
    to_remove = []
    for mr in list(ws.merged_cells.ranges):
        if (
            mr.min_row >= rmin
            and mr.max_row <= rmax
            and mr.min_col >= cmin
            and mr.max_col <= cmax
        ):
            to_remove.append(str(mr))
    for mr_str in to_remove:
        try:
            ws.unmerge_cells(mr_str)
        except Exception:
            pass


def _frame_box(ws: Worksheet, rmin: int, rmax: int, cmin: int, cmax: int):
    """Trace un encadré propre : cadre extérieur fin, aucun trait horizontal interne.

    Le template DOR001 d'origine porte des bordures résiduelles au milieu des
    encadrés émetteur/destinataire (la zone faisait 3 lignes avant d'être
    étendue à 5). Sans ce nettoyage, un trait traverse l'encadré.
    """
    # Note : les bordures sont assignables sur les MergedCell (contrairement
    # aux valeurs), il faut donc parcourir toute la zone et pas seulement les
    # cellules d'ancrage, sinon le cadre droit manque sur les zones fusionnées.
    for r in range(rmin, rmax + 1):
        for c in range(cmin, cmax + 1):
            cell = ws.cell(row=r, column=c)
            cell.border = Border(
                top=THIN if r == rmin else None,
                bottom=THIN if r == rmax else None,
                left=THIN if c == cmin else None,
                right=THIN if c == cmax else None,
            )


# ──────────────────────────────────────────────────────────────────────
# Clonage du gabarit
# ──────────────────────────────────────────────────────────────────────

# Valeurs immuables, partageables d'un clone à l'autre ; les autres sont copiées.
_VALEURS_SIMPLES = (str, int, float, bool, date, time, timedelta)

# Mise en page : tous les attributs sauf `id`, qui pointe vers les réglages d'imprimante
# du fichier source et n'aurait pas de cible dans le classeur de destination.
_ATTRIBUTS_MISE_EN_PAGE = tuple(a for a in PrintPageSetup.__attrs__ if a != "id")

# Vue de la feuille : tout l'affichage, sauf la sélection d'onglet. Reprise, `tabSelected`
# ferait grouper par Excel la facture avec l'onglet actif du classeur de l'école.
_ATTRIBUTS_VUE = tuple(a for a in SheetView.__attrs__ if a not in ("tabSelected", "workbookViewId"))

# Objets de feuille recopiés tels quels (copie profonde : openpyxl les resérialise).
_OBJETS_FEUILLE = (
    "sheet_format", "sheet_properties", "page_margins", "print_options", "HeaderFooter", "protection",
)


@dataclass(frozen=True)
class _StyleGabarit:
    """Un style de cellule du gabarit, décrit par les objets publics d'openpyxl."""

    font: object
    fill: object
    border: object
    alignment: object
    protection: object
    number_format: str
    quote_prefix: bool
    pivot_button: bool

    def poser_sur(self, cellule) -> None:
        cellule.font = _copy(self.font)
        cellule.fill = _copy(self.fill)
        cellule.border = _copy(self.border)
        cellule.alignment = _copy(self.alignment)
        cellule.protection = _copy(self.protection)
        cellule.number_format = self.number_format
        cellule.quotePrefix = self.quote_prefix
        cellule.pivotButton = self.pivot_button


@dataclass(frozen=True)
class _PlanGabarit:
    """Tout ce que le clonage recopie de la feuille MODELE.

    cellules : (ligne, colonne, valeur, indice dans `styles`, ou -1 sans style).
    colonnes : (lettre, largeur, masquée, niveau de plan), une entrée par colonne.
    lignes   : (numéro, hauteur, masquée, niveau de plan).
    fusions  : plages fusionnées, au format « A1:B2 ».
    feuille  : mise en page, impression et affichage de la feuille.
    """

    cellules: tuple
    styles: tuple
    colonnes: tuple
    lignes: tuple
    fusions: tuple
    feuille: dict


# Plans déjà lus : (chemin résolu, date de modification en ns, taille) -> plan.
_PLANS_GABARIT: dict[tuple[str, int, int], _PlanGabarit] = {}


def _plan_gabarit(template_path: Path) -> _PlanGabarit:
    """Plan du gabarit, relu seulement si le fichier a changé depuis la dernière lecture.

    La lecture du classeur (~0,8 s pour le gabarit standard) n'est ainsi payée qu'une
    fois par processus, même quand plusieurs factures sont produites d'affilée.
    """
    chemin = Path(template_path).resolve()
    etat = chemin.stat()
    cle = (str(chemin), etat.st_mtime_ns, etat.st_size)
    plan = _PLANS_GABARIT.get(cle)
    if plan is None:
        for perimee in [k for k in _PLANS_GABARIT if k[0] == cle[0]]:
            del _PLANS_GABARIT[perimee]
        plan = _PLANS_GABARIT[cle] = _lire_plan_gabarit(chemin)
    return plan


def _refuser_le_non_recopiable(src_ws: Worksheet) -> None:
    """Lève ValueError si la feuille MODELE porte un élément que le clonage ne recopie pas.

    Mieux vaut une erreur à la génération qu'une facture qui perd en silence une mise en
    forme conditionnelle, une liste de validation ou une image ajoutée au gabarit.
    """
    absents = []
    if len(src_ws.conditional_formatting):
        absents.append("mise en forme conditionnelle")
    if src_ws.data_validations.dataValidation:
        absents.append("validation des données")
    if getattr(src_ws, "_images", None) or getattr(src_ws, "_charts", None):
        absents.append("image ou graphique")
    if src_ws.tables:
        absents.append("tableau structuré")
    if absents:
        raise ValueError(
            "Le gabarit contient des éléments que le clonage ne sait pas recopier : "
            f"{', '.join(absents)}. Les retirer du gabarit ou étendre _lire_plan_gabarit."
        )


def _plages_sans_onglet(zone: Optional[str]) -> tuple:
    """« 'MODELE'!$A$1:$R$93 » -> (« $A$1:$R$93 », ), pour la réappliquer à un autre onglet."""
    if not zone:
        return ()
    return tuple(plage.rsplit("!", 1)[-1] for plage in zone.split(","))


def _lire_plan_gabarit(chemin: Path) -> _PlanGabarit:
    """Lit la feuille MODELE et en tire le plan de clonage (voir _PlanGabarit)."""
    src_wb = load_workbook(chemin)
    if "MODELE" not in src_wb.sheetnames:
        raise ValueError(
            f"Le gabarit {chemin.name} n'a pas d'onglet MODELE "
            f"(onglets présents : {', '.join(src_wb.sheetnames)})."
        )
    src = src_wb["MODELE"]
    _refuser_le_non_recopiable(src)

    styles: list[_StyleGabarit] = []
    indice_par_style: dict[int, int] = {}
    cellules = []
    for row in src.iter_rows():
        for cell in row:
            # Avant le tri des cellules vides : un commentaire peut porter sur l'une d'elles.
            if cell.comment is not None or cell.hyperlink is not None:
                raise ValueError(
                    f"Cellule {cell.coordinate} du gabarit : commentaire ou lien hypertexte, "
                    "que le clonage ne sait pas recopier."
                )
            if cell.value is None and not cell.has_style:
                continue
            indice = -1
            if cell.has_style:
                # style_id : index du style dans les tables du gabarit, identique pour deux
                # cellules de même style. Un style n'est donc décrit qu'une fois.
                connu = indice_par_style.get(cell.style_id)
                if connu is None:
                    if cell.style != "Normal":
                        raise ValueError(
                            f"Cellule {cell.coordinate} du gabarit : style nommé « {cell.style} », "
                            "que le clonage ne sait pas recopier (seul « Normal » est pris en charge)."
                        )
                    connu = indice_par_style[cell.style_id] = len(styles)
                    styles.append(_StyleGabarit(
                        font=_copy(cell.font), fill=_copy(cell.fill), border=_copy(cell.border),
                        alignment=_copy(cell.alignment), protection=_copy(cell.protection),
                        number_format=cell.number_format, quote_prefix=bool(cell.quotePrefix),
                        pivot_button=bool(cell.pivotButton),
                    ))
                indice = connu
            cellules.append((cell.row, cell.column, cell.value, indice))

    colonnes = []
    for lettre, dim in src.column_dimensions.items():
        if not (dim.width or dim.hidden or dim.outlineLevel):
            continue
        debut = dim.min or column_index_from_string(lettre)
        # Une dimension peut couvrir plusieurs colonnes (<col min="3" max="5">) : chacune
        # reçoit la largeur, sinon seule la première la garderait dans le clone.
        for c in range(debut, (dim.max or debut) + 1):
            colonnes.append((get_column_letter(c), dim.width, bool(dim.hidden), dim.outlineLevel or 0))

    lignes = tuple(
        (r, dim.height, bool(dim.hidden), dim.outlineLevel or 0)
        for r, dim in src.row_dimensions.items()
        if dim.height or dim.hidden or dim.outlineLevel
    )

    feuille = {
        "objets": {nom: _copy(getattr(src, nom)) for nom in _OBJETS_FEUILLE},
        "page_setup": tuple(
            (nom, getattr(src.page_setup, nom))
            for nom in _ATTRIBUTS_MISE_EN_PAGE if getattr(src.page_setup, nom) is not None
        ),
        "vue": tuple(
            (nom, getattr(src.sheet_view, nom))
            for nom in _ATTRIBUTS_VUE if getattr(src.sheet_view, nom) is not None
        ),
        "freeze_panes": src.freeze_panes,
        "zone_impression": _plages_sans_onglet(src.print_area),
        "titres_lignes": src.print_title_rows,
        "titres_colonnes": src.print_title_cols,
    }
    return _PlanGabarit(
        cellules=tuple(cellules), styles=tuple(styles), colonnes=tuple(colonnes), lignes=lignes,
        fusions=tuple(sorted(str(plage) for plage in src.merged_cells.ranges)), feuille=feuille,
    )


def _recopier_cellules(plan: _PlanGabarit, ws: Worksheet) -> None:
    """Valeurs et styles des cellules.

    Le gabarit compte ~26 800 cellules stylées pour une soixantaine de styles. Chaque style
    est posé attribut par attribut sur sa première cellule ; les suivantes reçoivent une
    copie de son tableau d'index (`_style`, structure interne d'openpyxl), ce qui évite
    ~27 000 recherches dans les tables de styles du classeur. Ce contrat est vérifié par
    tests/unit/test_clonage.py et openpyxl est épinglé en 3.1.x ; si la structure change
    malgré tout, la copie repasse d'elle-même par la voie publique, plus lente mais juste.
    """
    index_poses: list = [None] * len(plan.styles)
    rapide = StyleArray is not None
    for ligne, colonne, valeur, indice in plan.cellules:
        if valeur is not None and not isinstance(valeur, _VALEURS_SIMPLES):
            valeur = _copy(valeur)
        cellule = ws.cell(row=ligne, column=colonne, value=valeur)
        if indice < 0:
            continue
        deja = index_poses[indice]
        if deja is not None:
            # Copie obligatoire : openpyxl modifie ce tableau en place quand on change
            # ensuite le style d'une cellule ; partagé, il changerait toutes ses voisines.
            cellule._style = _copy(deja)
            continue
        plan.styles[indice].poser_sur(cellule)
        if rapide:
            index = getattr(cellule, "_style", None)
            if isinstance(index, StyleArray):
                index_poses[indice] = _copy(index)
            else:
                rapide = False


def _recopier_dimensions(plan: _PlanGabarit, ws: Worksheet) -> None:
    """Largeurs, hauteurs, lignes et colonnes masquées ou groupées."""
    for lettre, largeur, masquee, niveau in plan.colonnes:
        dim = ws.column_dimensions[lettre]
        if largeur:
            dim.width = largeur
        if masquee:
            dim.hidden = True
        if niveau:
            dim.outlineLevel = niveau
    for numero, hauteur, masquee, niveau in plan.lignes:
        dim = ws.row_dimensions[numero]
        if hauteur:
            dim.height = hauteur
        if masquee:
            dim.hidden = True
        if niveau:
            dim.outlineLevel = niveau


def _recopier_fusions(plan: _PlanGabarit, ws: Worksheet) -> None:
    """Fusions du gabarit. Une fusion qui ne passe pas arrête la génération.

    Une fusion manquante casse l'en-tête de la facture (bloc destinataire, bon de
    commande) sans que rien ne le signale : on vérifie donc aussi, après coup, que
    chaque plage du gabarit figure bien dans l'onglet. openpyxl ignore en effet sans
    erreur une plage incluse dans une autre déjà fusionnée.
    """
    for plage in plan.fusions:
        try:
            ws.merge_cells(plage)
        except Exception as exc:  # openpyxl lève ValueError ou TypeError selon le défaut
            raise ValueError(
                f"Fusion {plage} du gabarit impossible à recopier dans l'onglet « {ws.title} » : {exc}"
            ) from exc
    recopiees = {str(plage) for plage in ws.merged_cells.ranges}
    manquantes = [plage for plage in plan.fusions if plage not in recopiees]
    if manquantes:
        raise ValueError(
            f"Fusions du gabarit absentes de l'onglet « {ws.title} » après la copie "
            f"(plages qui se chevauchent dans le gabarit ?) : {', '.join(manquantes)}"
        )


def _recopier_mise_en_page(plan: _PlanGabarit, ws: Worksheet) -> None:
    """Mise en page, marges, impression, en-têtes et pieds, protection, vue, volets."""
    feuille = plan.feuille
    # sheet_properties d'abord : il porte l'option « ajuster à la page » de page_setup.
    for nom, objet in feuille["objets"].items():
        setattr(ws, nom, _copy(objet))
    for nom, valeur in feuille["page_setup"]:
        setattr(ws.page_setup, nom, valeur)
    for nom, valeur in feuille["vue"]:
        setattr(ws.sheet_view, nom, valeur)
    if feuille["freeze_panes"]:
        ws.freeze_panes = feuille["freeze_panes"]
    if feuille["zone_impression"]:
        ws.print_area = list(feuille["zone_impression"])
    if feuille["titres_lignes"]:
        ws.print_title_rows = feuille["titres_lignes"]
    if feuille["titres_colonnes"]:
        ws.print_title_cols = feuille["titres_colonnes"]


def _xworkbook_clone_modele(
    template_path: Path, dst_wb: Workbook, new_name: str
) -> Worksheet:
    """Recopie la feuille MODELE du gabarit dans un nouvel onglet de dst_wb.

    Repris à l'identique : valeurs, styles complets (police, remplissage, bordure,
    alignement, protection, format de nombre, préfixe texte), largeurs et hauteurs, lignes
    et colonnes masquées ou groupées, fusions, mise en page, marges, options d'impression,
    en-têtes et pieds de page, protection de la feuille, affichage, volets figés, zone et
    titres d'impression. Ce que le clonage ne sait pas recopier (mise en forme
    conditionnelle, validations, images, commentaires, styles nommés autres que
    « Normal ») provoque une ValueError plutôt qu'une perte silencieuse.

    Le gabarit n'est relu sur le disque que s'il a changé (voir _plan_gabarit).
    """
    plan = _plan_gabarit(template_path)
    new_ws = dst_wb.create_sheet(new_name)
    _recopier_cellules(plan, new_ws)
    _recopier_dimensions(plan, new_ws)
    _recopier_fusions(plan, new_ws)
    _recopier_mise_en_page(plan, new_ws)
    return new_ws


def _titre_facture(date_emission: date) -> str:
    """Texte du bandeau (B2), écrit par apply_metadata et contrôlé par verifier_facture."""
    return f"FACTURE\nDate d'émission: {date_emission.strftime('%d/%m/%Y')}"


def _texte_jour(seance: tuple):
    """Colonne Jour d'une séance (date, heures, taux[, horaire]) : sa date ; avec un horaire, le texte
    « JJ/MM/AAAA » et l'horaire à la ligne (F-27, ADR037 D2). Écrit par place_sessions et contrôlé par
    verifier_facture."""
    horaire = seance[3] if len(seance) > 3 else None
    return f"{seance[0]:%d/%m/%Y}\n{horaire}" if horaire else seance[0]


def _texte_echeance(echeance: date) -> str:
    """Ligne d'échéance, écrite par apply_mentions et contrôlée par verifier_facture."""
    return f"Échéance : {echeance.strftime('%d/%m/%Y')}"


def _decalage(ws: Worksheet, layout: dict) -> int:
    """Lignes insérées par place_sessions au-delà des 60 lignes de cours (0 sinon).

    place_sessions insère les lignes juste avant le total et y réécrit la formule
    `=SUM(Q<première ligne>:R<ligne au-dessus>)` : la ligne qui porte cette formule
    donne le décalage de tout ce qui suit (total, mentions, zone d'impression).

    Raises:
        RuntimeError: si la formule du total est introuvable sous le tableau.
    """
    col = layout["cols_table"]["total"]
    debut = (
        f"=SUM({get_column_letter(col)}{layout['cours_first_row']}:"
        f"{get_column_letter(col + 1)}"
    )
    for r in range(layout["total_row"], ws.max_row + 1):
        if ws.cell(row=r, column=col).value == f"{debut}{r - 1})":
            return r - layout["total_row"]
    raise RuntimeError(
        f"Formule du total introuvable en colonne {get_column_letter(col)} à partir de la "
        f"ligne {layout['total_row']} : la facture ne vient pas du gabarit."
    )


def _fusionner_ligne(ws: Worksheet, row: int, cmin: int, cmax: int):
    """Fusionne row sur les colonnes cmin à cmax, après avoir retiré les fusions qu'elles contiennent."""
    _unmerge_in_range(ws, row, row, cmin, cmax)
    ws.merge_cells(start_row=row, start_column=cmin, end_row=row, end_column=cmax)


def _ecrire_reference(ws: Worksheet, layout: dict, row: int, libelle: str, valeur: str):
    """Ligne de référence (bon de commande, contrat) : libellé en C, valeur fusionnée sur D:H.

    Libellé et valeur prennent la police du libellé « N° de Facture ».
    """
    label_col = layout["bon_commande_label_col"]
    vmin, vmax = layout["bon_commande_value_cols"]

    modele = ws[layout["n_facture_label_cell"]]
    for col, texte in ((label_col, libelle), (vmin, valeur)):
        cell = ws.cell(row=row, column=col)
        cell.value = texte
        cell.font = _copy(modele.font)
        cell.alignment = _copy(modele.alignment)

    _fusionner_ligne(ws, row, vmin, vmax)
    # Hauteur auto : la ligne fait 14.25pt dans le template, illisible en 18pt
    ws.row_dimensions[row].height = None


def _zone_impression(ws: Worksheet, layout: dict):
    """Zone d'impression des factures envoyées : colonnes du cadre (B:S), de la ligne 1 à la ligne sous
    la dernière mention légale, décalage compris."""
    cmin, cmax = (get_column_letter(c) for c in layout["cadre_cols"])
    derniere_ligne = layout["derniere_ligne_utile"] + _decalage(ws, layout) + 1
    ws.print_area = f"{cmin}1:{cmax}{derniere_ligne}"


def _modifier_bordure(cell, **cotes):
    """Remplace les côtés nommés de la bordure de cell (top, bottom, left, right), garde les autres."""
    bordure = _copy(cell.border)
    for cote, trait in cotes.items():
        setattr(bordure, cote, trait)
    cell.border = bordure


def _hauteur_ligne(ws: Worksheet, r: int) -> float:
    """Hauteur imprimée d'une ligne, en points : 0 si masquée ; estimée si elle est automatique.

    Une hauteur automatique (aucune hauteur déclarée) est estimée d'après le plus grand corps
    de police de la ligne et ses retours à la ligne explicites : 1,3 × corps par ligne de texte.
    """
    dim = ws.row_dimensions[r] if r in ws.row_dimensions else None
    if dim is not None and dim.hidden:
        return 0.0
    if dim is not None and dim.height is not None:
        return float(dim.height)
    besoin = 15.0  # hauteur par défaut du gabarit
    for c in range(1, ws.max_column + 1):
        cell = ws._cells.get((r, c))  # sans créer de cellule vide
        if cell is None or cell.value is None or isinstance(cell, MergedCell):
            continue
        lignes = str(cell.value).count("\n") + 1 if cell.alignment.wrap_text else 1
        besoin = max(besoin, 1.3 * (cell.font.sz or 11) * lignes)
    return besoin


_INTERLIGNE = 1.25  # hauteur d'une ligne de texte, en multiple du corps
_MARGE_CELLULE_PX = 3  # marge intérieure d'une cellule, de chaque côté


def _largeur_texte_px(texte: str, taille: float, gras: bool) -> float:
    """Largeur estimée d'un texte en Calibri, en pixels, volontairement large.

    0,62 em par majuscule, 0,52 em par autre caractère, 0,23 em par espace, +3 % en gras.
    """
    em = sum(0.23 if car == " " else 0.62 if car.isupper() else 0.52 for car in texte)
    return em * (1.03 if gras else 1.0) * taille * 96 / 72


def _nb_lignes_de_texte(texte: str, *, taille: float, gras: bool, place_px: float) -> int:
    """Nombre de lignes d'un texte renvoyé à la ligne mot par mot dans place_px pixels.

    Chaque retour à la ligne du texte ouvre une nouvelle ligne.
    """
    espace = _largeur_texte_px(" ", taille, gras)
    total = 0
    for paragraphe in str(texte).split("\n"):
        lignes, courante = 1, 0.0
        for mot in paragraphe.split():
            largeur = _largeur_texte_px(mot, taille, gras)
            if courante and courante + espace + largeur > place_px:
                lignes += 1
                courante = 0.0
            if largeur > place_px:  # mot plus long que la place : coupé sur plusieurs lignes
                lignes += int(largeur // place_px)
                largeur %= place_px
            courante += (espace if courante else 0.0) + largeur
        total += lignes
    return total


def _rehausser_pour_le_texte(ws: Worksheet, rmin: int, rmax: int, cmin: int, cmax: int):
    """Rehausse les lignes visibles de rmin à rmax si le texte de la cellule (rmin, cmin), renvoyé
    à la ligne sur les colonnes cmin à cmax, n'y tient pas ; le surplus est réparti entre elles."""
    cell = ws.cell(row=rmin, column=cmin)
    if cell.value is None:
        return
    taille = cell.font.sz or 11
    place = sum(_largeurs_colonnes_px(ws, cmax)[cmin - 1:cmax]) - 2 * _MARGE_CELLULE_PX
    n_lignes = _nb_lignes_de_texte(str(cell.value), taille=taille, gras=bool(cell.font.b), place_px=place)
    besoin = n_lignes * taille * _INTERLIGNE + 4
    lignes = [r for r in range(rmin, rmax + 1) if _hauteur_ligne(ws, r) > 0]
    hauteur = sum(_hauteur_ligne(ws, r) for r in lignes)
    if lignes and hauteur < besoin:
        surplus = (besoin - hauteur) / len(lignes)
        for r in lignes:
            ws.row_dimensions[r].height = _hauteur_ligne(ws, r) + surplus


def _largeurs_colonnes_px(ws: Worksheet, derniere_col: int) -> list:
    """Largeur imprimée (px) des colonnes 1 à derniere_col ; 0 pour une colonne masquée.

    Lit les dimensions déclarées sans en créer : demander `ws.column_dimensions[lettre]` pour
    une colonne non déclarée la créerait avec la largeur par défaut d'openpyxl (13), qui
    élargirait la colonne au prochain enregistrement.
    """
    largeurs = [float(_PX_COLONNE_PAR_DEFAUT)] * derniere_col
    for dim in ws.column_dimensions.values():
        # min et max ne sont renseignés qu'à la lecture d'un fichier ou à l'enregistrement.
        debut = dim.min or column_index_from_string(dim.index)
        fin = dim.max or debut
        for col in range(max(debut, 1), min(fin, derniere_col) + 1):
            if dim.hidden:
                largeurs[col - 1] = 0.0
            elif dim.width:
                largeurs[col - 1] = dim.width * _PX_PAR_UNITE_DE_LARGEUR
    return largeurs


def _capacite_page(ws: Worksheet) -> float:
    """Hauteur de feuille (pt) qu'une page A4 reçoit à l'échelle ECHELLE_MIN : sa hauteur utile
    divisée par l'échelle."""
    marges = ws.page_margins
    return (A4_POINTS[1] - 72 * ((marges.top or 0) + (marges.bottom or 0))) / ECHELLE_MIN


def _plan_de_pages(ws: Worksheet, layout: dict, decalage: int) -> list:
    """Lignes après lesquelles placer un saut de page manuel ; liste vide si tout tient sur une page.

    Une page : la facture estimée tient sur une page à l'échelle ECHELLE_MIN. Sinon, les pages,
    imprimées à cette échelle, sont remplies à REMPLISSAGE_MAX_PAGE et les sauts ne tombent
    qu'entre deux lignes de cours : le haut de facture reste sur la première page, le bloc du bas
    (de « Total HT » à l'indemnité) reste entier sur la dernière, avec au moins
    MIN_LIGNES_AVEC_TOTAL lignes de cours au-dessus de lui. Les pages suivantes répètent l'en-tête
    du tableau (apply_print_setup), compté dans leur hauteur.
    """
    hauteur_page = _capacite_page(ws)
    entete = layout["table_header_row"]
    total_row = layout["total_row"] + decalage
    haut = sum(_hauteur_ligne(ws, r) for r in range(1, entete + 1))
    titre = _hauteur_ligne(ws, entete)
    bas = sum(  # jusqu'à la ligne sous la dernière mention, bas de la zone d'impression
        _hauteur_ligne(ws, r)
        for r in range(total_row, layout["derniere_ligne_utile"] + decalage + 2)
    )
    lignes = [
        (r, h)
        for r in range(layout["cours_first_row"], total_row)
        if (h := _hauteur_ligne(ws, r)) > 0
    ]
    if haut + sum(h for _, h in lignes) + bas <= hauteur_page:
        return []

    capacite = hauteur_page * REMPLISSAGE_MAX_PAGE
    sauts, sur_la_page, rempli = [], [], haut
    for r, h in lignes:
        if sur_la_page and rempli + h > capacite:
            sauts.append(sur_la_page[-1])
            sur_la_page, rempli = [], titre
        sur_la_page.append(r)
        rempli += h
    if rempli + bas > capacite:
        sauts.append(sur_la_page[-1])  # le bloc du bas ne tient pas : il part sur une nouvelle page
    if sauts:
        # La dernière page garde au moins MIN_LIGNES_AVEC_TOTAL lignes de cours au-dessus du
        # total : sinon, le dernier saut remonte d'autant, sans vider la page précédente.
        rangs = [r for r, _ in lignes]
        i = rangs.index(sauts[-1])
        manque = MIN_LIGNES_AVEC_TOTAL - (len(rangs) - 1 - i)
        if manque > 0:
            precedent = rangs.index(sauts[-2]) if len(sauts) > 1 else -1
            sauts[-1] = rangs[max(precedent + 1, i - manque)]
    return sauts


def _scinder_fusions(ws: Worksheet, layout: dict, saut: int, decalage: int):
    """Coupe au saut de page les fusions du tableau qui le chevauchent (école, promotion, libellé).

    Sans cela, le texte d'une fusion à cheval sur deux pages est tranché par le saut. Chaque
    morceau reprend le texte et tout le style de la fusion d'origine, bordures comprises, et le
    tableau est fermé par un trait de part et d'autre du saut.

    La cellule d'ancrage du second morceau reçoit le style avant la fusion : openpyxl donne aux
    cellules du bord d'une fusion les bordures de son ancrage, et une cellule recréée par le
    défusionnement n'en a aucune (bord gauche du tableau et séparateurs perdus sous le saut).
    """
    cols = layout["cols_table"]
    cmin, cmax = cols["ecole"], cols["total"] + 1
    rmin, rmax = layout["cours_first_row"], layout["total_row"] + decalage - 1
    for mr in list(ws.merged_cells.ranges):
        if not (mr.min_row <= saut < mr.max_row and mr.min_col >= cmin and mr.max_col <= cmax
                and mr.min_row >= rmin and mr.max_row <= rmax):
            continue
        haut, bas, gauche, droite = mr.min_row, mr.max_row, mr.min_col, mr.max_col
        ws.unmerge_cells(str(mr))
        source, suite = ws.cell(row=haut, column=gauche), ws.cell(row=saut + 1, column=gauche)
        suite._style = _copy(source._style)
        suite.value = source.value
        ws.merge_cells(start_row=haut, start_column=gauche, end_row=saut, end_column=droite)
        ws.merge_cells(start_row=saut + 1, start_column=gauche, end_row=bas, end_column=droite)
        _rehausser_pour_le_texte(ws, haut, saut, gauche, droite)
        _rehausser_pour_le_texte(ws, saut + 1, bas, gauche, droite)
    for c in range(cmin, cmax + 1):
        _modifier_bordure(ws.cell(row=saut, column=c), bottom=THIN)
        _modifier_bordure(ws.cell(row=saut + 1, column=c), top=THIN)


def _tracer_cadre_de_page(ws: Worksheet, layout: dict, decalage: int):
    """Cadre de page des factures envoyées (F-27, ADR037 D1) : trait moyen à gauche de B et à droite de
    S sur toute la hauteur, du bandeau à la dernière mention, en haut du bandeau et sous la dernière
    mention.

    Le gabarit porte ce cadre, mais interrompu des lignes 27 à 79 depuis son extension à 60 lignes de
    cours, et absent des lignes insérées au-delà de 60 séances : il est retracé en entier. F-18 le
    retirait ; Adrian l'a repris sur ses factures du 25/11/2026.
    """
    cmin, cmax = layout["cadre_cols"]
    haut = layout["bandeau_row"]
    bas = layout["derniere_ligne_utile"] + decalage
    for r in range(haut, bas + 1):
        _modifier_bordure(ws.cell(row=r, column=cmin), left=TRAIT_CADRE)
        _modifier_bordure(ws.cell(row=r, column=cmax), right=TRAIT_CADRE)
    for c in range(cmin, cmax + 1):
        _modifier_bordure(ws.cell(row=haut, column=c), top=TRAIT_CADRE)
        _modifier_bordure(ws.cell(row=bas, column=c), bottom=TRAIT_CADRE)


# Clés du relevé situées sous le tableau, donc décalées au-delà de 60 séances.
_CLES_DU_BAS = (
    "total_formule", "iban", "bic", "echeance", "nda", "total_libelle", "net_a_payer_libelle",
    "net_a_payer_formule", "tva", "escompte", "penalites", "indemnite",
)


def _releve(ws: Worksheet, layout: dict, decalage: int) -> dict:
    """Cellules clés de la facture, le bas de facture lu avec le décalage donné."""
    cols = layout["cols_table"]
    rmin_em, _ = layout["emetteur_rows"]
    rmin_dest, _ = layout["destinataire_rows"]
    col_mentions = layout["mentions_col"]
    total_row = layout["total_row"] + decalage

    def mention(cle: str, col: int = col_mentions):
        return ws.cell(row=layout[cle] + decalage, column=col).value

    def decale(coord: str):
        r, c = coordinate_to_tuple(coord)
        return ws.cell(row=r + decalage, column=c).value

    return {
        "titre": ws.cell(row=layout["bandeau_row"], column=2).value,
        "emetteur_nom": ws.cell(row=rmin_em, column=layout["emetteur_col"]).value,
        "destinataire_nom": ws.cell(
            row=rmin_dest, column=layout["destinataire_col"]
        ).value,
        "n_facture": ws[layout["n_facture_cell"]].value,
        "siret": ws[layout["siret_cell"]].value,
        "ecole": ws.cell(row=layout["cours_first_row"], column=cols["ecole"]).value,
        "premier_libelle": ws.cell(
            row=layout["cours_first_row"], column=cols["libelle"]
        ).value,
        "total_formule": ws.cell(row=total_row, column=cols["total"]).value,
        "iban": decale(layout["rib_iban_cell"]),
        "bic": decale(layout["rib_bic_cell"]),
        "echeance": mention("echeance_row"),
        "nda": mention("nda_row"),
        "contrat": ws.cell(
            row=layout["contrat_row"], column=layout["bon_commande_value_cols"][0]
        ).value,
        "contrat_libelle": ws.cell(
            row=layout["contrat_row"], column=layout["bon_commande_label_col"]
        ).value,
        # F-17 (§ 8.1) : bon de commande, et les lignes d'adresse sous le nom du destinataire.
        # « N° de commande : <réf> » dans la seule cellule du libellé depuis F-27 (ADR037 D2).
        "bon_commande": ws.cell(
            row=layout["bon_commande_row"], column=layout["bon_commande_label_col"]
        ).value,
        "destinataire_adresse": [
            ws.cell(row=r, column=layout["destinataire_col"]).value
            for r in range(rmin_dest + 1, layout["destinataire_rows"][1] + 1)
        ],
        "total_libelle": ws.cell(row=total_row, column=cols["taux"]).value,
        "net_a_payer_libelle": mention("net_a_payer_row"),
        "net_a_payer_formule": mention("net_a_payer_row", col_mentions + 2),
        "tva": mention("tva_row"),
        "escompte": mention("escompte_row"),
        "penalites": mention("penalites_row"),
        "indemnite": mention("indemnite_row"),
    }


def _layout_for(entite: str) -> dict:
    """Plan des cellules de l'entité : le sien s'il est déclaré, sinon le standard."""
    return LAYOUTS.get(valider_entite(entite), LAYOUT_STANDARD)


def _emetteur_for(entite: str) -> dict:
    """Retourne l'émetteur lu depuis MASTER.Coordonnées."""
    return _load_master_data(entite)["emetteur"]


def _rib_for(entite: str) -> dict:
    """Retourne {IBAN, BIC} lu depuis MASTER.Coordonnées (Type=Info)."""
    info = _load_master_data(entite)["info"]
    return {"IBAN": info["IBAN"], "BIC": info["BIC"]}


def _siret_for(entite: str) -> str:
    """Retourne le SIRET lu depuis MASTER.Coordonnées (Type=Info)."""
    return _load_master_data(entite)["info"]["SIRET"]


# ──────────────────────────────────────────────────────────────────────
# API publique
# ──────────────────────────────────────────────────────────────────────


def clone_template(
    dst_wb: Workbook, sheet_name: str, *, entite: str
) -> Worksheet:
    """Charge MODELE depuis le template de l'entité et le copie dans dst_wb.

    Args:
        dst_wb: workbook de destination (doit déjà exister, peut être vide ou avoir d'autres sheets).
        sheet_name: nom de la nouvelle feuille (ex. "R_ABC001 Mars 2026").
        entite: code de l'entité (ex. "ROSARI").

    Returns:
        Le nouveau worksheet, prêt à recevoir les données via les autres fonctions.
    """
    gabarit = gabarit_pour(entite)
    if not gabarit.exists():
        raise FileNotFoundError(
            f"Gabarit introuvable : {gabarit}. "
            "Le régénérer avec scripts/build_template.py."
        )
    return _xworkbook_clone_modele(gabarit, dst_wb, sheet_name)


def apply_emetteur(ws: Worksheet, *, entite: str):
    """Re-écrit l'émetteur dans le bloc col C (ROSARI) ou équivalent.

    Idempotent : peut être appelé sur un template déjà rempli.

    Args:
        ws: worksheet cible (créé via clone_template).
        entite: "ROSARI" ou "KAUR".
    """
    layout = _layout_for(entite)
    emetteur = _emetteur_for(entite)
    rmin, rmax = layout["emetteur_rows"]
    col = layout["emetteur_col"]

    lignes = [
        emetteur["nom"],
        emetteur["adresse_l1"],
        emetteur["adresse_l2"],
        emetteur["email"],
        emetteur["tel"],
    ]
    for i, valeur in enumerate(lignes):
        r = rmin + i
        _set_if_not_merged(ws, r, col, valeur)
        cell = ws.cell(row=r, column=col)
        if not isinstance(cell, MergedCell):
            if i == 0:
                cell.font = _police(bold=True, size=12)
            # Réduire pour ajuster : une ligne longue reste entière dans l'encadré (F-18).
            cell.alignment = Alignment(horizontal="center", vertical="center", shrink_to_fit=True)

    _frame_box(ws, rmin, rmax, col, col + 2)


def _lignes_destinataire(dest: Optional[dict]) -> list:
    """Lignes du destinataire, dans l'ordre de l'encadré : nom, adresse L1, ville et pays sur une
    même ligne (la zone n'offre que 4 lignes), email ; les lignes vides sont omises.

    Partagée par `apply_destinataire` (écriture) et `verifier_facture` (contrôle, F-17 § 8.1) :
    ce qui est contrôlé est exactement ce qui est écrit. `dest=None` donne une liste vide.
    """
    if dest is None:
        return []
    ville = dest.get("adresse_l2", "")
    pays = dest.get("adresse_l3", "")
    if pays:
        ville = f"{ville}, {pays}" if ville else pays
    return [
        v
        for v in (
            dest.get("nom", ""),
            dest.get("adresse_l1", ""),
            ville,
            dest.get("email", ""),
        )
        if v
    ]


def apply_destinataire(
    ws: Worksheet, dest: Optional[dict], *, entite: str
):
    """Écrit le destinataire ou vide la zone si dest=None.

    Si dest=None : vide les valeurs (l'encadré reste, c'est un placeholder).
    Si dest=dict : écrit nom, adresse_l1, adresse_l2 (+ l3), email.

    Le template fusionne M7:P8 (le nom sur 2 lignes), ce qui faisait tomber la
    1re ligne d'adresse dans une MergedCell et la supprimait silencieusement.
    On démerge donc la zone et on refusionne une plage par ligne, pour disposer
    d'autant de slots que de lignes d'adresse.

    Args:
        ws: worksheet cible.
        dest: dict avec keys nom/adresse_l1/adresse_l2/adresse_l3/email, ou None.
        entite: "ROSARI" ou "KAUR".

    dest dict structure :
        {"nom": str, "adresse_l1": str, "adresse_l2": str,
         "adresse_l3": str (optional), "email": str (optional)}
    """
    layout = _layout_for(entite)
    rmin, rmax = layout["destinataire_rows"]
    col = layout["destinataire_col"]
    col_end = col + 3  # M:P

    # Normaliser la zone : une plage fusionnée par ligne
    _unmerge_in_range(ws, rmin, rmax, col, col_end)
    for r in range(rmin, rmax + 1):
        ws.merge_cells(
            start_row=r, start_column=col, end_row=r, end_column=col_end
        )
        ws.cell(row=r, column=col).value = None

    _frame_box(ws, rmin, rmax, col, col_end)

    if dest is None:
        # Encadré vide conservé comme placeholder
        return

    lignes = _lignes_destinataire(dest)
    if len(lignes) > rmax - rmin + 1:
        raise RuntimeError(
            f"Destinataire à {len(lignes)} lignes pour une zone de "
            f"{rmax - rmin + 1} lignes (rows {rmin}-{rmax})."
        )

    for i, valeur in enumerate(lignes):
        r = rmin + i
        cell = ws.cell(row=r, column=col)
        cell.value = valeur
        cell.font = _police(bold=True, size=12) if i == 0 else _police(size=11)
        # Rien n'est coupé (F-18) : une ligne d'adresse longue est réduite pour tenir ; la
        # dénomination juridique, souvent longue, passe à la ligne sans perdre son corps, et
        # sa ligne est rehaussée d'autant.
        cell.alignment = Alignment(
            horizontal="center", vertical="center", wrap_text=i == 0, shrink_to_fit=i > 0
        )
    if lignes:
        place = sum(_largeurs_colonnes_px(ws, col_end)[col - 1:col_end]) - 2 * _MARGE_CELLULE_PX
        n_lignes = _nb_lignes_de_texte(lignes[0], taille=12, gras=True, place_px=place)
        if n_lignes > 1:
            dim = ws.row_dimensions[rmin]
            dim.height = max(dim.height or 0, n_lignes * 12 * _INTERLIGNE + 4)


def apply_metadata(
    ws: Worksheet,
    n_facture: str,
    date_emission: date,
    *,
    entite: str,
    ref_bon_commande: Optional[str] = None,
    ref_contrat: Optional[str] = None,
):
    """Écrit titre row 2 + Bon de commande row 14 + Contrat row 15 + SIRET D16 + N° Facture D17.

    Args:
        ws: worksheet cible.
        n_facture: ex. "R_ABC001".
        date_emission: date d'émission de la facture.
        entite: "ROSARI" ou "KAUR".
        ref_bon_commande: réf. du bon de commande client (ex. "BC-EXEMPLE-0001").
            Si None, la ligne n'est pas écrite. Obligatoire pour une école dont
            la comptabilité rapproche facture et bon de commande.
        ref_contrat: n° du contrat (ex. "CT-EXEMPLE-0001"), sur sa propre ligne (ADR030 §3).
            Si None, la ligne 15 reste entièrement vide.
    """
    layout = _layout_for(entite)
    siret = _siret_for(entite)

    _set_if_not_merged(ws, layout["bandeau_row"], 2, _titre_facture(date_emission))

    # Largeurs des factures envoyées (F-27), posées avant place_sessions qui en dépend (hauteurs des
    # libellés, colonnes Jour masquées) ; les libellés C14 à C17 tiennent entiers dans C (F-18).
    label_col = layout["bon_commande_label_col"]
    dim = ws.column_dimensions[get_column_letter(label_col)]
    dim.width = max(dim.width or 0, LARGEUR_COLONNE_LIBELLES)
    for lettre, largeur in LARGEURS_COLONNES.items():
        ws.column_dimensions[lettre].width = largeur
    # En-tête du tableau renvoyé à la ligne, sur la hauteur des factures envoyées.
    entete = layout["table_header_row"]
    ws.row_dimensions[entete].height = HAUTEUR_ENTETE_TABLEAU
    for c in range(layout["cols_table"]["ecole"], layout["cols_table"]["total"] + 2):
        cell = ws.cell(row=entete, column=c)
        if not isinstance(cell, MergedCell):
            alignement = _copy(cell.alignment)
            alignement.wrap_text = True
            cell.alignment = alignement

    ws[layout["siret_label_cell"]] = "N° SIRET :"
    ws[layout["siret_cell"]] = siret

    ws[layout["n_facture_label_cell"]] = "N° de Facture :"
    ws[layout["n_facture_cell"]] = n_facture

    if ref_bon_commande:
        # « N° de commande : <réf> » dans la seule cellule du libellé, sans fusion (F-27, ADR037 D2) : le
        # texte déborde sur les cellules vides à sa droite.
        cell = ws.cell(row=layout["bon_commande_row"], column=label_col)
        cell.value = f"{LIBELLE_BON_COMMANDE} {ref_bon_commande}"
        cell.font = _copy(ws[layout["n_facture_label_cell"]].font)
        cell.alignment = _copy(ws[layout["n_facture_label_cell"]].alignment)
        ws.row_dimensions[layout["bon_commande_row"]].height = None  # 14,25 pt dans le gabarit : texte en 18 pt
    if ref_contrat:
        _ecrire_reference(ws, layout, layout["contrat_row"], LIBELLE_CONTRAT, ref_contrat)


def _inserer_lignes_de_cours(ws: Worksheet, layout: dict, last_row: int, n_extra: int):
    """Insère n_extra lignes de cours sous last_row, en gardant intact tout ce qui est en dessous.

    `insert_rows` d'openpyxl déplace les cellules (valeurs et styles) mais ni les fusions, ni les
    hauteurs de ligne : les fusions sous le tableau (total, net à payer, RIB, mentions) sont
    donc retirées avant l'insertion puis reposées décalées, et les hauteurs recopiées décalées.
    Les lignes insérées reprennent le style (bordures, polices) de la dernière ligne de cours.
    """
    fusions_dessous = [
        (mr.min_row, mr.min_col, mr.max_row, mr.max_col)
        for mr in ws.merged_cells.ranges
        if mr.min_row > last_row
    ]
    for haut, gauche, bas, droite in fusions_dessous:
        ws.unmerge_cells(start_row=haut, start_column=gauche, end_row=bas, end_column=droite)
    dims_dessous = {r: dim for r, dim in ws.row_dimensions.items() if r > last_row}
    for r in dims_dessous:
        del ws.row_dimensions[r]

    ws.insert_rows(last_row + 1, n_extra)

    for r, dim in dims_dessous.items():
        dim.index = r + n_extra
        ws.row_dimensions[r + n_extra] = dim
    for haut, gauche, bas, droite in fusions_dessous:
        ws.merge_cells(
            start_row=haut + n_extra, start_column=gauche, end_row=bas + n_extra, end_column=droite
        )
    derniere_col = layout["cols_table"]["total"] + 1
    for r in range(last_row + 1, last_row + n_extra + 1):
        ws.row_dimensions[r].height = layout["hauteur_ligne_cours"]
        ws.row_dimensions[r].hidden = False
        for c in range(1, derniere_col + 1):
            modele = ws.cell(row=last_row, column=c)
            if modele.has_style:
                ws.cell(row=r, column=c)._style = _copy(modele._style)


def place_sessions(
    ws: Worksheet,
    ecole_name: str,
    groups: list,
    *,
    entite: str,
    masquer_jour: bool = False,
):
    """Place sessions groupées avec merges Promotion/Libellé/Jour/Heures/Taux/Total.

    Args:
        ws: worksheet cible (template cloné).
        ecole_name: nom de l'école pour la colonne ECOLE (ex. "ÉCOLE FICTIVE B").
        groups: list of (promotion: str, libelle: str, sessions: list).
            Chaque session = (date: date | datetime, heures: float, taux: float), suivie de son
            horaire facultatif (str, ex. "14:00–16:15"), imprimé sous la date (F-27, ADR037 D2).
        entite: "ROSARI" ou "KAUR".
        masquer_jour: masque les colonnes Jour (K:L). À activer quand la facture
            agrège un volume horaire sans séance datée (ex. une école facturée à
            1 ligne par UE de bon de commande). La date reste saisie, simplement
            non imprimée.

    Comportement :
        - Démerge la zone cours du template
        - Vide les valeurs cours
        - Place chaque session : date, heures, taux, formule total
        - Applique merges : Promotion E:F par groupe, Libellé G:J par sous-groupe,
          ECOLE C:D global sur les rows utilisées
        - Si nb_sessions < 60 : masque les rows excédentaires (jamais delete)
        - Si nb_sessions > 60 : insert_rows pour étendre, avec démerge préalable
    """
    layout = _layout_for(entite)
    cols = layout["cols_table"]
    first_row = layout["cours_first_row"]
    last_row = layout["cours_last_row"]
    capacity = last_row - first_row + 1  # 60 rows

    # Aplatir les groupes
    flat = []
    libelle_subranges = []
    promo_ranges = []
    cur_row = first_row
    last_promo = None
    promo_start = None
    for promo, libelle, sessions in groups:
        libelle_start = cur_row
        for sess in sessions:
            flat.append((promo, libelle, _texte_jour(sess), *sess[1:3]))
            cur_row += 1
        libelle_end = cur_row - 1
        libelle_subranges.append((libelle, libelle_start, libelle_end))
        if promo != last_promo:
            if last_promo is not None:
                promo_ranges.append(
                    (last_promo, promo_start, libelle_start - 1)
                )
            last_promo = promo
            promo_start = libelle_start
    if last_promo is not None:
        promo_ranges.append((last_promo, promo_start, cur_row - 1))

    n_sessions = len(flat)
    last_session_row = first_row + n_sessions - 1
    # Formats de nombre appliqués à toutes les lignes de cours (F-18) : le gabarit ne les porte que sur
    # les 7 premières. Heures : celui de la première ligne ; taux et totaux : l'euro après le nombre (F-27).
    formats = {
        cols["heures"]: ws.cell(row=first_row, column=cols["heures"]).number_format,
        cols["taux"]: FORMAT_EUROS,
        cols["total"]: FORMAT_EUROS,
    }

    # Extension dynamique si > capacity
    if n_sessions > capacity:
        n_extra = n_sessions - capacity
        _inserer_lignes_de_cours(ws, layout, last_row, n_extra)
        last_row += n_extra
        total_row = layout["total_row"] + n_extra
        lettre_total = get_column_letter(cols["total"])
        ws.cell(row=total_row, column=cols["total"]).value = (
            f"=SUM({lettre_total}{first_row}:{get_column_letter(cols['total'] + 1)}{last_row})"
        )

    # Démerger zone cours actuelle (rows first_row à last_row, cols 3-18)
    # Important : démerger AUSSI la merge ECOLE globale C20:D79 si présente
    _unmerge_in_range(ws, first_row, last_row, 3, 18)

    # Vider toutes les valeurs cours
    for r in range(first_row, last_row + 1):
        for c in range(3, 19):
            cell = ws.cell(row=r, column=c)
            if not isinstance(cell, MergedCell):
                cell.value = None

    # Re-merger pattern uniforme
    for r in range(first_row, last_row + 1):
        ws.merge_cells(start_row=r, start_column=cols["promo"], end_row=r, end_column=cols["promo"] + 1)
        ws.merge_cells(start_row=r, start_column=cols["libelle"], end_row=r, end_column=cols["libelle"] + 3)
        ws.merge_cells(start_row=r, start_column=cols["date"], end_row=r, end_column=cols["date"] + 1)
        ws.merge_cells(start_row=r, start_column=cols["heures"], end_row=r, end_column=cols["heures"] + 1)
        ws.merge_cells(start_row=r, start_column=cols["taux"], end_row=r, end_column=cols["taux"] + 1)
        ws.merge_cells(start_row=r, start_column=cols["total"], end_row=r, end_column=cols["total"] + 1)

    # ECOLE merge global C:D sur toutes les rows utilisées (et pas plus)
    if n_sessions > 0:
        ws.merge_cells(
            start_row=first_row,
            start_column=cols["ecole"],
            end_row=last_session_row,
            end_column=cols["ecole"] + 1,
        )

    # Placer chaque session
    for i, (promo, libelle, d, heures, taux) in enumerate(flat):
        r = first_row + i

        # Date col K (mergée K:L), avec l'horaire du créneau en dessous s'il est donné (texte)
        cd = ws.cell(row=r, column=cols["date"])
        cd.value = d
        cd.number_format = "DD/MM/YYYY"
        cd.font = _police(size=14)
        cd.alignment = Alignment(horizontal="center", vertical="center", wrap_text=isinstance(d, str))

        # Heures col M (mergée M:N)
        ch = ws.cell(row=r, column=cols["heures"])
        ch.value = heures
        ch.font = _police(size=14)
        ch.alignment = Alignment(horizontal="center", vertical="center")

        # Taux col O (mergée O:P)
        ct = ws.cell(row=r, column=cols["taux"])
        ct.value = taux
        ct.font = _police(size=14)
        ct.alignment = Alignment(horizontal="center", vertical="center")

        # Total col Q (mergée Q:R) — formule
        col_taux_letter = chr(64 + cols["taux"])
        col_heures_letter = chr(64 + cols["heures"])
        cq = ws.cell(row=r, column=cols["total"])
        cq.value = f"={col_taux_letter}{r}*{col_heures_letter}{r}"
        cq.font = _police(size=14)
        cq.alignment = Alignment(horizontal="center", vertical="center")

    for r in range(first_row, last_row + 1):
        for c, format_nombre in formats.items():
            ws.cell(row=r, column=c).number_format = format_nombre

    # ECOLE valeur en C20
    if n_sessions > 0:
        ce = ws.cell(row=first_row, column=cols["ecole"])
        ce.value = ecole_name
        ce.font = _police(bold=True, size=18)
        ce.alignment = Alignment(
            horizontal="center", vertical="center", wrap_text=True
        )

    # Promotion + Libellé valeurs (avec merges multi-rows si group >= 2)
    # Note : on a fait les merges 1-row par défaut. Pour les groupes multi-rows,
    # on démerge les rows correspondantes et on re-merge multi-row.
    for promo, ps, pe in promo_ranges:
        if pe > ps:
            # Multi-row : démerger les rows individuelles, re-merger multi-row
            for r in range(ps, pe + 1):
                for mr in list(ws.merged_cells.ranges):
                    if (
                        mr.min_row == r
                        and mr.max_row == r
                        and mr.min_col == cols["promo"]
                        and mr.max_col == cols["promo"] + 1
                    ):
                        ws.unmerge_cells(str(mr))
                        break
            ws.merge_cells(
                start_row=ps,
                start_column=cols["promo"],
                end_row=pe,
                end_column=cols["promo"] + 1,
            )
        cell = ws.cell(row=ps, column=cols["promo"])
        cell.value = promo
        cell.font = _police(size=16)
        cell.alignment = Alignment(
            horizontal="center", vertical="center", wrap_text=True
        )

    for libelle, ls, le in libelle_subranges:
        if le > ls:
            for r in range(ls, le + 1):
                for mr in list(ws.merged_cells.ranges):
                    if (
                        mr.min_row == r
                        and mr.max_row == r
                        and mr.min_col == cols["libelle"]
                        and mr.max_col == cols["libelle"] + 3
                    ):
                        ws.unmerge_cells(str(mr))
                        break
            ws.merge_cells(
                start_row=ls,
                start_column=cols["libelle"],
                end_row=le,
                end_column=cols["libelle"] + 3,
            )
        cell = ws.cell(row=ls, column=cols["libelle"])
        cell.value = libelle
        cell.font = _police(size=14)
        cell.alignment = Alignment(
            horizontal="center", vertical="center", wrap_text=True
        )

    # Masquer rows excédentaires (jamais delete)
    for r in range(last_session_row + 1, last_row + 1):
        ws.row_dimensions[r].hidden = True

    if masquer_jour:
        # La largeur des colonnes Jour passe au libellé : le tableau garde sa largeur, donc la
        # facture son échelle d'impression et sa pagination (F-18).
        largeurs = _largeurs_colonnes_px(ws, cols["date"] + 1)
        liberee = largeurs[cols["date"] - 1] + largeurs[cols["date"]]
        dim = ws.column_dimensions[get_column_letter(cols["libelle"] + 3)]
        dim.width = (dim.width or 0) + liberee / _PX_PAR_UNITE_DE_LARGEUR
        for c in (cols["date"], cols["date"] + 1):
            ws.column_dimensions[get_column_letter(c)].hidden = True

    # Rien n'est coupé (F-18) : un libellé, une promotion ou un nom d'école trop long pour les
    # lignes de son groupe les rehausse.
    if n_sessions > 0:
        groupes_fusionnes = [(first_row, last_session_row, cols["ecole"], cols["ecole"] + 1)]
        groupes_fusionnes += [(ps, pe, cols["promo"], cols["promo"] + 1) for _, ps, pe in promo_ranges]
        groupes_fusionnes += [(ls, le, cols["libelle"], cols["libelle"] + 3) for _, ls, le in libelle_subranges]
        groupes_fusionnes += [
            (first_row + i, first_row + i, cols["date"], cols["date"] + 1)
            for i, (_, _, jour, _, _) in enumerate(flat) if isinstance(jour, str)  # date et horaire(s)
        ]
        for rmin, rmax, cmin, cmax in groupes_fusionnes:
            _rehausser_pour_le_texte(ws, rmin, rmax, cmin, cmax)


def apply_mentions(
    ws: Worksheet,
    *,
    entite: str,
    date_emission: date,
    echeance: Optional[date] = None,
):
    """Écrit les totaux et les mentions légales du bas de facture (ADR030, F-24).

    À appeler après place_sessions : au-delà de 60 séances, les lignes insérées
    décalent d'autant le total, les mentions et la zone d'impression.

    Écrit (plan du gabarit standard, sans décalage) : « Total HT » en O80 ; « Net à
    payer : » en C83, avec en E83 la formule qui reprend le total ; C84 vidée ; la
    mention de TVA en C85 ; le n° de déclaration d'activité en C86 ; l'échéance en
    C91 ; escompte, pénalités et indemnité forfaitaire en C92, C93 et C94.

    Args:
        ws: worksheet cible.
        entite: code de l'entité, qui fixe le MASTER où lire `Info` / `NDA`.
        date_emission: date d'émission de la facture.
        echeance: délai du contrat ou de l'école ; None pour la date d'émission plus 30 jours.

    Raises:
        ValueError: `Info` / `NDA` absent du MASTER, ou échéance antérieure à la date
            d'émission. Rien n'est écrit dans ce cas.
    """
    layout = _layout_for(entite)
    # Les données obligatoires sont lues avant toute écriture : en cas d'erreur, l'onglet reste intact.
    nda = get_nda(entite=entite)
    texte_echeance = _texte_echeance(calculer_echeance(date_emission, echeance))
    decalage = _decalage(ws, layout)
    cols = layout["cols_table"]
    col = layout["mentions_col"]
    courte, longue = layout["mentions_fin_courte"], layout["mentions_fin_longue"]
    total_row = layout["total_row"] + decalage

    def ligne(cle: str) -> int:
        return layout[cle] + decalage

    ws.cell(row=total_row, column=cols["taux"]).value = MENTION_TOTAL_HT

    net = ligne("net_a_payer_row")
    _fusionner_ligne(ws, net, col, col + 1)
    _fusionner_ligne(ws, net, col + 2, col + 3)
    ws.cell(row=net, column=col).value = MENTION_NET_A_PAYER
    ws.cell(row=net, column=col + 2).value = f"={get_column_letter(cols['total'])}{total_row}"
    for montant in (ws.cell(row=total_row, column=cols["total"]), ws.cell(row=net, column=col + 2)):
        montant.number_format = FORMAT_EUROS  # une seule écriture de l'euro (F-27)

    # Vidée ; sa ligne garde la hauteur des factures envoyées (F-27).
    ws.cell(row=ligne("ancienne_asterisque_row"), column=col).value = None

    # L'échéance garde la police du gabarit (18 pt gras).
    r = ligne("echeance_row")
    _fusionner_ligne(ws, r, col, courte)
    ws.cell(row=r, column=col).value = texte_echeance

    # Les autres mentions s'impriment en CORPS_MENTIONS (F-18) ; chaque ligne garde la hauteur des
    # factures envoyées, rehaussée si son texte, renvoyé à la ligne s'il ne tient pas sur une seule, la
    # dépasse (F-27). Le NDA n'est pas fusionné : un texte officiel déborde jusqu'au bord du tableau,
    # et n'est fusionné sur toute la largeur, pour passer à la ligne, que s'il est plus long qu'elle.
    bord_droit = cols["total"] + 1
    largeurs = _largeurs_colonnes_px(ws, bord_droit)
    for cle, texte, col_fin in (
        ("tva_row", MENTION_TVA, longue),
        ("nda_row", nda, None),
        ("escompte_row", MENTION_ESCOMPTE, courte),
        ("penalites_row", MENTION_PENALITES, longue),
        ("indemnite_row", MENTION_INDEMNITE, longue),
    ):
        r = ligne(cle)
        fin = col_fin or bord_droit
        place = sum(largeurs[col - 1:fin]) - 2 * _MARGE_CELLULE_PX
        n_lignes = _nb_lignes_de_texte(texte, taille=CORPS_MENTIONS, gras=False, place_px=place)
        if col_fin is not None or n_lignes > 1:
            _fusionner_ligne(ws, r, col, fin)
        cell = ws.cell(row=r, column=col)
        cell.value = texte
        cell.font = _police(size=CORPS_MENTIONS)
        cell.alignment = Alignment(horizontal="left", vertical="center", wrap_text=n_lignes > 1)
        dim = ws.row_dimensions[r]
        dim.height = max(dim.height or 0, n_lignes * CORPS_MENTIONS * _INTERLIGNE + 2)

    _zone_impression(ws, layout)


def apply_print_setup(ws: Worksheet, *, entite: str):
    """Fige la mise en page : A4 portrait, pagination maîtrisée (F-18), cadre, marges et zone
    d'impression des factures envoyées (F-27).

    La zone d'impression couvre les colonnes B à S, de la ligne 1 à la ligne sous la dernière
    mention légale, décalée comme elle au-delà de 60 séances ; marges de 0,25 pouce à gauche et à
    droite, 0,5 en haut et en bas, page centrée horizontalement. Le cadre de page B:S est retracé
    sur toute la hauteur.

    Pagination : une facture qui tient sur une page à l'échelle ECHELLE_MIN ou plus (la facture
    pilote) est ajustée à une page, en largeur comme en hauteur. Au-delà, elle s'imprime à
    l'échelle ECHELLE_MIN et des sauts de page manuels (`ws.row_breaks`) sont posés entre deux
    lignes de cours, jamais dans le bloc du bas ; chaque page suivante répète l'en-tête du
    tableau, et les fusions coupées par un saut (école, promotion, libellé) sont scindées pour
    que leur texte figure sur chaque page.

    À appeler en dernier, après place_sessions et apply_mentions.

    Args:
        ws: worksheet cible.
        entite: "ROSARI" ou "KAUR".
    """
    layout = _layout_for(entite)
    decalage = _decalage(ws, layout)
    ws.page_setup.orientation = "portrait"
    ws.page_setup.paperSize = PAPIER_A4
    ws.page_setup.fitToWidth = 1
    # Marges et centrage des factures envoyées (F-27).
    marges = ws.page_margins
    marges.left = marges.right = MARGES_LATERALES
    marges.top = marges.bottom = MARGES_HAUT_BAS
    ws.print_options.horizontalCentered = True
    _zone_impression(ws, layout)
    _tracer_cadre_de_page(ws, layout, decalage)

    ws.row_breaks = RowBreak()
    sauts = _plan_de_pages(ws, layout, decalage)
    # Ajusté à une page de large et de haut s'il n'y a pas de saut ; sinon à l'échelle fixe
    # ECHELLE_MIN, car un ajustement à N pages fait ignorer les sauts manuels (LibreOffice comme
    # Excel), et l'ajustement en largeur ajouterait des pages (F-27).
    ws.page_setup.fitToHeight = 0 if sauts else 1
    ws.sheet_properties.pageSetUpPr.fitToPage = not sauts
    ws.page_setup.scale = round(100 * ECHELLE_MIN) if sauts else None
    for saut in sauts:
        _scinder_fusions(ws, layout, saut, decalage)
        ws.row_breaks.append(Break(id=saut))
    if sauts:
        entete = layout["table_header_row"]
        ws.print_title_rows = f"{entete}:{entete}"


def apply_rib(ws: Worksheet, *, entite: str):
    """Re-écrit IBAN/BIC dans les cells du template (idempotent).

    Au-delà de 60 séances, les cellules descendent d'autant que les lignes insérées.

    Args:
        ws: worksheet cible.
        entite: "ROSARI" ou "KAUR".
    """
    layout = _layout_for(entite)
    rib = _rib_for(entite)
    decalage = _decalage(ws, layout)
    for cle, valeur in (("rib_iban_cell", rib["IBAN"]), ("rib_bic_cell", rib["BIC"])):
        r, c = coordinate_to_tuple(layout[cle])
        cell = ws.cell(row=r + decalage, column=c)
        cell.value = valeur
        if cle == "rib_iban_cell":
            # L'IBAN réduit sa police pour tenir dans sa fusion, comme sur les factures envoyées (F-27).
            alignement = _copy(cell.alignment)
            alignement.shrink_to_fit, alignement.wrap_text = True, False
            cell.alignment = alignement


def post_mortem(ws: Worksheet, *, entite: str) -> dict:
    """Retourne les cellules clés pour vérification après écriture.

    Au-delà de 60 séances, le bas de facture est relu aux lignes décalées : le décalage est
    celui de la formule du total (voir `_decalage`). Si cette formule est introuvable, le bas
    de facture ne peut pas être situé : ses clés valent None, sans lever d'erreur, et
    verifier_facture signale l'écart.

    Args:
        ws: worksheet à inspecter.
        entite: "ROSARI" ou "KAUR".

    Returns:
        dict avec : titre, emetteur_nom, destinataire_nom, n_facture, siret,
                    ecole, premier_libelle, total_formule, iban, bic,
                    echeance (texte de la ligne), nda, contrat, bon_commande,
                    destinataire_adresse (lignes sous le nom, liste), et les textes fixes :
                    contrat_libelle, total_libelle,
                    net_a_payer_libelle, net_a_payer_formule, tva, escompte, penalites,
                    indemnite.
    """
    layout = _layout_for(entite)
    try:
        return _releve(ws, layout, _decalage(ws, layout))
    except RuntimeError:  # formule du total introuvable
        releve = _releve(ws, layout, 0)
        return {cle: None if cle in _CLES_DU_BAS else valeur for cle, valeur in releve.items()}


def verifier_facture(
    ws: Worksheet,
    *,
    entite: str,
    n_facture: str,
    date_emission: date,
    dest: Optional[dict],
    ecole_name: str,
    groups: list,
    echeance: Optional[date] = None,
    ref_contrat: Optional[str] = None,
    ref_bon_commande: Optional[str] = None,
) -> list:
    """Compare les cellules relues d'une facture aux valeurs attendues (PCF étape 7.3, FA-12).

    Contrôle les cellules du post-mortem et, ligne par ligne, la date, les heures, le
    taux et la formule du total (`=O20*M20`, T-FMT-28) de chaque séance. Les valeurs attendues viennent des mêmes sources que
    l'écriture : la spec (numéro, date, échéance, contrat, bon de commande, séances) et
    MASTER.Coordonnées (émetteur, SIRET, IBAN, BIC, NDA). L'échéance, le NDA, la ligne de
    contrat et celle du bon de commande sont toujours contrôlées : sans `echeance`,
    l'échéance attendue est la date d'émission plus 30 jours ; sans `ref_contrat` (ou sans
    `ref_bon_commande`), la ligne doit être vide. Les lignes d'adresse du destinataire, sous
    son nom, sont contrôlées une à une (`_lignes_destinataire`, partagée avec l'écriture,
    F-17). Les textes fixes du bas de facture (Total HT, Net à payer et sa formule, TVA,
    escompte, pénalités, indemnité) sont contrôlés aussi (F-18).

    Sous la dernière séance, les lignes de cours jusqu'au total sont dans la plage du `=SUM`
    du total : une valeur parasite y fausserait le montant sans changer aucune séance. Elle
    est signalée avec sa ligne (F-17, T-FMT-27).

    Le bas de facture est relu là où il doit être d'après le nombre de séances : au-delà de 60,
    il descend d'autant de lignes. Une formule de total altérée est donc signalée comme un écart,
    au lieu de fausser la lecture des cellules suivantes.

    Args:
        ws: onglet de la facture, de préférence relu depuis le fichier écrit.
        entite: code de l'entité.
        n_facture, date_emission, dest, ecole_name, groups: ceux passés à
            apply_metadata, apply_destinataire et place_sessions.
        echeance, ref_contrat, ref_bon_commande: ceux passés à apply_mentions et
            apply_metadata.

    Returns:
        Une ligne « ERREUR sur cellule … : attendu …, trouvé … » par écart ; liste vide
        si la facture est conforme.

    Raises:
        ValueError: `Info` / `NDA` absent du MASTER, ou échéance antérieure à l'émission.
    """
    layout = _layout_for(entite)
    cols = layout["cols_table"]
    donnees = _load_master_data(entite)
    seances = [seance for _, _, sessions in groups for seance in sessions]
    capacite = layout["cours_last_row"] - layout["cours_first_row"] + 1
    decalage = max(0, len(seances) - capacite)
    pm = _releve(ws, layout, decalage)
    lettre_total = get_column_letter(cols["total"])
    lettre_total_fin = get_column_letter(cols["total"] + 1)
    rmin_dest, rmax_dest = layout["destinataire_rows"]
    adresse = _lignes_destinataire(dest)[1:]
    adresse += [None] * (rmax_dest - rmin_dest - len(adresse))

    attendu = {
        "titre": _titre_facture(date_emission),
        "emetteur_nom": donnees["emetteur"]["nom"],
        "destinataire_nom": dest["nom"] if dest else None,
        "n_facture": n_facture,
        "siret": donnees["info"]["SIRET"],
        "ecole": ecole_name,
        "premier_libelle": groups[0][1] if groups else None,
        "total_formule": (
            f"=SUM({lettre_total}{layout['cours_first_row']}:"
            f"{lettre_total_fin}{layout['cours_last_row'] + decalage})"
        ),
        "iban": donnees["info"]["IBAN"],
        "bic": donnees["info"]["BIC"],
        "echeance": _texte_echeance(calculer_echeance(date_emission, echeance)),
        "nda": get_nda(entite=entite),
        "contrat": ref_contrat or None,  # apply_metadata n'écrit pas de contrat vide
        "contrat_libelle": LIBELLE_CONTRAT if ref_contrat else None,
        # apply_metadata n'écrit pas de bon de commande vide
        "bon_commande": f"{LIBELLE_BON_COMMANDE} {ref_bon_commande}" if ref_bon_commande else None,
        "destinataire_adresse": adresse,
        "total_libelle": MENTION_TOTAL_HT,
        "net_a_payer_libelle": MENTION_NET_A_PAYER,
        "net_a_payer_formule": f"={lettre_total}{layout['total_row'] + decalage}",
        "tva": MENTION_TVA,
        "escompte": MENTION_ESCOMPTE,
        "penalites": MENTION_PENALITES,
        "indemnite": MENTION_INDEMNITE,
    }
    ecarts = [
        f"ERREUR sur cellule {cle} : attendu {valeur!r}, trouvé {pm[cle]!r}"
        for cle, valeur in attendu.items()
        if pm[cle] != valeur
    ]

    for i, seance in enumerate(seances):
        jour, (heures, taux) = _texte_jour(seance), seance[1:3]
        ligne = layout["cours_first_row"] + i
        # Le total de ligne est la formule de `place_sessions` : LibreOffice la recalcule (T-FMT-28).
        total = f"={get_column_letter(cols['taux'])}{ligne}*{get_column_letter(cols['heures'])}{ligne}"
        for nom, col, valeur in (
            ("date", cols["date"], jour), ("heures", cols["heures"], heures), ("taux", cols["taux"], taux),
            ("total", cols["total"], total),
        ):
            lu = ws.cell(row=ligne, column=col).value
            if nom == "date" and hasattr(lu, "date") and not hasattr(valeur, "hour"):
                lu = lu.date()  # une date relue revient en datetime
            if lu != valeur:
                coord = f"{get_column_letter(col)}{ligne}"
                ecarts.append(f"ERREUR sur cellule {nom} ({coord}) : attendu {valeur!r}, trouvé {lu!r}")

    # Lignes de cours sous la dernière séance, dans la plage du `=SUM` du total : vides (T-FMT-27).
    derniere_ligne_cours = layout["cours_last_row"] + decalage
    for ligne in range(layout["cours_first_row"] + len(seances), derniere_ligne_cours + 1):
        for col in range(cols["ecole"], cols["total"] + 2):
            lu = ws.cell(row=ligne, column=col).value
            if lu is None or (isinstance(lu, str) and not lu.strip()):
                continue
            coord = f"{get_column_letter(col)}{ligne}"
            ecarts.append(
                f"ERREUR sur cellule ligne {ligne} ({coord}) : attendu une ligne vide sous la dernière "
                f"séance (plage du total), trouvé {lu!r}"
            )
    return ecarts


def montant_total_releve(ws: Worksheet, *, entite: str) -> Decimal:
    """Somme exacte, non arrondie, des heures × taux relus dans les lignes de cours (F-17, § 8.1).

    Chaque ligne de cours, de la première à la dernière avant le total (au-delà de 60 séances,
    les lignes insérées comprises), qui porte des heures et un taux compte pour
    `heures.montant(heures, taux)`. Le total imprimé (`=SUM` des produits non arrondis) en est
    l'arrondi au centime : l'appelant compare `heures.arrondi_centime` de cette somme au total
    de la facture (§ 1.2).

    Raises:
        RuntimeError: formule du total introuvable (la facture ne vient pas du gabarit).
        ValueError: ligne de cours dont les heures ou le taux manquent seuls, ou ne sont pas des
            nombres ; le message nomme la ligne.
    """
    # Import local : `heures` charge la lecture de l'agenda (icalendar), inutile au reste du format.
    from facturation.heures import montant

    layout = _layout_for(entite)
    cols = layout["cols_table"]
    decalage = _decalage(ws, layout)
    total = Decimal(0)
    for ligne in range(layout["cours_first_row"], layout["cours_last_row"] + decalage + 1):
        heures = ws.cell(row=ligne, column=cols["heures"]).value
        taux = ws.cell(row=ligne, column=cols["taux"]).value
        if heures is None and taux is None:
            continue
        nombres = all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in (heures, taux))
        if not nombres:
            raise ValueError(
                f"Ligne de cours {ligne} : heures {heures!r} et taux {taux!r} — attendu deux nombres "
                "pour relire le montant."
            )
        total += montant(heures, taux)
    return total
