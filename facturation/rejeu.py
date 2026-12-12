"""rejeu.py — Rejeu des mois déjà facturés, suite de non-régression permanente (F-64).

Deux temps, sans qu'aucune donnée réelle n'entre dans le dépôt : attendus et rapports vivent à côté
des données, sous `<racine>/<ENTITE>/_recette/`.

- `figer(profil, mois)` lit, sans rien écrire dans le MASTER, les factures émises du mois (onglet
  `Factures`, lignes `Sessions` de leurs N°, pièces d'émission) et écrit leurs attendus dans
  `_recette/attendus/<AAAA-MM>.json` : N°, école, contrat, bon de commande, période, échéance,
  séances (date, horaire, heures facturées, taux, libellé) et total HT. Un fichier déjà figé n'est
  remplacé qu'avec `remplacer=True`.
- `rejouer(profil, mois)` copie le dossier de l'entité dans un dossier temporaire, hors de tout dépôt
  git ; dans la copie seulement, retire tout ce qui ferait dire « déjà émise » aux factures du mois
  (lignes `Sessions` et `Factures` de leurs N°, pièces d'émission, événements du journal des
  écritures, onglets des classeurs d'école) ; prépare le mois sur la copie par le chemin de
  `facturation preparer` (`preparation.lancer_preparation`, agenda du profil) ; applique au besoin un
  fichier de décisions comme `facturation decisions appliquer --oui` ; compare chaque brouillon aux
  attendus et écrit le rapport dans `_recette/rapports/<AAAA-MM>_<horodatage>.json`. Le rejeu
  s'arrête à l'aperçu : jamais de validation ni d'émission, et rien n'est écrit dans la vraie racine
  hors de `_recette/rapports/`.

Natures d'écart (`NATURES`) : séance manquante, séance en trop, séance non reconnue (restée dans la
file à classer), heures, taux, total, numéro, échéance, contrat, bon de commande, blocage, école sans
brouillon, brouillon sans facture ; en info seulement : bon de commande repris, non rejouable, séance
hors du mois, école hors du lot ou reportée. Chaque écart porte une gravité : « écart » (le rejeu
diffère de la facture émise) ou « info » (différence attendue, qui ne fait pas échouer le rejeu), et une
cause probable quand elle se déduit de la préparation. Le rapport compte les séances reconnues sur les
séances des factures rejouables (`seances_reconnues` / `seances_rejouables`).

Limites du rejeu, vues au premier rejeu sur les vraies données (correctif F-64) : ce ne sont pas des
défauts de facturation, donc des « info », jamais des écarts :
- bon de commande : quand la copie n'a aucune décision `bon_commande` active pour un brouillon et que la
  facture émise appariée porte une référence, le rejeu ajoute à la copie seulement une décision
  `bon_commande` au format d'un fichier de décisions (source « facture émise <N°> », modèle `rejeu`,
  confiance 1), par le chemin de `decisions appliquer --oui`, puis relance la préparation. Une référence
  du fichier `--decisions` (ou du journal gardé) prime : différente de la facture émise, elle reste un
  écart ;
- séances hors du mois : une séance hors du mois civil et hors des périodes des lignes de l'école
  (`Règles_facturation`) ne peut pas être retrouvée par la préparation du mois. Une facture dont toutes
  les séances sont hors du mois est « non rejouable » (marquée au figeage dans le champ facultatif
  `non_rejouable`, et reclassée à la comparaison pour des attendus figés avant ce champ) ; une facture en
  partie hors du mois n'est comparée que sur ses séances du mois, son total attendu devenant la somme de
  leurs montants ;
- école hors du lot ou reportée (`Statut lot` autre que `Lot 1` dans `Règles_facturation` de la copie,
  pour la ligne du contrat de la facture, sinon pour toutes les lignes de l'école) : facture faite hors
  outil, non rejouable.

Décidé (F-64) :
- les factures du mois sont celles du registre dont la période désigne le mois, celles des pièces
  d'émission du mois, et les N° de `Sessions` absents du registre dont la période (sinon toutes les
  dates de séance) désigne le mois ; une facture abandonnée ou restée « en émission » n'est pas figée
  (listée dans `ignorees`) ; une facture abandonnée reste dans la copie, son N° n'étant jamais
  réutilisé ;
- dans la copie, le MASTER est réenregistré en valeurs (les formules gardent leur dernière valeur
  calculée) : une formule sans valeur en cache se lirait vide après un enregistrement par openpyxl ;
- sans fichier de décisions, les décisions déjà prises pour le mois (journal du mois) restent dans la
  copie : le rejeu redonne le mois tel qu'il a été décidé. Avec `--decisions`, la copie repart sans
  ces décisions : le fichier les remplace ; son champ `preparation` est ignoré, la préparation de la
  copie étant neuve par construction ;
- ni les sauvegardes, ni les PDF, ni les verrous, ni `_recette/`, ni un fichier `agenda.secret` ne
  sont copiés : la préparation ne les lit pas, et l'adresse iCal n'est jamais recopiée ;
- un N° probable qui diffère parce que des factures postérieures de la même série existent est une
  « info » (la série a avancé depuis) ; un libellé différent aussi (les factures d'avant l'outil ne
  portent pas toujours le même libellé) ; les créneaux du mois restés dans la file à classer sans
  facture attendue sont des « info ».

Aucun IBAN, BIC ni SIRET n'entre dans les attendus ni dans le rapport ; toutes les chaînes du
rapport passent par `journal.masquer` (adresses et IBAN masqués, F-26c).
"""

from __future__ import annotations

import dataclasses
import json
import os
import re
import shutil
import stat
import tempfile
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import TYPE_CHECKING, Any
from zoneinfo import ZoneInfo

from facturation import __version__, chemins, fichiers, journal, master
from facturation import pcf_format as fmt

if TYPE_CHECKING:
    from facturation.config import Profil
    from facturation.preparation import Brouillon, LigneBrouillon, Preparation

FORMAT_ATTENDUS = 1
FORMAT_RAPPORT = 1
DOSSIER_RECETTE = "_recette"
DOSSIER_ATTENDUS = "attendus"
DOSSIER_RAPPORTS = "rapports"
PREFIXE_COPIE = "facturation_rejeu_"

ECART, INFO = "écart", "info"

SEANCE_MANQUANTE = "séance manquante"
SEANCE_EN_TROP = "séance en trop"
SEANCE_NON_RECONNUE = "séance non reconnue"
HEURES = "heures"
DECOUPAGE = "journée découpée autrement"
TAUX = "taux"
TOTAL = "total"
NUMERO = "numéro"
ECHEANCE = "échéance"
CONTRAT = "contrat"
BON_COMMANDE = "bon de commande"
LIBELLE = "libellé"
BLOCAGE = "blocage"
ECOLE_SANS_BROUILLON = "école sans brouillon"
BROUILLON_SANS_FACTURE = "brouillon sans facture"
CRENEAU_A_CLASSER = "créneau à classer"
BON_COMMANDE_REPRIS = "bon de commande repris"
NON_REJOUABLE = "non rejouable"
SEANCE_HORS_DU_MOIS = "séance hors du mois"
ECOLE_HORS_LOT = "école hors du lot ou reportée"
INVOICED_BY_HAND = "facturée à la main"
PO_NOT_FROZEN = "bon de commande non figé"
NATURES = (SEANCE_MANQUANTE, SEANCE_EN_TROP, SEANCE_NON_RECONNUE, HEURES, DECOUPAGE, TAUX, TOTAL, NUMERO, ECHEANCE, CONTRAT,
           BON_COMMANDE, LIBELLE, BLOCAGE, ECOLE_SANS_BROUILLON, BROUILLON_SANS_FACTURE, CRENEAU_A_CLASSER,
           BON_COMMANDE_REPRIS, NON_REJOUABLE, SEANCE_HORS_DU_MOIS, ECOLE_HORS_LOT, INVOICED_BY_HAND, PO_NOT_FROZEN)

# Motif d'une facture non rejouable, écrit au figeage dans le champ facultatif `non_rejouable` des attendus.
SEANCES_HORS_DU_MOIS = "séances hors du mois"
# Décision `bon_commande` ajoutée à la copie quand la référence vient de la facture émise.
MODELE_REJEU = "rejeu"

# Ce que la copie ne reprend pas : la préparation ne le lit pas, ou ce ne doit jamais être recopié.
_IGNORES_DOSSIERS = frozenset({DOSSIER_RECETTE.casefold(), fichiers.DOSSIER_SAUVEGARDES.casefold()})
_IGNORES_SUFFIXES = (".pdf", ".verrou")
_IGNORES_NOMS = frozenset({"agenda.secret"})


class RejeuImpossible(RuntimeError):
    """Le rejeu ou le figeage n'a pas pu aller au bout ; rien n'est écrit dans la vraie racine."""


class AttendusAbsents(RejeuImpossible):
    """Aucun fichier d'attendus pour ce mois : lancer `facturation rejouer figer` d'abord."""


class AttendusExistants(RejeuImpossible):
    """Les attendus du mois sont déjà figés : `--remplacer` pour les refaire."""


# ──────────────────────────────────────────────────────────────────────
# Chemins
# ──────────────────────────────────────────────────────────────────────


def dossier_recette(profil: "Profil") -> Path:
    """`<racine>/<ENTITE>/_recette/` : attendus et rapports, hors dépôt, à côté des données."""
    return profil.dossier_entite / DOSSIER_RECETTE


def fichier_attendus(profil: "Profil", mois: str) -> Path:
    chemins.mois_valide(mois)
    return dossier_recette(profil) / DOSSIER_ATTENDUS / f"{mois}.json"


def dossier_rapports(profil: "Profil") -> Path:
    return dossier_recette(profil) / DOSSIER_RAPPORTS


# ──────────────────────────────────────────────────────────────────────
# Petits outils
# ──────────────────────────────────────────────────────────────────────


def _texte(valeur: Any) -> str:
    return "" if valeur is None else str(valeur).strip()


def _decimal(valeur: Any) -> Decimal | None:
    if valeur is None or valeur == "":
        return None
    try:
        return Decimal(str(valeur))
    except (InvalidOperation, ValueError):
        return None


def _centimes(valeur: Any) -> str | None:
    montant = _decimal(valeur)
    return None if montant is None else str(montant.quantize(Decimal("0.01")))


def _nombre(valeur: Any) -> float | None:
    if valeur is None or valeur == "":
        return None
    try:
        return float(valeur)
    except (TypeError, ValueError):
        return None


def _meme_nombre(a: Any, b: Any) -> bool:
    """Deux heures ou deux taux égaux (à 1e-6 près : des float lus d'un classeur)."""
    x, y = _nombre(a), _nombre(b)
    if x is None or y is None:
        return x is None and y is None
    return abs(x - y) < 1e-6


def _hhmm(valeur: Any) -> str | None:
    if valeur is None or valeur == "":
        return None
    if hasattr(valeur, "strftime"):
        return valeur.strftime("%H:%M")
    return _texte(valeur)[:5] or None


def _date_fr(iso: str) -> str:
    try:
        return date.fromisoformat(iso).strftime("%d/%m/%Y")
    except (TypeError, ValueError):
        return str(iso)


def _h(valeur: Any) -> str:
    nombre = _nombre(valeur)
    return "—" if nombre is None else f"{nombre:g}".replace(".", ",") + " h"


def _taux(valeur: Any) -> str:
    nombre = _nombre(valeur)
    return "—" if nombre is None else f"{nombre:g}".replace(".", ",") + " €/h"


def _euros(valeur: Any) -> str:
    montant = _decimal(valeur)
    return "—" if montant is None else f"{montant.quantize(Decimal('0.01'))}".replace(".", ",") + " €"


def _cle(numero: Any) -> str:
    from facturation.registre import cle_numero

    return cle_numero(numero)


# ──────────────────────────────────────────────────────────────────────
# Périmètre du mois rejoué : fenêtre des séances, écoles du lot
# ──────────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class SchoolScope:
    """Ce que la préparation d'un mois peut retrouver, lu de `Règles_facturation`.

    `windows` : par école, les périodes de ses lignes (mois civil, ou cycle) ; une séance d'une facture
    est « dans le mois » si elle tombe dans le mois civil ou dans l'une de ces périodes. `statuses` :
    par école, (n° de contrat, statut lot) de chaque ligne ; une école sans ligne dans le lot ne se
    prépare pas (facture faite hors outil)."""

    month: tuple[date, date]
    windows: Mapping[str, tuple[tuple[date, date], ...]] = field(default_factory=dict)
    statuses: Mapping[str, tuple[tuple[str, str], ...]] = field(default_factory=dict)

    def in_window(self, school: str, day: Any) -> bool:
        """Vrai si la séance du jour `day` (ISO ou date) peut être retrouvée par la préparation du mois ;
        une date illisible compte comme dans le mois (le rejeu la compare, sans rien supposer)."""
        try:
            jour = day if isinstance(day, date) else date.fromisoformat(str(day)[:10])
        except (TypeError, ValueError):
            return True
        periods = (self.month, *self.windows.get(_texte(school).upper(), ()))
        return any(du <= jour <= au for du, au in periods)

    def out_of_batch(self, school: str, contract: Any = None) -> bool:
        """Vrai si l'école (ou la ligne de son contrat) est hors du lot : `Plus tard`, `Hors facturation`
        ou statut vide. Une école sans ligne dans `Règles_facturation` n'est pas « hors du lot » : elle
        reste un écart (école sans règle)."""
        from facturation.regles import LOT_DEFAUT

        lines = self.statuses.get(_texte(school).upper(), ())
        if not lines:
            return False
        in_batch = _forme_statut(LOT_DEFAUT)
        wanted = _texte(contract).casefold()
        own = [statut for contrat, statut in lines if wanted and contrat.casefold() == wanted]
        return all(_forme_statut(statut) != in_batch for statut in (own or [s for _, s in lines]))


def _forme_statut(statut: Any) -> str:
    return " ".join(_texte(statut).casefold().split())


def read_school_scope(lu: "master.Master", mois: str) -> SchoolScope:
    """Périmètre du mois d'après `Règles_facturation` ; règles illisibles : le mois civil seul, aucune
    école hors du lot (le rejeu compare alors tout, comme avant)."""
    import warnings

    from facturation.regles import periode_a_facturer, regles_par_ecole

    debut, fin = chemins.mois_valide(mois)
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            regles = regles_par_ecole(lu.regles_facturation)
    except (ValueError, TypeError):
        return SchoolScope(month=(debut, fin))
    windows: dict[str, list[tuple[date, date]]] = {}
    statuses: dict[str, list[tuple[str, str]]] = {}
    for regle in regles.values():
        statuses.setdefault(regle.ecole, []).append((_texte(regle.n_contrat), _texte(regle.statut_lot)))
        try:
            windows.setdefault(regle.ecole, []).append(periode_a_facturer(regle, debut.year, debut.month))
        except (ValueError, NotImplementedError):
            pass
    return SchoolScope(month=(debut, fin), windows={k: tuple(v) for k, v in windows.items()},
                       statuses={k: tuple(v) for k, v in statuses.items()})


def split_sessions(facture: Mapping[str, Any], scope: SchoolScope) -> tuple[list[Mapping[str, Any]],
                                                                            list[Mapping[str, Any]]]:
    """(séances dans le mois, séances hors du mois) d'une facture attendue."""
    ecole = _texte(facture.get("ecole"))
    inside, outside = [], []
    for seance in facture.get("seances") or []:
        (inside if scope.in_window(ecole, seance.get("date")) else outside).append(seance)
    return inside, outside


# ──────────────────────────────────────────────────────────────────────
# Figer les attendus
# ──────────────────────────────────────────────────────────────────────


def _periode_designe(periode: str, mois: str) -> bool | None:
    """Vrai si la période désigne le mois, faux si elle en désigne un autre, None si illisible."""
    from facturation.commandes.registre import _mois_de_la_periode

    designe = _mois_de_la_periode(periode or "")
    if designe is None:
        return None
    debut, _ = chemins.mois_valide(mois)
    return designe == (debut.year, debut.month)


def _seance_sessions(ligne) -> dict[str, Any]:
    return {
        "date": ligne.date_seance.isoformat() if ligne.date_seance else None,
        "debut": _hhmm(ligne.debut), "fin": _hhmm(ligne.fin),
        "heures": ligne.duree_h, "taux": ligne.taux, "montant": _centimes(ligne.total_ht),
        "libelle": ligne.module or None, "promotion": ligne.promotion or None, "intitule": ligne.summary or None,
    }


def _seance_piece(ligne: Mapping[str, Any]) -> dict[str, Any]:
    debut, fin = _texte(ligne.get("debut")), _texte(ligne.get("fin"))
    return {
        "date": _texte(ligne.get("date"))[:10] or None,
        "debut": debut[11:16] if len(debut) >= 16 else None, "fin": fin[11:16] if len(fin) >= 16 else None,
        "heures": _nombre(ligne.get("heures")), "taux": _nombre(ligne.get("taux")),
        "montant": _centimes(ligne.get("montant")), "libelle": ligne.get("libelle") or None,
        "promotion": ligne.get("promotion") or None, "intitule": ligne.get("intitule") or None,
    }


def attendus_du_mois(profil: "Profil", mois: str, *, maintenant: datetime | None = None) -> dict[str, Any]:
    """Attendus des factures émises du mois, lus sans rien écrire (MASTER, registre, pièces d'émission).

    Raises:
        RejeuImpossible: MASTER ou registre illisible, ou aucune facture émise pour ce mois.
    """
    from facturation import registre
    from facturation.sessions import lire_sessions

    chemins.mois_valide(mois)
    debut_mois, fin_mois = chemins.mois_valide(mois)
    try:
        lu = master.lire_master(profil.master)
        lignes_registre = registre.lire_registre(lu)
        sessions, _ = lire_sessions(lu)
        pieces = journal.pieces_emission(profil)
    except (OSError, ValueError, master.MasterVerrouille) as exc:
        raise RejeuImpossible(f"lecture des factures émises impossible : {fichiers.masquer_secrets(str(exc))}") from exc

    par_numero: dict[str, dict[str, Any]] = {}
    ignorees: dict[str, str] = {}
    abandonnes = {_cle(l.n_facture) for l in sessions if l.abandonnee}
    du_registre = {_cle(l.n_facture): l for l in lignes_registre if _cle(l.n_facture)}

    for cle, ligne in du_registre.items():
        designe = _periode_designe(ligne.periode, mois)
        if designe is None:
            designe = ligne.date_emission is not None and debut_mois <= ligne.date_emission <= fin_mois
        if not designe:
            continue
        if ligne.statut_saisi in (registre.ABANDONNEE, registre.EN_EMISSION):
            ignorees[cle] = ligne.statut_saisi
            continue
        par_numero[cle] = {"registre": ligne}
    for piece in pieces:
        if piece.mois != mois:
            continue
        cle = _cle(piece.n_facture)
        if piece.statut != journal.EMISE:
            ignorees.setdefault(cle, piece.statut)
            par_numero.pop(cle, None)
            continue
        if cle not in ignorees:
            par_numero.setdefault(cle, {})["piece"] = piece
    hors_registre: dict[str, list] = {}
    for ligne in sessions:
        cle = _cle(ligne.n_facture)
        if cle and cle not in du_registre and cle not in abandonnes:
            hors_registre.setdefault(cle, []).append(ligne)
    for cle, lignes in hors_registre.items():
        designe = _periode_designe(lignes[0].periode, mois)
        if designe is None:
            dates = [l.date_seance for l in lignes if l.date_seance]
            designe = bool(dates) and all(debut_mois <= d <= fin_mois for d in dates)
        if designe and cle not in ignorees:
            par_numero.setdefault(cle, {})
    if not par_numero:
        raise RejeuImpossible(
            f"aucune facture émise trouvée pour {mois} (registre `Factures`, `Sessions`, pièces d'émission) : "
            "rien à figer"
        )

    scope = read_school_scope(lu, mois)
    factures = []
    for cle in sorted(par_numero):
        sources = par_numero[cle]
        ligne_r = sources.get("registre")
        piece = sources.get("piece")
        brouillon = piece.brouillon if piece is not None else {}
        lignes_s = sorted((l for l in sessions if _cle(l.n_facture) == cle and not l.abandonnee),
                          key=lambda l: (l.date_seance or date.min, l.debut is None, str(l.debut), l.rang))
        provenance = []
        if ligne_r is not None:
            provenance.append("Factures")
        if lignes_s:
            seances = [_seance_sessions(l) for l in lignes_s]
            provenance.append("Sessions")
        else:
            seances = [_seance_piece(l) for l in brouillon.get("lignes") or []]
        if piece is not None:
            provenance.append("pièce d'émission")
        ecole = (ligne_r.ecole if ligne_r is not None else "") or (lignes_s[0].ecole if lignes_s else "") \
            or _texte(brouillon.get("ecole"))
        total = ligne_r.total_ht if ligne_r is not None and ligne_r.total_ht is not None else None
        if total is None and lignes_s and all(l.total_ht is not None for l in lignes_s):
            total = sum((l.total_ht for l in lignes_s), Decimal("0"))
        if total is None:
            total = _decimal(brouillon.get("total_ht"))
        echeance = ligne_r.echeance.isoformat() if ligne_r is not None and ligne_r.echeance else (
            _texte(brouillon.get("echeance")) or None)
        emission = ligne_r.date_emission.isoformat() if ligne_r is not None and ligne_r.date_emission else (
            _texte(brouillon.get("date_emission")) or None)
        factures.append({
            "n_facture": cle,
            "ecole": ecole,
            "identifiant": piece.identifiant if piece is not None else None,
            "contrat": (ligne_r.contrat if ligne_r is not None and ligne_r.contrat else None)
                       or (_texte(brouillon.get("contrat")) or None),
            "bon_commande": _texte(brouillon.get("bon_commande")) or None,
            "periode": (ligne_r.periode if ligne_r is not None else "") or (lignes_s[0].periode if lignes_s else ""),
            "date_emission": emission,
            "echeance": echeance,
            "total_ht": _centimes(total),
            "sources": provenance,
            "seances": seances,
        })
        dans_le_mois, hors_du_mois = split_sessions(factures[-1], scope)
        factures[-1]["non_rejouable"] = SEANCES_HORS_DU_MOIS if hors_du_mois and not dans_le_mois else None
    maintenant = maintenant or datetime.now(ZoneInfo(profil.fuseau))
    return {
        "format": FORMAT_ATTENDUS, "entite": profil.entite, "mois": mois, "fige_le": maintenant.isoformat(),
        "version_outil": __version__, "factures": factures,
        "ignorees": [{"n_facture": n, "statut": s} for n, s in sorted(ignorees.items())],
    }


def figer(profil: "Profil", mois: str, *, remplacer: bool = False,
          maintenant: datetime | None = None) -> tuple[Path, dict[str, Any]]:
    """Écrit les attendus du mois dans `_recette/attendus/<AAAA-MM>.json` ; ne touche pas au MASTER.

    Raises:
        AttendusExistants: le fichier existe et `remplacer` est faux ; rien n'est écrit.
        RejeuImpossible: lecture impossible, aucune facture émise, ou racine dans un dépôt git.
    """
    try:
        chemins.refuser_racine_dans_un_depot(profil.racine)
    except ValueError as exc:
        raise RejeuImpossible(str(exc)) from exc
    cible = fichier_attendus(profil, mois)
    if cible.exists() and not remplacer:
        raise AttendusExistants(
            f"attendus de {mois} déjà figés : {cible} ; rien n'est écrit. Pour les refaire : "
            f"`facturation rejouer figer --mois {mois} --remplacer`"
        )
    attendus = attendus_du_mois(profil, mois, maintenant=maintenant)
    contenu = journal.masquer(fichiers.en_json(attendus))
    if remplacer:
        fichiers.ecrire_json_atomique(cible, contenu)
    elif not fichiers.creer_json_exclusif(cible, contenu):
        raise AttendusExistants(f"attendus de {mois} figés entre-temps : {cible} ; rien n'est écrit")
    return cible, attendus


def lire_attendus(profil: "Profil", mois: str) -> dict[str, Any]:
    """Attendus figés du mois.

    Raises:
        AttendusAbsents: aucun fichier pour ce mois.
        RejeuImpossible: fichier illisible, d'un autre format, d'une autre entité ou d'un autre mois.
    """
    chemin = fichier_attendus(profil, mois)
    if not chemin.is_file():
        raise AttendusAbsents(
            f"aucun attendu figé pour {mois} ({chemin}) : lancez d'abord `facturation rejouer figer --mois {mois}`"
        )
    try:
        attendus = fichiers.lire_json(chemin)
    except (OSError, ValueError) as exc:
        raise RejeuImpossible(f"attendus illisibles : {exc}") from exc
    if not isinstance(attendus, dict) or attendus.get("format") != FORMAT_ATTENDUS:
        raise RejeuImpossible(f"attendus {chemin} : format inconnu (attendu {FORMAT_ATTENDUS})")
    if attendus.get("entite") != profil.entite or attendus.get("mois") != mois:
        raise RejeuImpossible(
            f"attendus {chemin} : entité {attendus.get('entite')} / mois {attendus.get('mois')}, alors que le rejeu "
            f"porte sur {profil.entite} / {mois} (ADR001)"
        )
    if not isinstance(attendus.get("factures"), list):
        raise RejeuImpossible(f"attendus {chemin} : liste « factures » absente")
    return attendus


# ──────────────────────────────────────────────────────────────────────
# Copie de travail
# ──────────────────────────────────────────────────────────────────────


def _ignorer(dossier: str, noms: list[str]) -> set[str]:
    ignores = set()
    for nom in noms:
        chemin = Path(dossier) / nom
        if nom.startswith(("~$", ".~lock")) or nom in _IGNORES_NOMS:
            ignores.add(nom)
        elif chemin.is_dir() and nom.casefold() in _IGNORES_DOSSIERS:
            ignores.add(nom)
        elif chemin.is_file() and nom.casefold().endswith(_IGNORES_SUFFIXES):
            ignores.add(nom)
    return ignores


def _supprimer_arbre(dossier: Path) -> None:
    """Supprime la copie ; sous Windows, un fichier en lecture seule ou encore tenu se réessaie."""
    def relancer(fonction, chemin, _info):
        try:
            os.chmod(chemin, stat.S_IWRITE)
            fonction(chemin)
        except OSError:
            pass

    for essai in range(3):
        if not dossier.exists():
            return
        try:
            shutil.rmtree(dossier, onerror=relancer)  # noqa: B026 — onexc n'existe qu'à partir de 3.12
        except OSError:
            pass
        if not dossier.exists():
            return
        time.sleep(0.2 * (essai + 1))


def _copier_entite(profil: "Profil") -> tuple[Path, "Profil"]:
    """Copie le dossier de l'entité dans un dossier temporaire hors de tout dépôt git ; rend (dossier
    temporaire, profil de la copie)."""
    temporaire = Path(tempfile.mkdtemp(prefix=PREFIXE_COPIE))
    try:
        chemins.refuser_racine_dans_un_depot(temporaire)
    except ValueError as exc:
        _supprimer_arbre(temporaire)
        raise RejeuImpossible(f"copie de travail refusée : le dossier temporaire est dans un dépôt git ({exc})") from exc
    racine = temporaire / "donnees"
    try:
        shutil.copytree(profil.dossier_entite, racine / profil.entite, ignore=_ignorer)
    except (OSError, shutil.Error) as exc:
        _supprimer_arbre(temporaire)
        raise RejeuImpossible(f"copie du dossier de l'entité impossible : {exc}") from exc
    return temporaire, dataclasses.replace(profil, racine=racine)


def _retirer_lignes_master(chemin: Path, numeros: set[str], by_hand: set[str]) -> dict[str, int]:
    """Retire, dans la copie du MASTER, les lignes `Sessions` (sauf celles des factures `by_hand`, dont les
    séances restent déjà facturées) et `Factures` des N° ; réenregistre le
    classeur en valeurs (formules remplacées par leur dernière valeur calculée)."""
    from openpyxl import load_workbook

    wb = load_workbook(chemin, data_only=True)
    retirees = {}
    try:
        for onglet, colonne in (("Sessions", "N°_Facture"), ("Factures", "N° facture")):
            if onglet not in wb.sheetnames:
                continue
            ws = wb[onglet]
            entetes = [_texte(c.value) for c in ws[1]]
            if colonne not in entetes:
                continue
            indice = entetes.index(colonne) + 1
            vises = numeros - by_hand if onglet == "Sessions" else numeros
            rangs = [r for r in range(2, ws.max_row + 1) if _cle(ws.cell(r, indice).value) in vises]
            for rang in reversed(rangs):
                ws.delete_rows(rang)
            retirees[onglet] = len(rangs)
        wb.save(chemin)
    finally:
        wb.close()
    return retirees


def _retirer_du_journal(chemin: Path, numeros: set[str]) -> int:
    """Retire, de la copie du journal des écritures, les événements des N° (la numérotation les lit)."""
    if not chemin.is_file():
        return 0
    gardees, retirees = [], 0
    for ligne in chemin.read_text(encoding="utf-8-sig").splitlines():
        try:
            evenement = json.loads(ligne)
        except json.JSONDecodeError:
            gardees.append(ligne)
            continue
        if isinstance(evenement, dict) and _cle(evenement.get("n_facture")) in numeros:
            retirees += 1
        else:
            gardees.append(ligne)
    chemin.write_bytes("".join(f"{l}\n" for l in gardees).encode("utf-8"))   # fins de ligne LF, aussi sous Windows
    return retirees


def _retirer_pieces(profil_copie: "Profil", numeros: set[str]) -> int:
    dossier = chemins.dossier_emissions(profil_copie)
    retirees = 0
    if not dossier.is_dir():
        return 0
    for fichier in dossier.iterdir():
        if not fichier.is_file():
            continue
        for suffixe in (".final.json", ".json", ".pdf"):
            if fichier.name.endswith(suffixe) and _cle(fichier.name[: -len(suffixe)]) in numeros:
                fichier.unlink()
                retirees += 1
                break
    return retirees


def _retirer_onglets(profil_copie: "Profil", numeros: set[str]) -> tuple[int, list[str]]:
    """Retire, des classeurs d'école de la copie, les onglets dont le titre porte un N° du mois.

    Rend (onglets retirés, avertissements) ; un classeur illisible est signalé, pas bloquant."""
    from openpyxl import load_workbook

    from facturation.emission import _numeros_d_un_titre

    retires, avertissements = 0, []
    for classeur in sorted(profil_copie.dossier_entite.rglob("*.xlsx")):
        relatif = classeur.relative_to(profil_copie.dossier_entite)
        if classeur == profil_copie.master or relatif.parts[0] == chemins.DOSSIER_SORTIES:
            continue
        try:
            lecture = load_workbook(classeur, read_only=True)
            try:
                a_retirer = [t for t in lecture.sheetnames if {_cle(n) for n in _numeros_d_un_titre(t)} & numeros]
            finally:
                lecture.close()
            if not a_retirer:
                continue
            wb = load_workbook(classeur)
            try:
                for titre in a_retirer:
                    del wb[titre]
                if not wb.sheetnames:
                    wb.create_sheet("Vide")
                wb.save(classeur)
            finally:
                wb.close()
            retires += len(a_retirer)
        except Exception as exc:  # noqa: BLE001 — un classeur abîmé ne retient pas le rejeu
            avertissements.append(f"classeur {relatif.as_posix()} : onglets du mois non retirés ({type(exc).__name__})")
    return retires, avertissements


def preparer_copie(profil_copie: "Profil", attendus: Mapping[str, Any], *, sans_decisions_du_mois: bool,
                   by_hand: Iterable[str] = ()) -> dict[str, Any]:
    """Retire de la copie ce qui ferait dire « déjà émise » aux factures du mois ; rend le relevé des retraits.

    Les lignes `Sessions` des factures faites à la main (`by_hand`) restent : leurs séances sont déjà
    facturées, le moteur ne les prépare pas. Leur ligne `Factures` part comme les autres : sans pièce
    d'émission, elle bloquerait les autres brouillons de l'école (« période déjà facturée hors outil »)."""
    numeros = {_cle(f["n_facture"]) for f in attendus["factures"]}
    mois = attendus["mois"]
    retraits: dict[str, Any] = {"numeros": sorted(numeros)}
    retraits |= {f"lignes_{k.lower()}": v for k, v in _retirer_lignes_master(
        profil_copie.master, numeros, {_cle(n) for n in by_hand}).items()}
    retraits["evenements_journal"] = _retirer_du_journal(chemins.journal_ecritures(profil_copie), numeros)
    retraits["pieces_emission"] = _retirer_pieces(profil_copie, numeros)
    retraits["onglets"], retraits["avertissements"] = _retirer_onglets(profil_copie, numeros)
    dossier_mois = chemins.dossier_mois(profil_copie, mois)
    retraits["decisions_du_mois"] = "retirées (remplacées par le fichier de décisions)" if sans_decisions_du_mois \
        else "gardées"
    if sans_decisions_du_mois and dossier_mois.is_dir():
        _supprimer_arbre(dossier_mois)
    return retraits


# ──────────────────────────────────────────────────────────────────────
# Comparaison
# ──────────────────────────────────────────────────────────────────────


@dataclass
class Ecart:
    nature: str
    gravite: str
    detail: str
    n_facture: str = ""
    ecole: str = ""
    brouillon: str = ""
    attendu: Any = None
    obtenu: Any = None
    cause_probable: str = ""


def _cle_ligne(l: "LigneBrouillon") -> tuple[str, str]:
    return l.date.isoformat(), f"{l.debut:%H:%M}"


def _apparier_seances(attendues: Sequence[Mapping[str, Any]], lignes: Sequence["LigneBrouillon"]
                      ) -> tuple[list[tuple[Mapping[str, Any], "LigneBrouillon"]], list[Mapping[str, Any]],
                                 list["LigneBrouillon"]]:
    """Paires (séance attendue, ligne du brouillon) : même date et même début ; à défaut d'heure
    attendue, même date (la première ligne libre)."""
    libres = list(sorted(lignes, key=lambda l: (l.debut, l.cle_seance)))
    paires, manquantes = [], []
    for seance in attendues:
        trouvee = next((l for l in libres if _cle_ligne(l) == (seance.get("date"), seance.get("debut"))), None)
        if trouvee is None and not seance.get("debut"):
            trouvee = next((l for l in libres if l.date.isoformat() == seance.get("date")), None)
        if trouvee is None:
            manquantes.append(seance)
        else:
            libres.remove(trouvee)
            paires.append((seance, trouvee))
    return paires, manquantes, libres


def _score(facture: Mapping[str, Any], b: "Brouillon") -> tuple[int, int, int]:
    dates = {s.get("date") for s in facture.get("seances") or []}
    return (int(bool(facture.get("identifiant")) and facture.get("identifiant") == b.identifiant),
            int(bool(facture.get("contrat")) and _texte(facture.get("contrat")).casefold() == _texte(b.contrat).casefold()),
            len(dates & {l.date.isoformat() for l in b.lignes}))


def _apparier_factures(factures: Sequence[Mapping[str, Any]], brouillons: Sequence["Brouillon"]
                       ) -> tuple[dict[int, "Brouillon"], list["Brouillon"]]:
    """Facture attendue (rang) → brouillon de la même école, au meilleur score ; rend aussi les brouillons libres."""
    libres = list(brouillons)
    paires: dict[int, Brouillon] = {}
    candidats = sorted(
        ((_score(f, b), -i, i, b) for i, f in enumerate(factures) for b in brouillons
         if b.ecole.upper() == _texte(f.get("ecole")).upper()),
        key=lambda t: (t[0], t[1]), reverse=True)
    for _, _, i, b in candidats:
        if i in paires or b not in libres:
            continue
        paires[i] = b
        libres.remove(b)
    return paires, libres


def _creneau(seance: Mapping[str, Any]) -> str:
    horaire = f" {seance.get('debut')}–{seance.get('fin')}" if seance.get("debut") else ""
    return f"séance du {_date_fr(seance.get('date'))}{horaire}"


def _cause_seance_manquante(seance: Mapping[str, Any], preparation: "Preparation", brouillon: "Brouillon | None"
                            ) -> tuple[str, str]:
    """(nature, cause probable) d'une séance attendue absente du brouillon."""
    jour, debut = seance.get("date"), seance.get("debut")

    def meme(seance_agenda) -> bool:
        return seance_agenda.date.isoformat() == jour and (not debut or f"{seance_agenda.debut:%H:%M}" == debut)

    for a in preparation.a_classer:
        if meme(a.seance):
            return SEANCE_NON_RECONNUE, (f"créneau « {a.seance.intitule} » resté dans la file à classer ({a.raison}) : "
                                         "règle de Correspondances absente ou changée, ou décision manquante")
    for e in preparation.exclues:
        if meme(e.seance):
            return SEANCE_MANQUANTE, f"exclue par une décision ({e.raison})"
    for d in preparation.deja_facturees:
        if d.date.isoformat() == jour:
            return SEANCE_MANQUANTE, f"retrouvée dans Sessions sous le N° {d.n_facture} ({d.certitude})"
    for h in preparation.hors_lot:
        if meme(h.seance):
            return SEANCE_MANQUANTE, f"reconnue pour {h.ecole}, mais son contrat n'est pas dans le lot (Statut lot)"
    for autre in preparation.brouillons:
        if autre is brouillon:
            continue
        if any(l.date.isoformat() == jour and (not debut or f"{l.debut:%H:%M}" == debut) for l in autre.lignes):
            return SEANCE_MANQUANTE, f"rangée dans un autre brouillon ({autre.identifiant}) : règle ou contrat changés"
    return SEANCE_MANQUANTE, ("introuvable dans la préparation : séance retirée ou déplacée dans l'agenda depuis "
                              "l'émission, ou hors de la période du brouillon")


def _numeros_posterieurs(numero: str, connus: Iterable[str]) -> list[str]:
    """N° connus de la même série, plus grands que `numero` (« R_ABC001 » → [« R_ABC002 »…])."""
    trouve = re.fullmatch(r"(.*?)(\d+)", numero)
    if not trouve:
        return []
    serie, rang = trouve.group(1), int(trouve.group(2))
    plus = []
    for n in connus:
        autre = re.fullmatch(r"(.*?)(\d+)", _cle(n))
        if autre and autre.group(1) == serie and int(autre.group(2)) > rang:
            plus.append(_cle(n))
    return sorted(set(plus))


@dataclass
class ReplayableInvoice:
    """Une facture attendue et ce que le rejeu peut en comparer.

    `reason` : None si la facture se rejoue, sinon `ECOLE_HORS_LOT` ou `SEANCES_HORS_DU_MOIS` ;
    `compared` : la facture réduite à ses séances du mois (total : somme de leurs montants, ou None si un
    montant manque), comparée au brouillon ; `outside` : ses séances hors du mois."""

    index: int
    invoice: Mapping[str, Any]
    reason: str | None
    compared: Mapping[str, Any] | None
    outside: list[Mapping[str, Any]]


def classify_invoices(factures: Sequence[Mapping[str, Any]], scope: SchoolScope,
                      by_hand: Iterable[str] = ()) -> list[ReplayableInvoice]:
    """Classe chaque facture attendue : rejouable (séances du mois seulement), école hors du lot, ou
    séances toutes hors du mois (champ `non_rejouable` figé, ou dates relues : attendus d'avant ce champ)."""
    classes = []
    by_hand = {_cle(n) for n in by_hand}
    for i, facture in enumerate(factures):
        inside, outside = split_sessions(facture, scope)
        if _cle(facture.get("n_facture")) in by_hand:
            classes.append(ReplayableInvoice(i, facture, INVOICED_BY_HAND, None, outside))
        elif scope.out_of_batch(facture.get("ecole"), facture.get("contrat")):
            classes.append(ReplayableInvoice(i, facture, ECOLE_HORS_LOT, None, outside))
        elif facture.get("non_rejouable") == SEANCES_HORS_DU_MOIS or (outside and not inside):
            classes.append(ReplayableInvoice(i, facture, SEANCES_HORS_DU_MOIS, None, outside))
        elif outside:
            montants = [_decimal(s.get("montant")) for s in inside]
            total = None if any(m is None for m in montants) else _centimes(sum(montants, Decimal("0")))
            classes.append(ReplayableInvoice(i, facture, None, {**facture, "seances": inside, "total_ht": total},
                                             outside))
        else:
            classes.append(ReplayableInvoice(i, facture, None, facture, []))
    return classes


def pair_replayable(classes: Sequence[ReplayableInvoice], preparation: "Preparation"
                    ) -> tuple[dict[int, "Brouillon"], list["Brouillon"]]:
    """Facture rejouable (`index`) → brouillon de la copie ; rend aussi les brouillons libres."""
    rejouables = [c for c in classes if c.reason is None]
    paires, libres = _apparier_factures([c.compared for c in rejouables], preparation.brouillons)
    return {rejouables[k].index: b for k, b in paires.items()}, libres


def _recognised(seances: Sequence[Mapping[str, Any]], preparation: "Preparation") -> int:
    """Séances attendues retrouvées dans une ligne d'un brouillon de la préparation (même date et même
    début ; même date à défaut d'heure attendue) : reconnues par le moteur."""
    lignes = {_cle_ligne(l) for b in preparation.brouillons for l in b.lignes}
    jours = {cle[0] for cle in lignes}
    return sum(1 for s in seances
               if ((s.get("date"), s.get("debut")) in lignes if s.get("debut") else s.get("date") in jours))


def comparer(attendus: Mapping[str, Any], preparation: "Preparation", *, numeros_connus: Iterable[str] = (),
             scope: SchoolScope | None = None, bons_repris: Mapping[str, str] | None = None,
             by_hand: Iterable[str] = ()) -> tuple[list[dict[str, Any]], list[Ecart]]:
    """Compare chaque facture rejouable au brouillon de la copie ; rend (factures, écarts).

    `scope` : périmètre du mois (`read_school_scope` sur la copie) ; à défaut, le mois civil et aucune
    école hors du lot. `bons_repris` : N° → référence de bon de commande reprise de la facture émise."""
    factures = list(attendus.get("factures") or [])
    debut_mois, fin_mois = chemins.mois_valide(preparation.mois)
    scope = scope or SchoolScope(month=(debut_mois, fin_mois))
    bons_repris = bons_repris or {}
    classes = classify_invoices(factures, scope, by_hand)
    paires, libres = pair_replayable(classes, preparation)
    connus = list(numeros_connus)
    ecarts: list[Ecart] = []
    resume: list[dict[str, Any]] = []
    for classe in classes:
        facture = classe.invoice
        n, ecole = _cle(facture.get("n_facture")), _texte(facture.get("ecole")).upper()
        b = paires.get(classe.index)
        propres: list[Ecart] = []

        def ajouter(nature: str, detail: str, *, gravite: str = ECART, attendu: Any = None, obtenu: Any = None,
                    cause: str = "") -> None:
            propres.append(Ecart(nature, gravite, detail, n, ecole, b.identifiant if b else "", attendu, obtenu, cause))

        if classe.reason == INVOICED_BY_HAND:
            ajouter(INVOICED_BY_HAND, f"facture {n} déclarée facturée à la main : non comparée", gravite=INFO,
                    cause="facture classée à la main à chaque fois (décision d'Adrian), listée dans "
                          "`_recette/a_la_main.txt` ou passée par `--a-la-main`")
        elif classe.reason == ECOLE_HORS_LOT:
            ajouter(ECOLE_HORS_LOT, f"école {ecole} hors du lot ou reportée : facture faite hors outil", gravite=INFO,
                    cause="Statut lot « Plus tard », « Hors facturation » ou vide dans Règles_facturation au moment "
                          "du rejeu : la préparation du mois ne prépare pas cette école")
        elif classe.reason == SEANCES_HORS_DU_MOIS:
            jours = sorted({_date_fr(s.get("date")) for s in classe.outside})
            ajouter(NON_REJOUABLE, f"non rejouable : séances hors du mois ({', '.join(jours) or '—'})", gravite=INFO,
                    cause="séances d'un autre mois facturées sous la période du mois : la préparation du mois ne "
                          "peut pas les retrouver")
        else:
            compared = classe.compared
            for seance in classe.outside:
                ajouter(SEANCE_HORS_DU_MOIS, f"{_creneau(seance)} hors du mois rejoué, non comparée", gravite=INFO,
                        attendu=seance, cause="séance d'un autre mois facturée sous la période du mois")
            if classe.outside and compared.get("total_ht") is None:
                ajouter(TOTAL, "total des seules séances du mois inconnu (montant de séance absent) : total non "
                        "comparé", gravite=INFO, cause="facture en partie hors du mois")
            if n in bons_repris:
                ajouter(BON_COMMANDE_REPRIS, f"bon de commande repris de la facture émise {n} : « {bons_repris[n]} »",
                        gravite=INFO, attendu=bons_repris[n], obtenu=bons_repris[n],
                        cause="aucune décision « bon_commande » dans la copie pour ce brouillon (référence écrite "
                              "autrement à l'époque) : décision ajoutée à la copie seulement")
            if b is None:
                ajouter(ECOLE_SANS_BROUILLON, f"aucun brouillon de l'école {ecole} pour la facture {n}",
                        cause=_cause_sans_brouillon(ecole, compared, preparation))
                for seance in compared.get("seances") or []:
                    nature, cause = _cause_seance_manquante(seance, preparation, None)
                    if nature == SEANCE_NON_RECONNUE:
                        ajouter(nature, _creneau(seance), attendu=seance, cause=cause)
            else:
                _comparer_facture(compared, b, preparation, connus, ajouter)
        ecarts.extend(propres)
        nb = sum(1 for e in propres if e.gravite == ECART)
        rejouable = classe.reason is None
        seances = list((classe.compared or facture).get("seances") or []) if rejouable else \
            list(facture.get("seances") or [])
        if not rejouable:
            statut = "non rejouable"
        else:
            statut = "sans brouillon" if b is None else ("identique" if nb == 0 else "écarts")
        resume.append({
            "n_facture": n, "ecole": ecole, "brouillon": b.identifiant if b else None,
            "numero_probable": b.numero_probable if b else None,
            "total_attendu": facture.get("total_ht"), "total_rejoue": _centimes(b.total_ht) if b else None,
            "seances_attendues": len(seances), "seances_rejouees": len(b.lignes) if b else 0,
            "seances_hors_du_mois": len(classe.outside),
            "seances_reconnues": _recognised(seances, preparation) if rejouable else 0,
            "rejouable": rejouable, "motif_non_rejouable": classe.reason,
            "statut": statut, "ecarts": nb, "infos": len(propres) - nb,
        })
    for b in libres:
        ecarts.append(Ecart(BROUILLON_SANS_FACTURE, ECART,
                            f"brouillon {b.identifiant} ({len(b.lignes)} séance(s), {_euros(b.total_ht)}) sans facture "
                            "émise correspondante", "", b.ecole, b.identifiant, None, _centimes(b.total_ht),
                            "séances ajoutées à l'agenda depuis l'émission, école ou contrat entrés dans le lot, ou "
                            "facture émise hors outil"))
    rattachees = {(s.get("date"), s.get("debut")) for f in factures for s in f.get("seances") or []}
    rattachees_jour = {s.get("date") for f in factures for s in f.get("seances") or [] if not s.get("debut")}
    for a in preparation.a_classer:
        if not debut_mois <= a.seance.date <= fin_mois:
            continue
        cle = (a.seance.date.isoformat(), f"{a.seance.debut:%H:%M}")
        if cle in rattachees or cle[0] in rattachees_jour:
            continue
        ecarts.append(Ecart(CRENEAU_A_CLASSER, INFO,
                            f"créneau du {a.seance.date:%d/%m/%Y} {a.seance.debut:%H:%M}–{a.seance.fin:%H:%M} "
                            f"« {a.seance.intitule} » dans la file à classer ({a.raison})", "", "", "", None, None,
                            "créneau sans facture attendue : réunion ou séance non facturée, à exclure par décision"))
    return resume, ecarts


def _cause_sans_brouillon(ecole: str, facture: Mapping[str, Any], preparation: "Preparation") -> str:
    if ecole in preparation.ecoles_sans_regle:
        return "école sans ligne de Règles_facturation"
    for e in preparation.ecoles_non_preparees:
        if e.ecole.upper() == ecole:
            return f"école non préparée : {e.raison}"
    for identifiant, numero, _ in preparation.deja_emises:
        if identifiant.upper().startswith(f"{ecole}-"):
            return f"brouillon {identifiant} déjà engagé (pièce d'émission {numero} restée dans la copie)"
    if ecole in preparation.ecoles_sans_seance or ecole in getattr(preparation, "ecoles_sans_seance_reconnue", ()):
        return "aucune séance reconnue pour l'école dans la période (règles de Correspondances, file à classer)"
    return "école absente du lot (Statut lot de Règles_facturation) ou aucune séance dans l'agenda"


def _days_split_differently(seances: list[Mapping[str, Any]], lignes: list["LigneBrouillon"],
                            ajouter: Callable[..., None]) -> tuple[list[Mapping[str, Any]], list["LigneBrouillon"]]:
    """Journées découpées autrement : la facture émise et l'agenda n'ont pas le même nombre de créneaux un jour
    donné (une ligne « journée » face à deux créneaux, ou l'inverse), mais le même total d'heures au même
    taux. Ce jour-là est comparé en bloc et donne une info, pas des écarts créneau par créneau.
    Rend les séances et lignes qui restent à comparer une à une."""
    par_jour_attendu: dict[str, list[Mapping[str, Any]]] = {}
    for seance in seances:
        par_jour_attendu.setdefault(_texte(seance.get("date")), []).append(seance)
    par_jour_obtenu: dict[str, list["LigneBrouillon"]] = {}
    for l in lignes:
        par_jour_obtenu.setdefault(l.date.isoformat(), []).append(l)
    regroupes: set[str] = set()
    for jour, attendues in par_jour_attendu.items():
        obtenues = par_jour_obtenu.get(jour) or []
        if not obtenues or len(obtenues) == len(attendues):
            continue
        taux = {_centimes(s.get("taux")) for s in attendues} | {_centimes(l.taux) for l in obtenues}
        heures_attendues = sum((_decimal(s.get("heures")) or Decimal(0)) for s in attendues)
        heures_obtenues = sum((_decimal(l.heures) or Decimal(0)) for l in obtenues)
        if len(taux) != 1 or None in taux or _centimes(heures_attendues) != _centimes(heures_obtenues):
            continue
        regroupes.add(jour)
        ajouter(DECOUPAGE, f"journée du {_date_fr(jour)} : {len(attendues)} ligne(s) facturée(s), "
                           f"{len(obtenues)} créneau(x) à l'agenda, même total ({_h(heures_obtenues)}) au même taux",
                gravite=INFO, attendu=[dict(s) for s in attendues],
                obtenu=[{"date": l.date.isoformat(), "debut": f"{l.debut:%H:%M}", "heures": l.heures} for l in obtenues],
                cause="journée découpée autrement dans l'agenda que sur la facture émise")
    return ([s for s in seances if _texte(s.get("date")) not in regroupes],
            [l for l in lignes if l.date.isoformat() not in regroupes])


def _comparer_facture(facture: Mapping[str, Any], b: "Brouillon", preparation: "Preparation", connus: list[str],
                      ajouter: Callable[..., None]) -> None:
    n = _cle(facture.get("n_facture"))
    seances = list(facture.get("seances") or [])
    seances, lignes = _days_split_differently(seances, list(b.lignes), ajouter)
    paires, manquantes, en_trop = _apparier_seances(seances, lignes)
    for seance in manquantes:
        nature, cause = _cause_seance_manquante(seance, preparation, b)
        ajouter(nature, _creneau(seance), attendu=seance, cause=cause)
    for l in en_trop:
        ajouter(SEANCE_EN_TROP, f"séance du {l.date:%d/%m/%Y} {l.debut:%H:%M}–{l.fin:%H:%M} « {l.intitule} »",
                obtenu={"date": l.date.isoformat(), "debut": f"{l.debut:%H:%M}", "heures": l.heures, "taux": l.taux},
                cause="absente de la facture émise : séance ajoutée à l'agenda depuis l'émission, ou exclue à la main "
                      "à l'époque")
    for seance, l in paires:
        creneau = _creneau(seance)
        if not _meme_nombre(seance.get("heures"), l.heures):
            ajouter(HEURES, f"{creneau} : attendu {_h(seance.get('heures'))}, obtenu {_h(l.heures)}",
                    attendu=seance.get("heures"), obtenu=l.heures,
                    cause=(f"règle d'heures de la ligne {l.cle_tarif} (mode et valeur de Correspondances, tranches) "
                           f"ou durée d'agenda changées (agenda : {_h(l.duree_agenda_h)})"
                           + (", séance classée par décision" if l.classee_par == "décision" else "")))
        if not _meme_nombre(seance.get("taux"), l.taux):
            ajouter(TAUX, f"{creneau} : attendu {_taux(seance.get('taux'))}, obtenu {_taux(l.taux)}",
                    attendu=seance.get("taux"), obtenu=l.taux,
                    cause=f"taux de la ligne de Tarifs « {l.cle_tarif} » changé, ou séance rangée sous une autre clé")
        libelle = _texte(seance.get("libelle"))
        if libelle and libelle != _texte(l.libelle):
            ajouter(LIBELLE, f"{creneau} : attendu « {libelle} », obtenu « {l.libelle} »", gravite=INFO,
                    attendu=libelle, obtenu=l.libelle, cause="libellé de la ligne de facture (module de Correspondances)")
    total_attendu, total_obtenu = _decimal(facture.get("total_ht")), b.total_ht
    if total_attendu is not None and (total_obtenu is None or total_attendu != total_obtenu.quantize(Decimal("0.01"))):
        seances_en_ecart = any(e for e in (manquantes, en_trop)) or any(
            not _meme_nombre(s.get("heures"), l.heures) or not _meme_nombre(s.get("taux"), l.taux) for s, l in paires)
        ajouter(TOTAL, f"total attendu {_euros(total_attendu)}, obtenu {_euros(total_obtenu)}",
                attendu=_centimes(total_attendu), obtenu=_centimes(total_obtenu),
                cause="suit les écarts de séances ci-dessus" if seances_en_ecart
                else "arrondi ou regroupement des lignes (Regroupement de Règles_facturation)")
    if _cle(b.numero_probable) != n:
        posterieurs = _numeros_posterieurs(n, connus)
        if not b.numero_probable and b.blocages:
            ajouter(NUMERO, f"N° attendu {n}, aucun N° probable", gravite=INFO, attendu=n, obtenu=None,
                    cause="brouillon bloqué : le plan d'émission le saute (voir le blocage)")
        elif b.numero_probable and posterieurs:
            ajouter(NUMERO, f"N° attendu {n}, N° probable {b.numero_probable}", gravite=INFO, attendu=n,
                    obtenu=b.numero_probable,
                    cause=f"série avancée depuis par des factures postérieures ({', '.join(posterieurs)})")
        else:
            ajouter(NUMERO, f"N° attendu {n}, N° probable {b.numero_probable or 'inconnu'}", attendu=n,
                    obtenu=b.numero_probable,
                    cause="N° probable inconnu : " + "; ".join(a for a in b.avertissements if "N°" in a)
                    if not b.numero_probable else
                    "numérotation : un N° de la série a été ajouté ou retiré depuis (Sessions, Factures, journal, "
                    "pièces, onglets des classeurs)")
    echeance = _texte(facture.get("echeance"))
    if echeance and (b.echeance is None or b.echeance.isoformat() != echeance):
        ajouter(ECHEANCE, f"échéance attendue {_date_fr(echeance)}, obtenue "
                f"{b.echeance.strftime('%d/%m/%Y') if b.echeance else '—'}", attendu=echeance,
                obtenu=b.echeance.isoformat() if b.echeance else None,
                cause="Délai de paiement de Règles_facturation changé, ou date d'émission différente")
    contrat = _texte(facture.get("contrat"))
    if contrat and contrat.casefold() != _texte(b.contrat).casefold():
        ajouter(CONTRAT, f"contrat attendu « {contrat} », obtenu « {b.contrat or '—'} »", attendu=contrat,
                obtenu=b.contrat, cause="N° de contrat de Règles_facturation ou Réf. contrat de Tarifs changés")
    bon = _texte(facture.get("bon_commande"))
    if bon and bon != _texte(b.bon_commande):
        ajouter(BON_COMMANDE, f"bon de commande attendu « {bon} », obtenu « {b.bon_commande or '—'} »", attendu=bon,
                obtenu=b.bon_commande, cause="décision « bon_commande » absente ou différente")
    for blocage in b.blocages:
        if not bon and "bon de commande" in blocage.casefold():
            ajouter(PO_NOT_FROZEN, f"brouillon {b.identifiant} bloqué faute de bon de commande, et la facture émise "
                    "n'en porte aucun dans les attendus : non comparable", gravite=INFO, obtenu=blocage,
                    cause="facture faite hors outil : sa référence de bon de commande n'a pas été figée ; fournir "
                          "une décision « bon_commande » par --decisions pour la comparer")
            continue
        ajouter(BLOCAGE, f"brouillon {b.identifiant} bloqué : {blocage}", obtenu=blocage,
                cause="la facture émise ne serait plus émissible en l'état")


# ──────────────────────────────────────────────────────────────────────
# Rejeu
# ──────────────────────────────────────────────────────────────────────


@dataclass
class Rapport:
    """Résultat d'un rejeu (écrit en JSON dans `_recette/rapports/`)."""

    mois: str
    entite: str
    rejoue_le: datetime
    attendus: Path
    fige_le: str
    factures: list[dict[str, Any]]
    ecarts: list[Ecart]
    retraits: dict[str, Any]
    decisions: dict[str, Any] | None
    copie: Path | None
    copie_gardee: bool
    fichier: Path | None = None
    avertissements: list[str] = field(default_factory=list)
    bons_repris: dict[str, str] = field(default_factory=dict)

    @property
    def seances_rejouables(self) -> int:
        """Séances des factures rejouables (séances hors du mois et factures non rejouables exclues)."""
        return sum(f["seances_attendues"] for f in self.factures if f.get("rejouable", True))

    @property
    def seances_reconnues(self) -> int:
        """Parmi elles, celles que la préparation de la copie range dans un brouillon."""
        return sum(f.get("seances_reconnues", 0) for f in self.factures if f.get("rejouable", True))

    @property
    def nb_ecarts(self) -> int:
        return sum(1 for e in self.ecarts if e.gravite == ECART)

    @property
    def nb_infos(self) -> int:
        return sum(1 for e in self.ecarts if e.gravite == INFO)

    @property
    def identique(self) -> bool:
        return self.nb_ecarts == 0

    def en_donnees(self) -> dict[str, Any]:
        return journal.masquer(fichiers.en_json({
            "format": FORMAT_RAPPORT, "mois": self.mois, "entite": self.entite, "rejoue_le": self.rejoue_le,
            "version_outil": __version__, "attendus": self.attendus, "fige_le": self.fige_le,
            "identique": self.identique, "nb_ecarts": self.nb_ecarts, "nb_infos": self.nb_infos,
            "seances_reconnues": self.seances_reconnues, "seances_rejouables": self.seances_rejouables,
            "factures": self.factures, "bons_repris": self.bons_repris,
            "ecarts": [dataclasses.asdict(e) for e in self.ecarts],
            "retraits_dans_la_copie": self.retraits, "decisions": self.decisions,
            "copie": {"dossier": self.copie if self.copie_gardee else None, "gardee": self.copie_gardee},
            "avertissements": self.avertissements, "valide_ou_emis": False,
        }))


def by_hand_file(profil: "Profil") -> Path:
    """Liste, tenue à la main, des factures faites à la main à chaque fois : un N° par ligne, texte après
    `#` = motif ; hors dépôt, à côté des attendus."""
    return dossier_recette(profil) / "a_la_main.txt"


def read_by_hand(profil: "Profil") -> set[str]:
    """N° listés dans `_recette/a_la_main.txt` (vide si le fichier manque).

    Raises:
        RejeuImpossible: fichier qui n'est pas en UTF-8."""
    try:
        texte = by_hand_file(profil).read_text("utf-8-sig")   # le Bloc-notes peut écrire un BOM
    except OSError:
        return set()
    except UnicodeDecodeError as exc:
        raise RejeuImpossible(f"{by_hand_file(profil)} n'est pas en UTF-8 : enregistrez-le en UTF-8, puis "
                              "relancez") from exc
    return {ligne.split("#", 1)[0].strip() for ligne in texte.splitlines()} - {""}


def rejouer(profil: "Profil", mois: str, *, contenu_ics: bytes | None = None, decisions: Path | None = None,
            maintenant: datetime | None = None, garder_copie: bool = False,
            retouche: Callable[["Profil"], None] | None = None, a_la_main: Iterable[str] = ()) -> Rapport:
    """Rejoue le mois sur une copie de la racine et compare aux attendus figés ; écrit le rapport.

    `retouche` (tests) modifie la copie juste avant la préparation, jamais la vraie racine.
    `a_la_main` : N° de factures faites à la main à chaque fois (jury, par exemple), ajoutés à ceux de
    `_recette/a_la_main.txt` ; elles donnent une info, pas d'écart.

    Raises:
        AttendusAbsents: aucun attendu figé pour le mois.
        RejeuImpossible: copie, préparation ou fichier de décisions impossibles ; rien n'est écrit dans
            la vraie racine.
    """
    from facturation import fichier_decisions as FD
    from facturation import preparation as prp

    attendus = lire_attendus(profil, mois)
    try:
        chemins.refuser_racine_dans_un_depot(profil.racine)
    except ValueError as exc:
        raise RejeuImpossible(str(exc)) from exc
    by_hand = set(a_la_main) | read_by_hand(profil)
    document = None
    if decisions is not None:
        try:
            document = FD.lire_fichier(decisions)
        except FD.FichierRefuse as exc:
            raise RejeuImpossible(f"fichier de décisions refusé : {'; '.join(exc.motifs) or exc}") from exc
        if document.mois != mois:
            raise RejeuImpossible(f"fichier de décisions du mois {document.mois}, alors que le rejeu porte sur {mois}")
        document = dataclasses.replace(document, preparation=None)
    maintenant = maintenant or datetime.now(ZoneInfo(profil.fuseau))
    ancienne_racine = fmt._DATA_ROOT
    temporaire, copie = _copier_entite(profil)
    try:
        retraits = preparer_copie(copie, attendus, sans_decisions_du_mois=document is not None, by_hand=by_hand)
        if retouche is not None:
            retouche(copie)
        try:
            preparation = prp.lancer_preparation(copie, mois, contenu_ics=contenu_ics, maintenant=maintenant)
        except prp.PreparationImpossible as exc:
            raise RejeuImpossible(f"préparation de la copie impossible : {exc}") from exc
        bilan_decisions = None
        if document is not None:
            bilan_decisions, preparation = _appliquer_decisions(copie, document, preparation, decisions, contenu_ics,
                                                                maintenant)
        try:
            scope = read_school_scope(master.lire_master(copie.master), mois)
        except (OSError, ValueError, master.MasterVerrouille):
            scope = None
        bons_repris, preparation, avertissements_bons = _take_po_from_issued(
            copie, attendus, preparation, scope, contenu_ics, maintenant, by_hand)
        connus: set[str] = set()
        for ecole in {_texte(f.get("ecole")).upper() for f in attendus["factures"]}:
            try:
                from facturation.emission import numeros_connus

                connus |= numeros_connus(profil, ecole)
            except Exception:  # noqa: BLE001 — la cause probable d'un N° s'en passe
                pass
        factures, ecarts = comparer(attendus, preparation, numeros_connus=connus, scope=scope,
                                    bons_repris=bons_repris, by_hand=by_hand)
        rapport = Rapport(mois=mois, entite=profil.entite, rejoue_le=maintenant,
                          attendus=fichier_attendus(profil, mois), fige_le=str(attendus.get("fige_le") or ""),
                          factures=factures, ecarts=ecarts, retraits=retraits, decisions=bilan_decisions,
                          copie=temporaire, copie_gardee=garder_copie,
                          avertissements=list(retraits.get("avertissements") or []) + avertissements_bons,
                          bons_repris=bons_repris)
    finally:
        fmt._DATA_ROOT = ancienne_racine
        fmt._MASTER_DATA_CACHE.clear()
        if not garder_copie:
            _supprimer_arbre(temporaire)
    horodatage = maintenant.strftime("%Y%m%d-%H%M%S")
    cible = dossier_rapports(profil) / f"{mois}_{horodatage}.json"
    rang = 1
    while cible.exists():
        rang += 1
        cible = dossier_rapports(profil) / f"{mois}_{horodatage}-{rang}.json"
    rapport.fichier = cible
    fichiers.ecrire_json_atomique(cible, rapport.en_donnees())
    return rapport


def _missing_po_decisions(copie: "Profil", attendus: Mapping[str, Any], preparation: "Preparation",
                          scope: SchoolScope | None, by_hand: Iterable[str] = ()) -> list[tuple[str, str, str]]:
    """(N°, identifiant de brouillon, référence) des bons de commande à reprendre des factures émises :
    l'attendu porte une référence, et la copie n'a aucune décision `bon_commande` active pour le brouillon
    apparié (une décision du journal gardé, ou du fichier `--decisions`, prime toujours)."""
    from facturation import decisions as D

    debut, fin = chemins.mois_valide(preparation.mois)
    classes = classify_invoices(list(attendus.get("factures") or []), scope or SchoolScope(month=(debut, fin)),
                                by_hand)
    paires, _ = pair_replayable(classes, preparation)
    decidees = {d.cible for d in D.decisions_actives(copie, preparation.mois) if d.nature == D.BON_COMMANDE}
    manquantes = []
    for classe in classes:
        b = paires.get(classe.index)
        reference = _texte(classe.invoice.get("bon_commande"))
        if b is not None and reference and b.identifiant not in decidees:
            manquantes.append((_cle(classe.invoice.get("n_facture")), b.identifiant, reference))
    return manquantes


def _take_po_from_issued(copie: "Profil", attendus: Mapping[str, Any], preparation: "Preparation",
                         scope: SchoolScope | None, contenu_ics: bytes | None, maintenant: datetime,
                         by_hand: Iterable[str] = ()) -> tuple[dict[str, str], "Preparation", list[str]]:
    """Ajoute à la copie seulement une décision `bon_commande` par bon manquant, au format d'un fichier de
    décisions (source « facture émise <N°> », modèle `rejeu`, confiance 1), par le chemin de
    `decisions appliquer --oui` (examen, contrôles, journal du mois), puis relance la préparation.

    Rend (N° → référence reprise, préparation, avertissements) ; un refus n'arrête pas le rejeu : le bon
    reste alors un écart, et l'avertissement dit pourquoi."""
    from facturation import fichier_decisions as FD
    from facturation import preparation as prp

    manquantes = _missing_po_decisions(copie, attendus, preparation, scope, by_hand)
    if not manquantes:
        return {}, preparation, []
    document = FD.Document(mois=preparation.mois, entite=copie.entite, preparation=None, decisions=tuple(
        FD.DecisionFichier(rang=rang, nature="bon_commande", cible=identifiant, confiance=1.0,
                           source=f"facture émise {numero}", modele=MODELE_REJEU, bon_commande=reference,
                           commentaire="bon de commande repris de la facture émise (rejeu)")
        for rang, (numero, identifiant, reference) in enumerate(manquantes, start=1)))
    try:
        lu = master.lire_master(copie.master)
        examen = FD.examiner(copie, document, preparation, lu, maintenant=maintenant, poste=master.poste_courant())
        if examen.refusees:
            motifs = "; ".join(f"{d.cible} : {motif}" for d, motif in examen.refusees)
            return {}, preparation, [f"bons de commande des factures émises non repris ({motifs})"]
        appliquees = FD.appliquer(copie, examen, preparation)
        if appliquees:
            preparation = prp.lancer_preparation(copie, preparation.mois, contenu_ics=contenu_ics,
                                                 maintenant=maintenant)
    except (FD.FichierRefuse, FD.ApplicationInterrompue, prp.PreparationImpossible, ValueError, OSError,
            master.MasterVerrouille) as exc:
        raise RejeuImpossible(f"reprise des bons de commande sur la copie impossible : {exc}") from exc
    cibles = {d.cible for d in appliquees}
    return {numero: reference for numero, identifiant, reference in manquantes if identifiant in cibles}, \
        preparation, []


def _appliquer_decisions(copie: "Profil", document, preparation: "Preparation", fichier: Path,
                         contenu_ics: bytes | None, maintenant: datetime) -> tuple[dict[str, Any], "Preparation"]:
    """Applique le fichier de décisions à la copie (comme `decisions appliquer --oui`), puis relance la préparation."""
    from facturation import fichier_decisions as FD
    from facturation import preparation as prp

    try:
        lu = master.lire_master(copie.master)
        examen = FD.examiner(copie, document, preparation, lu, maintenant=maintenant, poste=master.poste_courant())
    except FD.FichierRefuse as exc:
        raise RejeuImpossible(f"fichier de décisions refusé : {'; '.join(exc.motifs) or exc}") from exc
    except (ValueError, OSError, master.MasterVerrouille) as exc:
        raise RejeuImpossible(f"fichier de décisions : {exc}") from exc
    if examen.refusees:
        motifs = "; ".join(f"{d.nature} {d.cible} : {motif}" for d, motif in examen.refusees)
        raise RejeuImpossible(f"fichier de décisions : {len(examen.refusees)} décision(s) refusée(s), rien n'est "
                              f"appliqué ({motifs})")
    try:
        appliquees = FD.appliquer(copie, examen, preparation) if examen.a_appliquer else []
        if appliquees:
            preparation = prp.lancer_preparation(copie, preparation.mois, contenu_ics=contenu_ics,
                                                 maintenant=maintenant)
    except (FD.ApplicationInterrompue, prp.PreparationImpossible, ValueError, OSError) as exc:
        raise RejeuImpossible(f"application des décisions sur la copie impossible : {exc}") from exc
    bilan = {"fichier": fichier, "appliquees": len(appliquees),
             "a_demander": [{"nature": d.nature, "cible": d.cible, "confiance": d.confiance}
                            for d, _ in examen.a_demander]}
    return bilan, preparation


# ──────────────────────────────────────────────────────────────────────
# Affichage
# ──────────────────────────────────────────────────────────────────────


def resume_texte(rapport: Rapport) -> str:
    """Résumé lisible du rejeu (français), sans montant inventé : tout vient des attendus et des brouillons."""
    lignes = [f"Rejeu de {len(rapport.factures)} facture(s) émise(s), attendus figés le {rapport.fige_le[:10] or '—'}."]
    if rapport.decisions is not None:
        lignes.append(f"Décisions appliquées à la copie : {rapport.decisions['appliquees']} "
                      f"({len(rapport.decisions['a_demander'])} à demander, non appliquées).")
    lignes.append(f"Copie de travail : {rapport.copie} ({'gardée' if rapport.copie_gardee else 'supprimée'}).")
    par_facture: dict[str, list[Ecart]] = {}
    for e in rapport.ecarts:
        par_facture.setdefault(e.n_facture, []).append(e)
    for f in rapport.factures:
        n = f["n_facture"]
        etat = {"identique": "identique", "écarts": f"{f['ecarts']} écart(s)",
                "sans brouillon": "aucun brouillon",
                "non rejouable": f"non rejouable ({f.get('motif_non_rejouable') or '—'})"}[f["statut"]]
        lignes.append(f"  {n} ({f['ecole']}) : {etat} — {f['seances_rejouees']}/{f['seances_attendues']} séance(s), "
                      f"attendu {_euros(f['total_attendu'])}, rejoué {_euros(f['total_rejoue'])}")
        for e in par_facture.get(n, []):
            lignes.append(_ligne_ecart(e))
    autres = par_facture.get("", [])
    if autres:
        lignes.append("  Hors des factures attendues :")
        lignes.extend(_ligne_ecart(e) for e in autres)
    for avertissement in rapport.avertissements:
        lignes.append(f"  [ATTENTION] {avertissement}")
    lignes.append(f"Séances reconnues : {rapport.seances_reconnues} / {rapport.seances_rejouables} "
                  "(séances des factures rejouables).")
    verdict = "identique aux factures émises" if rapport.identique else f"{rapport.nb_ecarts} écart(s)"
    lignes.append(f"Résultat : {verdict}, {rapport.nb_infos} information(s).")
    if rapport.fichier is not None:
        lignes.append(f"Rapport : {rapport.fichier}")
    lignes.append("Rien n'a été validé ni émis ; la vraie racine n'a reçu que le rapport.")
    return fichiers.masquer_secrets("\n".join(lignes)) + "\n"


def _ligne_ecart(e: Ecart) -> str:
    marque = "-" if e.gravite == ECART else "·"
    cause = f" — cause probable : {e.cause_probable}" if e.cause_probable else ""
    etiquette = e.nature if e.gravite == ECART else f"{e.nature} (info)"
    return f"     {marque} {etiquette} : {e.detail}{cause}"
