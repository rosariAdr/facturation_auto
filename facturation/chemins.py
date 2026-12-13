"""chemins.py — Mois, noms d'onglets et arborescence des sorties (P-0b, socle du lot 1).

Tous les chemins se calculent sous `<racine>/<ENTITE>/` (ADR001), à partir du profil :

    <racine>/<ENTITE>/
    ├── <ECOLE>/<ENTITE>_<ECOLE>.xlsx · <ECOLE>/<onglet>.pdf
    │     (ou le dossier de la colonne « Dossier » de `Écoles`, ADR037 ; voir `dossier_ecole`,
    │      et `classeur_ecole` pour une série rangée dans le classeur d'un autre dossier, F-28)
    └── _sorties/
        ├── journal.jsonl                 journal des écritures
        ├── <AAAA-MM>/journal.jsonl       journal du mois
        ├── emissions/<N°>.json · <N°>.final.json · <N°>.pdf · abandonnees/
        ├── audits/
        └── signalements.jsonl
    <dossier du profil>/journal_tache.jsonl

Les fonctions de chemin ne créent aucun dossier. Les noms d'onglet créés par l'outil prennent
les abréviations Janv, Févr, Mars, Avr, Mai, Juin, Juil, Août, Sept, Oct, Nov, Déc (constat du
MASTER réel, contrats des vagues 3 à 5, § 15).

Lectures retenues (validées par Adrian le 28/11/2026) : `.git` peut être un dossier (clone) ou un
fichier (copie de travail `git worktree`) ; un n° de facture ou un code école qui contient un
séparateur de chemin est refusé ; un mois écrit avec des chiffres non ASCII (« ２０２６-12 ») est
refusé ; la racine est comparée après résolution (« .. », liens et jonctions suivis).
"""

from __future__ import annotations

import calendar
import functools
import os
import re
from datetime import date
from pathlib import Path
from typing import TYPE_CHECKING

from facturation import config
from facturation.fichiers import DOSSIER_SAUVEGARDES

if TYPE_CHECKING:  # agenda importe les bibliothèques iCal : pas à l'exécution
    from facturation.agenda import Seance
    from facturation.config import Profil

ABREVIATIONS_MOIS = ("Janv", "Févr", "Mars", "Avr", "Mai", "Juin", "Juil", "Août", "Sept", "Oct", "Nov", "Déc")
NOMS_MOIS = (
    "janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre",
    "octobre", "novembre", "décembre",
)

LONGUEUR_MAX_ONGLET = 31  # limite d'Excel
CARACTERES_INTERDITS_ONGLET = "[]:*?/\\"

COLONNE_DOSSIER = "Dossier"   # onglet `Écoles` du MASTER (ADR037, F-28)
DOSSIER_SORTIES = "_sorties"
NOM_JOURNAL = "journal.jsonl"
NOM_JOURNAL_TACHE = "journal_tache.jsonl"

# Chiffres ASCII seulement : « ２０２６-12 » ferait un second dossier `_sorties/` pour le même mois.
_MOIS_RE = re.compile(r"([0-9]{4})-(0[1-9]|1[0-2])")


# ──────────────────────────────────────────────────────────────────────
# Mois et libellés
# ──────────────────────────────────────────────────────────────────────


def _annee_mois(mois: str) -> tuple[int, int]:
    trouve = _MOIS_RE.fullmatch(mois) if isinstance(mois, str) else None
    if not trouve:
        raise ValueError(f"Mois invalide : « {mois} ». Attendu : AAAA-MM, mois de 01 à 12 (ex. 2026-12).")
    return int(trouve.group(1)), int(trouve.group(2))


def mois_valide(mois: str) -> tuple[date, date]:
    """« AAAA-MM » → (premier jour, dernier jour) du mois.

    Raises:
        ValueError: le texte n'est pas « AAAA-MM » avec un mois de 01 à 12 ; le message le cite.
    """
    annee, numero = _annee_mois(mois)
    return date(annee, numero, 1), date(annee, numero, calendar.monthrange(annee, numero)[1])


def mois_precedent(mois: str) -> str:
    """Mois qui précède « AAAA-MM » (changement d'année compris)."""
    annee, numero = _annee_mois(mois)
    return f"{annee - 1}-12" if numero == 1 else f"{annee}-{numero - 1:02d}"


def mois_suivant(mois: str) -> str:
    """Mois qui suit « AAAA-MM » (changement d'année compris)."""
    annee, numero = _annee_mois(mois)
    return f"{annee + 1}-01" if numero == 12 else f"{annee}-{numero + 1:02d}"


def libelle_periode(mois: str) -> str:
    """Libellé de la période dans un nom d'onglet : « 2026-12 » → « Déc 2026 »."""
    annee, numero = _annee_mois(mois)
    return f"{ABREVIATIONS_MOIS[numero - 1]} {annee}"


def onglet_facture(n_facture: str, periode_label: str) -> str:
    """Nom de l'onglet d'une facture : « <N°> <Période> » (ex. « R_ABC001 Déc 2026 »).

    Raises:
        ValueError: nom vide, de plus de 31 caractères (limite d'Excel), ou qui contient l'un des
            caractères interdits par Excel `[]:*?/\\`.
    """
    nom = f"{str(n_facture).strip()} {str(periode_label).strip()}".strip()
    if not str(n_facture).strip():
        raise ValueError(f"Nom d'onglet sans n° de facture : « {nom} ».")
    if len(nom) > LONGUEUR_MAX_ONGLET:
        raise ValueError(
            f"Nom d'onglet trop long : « {nom} » ({len(nom)} caractères, {LONGUEUR_MAX_ONGLET} au plus "
            "dans Excel). Raccourcissez la période."
        )
    interdits = sorted({c for c in nom if c in CARACTERES_INTERDITS_ONGLET})
    if interdits:
        raise ValueError(
            f"Nom d'onglet « {nom} » : caractère{'s' if len(interdits) > 1 else ''} interdit"
            f"{'s' if len(interdits) > 1 else ''} par Excel : {' '.join(interdits)}."
        )
    return nom


def cle_seance(seance: "Seance") -> str:
    """Identifiant stable d'une occurrence de séance : `<uid>@<début AAAA-MM-JJTHH:MM±hhmm>`."""
    return f"{seance.uid}@{seance.debut:%Y-%m-%dT%H:%M%z}"


# ──────────────────────────────────────────────────────────────────────
# Racine hors dépôt
# ──────────────────────────────────────────────────────────────────────


def refuser_racine_dans_un_depot(racine: Path) -> None:
    """Refuse une racine de données placée dans un dépôt git : aucune donnée réelle dans le dépôt.

    La racine est comparée après résolution (`resolve`) : `<dépôt>/../donnees` est hors du dépôt,
    et une jonction ou un lien symbolique qui mène dans un dépôt y est.

    Raises:
        ValueError: la racine, ou l'un de ses parents, contient `.git` (dossier d'un clone ou
            fichier d'une copie de travail).
    """
    ecrite = Path(racine).expanduser()
    try:
        chemin = ecrite.resolve()
    except (OSError, RuntimeError):  # lecteur absent, boucle de liens : « .. » au moins est résolu
        chemin = Path(os.path.abspath(ecrite))
    for dossier in (chemin, *chemin.parents):
        if (dossier / ".git").exists():
            designation = str(chemin) if chemin == ecrite.absolute() else f"{ecrite} (soit {chemin})"
            raise ValueError(
                f"Racine de données refusée : {designation} est dans le dépôt git {dossier}. Aucune donnée "
                "réelle ne vit dans un dépôt : placez la racine ailleurs (par exemple sur le lecteur "
                "Google Drive) et corrigez [donnees] racine dans le profil."
            )


# ──────────────────────────────────────────────────────────────────────
# Arborescence des sorties
# ──────────────────────────────────────────────────────────────────────


def _nom_sur(valeur: str, quoi: str) -> str:
    """Un élément de chemin (n° de facture, code école, onglet) : non vide, sans séparateur."""
    texte = str(valeur).strip()
    if not texte or texte in (".", "..") or any(c in texte for c in "/\\:"):
        raise ValueError(f"{quoi} invalide pour un nom de fichier : « {valeur} ».")
    return texte


def dossier_sorties(profil: "Profil") -> Path:
    """`<racine>/<ENTITE>/_sorties/` (celui du profil)."""
    return profil.dossier_sorties


def dossier_mois(profil: "Profil", mois: str) -> Path:
    """`_sorties/<AAAA-MM>/` ; un mois invalide lève `ValueError`."""
    mois_valide(mois)
    return dossier_sorties(profil) / mois


def journal_mois(profil: "Profil", mois: str) -> Path:
    """Journal du mois : préparations, décisions, validations."""
    return dossier_mois(profil, mois) / NOM_JOURNAL


def journal_ecritures(profil: "Profil") -> Path:
    """Journal des écritures : émission, abandon, registre, correspondances."""
    return dossier_sorties(profil) / NOM_JOURNAL


def dossier_emissions(profil: "Profil") -> Path:
    return dossier_sorties(profil) / "emissions"


def piece_emission(profil: "Profil", n_facture: str) -> Path:
    return dossier_emissions(profil) / f"{_nom_sur(n_facture, 'N° de facture')}.json"


def piece_finale(profil: "Profil", n_facture: str) -> Path:
    return dossier_emissions(profil) / f"{_nom_sur(n_facture, 'N° de facture')}.final.json"


def pdf_en_attente(profil: "Profil", n_facture: str) -> Path:
    """PDF produit, en attente du contrôle après écriture."""
    return dossier_emissions(profil) / f"{_nom_sur(n_facture, 'N° de facture')}.pdf"


def dossier_abandonnees(profil: "Profil") -> Path:
    return dossier_emissions(profil) / "abandonnees"


@functools.lru_cache(maxsize=8)
def _dossiers_lus(chemin_master: Path, _mtime_ns: int, _taille: int) -> tuple[tuple[str, str], ...]:
    """(code, dossier) de chaque ligne de `Écoles` qui remplit la colonne « Dossier ».

    Relu seulement quand le MASTER change (date et taille dans la clé du cache)."""
    from facturation import master  # import tardif : `master` charge openpyxl

    return tuple(
        (str(ligne.get("Code facturation") or "").strip().upper(), str(ligne.get(COLONNE_DOSSIER) or "").strip())
        for ligne in master.lire_master(chemin_master).ecoles if str(ligne.get(COLONNE_DOSSIER) or "").strip()
    )


def dossier_ecole(profil: "Profil", ecole: str) -> Path:
    """`<racine>/<E>/<Dossier>/` : le dossier de l'école se lit dans la colonne « Dossier » de l'onglet
    `Écoles` du MASTER (ADR037, F-28) ; colonne absente ou vide, ou MASTER absent : `<racine>/<E>/<ECOLE>/`.

    Raises:
        ValueError: « Dossier » qui sortirait du dossier de l'entité (séparateur, « .. », lecteur), qui
            désigne un dossier technique de l'outil (`_sorties`, `sauvegardes`), ou deux dossiers différents
            pour la même école ; le message nomme l'école.
    """
    code = _nom_sur(ecole, "Code école")
    try:
        etat = profil.master.stat()
    except FileNotFoundError:
        return profil.dossier_entite / code
    dossiers = sorted({d for c, d in _dossiers_lus(profil.master, etat.st_mtime_ns, etat.st_size) if c == code.upper()})
    if len(dossiers) > 1:
        raise ValueError(
            f"École {code} : plusieurs dossiers dans la colonne « {COLONNE_DOSSIER} » de l'onglet Écoles du MASTER "
            f"({', '.join(f'« {d} »' for d in dossiers)}) : gardez-en un seul ; le dossier n'est jamais deviné."
        )
    if not dossiers:
        return profil.dossier_entite / code
    dossier = _nom_sur(dossiers[0], f"École {code} : « {COLONNE_DOSSIER} » de l'onglet Écoles")
    if dossier.casefold() in {DOSSIER_SORTIES.casefold(), DOSSIER_SAUVEGARDES.casefold()}:
        raise ValueError(
            f"École {code} : la colonne « {COLONNE_DOSSIER} » de l'onglet Écoles du MASTER vaut « {dossier} », un "
            f"dossier technique de l'outil (journaux, sauvegardes) : donnez à l'école son propre dossier, puis relancez."
        )
    return profil.dossier_entite / dossier


def classeur_attendu(profil: "Profil", ecole: str) -> Path:
    """Classeur de l'école dans son dossier (`dossier_ecole`) : `<E>_<ECOLE>.xlsx`, ou `<E>_<Dossier>.xlsx`
    quand seul ce dernier existe (classeur tenu à la main, nommé d'après son dossier). Un classeur à créer
    prend le nom `<E>_<ECOLE>.xlsx`."""
    code = _nom_sur(ecole, "Code école")
    dossier = dossier_ecole(profil, code)
    par_code = dossier / f"{profil.entite}_{code}.xlsx"
    par_dossier = dossier / f"{profil.entite}_{dossier.name}.xlsx"
    return par_dossier if not par_code.is_file() and par_dossier.is_file() else par_code


def classeur_ecole(profil: "Profil", ecole: str) -> Path:
    """Classeur où vont les factures de l'école : `classeur_attendu` ; s'il n'existe pas, le seul classeur
    d'un autre dossier de l'entité qui porte déjà un N° de la série de l'école (F-28, décision d'Adrian du
    03/12/2026 : la facture y entre, à la suite de la série, avec une alerte, `emission.alerte_classeur`).
    Seule résolution du classeur : la numérotation, l'aperçu, l'émission et le PDF passent par elle.

    Raises:
        ValueError: dossier de l'école invalide (`dossier_ecole`) ; plusieurs classeurs d'autres dossiers
            portent la série de l'école (l'outil ne choisit pas).
    """
    attendu = classeur_attendu(profil, ecole)
    if attendu.is_file():
        return attendu
    from facturation import emission  # import tardif : la recherche lit les titres d'onglets des classeurs

    return emission.classeur_d_un_autre_dossier(profil, ecole, attendu) or attendu


def pdf_facture(profil: "Profil", ecole: str, onglet: str) -> Path:
    """`<dossier du classeur de l'école>/<onglet>.pdf`, à côté du classeur (`classeur_ecole`)."""
    nom = _nom_sur(onglet, "Nom d'onglet")
    return classeur_ecole(profil, ecole).parent / f"{nom}.pdf"


def dossier_audits(profil: "Profil") -> Path:
    return dossier_sorties(profil) / "audits"


def fichier_signalements(profil: "Profil") -> Path:
    return dossier_sorties(profil) / "signalements.jsonl"


def journal_tache(chemin_profil: Path | None) -> Path:
    """Journal de la tâche planifiée, à côté du profil (hors racine : il survit à un lecteur absent)."""
    profil = Path(chemin_profil) if chemin_profil else config.emplacement_par_defaut()
    return profil.parent / NOM_JOURNAL_TACHE
