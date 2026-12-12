"""proposed_rules.py — Règles du MASTER proposées par un LLM à partir des pièces (F-60, F-63, ADR040).

Le LLM lit une pièce nouvelle (contrat, bon de commande, mail de taux, facture passée) et propose la
modification du MASTER par un **fichier de règles proposées** (JSON, format dans
`references/FORMAT_DECISIONS.md` § 11). Le moteur contrôle ce fichier, l'essaie sur une copie de
travail hors dépôt, et n'écrit au vrai MASTER que ce qui suit le seuil de confiance et ne change
aucun montant des brouillons en cours (accord donné d'avance par Adrian, ADR040, conséquences).

Une proposition : `id`, `onglet` (`Écoles`, `Règles_facturation`, `Tarifs`, `Correspondances`,
`Devis`), `action` (`ajouter` une ligne, ou `modifier` des cellules d'une ligne désignée par sa clé
stable, jamais supprimer), `cle` (pour `modifier`), `valeurs`, `source` (pièce : `type`, `reference`,
`date`, `extrait`, `page` facultative), `confiance` (0 à 1), `modele`, `conflits` et `commentaire`
facultatifs.

Trois temps, rien n'est écrit avant le troisième :
1. `read_document` / `read_file` : forme du fichier. Un défaut refuse **le fichier entier**
   (`ProposalFileRefused`) : version inconnue, champ inconnu, onglet ou colonne hors du schéma,
   suppression, valeur vide, formule, « € » dans une valeur, **valeur bancaire** (IBAN, BIC, SIRET,
   où qu'elle soit), **pièce source absente** ou incomplète (refus d'inventer), valeur citée
   (taux, montant, heures commandées, références, adresse) absente de l'extrait de la pièce.
2. `examine` : contre le MASTER réel (lecture seule). Une proposition est refusée si sa clé est
   absente ou ambiguë (`modifier`), déjà présente (`ajouter`), si elle vise une formule, si elle est
   sans effet, ou si l'école ou la clé tarif qu'elle cite n'existent ni au MASTER ni dans le fichier.
   Une seule proposition refusée suffit : rien n'est écrit. Elle note aussi ce qui revient toujours à
   Adrian, quelle que soit la confiance : la modification d'un taux ou d'un montant existant (écart
   entre ce qui est posé au MASTER et la pièce : le contrat prime, Adrian tranche), un taux nouveau
   tiré d'une autre pièce qu'un contrat ou un bon de commande, un `Montant HT` de `Devis`, et tout
   conflit entre pièces. Un taux nouveau (ligne de `Tarifs` ajoutée) cité dans un contrat ou un bon
   de commande suit le seuil comme les autres lignes (ADR042, décision d'Adrian du 11/12/2026).
3. `simulate` : sur une copie du dossier de l'entité (mécanique du rejeu, `rejeu._copier_entite`),
   le mois est préparé avant, puis après chaque proposition (avec celles dont elle dépend), puis
   après toutes ; chaque brouillon dit si un montant change. `classify` en tire les propositions à
   appliquer (confiance ≥ seuil, rien qui revienne à Adrian, aucun montant changé, seules ou
   ensemble) et celles à demander à Adrian. `write_to_master` écrit les premières au vrai MASTER
   par le chemin d'écriture sûr (`master.ecriture_master` : refus d'un classeur ouvert, verrou,
   sauvegarde datée ; contrôle de fidélité ; enregistrement atomique ; relecture des cellules
   annoncées) et journalise chacune (événement `regle_proposee`, avec sa pièce source).

Conflits : chaque conflit nomme la colonne et les valeurs lues dans chaque pièce. Le bon de commande
fait foi (ADR040) : la valeur proposée doit être celle du bon. Un conflit est toujours porté à
Adrian, avec l'écart ; un conflit non résolu en faveur du bon de commande est signalé comme tel.

Décidé (F-60, F-63) :
- une valeur citée (taux, montant, heures commandées, n° de contrat, de devis, de bon de commande,
  référence de contrat, adresse de contact) doit se lire dans l'extrait de la pièce ;
- `Coordonnées` (identités, adresses, coordonnées bancaires), `Sessions`, `Factures` et `Cours`
  restent hors du fichier, comme la colonne `N° Facture générée` de `Devis` (un numéro de facture) ;
- une modification ne touche jamais les colonnes de la clé donnée (ce serait supprimer une ligne et en
  créer une autre) ; le bon reçu se note sur un devis désigné par son numéro, mais remplacer une
  référence déjà notée reste à demander ;
- `Gardée le` d'une ligne de `Correspondances` ajoutée prend la date du jour si elle manque ;
- le seuil ne descend jamais sous 0,90.
"""

from __future__ import annotations

import json
import math
import re
import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import TYPE_CHECKING, Any

from facturation import chemins, fichiers, journal, master
from facturation import pcf_format as fmt
from facturation.fichier_decisions import SEUIL_CONFIANCE

if TYPE_CHECKING:
    from facturation.config import Profil
    from facturation.preparation import Brouillon, Preparation

FORMAT_VERSION = 1
DEFAULT_THRESHOLD = SEUIL_CONFIANCE
ADD, MODIFY = "ajouter", "modifier"
ACTIONS = (ADD, MODIFY)
PURCHASE_ORDER = "bon_de_commande"
CONTRACT = "contrat"
SOURCE_TYPES = (CONTRACT, PURCHASE_ORDER, "mail", "facture_passee")
RATE_SOURCES = (CONTRACT, PURCHASE_ORDER)   # pièces dont un taux nouveau suit le seuil (ADR042)
MAX_EXCERPT = 800
JOURNAL_EVENT = "regle_proposee"

TO_APPLY, APPLIED, TO_ASK, REFUSED = "à appliquer", "appliquée", "à demander", "refusée"

_ROOT_FIELDS = frozenset({"version_format", "entite", "propositions"})
_PROPOSAL_FIELDS = frozenset({"id", "onglet", "action", "cle", "valeurs", "source", "confiance", "modele", "conflits",
                              "commentaire"})
_SOURCE_FIELDS = frozenset({"type", "reference", "date", "extrait", "page"})
_CONFLICT_FIELDS = frozenset({"champ", "lectures", "retenu", "commentaire"})
_READING_FIELDS = frozenset({"source", "valeur"})
_BANK_WORDS = frozenset({"iban", "bic", "swift", "siret", "siren", "rib"})
_IBAN_RE = re.compile(r"(?<![A-Za-z0-9])[A-Za-z]{2}\d{2}(?:[ ]?[A-Za-z0-9]{4}){3,7}(?:[ ]?[A-Za-z0-9]{1,4})?(?![A-Za-z0-9])")
_SIRET_RE = re.compile(r"(?<!\d)\d{3}[  ]?\d{3}[  ]?\d{3}[  ]?\d{5}(?!\d)")
# Un chiffre collé à une lettre (« M2 ») n'est pas une valeur citée.
_GROUPED_NUMBER_RE = re.compile(r"(?<![^\W_])\d{1,3}(?:[   .]\d{3})+(?:,\d+)?(?!\d)")
_PLAIN_NUMBER_RE = re.compile(r"(?<![^\W_])\d+(?:[.,]\d+)?(?!\d)")
_ILLEGAL_RE = re.compile(r"[\000-\010]|[\013-\014]|[\016-\037]")


@dataclass(frozen=True)
class SheetSpec:
    """Ce qu'un fichier de règles proposées peut écrire dans un onglet du MASTER."""

    name: str
    columns: tuple[str, ...]                 # colonnes permises (MASTER_SCHEMA)
    keys: tuple[tuple[str, ...], ...]        # clés stables possibles, dans l'ordre de préférence
    required: tuple[str, ...] = ()           # colonnes exigées pour `ajouter`
    numbers: tuple[str, ...] = ()            # nombres JSON strictement positifs
    dates: tuple[str, ...] = ()              # « AAAA-MM-JJ »
    money: tuple[str, ...] = ()              # taux ou montant : à Adrian, sauf taux nouveau d'un contrat (ADR042)
    quoted: tuple[str, ...] = ()             # valeur à lire dans l'extrait de la pièce
    schools: tuple[str, ...] = ("École",)    # colonnes qui désignent une école (code ou libellé)
    optional_key: tuple[str, ...] = ()       # colonnes de clé qui peuvent rester vides (« »)


SCHOOLS, RULES, RATES, MAPPINGS, QUOTES = "Écoles", "Règles_facturation", "Tarifs", "Correspondances", "Devis"

SHEETS: dict[str, SheetSpec] = {
    SCHOOLS: SheetSpec(
        SCHOOLS, ("École", "Code facturation", "Entité légale", "Contact", "Email contact", "Statut mission", "Dossier"),
        keys=(("Code facturation",),), required=("École", "Code facturation"), quoted=("Email contact",), schools=(),
    ),
    RULES: SheetSpec(
        RULES, (*master.ONGLETS_PREVUS[RULES], "Tranches"), keys=(("École", "N° de contrat"),), required=("École",),
        quoted=("N° de contrat",), optional_key=("N° de contrat",),
    ),
    RATES: SheetSpec(
        RATES, (*master.ONGLETS_SUIVI[RATES], *master.COLONNES_FACULTATIVES[RATES]),
        keys=(("École", "Module / Matière", "Classe / Programme"),),
        required=("École", "Module / Matière", "Classe / Programme", "Taux HT/h"), numbers=("Taux HT/h",),
        money=("Taux HT/h",), quoted=("Taux HT/h", "Réf. contrat"),
    ),
    MAPPINGS: SheetSpec(
        MAPPINGS, master.ONGLETS_PREVUS[MAPPINGS], keys=(("Type de clé", "Clé"),),
        required=("Clé", "Type de clé", "École", "Clé tarif"), numbers=("Valeur",), dates=("Gardée le",),
    ),
    QUOTES: SheetSpec(
        QUOTES, ("École", "Module", "N° Devis", "Date émission", "Montant HT", "Statut", "PO reçu",
                 "Heures commandées (h)"),
        keys=(("École", "N° Devis"), ("École", "PO reçu")), required=("École",),
        numbers=("Montant HT", "Heures commandées (h)"), dates=("Date émission",), money=("Montant HT",),
        quoted=("Montant HT", "Heures commandées (h)", "N° Devis", "PO reçu"),
    ),
}
# Ordre d'écriture : une école avant ses règles, un tarif avant la correspondance qui le cite.
_WRITE_ORDER = (SCHOOLS, RULES, RATES, MAPPINGS, QUOTES)


class ProposalFileRefused(ValueError):
    """Fichier de règles proposées refusé en entier ; rien n'est écrit. `motifs` : un motif par défaut."""

    def __init__(self, motifs: list[str]):
        self.motifs = list(motifs)
        super().__init__("Fichier de règles proposées refusé, rien n'est écrit : " + " ; ".join(self.motifs))


class SimulationImpossible(RuntimeError):
    """L'aperçu sur copie n'a pas pu se faire : rien n'est écrit au MASTER."""


class WriteRefused(RuntimeError):
    """L'écriture au MASTER est refusée avant tout enregistrement (MASTER changé, perte, clé disparue)."""


class WriteNotConform(RuntimeError):
    """Le MASTER a été écrit, mais la relecture ou le journal ont échoué ; le message cite la sauvegarde."""

    def __init__(self, message: str, backup: Path):
        self.backup = backup
        super().__init__(message)


# ──────────────────────────────────────────────────────────────────────
# Fichier : forme
# ──────────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Conflict:
    column: str
    readings: tuple[tuple[dict[str, Any], Any], ...]   # (source, valeur lue)
    kept: str                                          # type de la pièce retenue
    comment: str = ""


@dataclass(frozen=True)
class Proposal:
    rank: int
    id: str
    sheet: str
    action: str
    key: dict[str, Any]
    values: dict[str, Any]
    source: dict[str, Any]
    confidence: float
    model: str
    conflicts: tuple[Conflict, ...] = ()
    comment: str = ""

    @property
    def spec(self) -> SheetSpec:
        return SHEETS[self.sheet]

    def en_json(self) -> dict[str, Any]:
        donnees: dict[str, Any] = {"id": self.id, "onglet": self.sheet, "action": self.action}
        if self.action == MODIFY:
            donnees["cle"] = self.key
        donnees |= {"valeurs": self.values, "source": self.source, "confiance": self.confidence, "modele": self.model}
        if self.comment:
            donnees["commentaire"] = self.comment
        return donnees


@dataclass(frozen=True)
class ProposalFile:
    entity: str | None
    proposals: tuple[Proposal, ...]


def _nfc(texte: Any) -> str:
    return unicodedata.normalize("NFC", "" if texte is None else str(texte)).strip()


def _fold(texte: Any) -> str:
    """Forme de comparaison : NFC, sans casse, espaces réduits."""
    return re.sub(r"\s+", " ", _nfc(texte).casefold())


def _plain(texte: str) -> str:
    decompose = unicodedata.normalize("NFD", texte.casefold())
    return "".join(c for c in decompose if not unicodedata.combining(c))


def _strings(valeur: Any) -> Iterable[str]:
    """Toutes les chaînes d'une valeur JSON, clés comprises."""
    if isinstance(valeur, str):
        yield valeur
    elif isinstance(valeur, Mapping):
        for cle, contenu in valeur.items():
            yield str(cle)
            yield from _strings(contenu)
    elif isinstance(valeur, (list, tuple)):
        for contenu in valeur:
            yield from _strings(contenu)


def bank_value_found(valeur: Any, secrets: Sequence[str] = ()) -> str | None:
    """Ce qui fait d'une valeur JSON une coordonnée bancaire (IBAN, BIC, SIRET), ou None.

    Prudence (Décidé) : un mot « IBAN », « BIC », « SWIFT », « SIRET », « SIREN » ou « RIB », une forme
    d'IBAN, 14 chiffres d'un SIRET, ou une coordonnée de l'émetteur lue au MASTER suffisent.
    """
    for texte in _strings(valeur):
        mots = set(re.split(r"[^a-z0-9]+", _plain(texte)))
        trouve = sorted(mots & _BANK_WORDS)
        if trouve:
            return f"mot « {trouve[0].upper()} »"
        if _IBAN_RE.search(texte):
            return "forme d'IBAN"
        if _SIRET_RE.search(texte):
            return "numéro à 14 chiffres (SIRET)"
        compact = re.sub(r"\s+", "", texte).upper()
        if any(secret and secret in compact for secret in secrets):
            return "coordonnée de l'émetteur"
    return None


def _numbers_in(texte: str) -> set[Decimal]:
    trouves: set[Decimal] = set()
    for m in _GROUPED_NUMBER_RE.finditer(texte):
        brut = re.sub(r"[   .]", "", m[0]).replace(",", ".")
        try:
            trouves.add(Decimal(brut))
        except InvalidOperation:
            pass
    for m in _PLAIN_NUMBER_RE.finditer(texte):
        try:
            trouves.add(Decimal(m[0].replace(",", ".")))
        except InvalidOperation:
            pass
    return trouves


def quoted_in_excerpt(valeur: Any, extrait: str) -> bool:
    """La valeur se lit-elle dans l'extrait ? Un nombre au même montant (« 55 », « 55,00 », « 1 200 ») ;
    un texte tel quel, sans casse ni différence d'espaces."""
    if isinstance(valeur, (int, float)) and not isinstance(valeur, bool):
        return Decimal(str(valeur)) in _numbers_in(extrait)
    return _fold(valeur) in _fold(extrait)


def _iso_date(valeur: Any) -> bool:
    if not isinstance(valeur, str):
        return False
    try:
        date.fromisoformat(valeur)
    except ValueError:
        return False
    return True


def key_candidates(p: "Proposal") -> list[dict[str, Any]]:
    """Clés complètes que porte une ligne à ajouter ; une colonne de clé facultative manquante vaut « »."""
    cles = []
    for k in p.spec.keys:
        cle = {c: p.values.get(c, "" if c in p.spec.optional_key else None) for c in k}
        if all(v is not None for v in cle.values()):
            cles.append(cle)
    return cles


def _read_source(valeur: Any, ou: str, motifs: list[str]) -> dict[str, Any]:
    if not isinstance(valeur, Mapping):
        motifs.append(f"{ou} : pièce source absente (« source » : type, reference, date, extrait) ; une proposition "
                      "sans pièce est refusée : le moteur n'invente rien")
        return {}
    inconnus = sorted(set(valeur) - _SOURCE_FIELDS)
    if inconnus:
        motifs.append(f"{ou} : champ(s) inconnu(s) dans « source » : {', '.join(map(str, inconnus))}")
    type_ = valeur.get("type")
    if type_ not in SOURCE_TYPES:
        motifs.append(f"{ou} : type de pièce « {type_} » inconnu (attendu : {', '.join(SOURCE_TYPES)})")
    for champ in ("reference", "extrait"):
        if not isinstance(valeur.get(champ), str) or not valeur[champ].strip():
            motifs.append(f"{ou} : « source.{champ} » absent ou vide : chaque ligne cite sa pièce")
    extrait = valeur.get("extrait")
    if isinstance(extrait, str) and len(extrait) > MAX_EXCERPT:
        motifs.append(f"{ou} : « source.extrait » trop long ({len(extrait)} caractères, {MAX_EXCERPT} au plus) : "
                      "un extrait court, celui qui porte la valeur")
    jour = valeur.get("date")
    if not _iso_date(jour):
        motifs.append(f"{ou} : « source.date » {jour!r} invalide (AAAA-MM-JJ attendu)")
    page = valeur.get("page")
    if page is not None and (isinstance(page, bool) or not isinstance(page, (int, str))):
        motifs.append(f"{ou} : « source.page » doit être un entier ou un texte")
    return {c: valeur[c] for c in ("type", "reference", "date", "page", "extrait") if valeur.get(c) not in (None, "")}


def _check_cell_value(colonne: str, valeur: Any, spec: SheetSpec, ou: str, motifs: list[str]) -> None:
    if valeur is None or (isinstance(valeur, str) and not valeur.strip()):
        motifs.append(f"{ou} : « {colonne} » vide : une proposition n'efface jamais une cellule")
        return
    if isinstance(valeur, (dict, list)):
        motifs.append(f"{ou} : « {colonne} » doit être un texte, un nombre ou un booléen")
        return
    if colonne in spec.numbers:
        if isinstance(valeur, bool) or not isinstance(valeur, (int, float)) or not math.isfinite(valeur) or valeur <= 0:
            motifs.append(f"{ou} : « {colonne} » doit être un nombre strictement positif (reçu {valeur!r})")
        return
    if isinstance(valeur, float) and not math.isfinite(valeur):
        motifs.append(f"{ou} : « {colonne} » n'est pas un nombre fini")
        return
    if colonne in spec.dates:
        if not _iso_date(valeur):
            motifs.append(f"{ou} : « {colonne} » {valeur!r} n'est pas une date AAAA-MM-JJ")
        return
    if isinstance(valeur, str):
        if valeur.lstrip().startswith("="):
            motifs.append(f"{ou} : « {colonne} » commence par « = » : l'outil n'écrit jamais de formule")
        if _ILLEGAL_RE.search(valeur):
            motifs.append(f"{ou} : « {colonne} » porte un caractère de contrôle qu'Excel ne peut pas enregistrer")
        if "€" in valeur:
            motifs.append(f"{ou} : « {colonne} » porte un montant (« € ») dans un texte : un taux ou un montant ne "
                          "s'écrit que dans sa colonne, en nombre")


def _read_conflicts(valeur: Any, values: Mapping[str, Any], ou: str, motifs: list[str]) -> tuple[Conflict, ...]:
    if valeur is None:
        return ()
    if not isinstance(valeur, list):
        motifs.append(f"{ou} : « conflits » doit être une liste")
        return ()
    conflits = []
    for i, c in enumerate(valeur, start=1):
        ici = f"{ou}, conflit {i}"
        if not isinstance(c, Mapping):
            motifs.append(f"{ici} : un objet JSON est attendu")
            continue
        inconnus = sorted(set(c) - _CONFLICT_FIELDS)
        if inconnus:
            motifs.append(f"{ici} : champ(s) inconnu(s) : {', '.join(map(str, inconnus))}")
        colonne = c.get("champ")
        if colonne not in values:
            motifs.append(f"{ici} : « champ » {colonne!r} n'est pas une colonne des valeurs proposées")
        lectures = c.get("lectures")
        lues: list[tuple[dict[str, Any], Any]] = []
        if not isinstance(lectures, list) or len(lectures) < 2:
            motifs.append(f"{ici} : « lectures » doit porter au moins deux valeurs lues, chacune avec sa pièce")
            lectures = []
        for j, lecture in enumerate(lectures, start=1):
            if not isinstance(lecture, Mapping) or set(lecture) - _READING_FIELDS or "valeur" not in lecture:
                motifs.append(f"{ici}, lecture {j} : {{« source », « valeur »}} attendu")
                continue
            lues.append((_read_source(lecture.get("source"), f"{ici}, lecture {j}", motifs), lecture["valeur"]))
        retenu = c.get("retenu")
        if retenu not in SOURCE_TYPES:
            motifs.append(f"{ici} : « retenu » {retenu!r} inconnu (type de la pièce retenue : {', '.join(SOURCE_TYPES)})")
        commentaire = c.get("commentaire", "")
        conflits.append(Conflict(str(colonne), tuple(lues), str(retenu),
                                 commentaire if isinstance(commentaire, str) else ""))
    return tuple(conflits)


def _read_proposal(rang: int, p: Any, motifs: list[str]) -> Proposal | None:
    ou = f"proposition {rang}"
    if not isinstance(p, Mapping):
        motifs.append(f"{ou} : un objet JSON est attendu")
        return None
    ident = p.get("id")
    if isinstance(ident, str) and ident.strip():
        ou = f"proposition {ident.strip()}"
    else:
        motifs.append(f"{ou} : « id » absent ou vide (identifiant stable, ex. « P1 »)")
        ident = str(rang)
    inconnus = sorted(set(p) - _PROPOSAL_FIELDS)
    if inconnus:
        motifs.append(f"{ou} : champ(s) non admis : {', '.join(map(str, inconnus))}")
    onglet, action = p.get("onglet"), p.get("action")
    if onglet not in SHEETS:
        motifs.append(f"{ou} : onglet « {onglet} » hors du fichier de règles proposées (onglets : "
                      f"{', '.join(SHEETS)})")
        return None
    spec = SHEETS[onglet]
    if action not in ACTIONS:
        jamais = " : une proposition ne supprime jamais rien" if _plain(str(action)).startswith(("suppr", "retir",
                                                                                               "effac")) else ""
        motifs.append(f"{ou} : action « {action} » inconnue (attendu : {', '.join(ACTIONS)}){jamais}")
        return None
    valeurs = p.get("valeurs")
    if not isinstance(valeurs, Mapping) or not valeurs:
        motifs.append(f"{ou} : « valeurs » absent ou vide ({{colonne : valeur}} attendu)")
        valeurs = {}
    valeurs = {_nfc(c): v for c, v in valeurs.items()}
    hors = sorted(c for c in valeurs if c not in spec.columns)
    if hors:
        motifs.append(f"{ou} : colonne(s) inconnue(s) de l'onglet « {onglet} » : {', '.join(hors)} (colonnes : "
                      f"{', '.join(spec.columns)})")
    for colonne, valeur in valeurs.items():
        if colonne in spec.columns:
            _check_cell_value(colonne, valeur, spec, ou, motifs)
    cle: dict[str, Any] = {}
    if action == MODIFY:
        brute = p.get("cle")
        if not isinstance(brute, Mapping):
            motifs.append(f"{ou} : « cle » absente : une modification désigne sa ligne par une clé stable "
                          f"({' ou '.join(' + '.join(k) for k in spec.keys)})")
        else:
            cle = {_nfc(c): v for c, v in brute.items()}
            if tuple(sorted(cle)) not in {tuple(sorted(k)) for k in spec.keys}:
                motifs.append(f"{ou} : clé {sorted(cle)} invalide pour « {onglet} » (attendu : "
                              f"{' ou '.join(' + '.join(k) for k in spec.keys)})")
            if any(v is None or isinstance(v, (dict, list, bool)) for v in cle.values()):
                motifs.append(f"{ou} : chaque valeur de la clé doit être un texte ou un nombre")
            dans_cle = sorted(c for c in valeurs if c in cle)
            if dans_cle:
                motifs.append(f"{ou} : une modification ne change jamais une colonne de clé ({', '.join(dans_cle)}) : "
                              "proposez une ligne à ajouter")
    else:
        if p.get("cle") is not None:
            motifs.append(f"{ou} : « cle » ne va qu'avec « modifier »")
        manquantes = [c for c in spec.required if c not in valeurs]
        if manquantes:
            motifs.append(f"{ou} : colonne(s) exigée(s) pour ajouter une ligne à « {onglet} » : {', '.join(manquantes)}")
        if not any(all(c in valeurs or c in spec.optional_key for c in k) for k in spec.keys) and not manquantes:
            motifs.append(f"{ou} : la ligne ajoutée doit porter une clé complète ({' ou '.join(' + '.join(k) for k in spec.keys)})")
    source = _read_source(p.get("source"), ou, motifs)
    extrait = source.get("extrait", "")
    if extrait:
        for colonne in spec.quoted:
            if colonne in valeurs and valeurs[colonne] not in (None, "") and not quoted_in_excerpt(valeurs[colonne],
                                                                                                  extrait):
                motifs.append(f"{ou} : « {colonne} » = {valeurs[colonne]!r} ne se lit pas dans l'extrait de la pièce "
                              f"« {source.get('reference', '')} » : chaque valeur se cite, elle ne s'invente pas")
    confiance = p.get("confiance")
    if isinstance(confiance, bool) or not isinstance(confiance, (int, float)) or not math.isfinite(confiance) \
            or not 0 <= confiance <= 1:
        motifs.append(f"{ou} : « confiance » absente ou hors de [0, 1]")
        confiance = 0.0
    modele = p.get("modele")
    if not isinstance(modele, str) or not modele.strip():
        motifs.append(f"{ou} : « modele » absent ou vide")
        modele = ""
    commentaire = p.get("commentaire", "")
    if not isinstance(commentaire, str):
        motifs.append(f"{ou} : « commentaire » doit être un texte")
        commentaire = ""
    conflits = _read_conflicts(p.get("conflits"), valeurs, ou, motifs)
    return Proposal(rank=rang, id=str(ident).strip(), sheet=onglet, action=action, key=cle, values=dict(valeurs),
                    source=source, confidence=float(confiance), model=str(modele).strip(), conflicts=conflits,
                    comment=commentaire.strip())


def read_document(donnees: Any, *, secrets: Sequence[str] = ()) -> ProposalFile:
    """Contrôle la forme d'un fichier de règles proposées (déjà lu en JSON).

    `secrets` : coordonnées de l'émetteur (forme compacte), refusées partout dans le fichier.

    Raises:
        ProposalFileRefused: tous les défauts trouvés, d'un coup (docstring du module).
    """
    if not isinstance(donnees, Mapping):
        raise ProposalFileRefused(["un objet JSON est attendu à la racine du fichier"])
    version = donnees.get("version_format")
    if isinstance(version, bool) or version != FORMAT_VERSION:
        raise ProposalFileRefused([f"version de format {version!r} inconnue (attendu {FORMAT_VERSION})"])
    motifs: list[str] = []
    inconnus = sorted(set(donnees) - _ROOT_FIELDS)
    if inconnus:
        motifs.append(f"champ(s) inconnu(s) à la racine : {', '.join(map(str, inconnus))}")
    entite = donnees.get("entite")
    if entite is not None and not isinstance(entite, str):
        motifs.append("« entite » doit être un texte")
    liste = donnees.get("propositions")
    if not isinstance(liste, list) or not liste:
        motifs.append("« propositions » absent ou vide (liste attendue)")
        liste = []
    lues = []
    for rang, p in enumerate(liste, start=1):
        bancaire = bank_value_found(p, secrets)
        if bancaire is not None:
            nom = p.get("id") if isinstance(p, Mapping) else rang
            motifs.append(f"proposition {nom} : valeur bancaire ({bancaire}) : aucune coordonnée bancaire n'entre dans "
                          "un fichier de règles proposées")
        lues.append(_read_proposal(rang, p, motifs))
    vus: set[str] = set()
    for p in lues:
        if p is not None:
            if p.id in vus:
                motifs.append(f"identifiant « {p.id} » donné à deux propositions")
            vus.add(p.id)
    if motifs:
        raise ProposalFileRefused(motifs)
    return ProposalFile(entity=entite, proposals=tuple(p for p in lues if p is not None))


def read_file(chemin: Path, *, secrets: Sequence[str] = ()) -> ProposalFile:
    """`read_document` sur un fichier JSON (UTF-8, BOM toléré)."""
    try:
        donnees = json.loads(Path(chemin).read_text(encoding="utf-8-sig"))
    except OSError as exc:
        raise ProposalFileRefused([f"impossible de lire {chemin} : {exc.strerror or exc}"]) from exc
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ProposalFileRefused([f"{chemin} n'est pas un JSON lisible ({exc})"]) from exc
    return read_document(donnees, secrets=secrets)


def emitter_secrets(lu: master.Master, entite: str) -> list[str]:
    """SIRET, IBAN et BIC de l'émetteur (onglet `Coordonnées`), en forme compacte."""
    secrets = []
    for ligne in lu.coordonnees:
        if (_nfc(ligne.get("Type")) == "Info" and _nfc(ligne.get("Code")) == entite
                and _nfc(ligne.get("Nom / Raison sociale")).upper() in fichiers.COORDONNEES_MASQUEES):
            valeur = re.sub(r"\s+", "", _nfc(ligne.get("Adresse L1"))).upper()
            if len(valeur) >= 6:
                secrets.append(valeur)
    return secrets


# ──────────────────────────────────────────────────────────────────────
# Examen contre le MASTER réel (lecture seule)
# ──────────────────────────────────────────────────────────────────────


@dataclass
class Review:
    """Ce que le moteur pense d'une proposition ; rien n'est écrit tant que `write_to_master` n'est pas appelé."""

    proposal: Proposal
    status: str = TO_APPLY
    refusal: str | None = None
    reasons: list[str] = field(default_factory=list)       # pourquoi elle revient à Adrian
    depends_on: list[str] = field(default_factory=list)    # identifiants des propositions dont elle dépend
    row: int | None = None                                 # ligne Excel visée (modifier)
    before: dict[str, Any] = field(default_factory=dict)   # valeurs avant (modifier)
    draft_changes: list["DraftChange"] = field(default_factory=list)
    conflicts: list[dict[str, Any]] = field(default_factory=list)
    written_row: int | None = None

    def en_json(self) -> dict[str, Any]:
        donnees = self.proposal.en_json() | {"statut": self.status, "motifs": list(self.reasons)}
        if self.refusal:
            donnees["motif_refus"] = self.refusal
        if self.depends_on:
            donnees["depend_de"] = list(self.depends_on)
        if self.row is not None:
            donnees["ligne_master"] = self.row
        if self.before:
            donnees["avant"] = dict(self.before)
        if self.conflicts:
            donnees["conflits"] = list(self.conflicts)
        donnees["brouillons_changes"] = [c.en_json() for c in self.draft_changes]
        if self.written_row is not None and self.status == APPLIED:   # l'aperçu sur copie la pose aussi
            donnees["ligne_ecrite"] = self.written_row
        return donnees


def _school(valeur: Any, ecoles: Sequence[Mapping[str, Any]]) -> str:
    from facturation.sessions import code_ecole

    return code_ecole(valeur, ecoles) or ""


def _key_value(colonne: str, valeur: Any, spec: SheetSpec, ecoles: Sequence[Mapping[str, Any]]) -> str:
    """Forme de comparaison d'une valeur de clé : code d'école, type de clé normalisé, texte replié."""
    from facturation.decisions import forme_regle

    if colonne in spec.schools:
        try:
            return _school(valeur, ecoles)
        except ValueError:
            return _fold(valeur)
    if spec.name == MAPPINGS:
        return forme_regle(valeur)
    if colonne == "Code facturation":
        return _nfc(valeur).upper()
    if isinstance(valeur, float) and valeur.is_integer():
        valeur = int(valeur)
    return _fold(valeur)


def _identity(onglet: str, cle: Mapping[str, Any], spec: SheetSpec, ecoles: Sequence[Mapping[str, Any]]) -> tuple:
    return onglet, tuple(sorted((c, _key_value(c, v, spec, ecoles)) for c, v in cle.items()))


def _rows_matching(lignes: Sequence[Mapping[str, Any]], rangs: Sequence[int], cle: Mapping[str, Any], spec: SheetSpec,
                   ecoles: Sequence[Mapping[str, Any]]) -> list[tuple[int, Mapping[str, Any]]]:
    cherche = {c: _key_value(c, v, spec, ecoles) for c, v in cle.items()}
    return [(rang, ligne) for rang, ligne in zip(rangs, lignes)
            if all(_key_value(c, ligne.get(c), spec, ecoles) == v for c, v in cherche.items())]


def _same_value(avant: Any, apres: Any) -> bool:
    if isinstance(avant, datetime):
        avant = avant.date()
    if isinstance(apres, str) and isinstance(avant, date):
        try:
            return date.fromisoformat(apres) == avant
        except ValueError:
            return False
    if isinstance(apres, (int, float)) and not isinstance(apres, bool) and isinstance(avant, (int, float)):
        return Decimal(str(apres)) == Decimal(str(avant))
    return _fold(avant) == _fold(apres)


def _attribute(sheet: str) -> str:
    return master.ATTRIBUTS[sheet]


def _headers(wb: Any) -> dict[str, list[str]]:
    return {onglet: [_nfc(c.value) for c in next(wb[onglet].iter_rows(min_row=1, max_row=1), ())]
            for onglet in SHEETS if onglet in wb.sheetnames}


def _conflict_report(p: Proposal) -> tuple[list[dict[str, Any]], list[str]]:
    """(conflits lisibles, motifs) : le bon de commande fait foi, l'écart est toujours porté à Adrian."""
    rapports, motifs = [], []
    for c in p.conflicts:
        lues = "; ".join(f"{s.get('type', '?')} {s.get('reference', '')} : {v}" for s, v in c.readings)
        bons = [v for s, v in c.readings if s.get("type") == PURCHASE_ORDER]
        propose = p.values.get(c.column)
        en_faveur_du_bon = bool(bons) and c.kept == PURCHASE_ORDER and all(_same_value(b, propose) for b in bons)
        if en_faveur_du_bon:
            etat = "résolu en faveur du bon de commande"
        elif bons:
            etat = "non résolu en faveur du bon de commande (le bon fait foi)"
        else:
            etat = "sans bon de commande : à trancher"
        ecart = f"« {c.column} » : {lues} ; proposé : {propose} ; {etat}"
        rapports.append({"champ": c.column, "lectures": [{"source": s, "valeur": v} for s, v in c.readings],
                         "retenu": c.kept, "propose": propose, "en_faveur_du_bon": en_faveur_du_bon, "ecart": ecart})
        motifs.append(f"conflit de pièces {ecart} : toujours soumis à Adrian")
    return rapports, motifs


def examine(profil: "Profil", document: ProposalFile, *, threshold: float = DEFAULT_THRESHOLD) -> list[Review]:
    """Examine chaque proposition contre le MASTER réel, sans rien écrire.

    Raises:
        ProposalFileRefused: entité du fichier qui n'est pas celle du profil, ou onglet visé absent du MASTER.
        master.MasterInvalide, master.MasterVerrouille, FileNotFoundError: MASTER illisible.
    """
    from openpyxl import load_workbook

    if document.entity is not None and document.entity != profil.entite:
        raise ProposalFileRefused([f"entité « {document.entity} », alors que le profil est celui de "
                                   f"« {profil.entite} » (ADR001)"])
    lu = master.lire_master(profil.master)
    wb = load_workbook(profil.master, data_only=False)
    try:
        entetes = _headers(wb)
        reviews = [Review(p) for p in document.proposals]
        absents = sorted({r.proposal.sheet for r in reviews if r.proposal.sheet not in entetes})
        if absents:
            raise ProposalFileRefused([f"onglet « {o} » absent du MASTER : créez-le avec ses en-têtes "
                                       "(references/MASTER_SCHEMA.md), puis relancez" for o in absents])
        pending_schools = {_nfc(r.proposal.values.get("Code facturation")).upper(): r.proposal.id for r in reviews
                           if r.proposal.sheet == SCHOOLS and r.proposal.action == ADD}
        pending_labels = {_fold(r.proposal.values.get("École")): code for r in reviews
                          if r.proposal.sheet == SCHOOLS and r.proposal.action == ADD
                          for code in [_nfc(r.proposal.values.get("Code facturation")).upper()]}
        ecoles = list(lu.ecoles) + [{"École": r.proposal.values.get("École"),
                                     "Code facturation": r.proposal.values.get("Code facturation")}
                                    for r in reviews if r.proposal.sheet == SCHOOLS and r.proposal.action == ADD]
        pending_rates = {}
        for r in reviews:
            p = r.proposal
            if p.sheet == RATES and p.action == ADD:
                try:
                    code = _school(p.values.get("École"), ecoles)
                except ValueError:
                    continue
                pending_rates["|".join((code, _fold(p.values["Module / Matière"]), _fold(p.values["Classe / Programme"])))] = p.id
        vues: dict[tuple, str] = {}
        for r in reviews:
            try:
                _examine_one(r, lu, wb, entetes, ecoles, pending_schools, pending_labels, pending_rates, vues)
            except ValueError as exc:
                r.status, r.refusal = REFUSED, str(exc)
                continue
            p = r.proposal
            if p.confidence < threshold:
                r.reasons.append(f"confiance {p.confidence:.2f} sous le seuil {threshold:.2f}".replace(".", ","))
            r.reasons += [m for m in (_money_reason(p), _unquoted_hours_reason(p), _replaced_key_reason(r)) if m]
            r.conflicts, motifs = _conflict_report(p)
            r.reasons += motifs
    finally:
        wb.close()
    by_id = {r.proposal.id: r for r in reviews}
    for r in reviews:   # une dépendance refusée refuse ; une dépendance « à demander » fait demander
        for dep in _all_dependencies(r, by_id):
            d = by_id[dep]
            if d.status == REFUSED and r.status != REFUSED:
                r.status, r.refusal = REFUSED, f"dépend de la proposition {dep}, refusée"
    return reviews


def new_rate_from_contract(p: Proposal) -> bool:
    """Un taux nouveau cité dans un contrat ou un bon de commande : il suit le seuil (ADR042).

    Ligne de `Tarifs` ajoutée (aucun taux posé à remplacer), pièce de type contrat ou bon de commande ;
    le taux se lit dans l'extrait (contrôlé à la lecture du fichier). Le reste des garde-fous ne change
    pas : confiance, conflits entre pièces, aucun montant des brouillons changé.
    """
    return p.sheet == RATES and p.action == ADD and str(p.source.get("type", "")) in RATE_SOURCES


def _money_reason(p: Proposal) -> str:
    """Le motif « à demander » d'une proposition qui écrit un taux ou un montant, ou « » si aucun."""
    argent = [c for c in p.spec.money if c in p.values]
    if not argent or new_rate_from_contract(p):
        return ""
    colonnes = ", ".join(argent)
    if p.action == MODIFY:
        return (f"modifie un taux ou un montant existant ({colonnes}) : écart entre le MASTER et la pièce, "
                "le contrat prime mais Adrian tranche (ADR042)")
    if p.sheet == RATES:
        return (f"écrit un taux ({colonnes}) tiré d'une pièce « {p.source.get('type')} » : seul un contrat ou "
                "un bon de commande permet de l'écrire sans Adrian (ADR042)")
    return f"écrit un montant ({colonnes}) : toujours soumis à Adrian (ADR040)"


def _unquoted_hours_reason(p: Proposal) -> str:
    """Motif « à demander » d'une `Valeur` de correspondance (heures, coefficient) absente de l'extrait, ou « »."""
    valeur = p.values.get("Valeur") if p.sheet == MAPPINGS else None
    if valeur is None or quoted_in_excerpt(valeur, str(p.source.get("extrait", ""))):
        return ""
    return (f"« Valeur » = {valeur} ne se lit pas dans l'extrait de la pièce : elle fait les heures facturées, "
            "elle ne s'invente pas")


def _replaced_key_reason(r: Review) -> str:
    """Motif « à demander » d'un n° de devis ou de bon déjà noté que la proposition remplace, ou « »."""
    key_columns = {c for k in r.proposal.spec.keys for c in k}
    replaced = [f"« {c} » {r.before[c]} → {v}" for c, v in r.proposal.values.items()
                if c in key_columns and r.before.get(c) not in (None, "") and not _same_value(r.before[c], v)]
    return f"remplace une référence déjà notée ({', '.join(replaced)})" if replaced else ""


def _examine_one(r: Review, lu: master.Master, wb: Any, entetes: Mapping[str, list[str]],
                 ecoles: Sequence[Mapping[str, Any]], pending_schools: Mapping[str, str],
                 pending_labels: Mapping[str, str], pending_rates: Mapping[str, str], vues: dict[tuple, str]) -> None:
    from facturation.numerotation import valider_code_ecole

    p, spec = r.proposal, r.proposal.spec
    colonnes = set(entetes[p.sheet])
    absentes = sorted({*p.values, *p.key} - colonnes)
    if absentes:
        raise ValueError(f"colonne(s) absente(s) de l'onglet « {p.sheet} » du MASTER : {', '.join(absentes)} ; "
                         "ajoutez l'en-tête en ligne 1 (references/MASTER_SCHEMA.md), puis relancez")
    if p.sheet == MAPPINGS and p.action == ADD and "Gardée le" not in colonnes:
        raise ValueError(f"colonne « Gardée le » absente de l'onglet « {MAPPINGS} » du MASTER")
    # Écoles citées : au MASTER, ou ajoutées par le fichier (dépendance).
    for colonne in spec.schools:
        valeur = p.values.get(colonne, p.key.get(colonne))
        if valeur is None:
            continue
        try:
            code = _school(valeur, ecoles)
        except ValueError as exc:
            raise ValueError(f"« {colonne} » : {exc}") from None
        if p.action == ADD and code not in _known_schools(lu, ecoles):
            raise ValueError(f"« {colonne} » : école « {valeur} » inconnue, ni dans « {SCHOOLS} » ni dans « Coordonnées » "
                             f"du MASTER, ni ajoutée par le fichier : proposez d'abord sa ligne de « {SCHOOLS} »")
        if code in pending_schools and pending_schools[code] != p.id:
            r.depends_on.append(pending_schools[code])
        elif _fold(valeur) in pending_labels and pending_schools.get(pending_labels[_fold(valeur)]) not in (None, p.id):
            r.depends_on.append(pending_schools[pending_labels[_fold(valeur)]])
    attribut = _attribute(p.sheet)
    lignes, rangs = getattr(lu, attribut), lu.rangs.get(attribut, [])
    if p.action == MODIFY:
        trouvees = _rows_matching(lignes, rangs, p.key, spec, ecoles)
        cle = ", ".join(f"{c} = {v}" for c, v in p.key.items())
        if not trouvees:
            raise ValueError(f"clé absente de l'onglet « {p.sheet} » du MASTER ({cle}) : une modification vise une "
                             "ligne existante")
        if len(trouvees) > 1:
            raise ValueError(f"clé ambiguë dans l'onglet « {p.sheet} » ({cle}) : lignes "
                             f"{', '.join(str(rang) for rang, _ in trouvees)} ; corrigez le MASTER, puis relancez")
        r.row, ligne = trouvees[0]
        r.before = {c: ligne.get(c) for c in p.values}
        if all(_same_value(ligne.get(c), v) for c, v in p.values.items()):
            raise ValueError(f"sans effet : la ligne {r.row} de « {p.sheet} » porte déjà ces valeurs")
        ws = wb[p.sheet]
        for colonne in p.values:
            cellule = ws.cell(row=r.row, column=entetes[p.sheet].index(colonne) + 1)
            if cellule.data_type == "f" or (isinstance(cellule.value, str) and cellule.value.startswith("=")):
                raise ValueError(f"la cellule {cellule.coordinate} (« {colonne} ») de « {p.sheet} » contient une "
                                 "formule : l'outil ne l'écrase jamais")
        identities = [_identity(p.sheet, p.key, spec, ecoles), (p.sheet, r.row)]   # deux clés, une même ligne
        for key_columns in spec.keys:   # la ligne change d'une autre clé (bon reçu sur un devis) : elle reste unique
            new_key = {c: p.values.get(c, ligne.get(c)) for c in key_columns}
            if not any(c in p.values for c in key_columns) or any(v in (None, "") for v in new_key.values()):
                continue
            others = [rang for rang, _ in _rows_matching(lignes, rangs, new_key, spec, ecoles) if rang != r.row]
            if others:
                raise ValueError(f"une autre ligne de « {p.sheet} » (ligne {others[0]}) porte déjà "
                                 f"{', '.join(f'{c} = {v}' for c, v in new_key.items())}")
            identities.append(_identity(p.sheet, new_key, spec, ecoles))
    else:
        if p.sheet == SCHOOLS:
            try:
                valider_code_ecole(_nfc(p.values["Code facturation"]), nouveau=True)
            except ValueError as exc:
                raise ValueError(str(exc)) from None
        identities = []
        for cle in key_candidates(p):
            deja = _rows_matching(lignes, rangs, cle, spec, ecoles)
            if deja:
                raise ValueError(f"la ligne existe déjà dans « {p.sheet} » (ligne {deja[0][0]}, "
                                 f"{', '.join(f'{c} = {v}' for c, v in cle.items())}) : proposez une modification")
            identities.append(_identity(p.sheet, cle, spec, ecoles))
    for identity in identities:
        if identity in vues:
            raise ValueError(f"même ligne que la proposition {vues[identity]} : une ligne n'est visée qu'une fois")
    vues.update(dict.fromkeys(identities, p.id))
    if p.sheet == MAPPINGS and "Clé tarif" in p.values:
        _check_rate_key(r, lu, ecoles, pending_rates)


def _known_schools(lu: master.Master, ecoles: Sequence[Mapping[str, Any]]) -> set[str]:
    """Codes des écoles connues : `Écoles` (et les écoles ajoutées par le fichier), destinataires de `Coordonnées`."""
    codes = {_nfc(e.get("Code facturation")).upper() for e in ecoles}
    codes |= {_nfc(c.get("Code")).upper() for c in lu.coordonnees if _nfc(c.get("Type")) == "Destinataire"}
    return codes - {""}


def _check_rate_key(r: Review, lu: master.Master, ecoles: Sequence[Mapping[str, Any]],
                    pending_rates: Mapping[str, str]) -> None:
    from facturation import heures

    p = r.proposal
    morceaux = [m.strip() for m in _nfc(p.values["Clé tarif"]).split(heures.SEPARATEUR_CLE)]
    if len(morceaux) != 3 or not all(morceaux):
        raise ValueError(f"« Clé tarif » {p.values['Clé tarif']!r} : ÉCOLE|Module|Classe attendu")
    try:
        code = _school(morceaux[0], ecoles)
    except ValueError as exc:
        raise ValueError(f"« Clé tarif » : {exc}") from None
    ecole = p.values.get("École", p.key.get("École"))
    if ecole is not None and code != _school(ecole, ecoles):
        raise ValueError(f"« Clé tarif » {p.values['Clé tarif']!r} d'une autre école que « {ecole} »")
    cherche = "|".join((code, _fold(morceaux[1]), _fold(morceaux[2])))
    for ligne in lu.tarifs:
        try:
            ligne_code = _school(ligne.get("École"), ecoles)
        except ValueError:
            continue
        if "|".join((ligne_code, _fold(ligne.get("Module / Matière")), _fold(ligne.get("Classe / Programme")))) == cherche:
            return
    if cherche in pending_rates:
        r.depends_on.append(pending_rates[cherche])
        return
    raise ValueError(f"« Clé tarif » {p.values['Clé tarif']!r} absente de « Tarifs », au MASTER comme dans le "
                     "fichier : un taux ne se devine pas")


def _all_dependencies(r: Review, by_id: Mapping[str, Review]) -> list[str]:
    vues: list[str] = []
    pile = list(r.depends_on)
    while pile:
        dep = pile.pop()
        if dep in vues or dep == r.proposal.id or dep not in by_id:
            continue
        vues.append(dep)
        pile.extend(by_id[dep].depends_on)
    return vues


# ──────────────────────────────────────────────────────────────────────
# Écriture dans un classeur (copie de travail ou vrai MASTER)
# ──────────────────────────────────────────────────────────────────────


def _cell_value(colonne: str, valeur: Any, spec: SheetSpec) -> Any:
    if colonne in spec.dates and isinstance(valeur, str):
        return date.fromisoformat(valeur)
    if isinstance(valeur, str):
        return valeur.strip()
    return valeur


def apply_to_workbook(wb: Any, reviews: Sequence[Review], *, today: date) -> dict[tuple[str, str], Any]:
    """Écrit les propositions dans le classeur ouvert (sans l'enregistrer) ; rend {(onglet, cellule) : valeur}.

    Une ligne ajoutée va sous la dernière ligne remplie ; une modification écrit la ligne trouvée à
    l'examen, après avoir vérifié qu'elle porte toujours la clé.

    Raises:
        WriteRefused: clé qui ne se lit plus à la ligne attendue, ou cellule à formule ; rien n'est enregistré.
    """
    cellules: dict[tuple[str, str], Any] = {}
    ordre = sorted(reviews, key=lambda r: (_WRITE_ORDER.index(r.proposal.sheet), r.proposal.rank))
    for r in ordre:
        p, spec = r.proposal, r.proposal.spec
        ws = wb[p.sheet]
        valeurs = dict(p.values)
        if p.sheet == MAPPINGS and p.action == ADD and "Gardée le" not in valeurs:
            valeurs["Gardée le"] = today.isoformat()
        index = master.index_colonnes(ws, [*valeurs, *p.key], onglet=p.sheet)
        if p.action == ADD:
            rang = max(master.derniere_ligne_remplie(ws), 1) + 1
        else:
            rang = r.row
            ecoles = _schools_of(wb)
            for colonne, attendu in p.key.items():
                lue = ws.cell(row=rang, column=index[colonne]).value
                if _key_value(colonne, lue, spec, ecoles) != _key_value(colonne, attendu, spec, ecoles):
                    raise WriteRefused(f"proposition {p.id} : la ligne {rang} de « {p.sheet} » ne porte plus la clé "
                                       f"attendue (« {colonne} » = {lue!r}) ; rien n'est écrit, relancez")
        for colonne, valeur in valeurs.items():
            cellule = ws.cell(row=rang, column=index[colonne])
            if cellule.data_type == "f" or (isinstance(cellule.value, str) and cellule.value.startswith("=")):
                raise WriteRefused(f"proposition {p.id} : la cellule {cellule.coordinate} de « {p.sheet} » contient une "
                                   "formule : l'outil ne l'écrase jamais ; rien n'est écrit")
            ecrite = _cell_value(colonne, valeur, spec)
            cellule.value = ecrite
            if isinstance(ecrite, str):
                cellule.data_type = "s"
            if isinstance(ecrite, date):
                cellule.number_format = "DD/MM/YYYY"
            cellules[(p.sheet, cellule.coordinate)] = ecrite
        r.written_row = rang
    return cellules


def _schools_of(wb: Any) -> list[dict[str, Any]]:
    if SCHOOLS not in wb.sheetnames:
        return []
    lignes = list(wb[SCHOOLS].iter_rows(values_only=True))
    if not lignes:
        return []
    entetes = [_nfc(v) for v in lignes[0]]
    return [{e: v for e, v in zip(entetes, ligne)} for ligne in lignes[1:]]


# ──────────────────────────────────────────────────────────────────────
# Aperçu sur copie : le mois préparé avant et après
# ──────────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class DraftChange:
    """Ce qui change, pour un brouillon du mois, entre la préparation d'avant et celle d'après."""

    identifier: str
    school: str
    total_before: Decimal | None
    total_after: Decimal | None
    amount_changed: bool
    other_changes: tuple[str, ...] = ()

    def en_json(self) -> dict[str, Any]:
        return {"identifiant": self.identifier, "ecole": self.school, "total_avant": self.total_before,
                "total_apres": self.total_after, "montant_change": self.amount_changed,
                "autres_changements": list(self.other_changes)}


def _amounts(b: "Brouillon | None") -> tuple:
    if b is None:
        return ()
    return (b.total_ht, tuple(sorted((l.cle_seance, l.heures, l.taux, l.montant) for l in b.lignes)))


def compare_drafts(avant: "Preparation", apres: "Preparation") -> list[DraftChange]:
    """Un `DraftChange` par brouillon de l'une ou l'autre préparation, dans l'ordre des identifiants.

    Un montant change quand le total HT, ou les heures, le taux ou le montant d'une séance changent,
    ou quand un brouillon apparaît ou disparaît.
    """
    a = {b.identifiant: b for b in avant.brouillons}
    p = {b.identifiant: b for b in apres.brouillons}
    changes = []
    for ident in sorted(a.keys() | p.keys()):
        b_avant, b_apres = a.get(ident), p.get(ident)
        autres = []
        if b_avant is not None and b_apres is not None:
            for nom, attribut in (("statut", "statut"), ("échéance", "echeance"), ("contrat", "contrat"),
                                  ("bon de commande", "bon_commande")):
                if getattr(b_avant, attribut) != getattr(b_apres, attribut):
                    autres.append(f"{nom} : {getattr(b_avant, attribut)} → {getattr(b_apres, attribut)}")
            nouveaux = sorted(set(b_apres.blocages) - set(b_avant.blocages))
            autres += [f"blocage : {x}" for x in nouveaux]
        elif b_avant is None:
            autres.append("brouillon nouveau")
        else:
            autres.append("brouillon disparu")
        ecole = (b_apres or b_avant).ecole
        changes.append(DraftChange(ident, ecole, b_avant.total_ht if b_avant else None,
                                   b_apres.total_ht if b_apres else None, _amounts(b_avant) != _amounts(b_apres),
                                   tuple(autres)))
    return changes


@dataclass
class Simulation:
    month: str
    master_fingerprint: str
    drafts: list[DraftChange] = field(default_factory=list)          # tout appliqué, chaque brouillon
    all_error: str | None = None
    auto_changes: list[DraftChange] = field(default_factory=list)    # propositions à appliquer, ensemble


def _resave_in_values(chemin: Path) -> None:
    from openpyxl import load_workbook

    wb = load_workbook(chemin, data_only=True)
    try:
        wb.save(chemin)
    finally:
        wb.close()


def _run(copie: "Profil", base: bytes, reviews: Sequence[Review], month: str, contenu_ics: bytes | None,
         maintenant: datetime) -> "Preparation":
    from openpyxl import load_workbook

    from facturation import preparation as prp
    from facturation import regles

    copie.master.write_bytes(base)
    if reviews:
        wb = load_workbook(copie.master)
        try:
            apply_to_workbook(wb, reviews, today=maintenant.date())
            wb.save(copie.master)
        finally:
            wb.close()
    lu = master.lire_master(copie.master)
    regles.regles_par_ecole(lu.regles_facturation)
    return prp.lancer_preparation(copie, month, contenu_ics=contenu_ics, maintenant=maintenant)


def simulate(profil: "Profil", reviews: list[Review], month: str, *, contenu_ics: bytes | None = None,
             maintenant: datetime, threshold: float = DEFAULT_THRESHOLD) -> Simulation:
    """Essaie les propositions sur une copie de travail hors dépôt, puis classe chacune (`classify`).

    Le mois est préparé sur la copie avant toute proposition ; puis après chaque proposition non
    refusée (avec celles dont elle dépend) : un brouillon dont un montant change, ou une préparation
    impossible, la font demander ou refuser ; puis après toutes ; puis après celles à appliquer,
    ensemble. Le vrai MASTER n'est jamais ouvert en écriture.

    Raises:
        SimulationImpossible: racine dans un dépôt, copie impossible, ou préparation du mois
            impossible avant toute proposition (agenda, MASTER) ; rien n'est écrit.
    """
    from facturation import preparation as prp
    from facturation import rejeu

    try:
        chemins.refuser_racine_dans_un_depot(profil.racine)
    except ValueError as exc:
        raise SimulationImpossible(str(exc)) from exc
    empreinte = fichiers.empreinte_fichier(profil.master)
    simulation = Simulation(month=month, master_fingerprint=empreinte)
    ancienne_racine = fmt._DATA_ROOT
    try:
        temporaire, copie = rejeu._copier_entite(profil)
    except rejeu.RejeuImpossible as exc:
        raise SimulationImpossible(str(exc)) from exc
    try:
        _resave_in_values(copie.master)
        base = copie.master.read_bytes()
        try:
            avant = _run(copie, base, [], month, contenu_ics, maintenant)
        except (prp.PreparationImpossible, ValueError, OSError, master.MasterVerrouille) as exc:
            raise SimulationImpossible(f"préparation de {month} sur la copie impossible : {exc}") from exc
        by_id = {r.proposal.id: r for r in reviews}
        for r in reviews:
            if r.status == REFUSED:
                continue
            groupe = [r, *(by_id[d] for d in _all_dependencies(r, by_id))]
            try:
                apres = _run(copie, base, groupe, month, contenu_ics, maintenant)
            except (prp.PreparationImpossible, ValueError, OSError, WriteRefused, master.MasterVerrouille) as exc:
                r.status, r.refusal = REFUSED, f"le MASTER de la copie ne se prépare plus avec cette proposition : {exc}"
                continue
            r.draft_changes = [c for c in compare_drafts(avant, apres) if c.amount_changed]
        for r in reviews:
            for dep in _all_dependencies(r, by_id):
                if by_id[dep].status == REFUSED and r.status != REFUSED:
                    r.status, r.refusal = REFUSED, f"dépend de la proposition {dep}, refusée"
        valides = [r for r in reviews if r.status != REFUSED]
        if valides:
            try:
                simulation.drafts = compare_drafts(avant, _run(copie, base, valides, month, contenu_ics, maintenant))
            except (prp.PreparationImpossible, ValueError, OSError, WriteRefused, master.MasterVerrouille) as exc:
                simulation.all_error = str(exc)
        classify(reviews, threshold=threshold)
        auto = [r for r in reviews if r.status == TO_APPLY]
        if auto:
            try:
                ensemble = compare_drafts(avant, _run(copie, base, auto, month, contenu_ics, maintenant))
                simulation.auto_changes = [c for c in ensemble if c.amount_changed]
            except (prp.PreparationImpossible, ValueError, OSError, WriteRefused, master.MasterVerrouille) as exc:
                simulation.auto_changes = []
                for r in auto:
                    r.status = TO_ASK
                    r.reasons.append(f"ensemble, ces propositions empêchent la préparation de {month} : {exc}")
            if simulation.auto_changes:
                touches = ", ".join(c.identifier for c in simulation.auto_changes)
                for r in auto:
                    r.status = TO_ASK
                    r.reasons.append(f"ensemble, les propositions à appliquer changent un montant ({touches})")
    finally:
        fmt._DATA_ROOT = ancienne_racine
        fmt._MASTER_DATA_CACHE.clear()
        rejeu._supprimer_arbre(temporaire)  # noqa: SLF001 — même copie de travail que le rejeu
    return simulation


def classify(reviews: list[Review], *, threshold: float = DEFAULT_THRESHOLD) -> None:
    """Range chaque proposition non refusée : à appliquer, ou à demander à Adrian (avec ses motifs)."""
    by_id = {r.proposal.id: r for r in reviews}
    for r in reviews:
        if r.status == REFUSED:
            continue
        if r.draft_changes and not any("montant des brouillons" in m for m in r.reasons):
            touches = ", ".join(f"{c.identifier} ({c.total_before} → {c.total_after})" for c in r.draft_changes)
            r.reasons.append(f"change un montant des brouillons en cours : {touches}")
        r.status = TO_ASK if r.reasons else TO_APPLY
    changed = True
    while changed:   # une proposition qui dépend d'une proposition à demander est à demander
        changed = False
        for r in reviews:
            if r.status != TO_APPLY:
                continue
            attente = [d for d in _all_dependencies(r, by_id) if by_id[d].status == TO_ASK]
            if attente:
                r.status = TO_ASK
                r.reasons.append(f"dépend de la proposition {', '.join(attente)}, à demander")
                changed = True


# ──────────────────────────────────────────────────────────────────────
# Écriture au vrai MASTER
# ──────────────────────────────────────────────────────────────────────


def write_to_master(profil: "Profil", reviews: Sequence[Review], *, expected_fingerprint: str,
                    today: date) -> Path:
    """Écrit au vrai MASTER les propositions `TO_APPLY` (jamais les autres), par le chemin sûr ; rend la sauvegarde.

    Refus avant tout enregistrement : racine dans un dépôt, MASTER changé depuis l'aperçu (empreinte),
    perte à l'enregistrement par openpyxl, classeur ouvert ou verrou d'un autre poste, clé qui ne se
    lit plus. Après l'enregistrement : un événement `regle_proposee` par proposition au journal des
    écritures, avec sa pièce source, puis relecture (seules les cellules annoncées ont changé).

    Raises:
        WriteRefused: refus avant l'enregistrement ; rien n'est écrit.
        WriteNotConform: MASTER écrit, mais journal ou relecture en échec ; le message cite la sauvegarde.
        master.MasterVerrouille: classeur ouvert, ou verrou d'un autre poste.
    """
    from facturation import registre

    a_ecrire = [r for r in reviews if r.status == TO_APPLY]
    if not a_ecrire:
        raise WriteRefused("aucune proposition à appliquer : rien n'est écrit")
    try:
        chemins.refuser_racine_dans_un_depot(profil.racine)
    except ValueError as exc:
        raise WriteRefused(str(exc)) from exc
    if fichiers.empreinte_fichier(profil.master) != expected_fingerprint:
        raise WriteRefused("le MASTER a changé depuis l'aperçu sur copie (une saisie dans Excel entre-temps ?) : rien "
                           "n'est écrit ; relancez la commande pour un nouvel aperçu")
    pertes = master.fidelite_aller_retour(profil.master)
    if pertes:
        raise WriteRefused(f"un enregistrement du MASTER {profil.master.name} par l'outil perdrait : {' ; '.join(pertes)}. "
                           "Rien n'est écrit : saisissez ces lignes dans Excel, ou retirez d'abord ce que l'outil ne "
                           "sait pas conserver (`facturation profil verifier`)")
    poste = master.poste_courant()
    with master.ecriture_master(profil.master, poste=poste) as sauvegarde:
        if fichiers.empreinte_fichier(profil.master) != expected_fingerprint:
            raise WriteRefused("le MASTER a changé depuis l'aperçu sur copie : rien n'est écrit ; relancez")
        wb = registre._charger(profil.master)  # noqa: SLF001 — même chargement que les écritures du registre
        try:
            onglets_avant = list(wb.sheetnames)
            avant = registre._instantane(wb)  # noqa: SLF001
            cellules = apply_to_workbook(wb, a_ecrire, today=today)
            fichiers.enregistrer_classeur_atomique(wb, profil.master)
        finally:
            wb.close()
        chemin_journal = chemins.journal_ecritures(profil)
        try:
            emplacement: Path = sauvegarde.relative_to(profil.dossier_entite)
        except ValueError:
            emplacement = sauvegarde
        erreur_journal = None
        try:
            for r in a_ecrire:
                p = r.proposal
                plus: dict[str, Any] = {"rang": r.written_row}
                if p.action == MODIFY:
                    plus |= {"cle": p.key, "avant": r.before}
                if r.conflicts:
                    plus["conflits"] = r.conflicts
                if p.comment:
                    plus["commentaire"] = p.comment
                journal.ajouter_evenement(
                    chemin_journal, JOURNAL_EVENT, poste=poste, entite=profil.entite, proposition=p.id,
                    onglet=p.sheet, action=p.action, valeurs=p.values, source=p.source, confiance=p.confidence,
                    modele=p.model, sauvegarde=emplacement, **plus,
                )
        except (OSError, ValueError, TypeError) as exc:
            erreur_journal = exc
        resultat = registre._Resultat(cellules=cellules)  # noqa: SLF001
        ecarts = registre._ecarts_a_la_relecture(profil.master, avant, onglets_avant, resultat)  # noqa: SLF001
    for r in a_ecrire:   # avant tout échec de contrôle : le MASTER est écrit
        r.status = APPLIED
    if erreur_journal is not None or ecarts:
        problemes = []
        if erreur_journal is not None:
            problemes.append(f"le journal des écritures {chemin_journal} n'a pas pu être complété "
                             f"({type(erreur_journal).__name__} : {erreur_journal}) : notez ces écritures à la main")
        if ecarts:
            problemes.append(f"contrôle après écriture non conforme : {' ; '.join(ecarts)}")
        raise WriteNotConform(f"Le MASTER {profil.master.name} a été écrit, mais {' ; '.join(problemes)}. La sauvegarde "
                              f"{sauvegarde} contient le MASTER d'avant l'écriture.", sauvegarde)
    return sauvegarde


def questions_for_adrian(reviews: Sequence[Review]) -> list[str]:
    """La liste groupée des questions pour Adrian : une ligne par proposition à demander."""
    lignes = []
    for r in reviews:
        if r.status != TO_ASK:
            continue
        p = r.proposal
        quoi = ", ".join(f"{c} = {v}" for c, v in p.values.items())
        cle = f" [{', '.join(f'{c} = {v}' for c, v in p.key.items())}]" if p.key else ""
        s = p.source
        lignes.append(f"{p.id} — {p.sheet}, {p.action}{cle} : {quoi} — pièce : {s.get('type')} {s.get('reference')} "
                      f"du {s.get('date')} (« {s.get('extrait')} ») — confiance {p.confidence:.2f} — "
                      f"{' ; '.join(r.reasons)}")
    return lignes
