"""emission.py — Émission des factures validées, avec reprise (F-17, PROC00 étapes 5 à 7 ; contrats des vagues 3 à 5, § 8.4 à 8.8).

`emettre(profil, mois)` émet les brouillons validés `oui` à l'empreinte courante, et reprend les
factures « en émission ». Les autres (à valider, à revalider, refusées, à corriger, bloquées) sont
sautées avec leur motif : elles ne retiennent jamais les autres (ADR031).

**Recontrôle** (facture sans pièce d'émission) : `fraicheur_master` toujours ; avec `recontrole`,
`preparation.preparer` sur l'agenda lu une seule fois par exécution et un MASTER frais : l'empreinte
doit être celle de la validation. Une facture bloquée ne consomme aucun numéro. Une facture déjà
commencée n'est jamais recontrôlée : son contenu est figé dans sa pièce (un changement relève de F-23).

**Sept étapes**, chacune « sonde, action si la sonde dit à faire, événement `emission` » ; la
vérité est lue sur le disque, jamais seulement dans le journal :

| Étape | Sonde | Action |
|---|---|---|
| `numero` | pièce `emissions/<N°>.json` de l'identifiant | prochain N° (`numeros_connus`), pièce créée en exclusif |
| `classeur` | onglet présent et conforme | contrôle de fidélité, sauvegarde, `facture.ecrire_onglet`, enregistrement atomique, relecture |
| `master` | lignes `Sessions` et ligne `Factures` du N° conformes | une ligne `Sessions` par séance, ligne `Factures` « en émission », un seul enregistrement |
| `cours` | N° dans « N° Facture liée » de chaque ligne retenue | `cours.etape_cours` (F-17b) : heures facturées et à facturer, N° ajouté, son propre enregistrement ; sinon « sans objet » avec « à mettre à jour à la main », sans bloquer |
| `pdf` | PDF en attente au sha256 du dernier `pdf/faite` | `pdf.exporter_onglet_pdf`, hors verrou |
| `controle` | aucune (toujours refait) | onglet, montant relu, MASTER, PDF |
| `finalisation` | PDF final, ligne `Factures` « émise », pièce finale | PDF déplacé dans le dossier de l'école, registre « émise », pièce finale, événement `emise` |

**Temps de traitement (F-29)** : chaque événement final d'une étape porte sa durée (`duree_ms`) ; le
recontrôle a son événement (`etape` « recontrole », sans N°) et la sonde du classeur la sienne
(`sonde_ms`, sur l'événement `classeur`). Un gros classeur d'école se charge en entier quatre fois par
facture au lieu de neuf : le contrôle de fidélité du recontrôle (deux chargements) vaut pour l'étape
`classeur` tant que le sha256 du fichier n'a pas changé ; la sonde et l'écriture partagent un chargement ;
le classeur relu après l'écriture sert à la copie à un onglet du PDF et aux écarts de l'onglet du
`controle`, tant que le fichier garde le sha256 relevé à la relecture ; sinon, chacun recharge le fichier.

Les étapes `numero` à `cours` se font sous `master.ecriture_master` (bloc A), `controle` et
`finalisation` aussi (bloc B) ; le PDF se fait entre les deux, sans tenir le verrou pendant les
180 s possibles de LibreOffice. `MasterVerrouille` à l'entrée d'un bloc, ou une `OSError` (disque
plein), arrêtent toute l'exécution ; `ClasseurVerrouille` ne bloque que sa facture.

Lectures retenues (validées par Adrian le 28/11/2026), là où le contrat se tait :
- les listes `emises`, `deja_emises` et `non_conformes` du rapport portent les N° ; `sautees`,
  `bloquees` et `en_echec` portent l'identifiant en tête (une facture sautée n'a pas de N°), et le
  motif cite le N° quand il existe ; un `PdfImpossible`, ou toute erreur imprévue, est « en échec » ;
- le MASTER (une fois par exécution) et le classeur d'école sont soumis à
  `master.fidelite_aller_retour` dès le recontrôle, avant de consommer un numéro, puis de nouveau
  avant d'y écrire (§ 15 et 17) — pour le classeur, sauf si son sha256 n'a pas changé depuis le
  premier contrôle (F-29) : toute perte refuse l'écriture, sans rien modifier ; le classeur
  ouvert est refusé dès le recontrôle aussi ;
- sans recontrôle de l'agenda, les blocages qui ne dépendent que du MASTER (bon de commande requis,
  destinataire, émetteur, NDA, SIRET, IBAN, BIC, et, comme la préparation, l'anti-doublon contre
  `Sessions` et la période déjà facturée hors outil, T-EMI-17b) sont recalculés quand même
  (T-VAL-07), et l'absence de recontrôle est notée dans l'événement `numero` de la facture ;
- sous le verrou, l'étape `numero` relit les pièces sur le disque : une émission qui en chevauche
  une autre reprend le numéro déjà réservé pour le brouillon, ou le dit « déjà émise » (T-EMI-30) ;
- `abandonner` relancé après une interruption reprend là où il s'est arrêté (ligne `Factures` déjà
  « abandonnée » laissée telle quelle), et range aussi le PDF qu'une finalisation interrompue a déjà
  déposé dans le dossier de l'école (au sha256 du dernier `pdf/faite`) ;
- `a_envoyer.txt` signale une facture émise « incohérente » (PDF final changé ou disparu, registre) ;
- `Période_facture` (§ 15) et `Factures.Période` : le mois en entier suivi de l'année
  (« Décembre 2026 ») ; `Date_log` : la date de `maintenant` ; `Durée_h` : les heures facturées (Q-B4) ;
- une pièce porte, dans `validation`, le rang de la validation consommée (`rang`) : après un
  abandon, le brouillon doit être revalidé (une nouvelle validation au journal) pour être émis sous
  le numéro suivant ; d'ici là il est « abandonnée » ;
- l'événement `pdf/faite` porte le sha256 du PDF (`pdf_sha256`) ; un PDF déjà déplacé dans le
  dossier de l'école au bon sha256 compte comme produit (reprise après une finalisation interrompue) ;
- le contrôle compare aussi l'émetteur, le SIRET, l'IBAN, le BIC et le NDA de l'onglet à ceux du
  brouillon validé ;
- `etat_du_mois` : une facture validée non commencée est « prête à émettre » (étapes à faire, `cours`
  sans objet) ; une facture émise dont le PDF final a changé ou disparu, ou dont la ligne `Factures`
  manque, est « incohérente », comme une facture en émission dont le MASTER est partiel ou dont un
  onglet journalisé « fait » a disparu sans `--refaire-onglet`.
"""

from __future__ import annotations

import os
import re
import secrets
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, time
from decimal import Decimal
from pathlib import Path
from time import perf_counter
from typing import TYPE_CHECKING, Any
from zoneinfo import ZoneInfo

from openpyxl import Workbook, load_workbook
from openpyxl.utils.cell import coordinate_to_tuple

from facturation import agenda, chemins, cours, facture, fichiers, journal, master, registre
from facturation import pcf_format as fmt
from facturation import pdf as pdf_
from facturation import preparation as prp
from facturation.heures import arrondi_centime, ligne_tarif, taux_horaire
from facturation.numerotation import _rangs, lire_numeros, prochain_numero
from facturation.regles import RegleEcole, echeance_selon_regle, regles_par_ecole
from facturation.regles import blocages as blocages_de_la_regle
from facturation.sessions import chercher

if TYPE_CHECKING:
    from facturation.config import Profil

ETAPES = ("numero", "classeur", "master", "cours", "pdf", "controle", "finalisation")

# États d'une étape (EtatFacture.etapes).
FAITE, A_FAIRE, SANS_OBJET, EN_ECHEC, BLOQUEE = "faite", "à faire", "sans objet", "en échec", "bloquée"
# Statuts d'un événement `emission` (schéma de P-0b).
EV_DEBUT, EV_FAITE, EV_SANS_OBJET, EV_ECHEC, EV_BLOQUEE = "début", "faite", "sans objet", "échec", "bloquée"
# Statuts d'une facture (EtatFacture.statut), en plus des états de validation.
PRETE, EN_EMISSION, EMISE, ABANDONNEE, INCOHERENTE = (
    "prête à émettre", journal.EN_EMISSION, journal.EMISE, journal.ABANDONNEE, "incohérente",
)

MESSAGE_NON_CONFORME = "NON CONFORME : ne pas envoyer"
MESSAGE_RIEN_ENVOYE = "Rien n'a été envoyé : programmez l'envoi vous-même."
MESSAGE_SANS_RECONTROLE = "sans recontrôle de l'agenda (--sans-recontrole)"
NOM_A_ENVOYER = "a_envoyer.txt"
COLONNES_SESSIONS = master.ONGLETS_OBLIGATOIRES["Sessions"]
FORMAT_DATE = "DD/MM/YYYY"
TAILLE_MIN_PDF = pdf_.TAILLE_MIN_PDF
STATUTS_REGISTRE_EMIS = (registre.EMISE, registre.ENVOYEE, registre.PAYEE)

# Numéro dans un titre d'onglet, même collé à un mot (« PAID_R_ABC003 », « R_ABC003-Déc 2026 ») :
# chaque départ possible est essayé, `prochain_numero` ne retient que ceux de la série.
_NUMERO_DANS_UN_TITRE = re.compile(r"[A-Z]{1,3}_[A-Z][A-Z0-9]*?_?\d{3}(?!\d)", re.IGNORECASE)

# Agenda vide : `charger_entrees` sans téléchargement, pour relire le seul MASTER (sans recontrôle).
_ICS_VIDE = b"BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//facturation_auto//sans recontrole//FR\r\nEND:VCALENDAR\r\n"


class EmissionBloquee(RuntimeError):
    """Une étape ne peut pas se faire tant qu'une cause n'est pas levée ; rien n'a été écrit par elle."""

    def __init__(self, etape: str, raisons: Sequence[str]):
        self.etape = etape
        self.raisons = [fichiers.masquer_secrets(str(r)) for r in raisons]
        super().__init__(" ; ".join(self.raisons))


class ControleNonConforme(RuntimeError):
    """Le contrôle après écriture a trouvé des écarts : la facture reste « en émission », à ne pas envoyer."""

    def __init__(self, ecarts: Sequence[str]):
        self.ecarts = [fichiers.masquer_secrets(str(e)) for e in ecarts]
        super().__init__(f"{MESSAGE_NON_CONFORME} — " + " ; ".join(self.ecarts))


@dataclass(frozen=True)
class EtatFacture:
    """Où en est une facture du mois (`etat_du_mois`)."""

    identifiant: str
    ecole: str
    n_facture: str | None
    validation: str
    etapes: dict[str, str]        # "faite" | "à faire" | "sans objet" | "en échec" | "bloquée"
    statut: str                   # à valider | à revalider | refusée | à corriger | bloquée | prête à émettre
                                  # | en émission | émise | abandonnée | incohérente
    message: str
    pdf: Path | None


@dataclass(frozen=True)
class RapportEmission:
    """Ce qu'une exécution d'`emettre` a fait."""

    execution: str
    emises: tuple[str, ...]
    deja_emises: tuple[str, ...]
    sautees: tuple[tuple[str, str], ...]
    bloquees: tuple[tuple[str, str], ...]
    en_echec: tuple[tuple[str, str, str], ...]
    non_conformes: tuple[str, ...]
    avertissements: tuple[tuple[str, str], ...] = ()   # (N°, suivi Cours à mettre à jour à la main)

    @property
    def code_retour(self) -> int:
        """2 si une facture est non conforme ; sinon 3 si une facture est sautée, bloquée ou en
        échec, ou si le suivi `Cours` reste à mettre à jour à la main (une action d'Adrian est
        requise) ; sinon 0 (§ 1.6)."""
        if self.non_conformes:
            return 2
        if self.sautees or self.bloquees or self.en_echec or self.avertissements:
            return 3
        return 0


# ──────────────────────────────────────────────────────────────────────
# Petits outils
# ──────────────────────────────────────────────────────────────────────


def _texte(valeur: Any) -> str:
    if valeur is None:
        return ""
    if isinstance(valeur, float) and valeur.is_integer():
        valeur = int(valeur)
    return unicodedata.normalize("NFC", str(valeur)).strip()


def _forme(valeur: Any) -> str:
    return " ".join(_texte(valeur).casefold().split())


def _cle(numero: Any) -> str:
    return registre.cle_numero(numero)


def _sha256(chemin: Path) -> str:
    return fichiers.empreinte_fichier(chemin)


def _relatif(profil: "Profil", chemin: Path) -> str:
    try:
        return Path(chemin).relative_to(profil.dossier_entite).as_posix()
    except ValueError:
        return Path(chemin).as_posix()


def _libelle_mois(mois: str) -> str:
    debut, _ = chemins.mois_valide(mois)
    return f"{chemins.NOMS_MOIS[debut.month - 1]} {debut.year}"


def _periode_sessions(mois: str) -> str:
    """`Période_facture` d'une nouvelle ligne (§ 15) : le mois en entier suivi de l'année."""
    debut, _ = chemins.mois_valide(mois)
    return f"{chemins.NOMS_MOIS[debut.month - 1].capitalize()} {debut.year}"


def _euros(montant: Decimal | None) -> str:
    """Montant à la française, arrondi au centime : « 1 234,56 € » ; « — » s'il est inconnu."""
    if montant is None:
        return "—"
    arrondi = arrondi_centime(montant)
    entier, _, decimales = f"{abs(arrondi):.2f}".partition(".")
    milliers = f"{int(entier):,}".replace(",", " ")
    return f"{'-' if arrondi < 0 else ''}{milliers},{decimales} €"


def _message(exc: BaseException) -> str:
    return fichiers.masquer_secrets(str(exc)) or type(exc).__name__


def _brouillon_de_la_piece(piece: journal.PieceEmission) -> prp.Brouillon:
    """Le brouillon figé dans la pièce d'émission (ce qui a été validé).

    Raises:
        ValueError: pièce dont le brouillon ne se relit pas, ou ne correspond plus à son empreinte.
    """
    try:
        brouillon = prp._brouillon_de(piece.brouillon)  # même relecture que preparation.json
    except (KeyError, IndexError, TypeError, ValueError, ArithmeticError) as exc:
        raise ValueError(
            f"Pièce d'émission {piece.n_facture} : brouillon illisible ({type(exc).__name__} : {exc}) ; gardez la pièce "
            "à sa place et restaurez-la depuis une copie du dossier."
        ) from exc
    if prp.empreinte_brouillon(brouillon) != piece.empreinte or brouillon.empreinte != piece.empreinte:
        raise ValueError(
            f"Pièce d'émission {piece.n_facture} : son brouillon ne correspond plus à son empreinte (pièce modifiée "
            "à la main ?) ; elle n'est pas reprise."
        )
    return brouillon


def _evenements(profil: "Profil") -> list[dict[str, Any]]:
    return journal.lire_evenements(chemins.journal_ecritures(profil),
                                   types=["emission", "onglet_refait", "emise", "abandon"])


def _du_numero(evenements: Sequence[Mapping[str, Any]], n_facture: str) -> list[Mapping[str, Any]]:
    cle = _cle(n_facture)
    return [e for e in evenements if _cle(e.get("n_facture")) == cle]


def _dernier_sha_pdf(evenements: Sequence[Mapping[str, Any]], n_facture: str) -> str | None:
    sha = None
    for e in _du_numero(evenements, n_facture):
        if e.get("type") == "emission" and e.get("etape") == "pdf" and e.get("statut") == EV_FAITE:
            sha = e.get("pdf_sha256") or sha
    return sha


def _pdf_produit(profil: "Profil", n_facture: str, ecole: str, onglet: str,
                 evenements: Sequence[Mapping[str, Any]]) -> tuple[Path | None, str | None]:
    """PDF produit pour le N° (en attente, ou déjà dans le dossier de l'école), au sha256 du dernier
    événement `pdf/faite` ; (None, sha) s'il n'y en a pas."""
    sha = _dernier_sha_pdf(evenements, n_facture)
    if sha is None:
        return None, None
    for chemin in (chemins.pdf_en_attente(profil, n_facture), chemins.pdf_facture(profil, ecole, onglet)):
        if chemin.is_file() and _sha256(chemin) == sha:
            return chemin, sha
    return None, sha


def _regle_du_brouillon(brouillon: prp.Brouillon, regles: Mapping[Any, RegleEcole]) -> RegleEcole | None:
    """Ligne de `Règles_facturation` du brouillon : la seule de l'école, ou celle de son contrat."""
    de_l_ecole = [r for r in regles.values() if r.ecole == brouillon.ecole]
    if len(de_l_ecole) == 1:
        return de_l_ecole[0]
    contrat = _forme(brouillon.contrat)
    for regle in de_l_ecole:
        if contrat and _forme(regle.n_contrat) == contrat:
            return regle
    return None


def _libelle_ecole(code: str, ecoles: Sequence[Mapping[str, Any]]) -> str:
    for ligne in ecoles:
        if _texte(ligne.get("Code facturation")).upper() == code and _texte(ligne.get("École")):
            return _texte(ligne.get("École"))
    return code


def _email_ecole(code: str, ecoles: Sequence[Mapping[str, Any]]) -> str:
    for ligne in ecoles:
        if _texte(ligne.get("Code facturation")).upper() == code:
            return _texte(ligne.get("Email contact"))
    return ""


def _destinataire(destinataires: Mapping[str, Any], code: str) -> dict | None:
    if code in destinataires:
        return destinataires[code]
    for cle, dest in destinataires.items():
        if _texte(cle).upper() == code:
            return dest
    return None


# ──────────────────────────────────────────────────────────────────────
# Fonctions pures
# ──────────────────────────────────────────────────────────────────────


def lignes_sessions(brouillon: prp.Brouillon, n_facture: str, *, date_log: date) -> list[dict[str, Any]]:
    """Lignes `Sessions` du brouillon pour le N° : une par séance, même en regroupement « jour »
    (ADR003), dans l'ordre chronologique.

    Formes (§ 15) : `Date_log` en texte AAAA-MM-JJ, `Début` et `Fin` en texte HH:MM,
    `Période_facture` = le mois en entier suivi de l'année, `Date_séance` une date, `Durée_h` les
    heures facturées (Q-B4), `Total HT` l'arrondi au centime du montant de la séance.

    Raises:
        ValueError: séance sans heures, sans taux ou sans montant (brouillon bloqué).
    """
    periode = _periode_sessions(brouillon.mois)
    lignes = []
    for l in sorted(brouillon.lignes, key=lambda l: (l.debut, l.cle_seance)):
        if l.heures is None or l.taux is None or l.montant is None:
            raise ValueError(
                f"{brouillon.identifiant} : séance du {l.date:%d/%m/%Y} sans heures, taux ou montant : brouillon bloqué, "
                "aucune ligne Sessions."
            )
        lignes.append({
            "Date_log": date_log.isoformat(),
            "École": brouillon.ecole,
            "Période_facture": periode,
            "N°_Facture": n_facture,
            "Date_séance": l.date,
            "Début": f"{l.debut:%H:%M}",
            "Fin": f"{l.fin:%H:%M}",
            "Durée_h": float(l.heures),
            "Promotion": l.promotion,
            "Module / UE": l.libelle,
            "Taux": float(l.taux),
            "Total HT": float(arrondi_centime(l.montant)),
            "Summary calendrier verbatim": l.intitule,
        })
    return lignes


def _contrat_attendu(brouillon: prp.Brouillon, regle: RegleEcole, regles: Mapping[Any, RegleEcole],
                     lu: master.Master) -> str | None:
    """Contrat que la préparation donnerait aujourd'hui au brouillon (§ 4 étape 7, § 16)."""
    de_l_ecole = [r for r in regles.values() if r.ecole == brouillon.ecole]
    if len(de_l_ecole) > 1 or regle.une_facture_par_contrat:
        # Facture par contrat : le contrat est celui de la ligne de règles (ou la `Réf. contrat` de
        # Tarifs quand la seule ligne de l'école n'en porte pas).
        if regle.n_contrat and _forme(regle.n_contrat) != _forme(brouillon.contrat):
            return regle.n_contrat
        return brouillon.contrat
    if regle.n_contrat:
        return regle.n_contrat
    references: list[str] = []
    for cle in dict.fromkeys(l.cle_tarif for l in brouillon.lignes):
        try:
            reference = _texte(ligne_tarif(cle, lu.tarifs, ecoles=lu.ecoles).get("Réf. contrat"))
        except ValueError:
            continue
        if reference and _forme(reference) not in {_forme(r) for r in references}:
            references.append(reference)
    return references[0] if len(references) == 1 else None


def fraicheur_master(brouillon: prp.Brouillon, entrees: prp.EntreesPreparation) -> list[str]:
    """Ce qui a changé dans le MASTER depuis la préparation du brouillon, sans l'agenda : un motif par
    différence (destinataire, émetteur et « EI », SIRET, IBAN, BIC, NDA, taux de chaque clé tarif,
    libellé d'école, contrat, échéance, colonne Jour). Liste vide : le MASTER dit encore ce que le
    brouillon dit."""
    b = brouillon
    lu = entrees.master
    code = b.ecole
    motifs: list[str] = []

    dest = _destinataire(entrees.destinataires, code)
    if (dest or None) != (b.destinataire or None):
        avant, apres = b.destinataire or {}, dest or {}
        champs = sorted(k for k in set(avant) | set(apres) if _texte(avant.get(k)) != _texte(apres.get(k)))
        detail = f"champ(s) {', '.join(champs)}" if dest is not None and b.destinataire is not None else (
            "ligne absente" if dest is None else "ligne ajoutée")
        motifs.append(f"destinataire {code} modifié dans l'onglet Coordonnées (ligne Destinataire / {code}, {detail})")

    if entrees.erreur_coordonnees:
        motifs.append(f"coordonnées de l'émetteur incomplètes (onglet Coordonnées) : {entrees.erreur_coordonnees}")
    elif (entrees.emetteur or None) != (b.emetteur or None):
        avant, apres = b.emetteur or {}, entrees.emetteur or {}
        champs = sorted(k for k in set(avant) | set(apres) if _texte(avant.get(k)) != _texte(apres.get(k)))
        motifs.append(f"émetteur modifié dans l'onglet Coordonnées (ligne Émetteur, champ(s) {', '.join(champs)})")
    if entrees.emetteur is not None and not fmt.emetteur_porte_ei(entrees.emetteur.get("nom")):
        motifs.append(
            f"le nom de l'émetteur « {entrees.emetteur.get('nom')} » ne porte plus la mention « EI » (onglet "
            "Coordonnées, ligne Émetteur) : mention obligatoire (ADR030)"
        )
    for nom in ("SIRET", "IBAN", "BIC"):
        if _texte(entrees.info.get(nom)) != _texte(b.info.get(nom)):
            motifs.append(f"{nom} modifié dans l'onglet Coordonnées (ligne Info / {nom})")
    if (entrees.nda or None) != (b.nda or None):
        motifs.append("n° de déclaration d'activité (NDA) modifié dans l'onglet Coordonnées (ligne Info / NDA)")

    for cle in dict.fromkeys(l.cle_tarif for l in b.lignes):
        valides = {l.taux for l in b.lignes if l.cle_tarif == cle}
        try:
            taux = taux_horaire(cle, lu.tarifs, ecoles=lu.ecoles)
        except ValueError as exc:
            motifs.append(f"taux de la clé « {cle} » illisible dans l'onglet Tarifs : {exc}")
            continue
        if any(t != taux for t in valides):
            ancien = ", ".join(f"{t}" for t in sorted(t for t in valides if t is not None)) or "—"
            motifs.append(f"taux de la clé « {cle} » modifié dans l'onglet Tarifs : {ancien} → {taux} €/h")

    libelle = _libelle_ecole(code, lu.ecoles)
    if libelle != b.ecole_label:
        motifs.append(f"libellé de l'école {code} modifié dans l'onglet Écoles : « {b.ecole_label} » → « {libelle} »")

    regle = _regle_du_brouillon(b, entrees.regles)
    if regle is None:
        motifs.append(f"règle de l'école {code}{f' (contrat {b.contrat})' if b.contrat else ''} introuvable dans "
                      "l'onglet Règles_facturation")
        return motifs
    attendu = _contrat_attendu(b, regle, entrees.regles, lu)
    if _forme(attendu) != _forme(b.contrat):
        motifs.append(f"contrat de {b.identifiant} modifié (Règles_facturation ou Tarifs) : « {b.contrat or '—'} » → "
                      f"« {attendu or '—'} »")
    try:
        echeance = fmt.calculer_echeance(b.date_emission, echeance_selon_regle(b.date_emission, regle.delai_paiement))
    except (ValueError, TypeError) as exc:
        motifs.append(f"échéance impossible à calculer (Règles_facturation, colonne « Délai de paiement ») : {exc}")
    else:
        if echeance != b.echeance:
            avant = f"{b.echeance:%d/%m/%Y}" if b.echeance else "—"
            motifs.append(f"échéance de {b.identifiant} modifiée (Règles_facturation, colonne « Délai de paiement ») : "
                          f"{avant} → {echeance:%d/%m/%Y}")
    if (regle.colonne_jour == "masquée") != b.masquer_jour:
        motifs.append(f"colonne Jour de l'école {code} modifiée (Règles_facturation, colonne « Colonne Jour »)")
    return motifs


def _blocages_sans_agenda(brouillon: prp.Brouillon, entrees: prp.EntreesPreparation) -> list[str]:
    """Blocages qui ne dépendent que du MASTER et du brouillon, recalculés sans l'agenda (T-VAL-07)."""
    b = brouillon
    blocages: list[str] = []
    regle = _regle_du_brouillon(b, entrees.regles)
    if regle is not None:
        blocages += blocages_de_la_regle(regle, ref_bon_commande=b.bon_commande)
    if b.destinataire is None:
        blocages.append(f"destinataire {b.ecole} absent (onglet Coordonnées)")
    elif fmt.champs_destinataire_manquants(b.destinataire):
        manquants = ", ".join(fmt.champs_destinataire_manquants(b.destinataire))
        blocages.append(f"destinataire {b.ecole} incomplet : {manquants} (onglet Coordonnées)")
    if b.emetteur is None or not fmt.emetteur_porte_ei(b.emetteur.get("nom")):
        blocages.append("émetteur absent ou sans la mention « EI » (onglet Coordonnées, ADR030)")
    if not b.nda:
        blocages.append("n° de déclaration d'activité (NDA) absent (onglet Coordonnées)")
    for nom in ("SIRET", "IBAN", "BIC"):
        if not _texte(b.info.get(nom)):
            blocages.append(f"{nom} absent (onglet Coordonnées)")
    if b.total_ht is None or any(l.heures is None or l.taux is None for l in b.lignes):
        blocages.append("heures ou taux non calculables")
    # Anti-doublon (ADR005) et période déjà facturée : ils ne lisent que le MASTER, comme `preparer`.
    inclure = prp._Decisions.depuis(entrees.decisions).inclure
    for l in b.lignes:
        exactes, sans_heure = chercher(b.ecole, l.debut, l.fin, entrees.sessions)
        trouvees = exactes or ([] if l.cle_seance in inclure else sans_heure)
        if trouvees:
            blocages.append(
                f"séance du {l.date:%d/%m/%Y} {l.debut:%H:%M}–{l.fin:%H:%M} déjà facturée sous "
                f"{trouvees[0].n_facture or '(sans n°)'} (onglet Sessions, ligne {trouvees[0].rang}) : relancez "
                f"`facturation preparer --mois {b.mois}`, puis revalidez"
            )
    if b.identifiant not in inclure:
        blocages += prp._periode_deja_facturee(b.ecole, b.contrat, b.mois, entrees.master, entrees.engagees.values(),
                                               b.identifiant)[0]
    return blocages


# ──────────────────────────────────────────────────────────────────────
# Numéros connus
# ──────────────────────────────────────────────────────────────────────


def _numeros_d_un_titre(titre: str) -> set[str]:
    return {m.group(0) for i in range(len(titre)) if (m := _NUMERO_DANS_UN_TITRE.match(titre, i))}


def _numeros_d_un_classeur(chemin: Path, *, cellule_n: tuple[int, int] | None) -> set[str]:
    """Numéros relevés dans les titres d'onglets d'un classeur, et la cellule N° de chaque onglet si demandé.

    Raises:
        ValueError: classeur illisible (le message le nomme) : un numéro qu'on ne peut pas relire
            pourrait être réutilisé.
    """
    numeros: set[str] = set()
    try:
        wb = load_workbook(chemin, read_only=True, data_only=True)
    except Exception as exc:
        raise ValueError(
            f"classeur {chemin.name} du dossier {chemin.parent.name}/ illisible ({type(exc).__name__} : {exc}) : les "
            "numéros qu'il porte ne peuvent pas être relevés ; réparez-le dans Excel ou retirez-le du dossier, puis "
            "relancez (un numéro n'est jamais réutilisé, ADR029)"
        ) from exc
    try:
        for titre in wb.sheetnames:
            numeros |= _numeros_d_un_titre(titre)
            if cellule_n is None:
                continue
            feuille = wb[titre]
            if not hasattr(feuille, "iter_rows"):
                continue
            ligne, colonne = cellule_n
            feuille.reset_dimensions()
            for (valeur,) in feuille.iter_rows(min_row=ligne, max_row=ligne, min_col=colonne, max_col=colonne,
                                               values_only=True):
                if isinstance(valeur, str) and valeur.strip():
                    numeros.add(valeur.strip())
    finally:
        wb.close()
    return numeros


def _autres_classeurs_de_l_ecole(profil: "Profil", ecole: str, cible: Path) -> list[tuple[Path, list[str]]]:
    """(classeur, titres d'onglets) des classeurs des autres dossiers de l'entité (`<racine>/<E>/<dossier>/
    *.xlsx`, hors sauvegardes et sorties) dont un titre d'onglet porte un N° de la série de l'école (F-28),
    où que soit rangé ce classeur : un onglet R_ABC009 dit que R_ABC001 à 009 peuvent exister (ADR029).
    Ceux du dossier de `cible`, `numeros_connus` les lit déjà : un classeur créé à côté d'eux garde la série
    (T-EMI-07). Un classeur illisible est passé : l'erreur d'un autre dossier ne retient pas cette école
    (ADR031, T-PRP-73) ; elle est signalée pour l'école dont c'est le dossier.
    """
    autres = []
    for classeur in sorted(profil.dossier_entite.glob("*/*.xlsx")):
        if classeur.parent in (cible.parent, profil.dossier_entite / master.DOSSIER_SAUVEGARDES,
                               chemins.dossier_sorties(profil))                 or classeur.name.startswith(("~$", ".~lock")) or not classeur.is_file():
            continue
        try:
            wb = load_workbook(classeur, read_only=True)
        except Exception:
            continue
        try:
            onglets = [t for t in wb.sheetnames if _rangs(_numeros_d_un_titre(t), profil.prefixe_facture, ecole)]
        finally:
            wb.close()
        if onglets:
            autres.append((classeur, onglets))
    return autres


def _onglets_trouves(autres: Sequence[tuple[Path, Sequence[str]]]) -> str:
    return " ; ".join(
        f"onglet{'s' if len(onglets) > 1 else ''} {', '.join(f'« {o} »' for o in onglets)} "
        f"du classeur {c.parent.name}/{c.name}"
        for c, onglets in autres
    )


def classeur_d_un_autre_dossier(profil: "Profil", ecole: str, attendu: Path) -> Path | None:
    """Le classeur attendu de l'école n'existe pas : le seul classeur d'un autre dossier de l'entité qui porte
    déjà un N° de sa série, où la facture entre (F-28, décision d'Adrian du 03/12/2026) ; None s'il n'y en a
    aucun (le classeur attendu sera créé). Appelée par `chemins.classeur_ecole`.

    Raises:
        ValueError: plusieurs classeurs portent la série : l'outil ne choisit pas (Décidé : prudence).
    """
    autres = _autres_classeurs_de_l_ecole(profil, ecole, attendu)
    if len(autres) > 1:
        raise ValueError(
            f"aucun classeur {attendu.name} dans le dossier {attendu.parent.name}/, et plusieurs classeurs d'autres "
            f"dossiers de l'entité portent déjà un N° de {ecole} ({_onglets_trouves(autres)}) : l'outil ne choisit pas ; "
            f"indiquez le dossier de {ecole} dans la colonne « {chemins.COLONNE_DOSSIER} » de l'onglet Écoles du MASTER, "
            f"ou déplacez les onglets mal rangés dans le classeur de {ecole}, puis relancez. Aucun classeur n'est créé "
            "(ADR037) : un N° n'est jamais réutilisé (ADR029)"
        )
    return autres[0][0] if autres else None


def alerte_classeur(profil: "Profil", ecole: str) -> str:
    """Alerte non bloquante (F-28) quand les factures de l'école vont dans le classeur d'un autre dossier
    (`chemins.classeur_ecole`) : ce qui a été trouvé, ce qui est fait, ce qu'il faut trancher ; "" sinon.

    Raises:
        ValueError: comme `chemins.classeur_ecole`.
    """
    attendu = chemins.classeur_attendu(profil, ecole)
    if attendu.is_file():
        return ""
    autres = _autres_classeurs_de_l_ecole(profil, ecole, attendu)
    if len(autres) != 1:
        return ""  # aucun : le classeur attendu sera créé ; plusieurs : `classeur_d_un_autre_dossier` refuse
    classeur = autres[0][0]
    ici = f"{classeur.parent.name}/{classeur.name}"
    return (
        f"ALERTE classeur : aucun classeur {attendu.name} dans le dossier {attendu.parent.name}/, mais "
        f"{_onglets_trouves(autres)} porte déjà un N° de {ecole} ; la facture de {ecole} est écrite dans {ici}, à la "
        f"suite de sa série, et son PDF à côté. À trancher : si {ici} est aussi le classeur de {ecole}, indiquez son "
        f"dossier dans la colonne « {chemins.COLONNE_DOSSIER} » de l'onglet Écoles du MASTER (l'alerte disparaît) ; "
        f"si l'onglet est mal rangé, déplacez-le dans {attendu.parent.name}/{attendu.name}"
    )


def numeros_connus(profil: "Profil", ecole: str) -> set[str]:
    """Tous les N° déjà attribués que l'émission doit sauter (ADR029 : un numéro n'est jamais réutilisé).

    Réunit : `Sessions` et `Factures` du MASTER ; les N° des événements du journal des écritures ;
    les pièces de `emissions/` et de `emissions/abandonnees/` ; les titres d'onglets de tous les
    classeurs `*.xlsx` du dossier de l'école (`chemins.dossier_ecole`, colonne « Dossier » de
    `Écoles`) et du dossier du classeur retenu (`chemins.classeur_ecole` : celui d'un autre dossier
    quand il porte la série, F-28), sans descendre dans `sauvegardes/` (« PAID … » compris) ; la
    cellule N° des onglets du classeur retenu. Lecture seule.

    Raises:
        FileNotFoundError, ValueError: MASTER introuvable ou illisible, classeur du dossier illisible,
            dossier de l'école invalide ; plusieurs classeurs d'autres dossiers portent la série de
            l'école (F-28 : l'outil ne choisit pas).
    """
    try:
        numeros: set[str] = set(lire_numeros(profil.master))
    except (OSError, ValueError):
        raise
    except Exception as exc:  # archive abîmée (BadZipFile…) : un message, jamais une trace Python
        raise master.MasterInvalide(
            f"MASTER {profil.master.name} illisible ({type(exc).__name__} : {exc}) : ses numéros ne peuvent pas être "
            "relevés ; ouvrez-le dans Excel, qui propose de le réparer, ou reprenez sa dernière sauvegarde"
        ) from exc
    for evenement in journal.lire_evenements(chemins.journal_ecritures(profil)):
        if evenement.get("n_facture"):
            numeros.add(str(evenement["n_facture"]))
    for dossier in (chemins.dossier_emissions(profil), chemins.dossier_abandonnees(profil)):
        if not dossier.is_dir():
            continue
        for fichier in dossier.iterdir():
            if not fichier.is_file():
                continue
            nom = fichier.name
            for suffixe in (".final.json", ".json", ".pdf"):
                if nom.endswith(suffixe):
                    numeros.add(nom[: -len(suffixe)])
                    break
    cible = chemins.classeur_ecole(profil, ecole)
    plan = fmt.LAYOUTS.get(fmt.valider_entite(profil.entite), fmt.LAYOUT_STANDARD)
    cellule_n = coordinate_to_tuple(plan["n_facture_cell"])
    for dossier in sorted({chemins.dossier_ecole(profil, ecole), cible.parent}):
        if not dossier.is_dir():
            continue
        for classeur in sorted(dossier.glob("*.xlsx")):
            if classeur.name.startswith(("~$", ".~lock")) or not classeur.is_file():
                continue
            numeros |= _numeros_d_un_classeur(classeur, cellule_n=cellule_n if classeur == cible else None)
    return numeros


# ──────────────────────────────────────────────────────────────────────
# Sondes (lecture seule)
# ──────────────────────────────────────────────────────────────────────


def _ecarts_brouillon(ws, brouillon: prp.Brouillon) -> list[str]:
    """L'onglet porte-t-il l'émetteur, le SIRET, l'IBAN, le BIC et le NDA du brouillon validé ?"""
    pm = fmt.post_mortem(ws, entite=brouillon.entite)
    attendus = {
        "emetteur_nom": (brouillon.emetteur or {}).get("nom"),
        "siret": brouillon.info.get("SIRET"), "iban": brouillon.info.get("IBAN"), "bic": brouillon.info.get("BIC"),
        "nda": brouillon.nda,
    }
    return [
        f"ERREUR sur cellule {cle} : attendu (brouillon validé) {fichiers.affichable(cle, valeur)!r}, "
        f"trouvé {fichiers.affichable(cle, pm.get(cle))!r}"
        for cle, valeur in attendus.items() if _texte(pm.get(cle)) != _texte(valeur)
    ]


def _ecarts_onglet(ws, brouillon: prp.Brouillon, spec: dict) -> list[str]:
    return (facture.verifier_onglet(ws, spec, brouillon.destinataire, entite=brouillon.entite)
            + _ecarts_brouillon(ws, brouillon))


def _ecarts_montant(ws, brouillon: prp.Brouillon) -> list[str]:
    """Le montant relu dans l'onglet est-il le total HT du brouillon ?"""
    try:
        releve = arrondi_centime(fmt.montant_total_releve(ws, entite=brouillon.entite))
    except (RuntimeError, ValueError) as exc:
        return [f"montant relu impossible : {_message(exc)}"]
    if releve != brouillon.total_ht:
        return [f"montant relu dans l'onglet : {releve} au lieu de {brouillon.total_ht} (total HT)"]
    return []


def _ms(debut: float) -> int:
    """Durée écoulée depuis `debut` (`perf_counter`), en millisecondes (F-29)."""
    return round((perf_counter() - debut) * 1000)


def _sonde_classeur(profil: "Profil", brouillon: prp.Brouillon, n_facture: str) -> tuple[str, list[str]]:
    """("faite", []) si l'onglet est présent et conforme ; ("à faire", []) s'il est absent sans conflit ;
    ("bloquée", raisons) s'il est présent mais non conforme, ou si le numéro figure déjà ailleurs."""
    classeur = chemins.classeur_ecole(profil, brouillon.ecole)
    if not classeur.is_file():
        return A_FAIRE, []
    wb = load_workbook(classeur)
    try:
        return _sonde_dans(wb, classeur, brouillon, n_facture)
    finally:
        wb.close()


def _sonde_dans(wb: Workbook, classeur: Path, brouillon: prp.Brouillon, n_facture: str) -> tuple[str, list[str]]:
    """`_sonde_classeur` sur le classeur déjà chargé `wb` ; ne le modifie pas (`conflits_ecriture` ne lit
    que dans l'étendue des onglets)."""
    spec = brouillon.spec(n_facture)
    onglet = spec["onglet"]
    if onglet in wb.sheetnames:
        ecarts = _ecarts_onglet(wb[onglet], brouillon, spec)
        if not ecarts:
            return FAITE, []
        return BLOQUEE, [
            f"{n_facture} : onglet « {onglet} » présent dans {classeur.name} mais non conforme : ne pas l'envoyer ; "
            f"`facturation emettre --refaire-onglet {n_facture}` ou `facturation emettre --abandonner {n_facture}` "
            f"(écarts : {' ; '.join(ecarts)})"
        ]
    conflits = facture.conflits_ecriture(wb, onglet, n_facture, entite=brouillon.entite)
    if conflits:
        return BLOQUEE, [f"{n_facture} : {classeur.name} : {' ; '.join(conflits)} — rien n'est écrit par-dessus"]
    return A_FAIRE, []


def _ligne_comparable(ligne: Mapping[str, Any]) -> tuple[str, ...]:
    """Ligne `Sessions` sous une forme comparable d'une lecture à l'autre (hors `Date_log`)."""
    def jour(v: Any) -> str:
        if isinstance(v, datetime):
            return v.date().isoformat()
        if isinstance(v, date):
            return v.isoformat()
        return _texte(v)

    def heure(v: Any) -> str:
        if isinstance(v, (time, datetime)):
            return v.strftime("%H:%M")
        return _texte(v)

    def nombre(v: Any) -> str:
        if isinstance(v, bool) or v is None:
            return _texte(v)
        try:
            return repr(float(v))
        except (TypeError, ValueError):
            return _texte(v)

    return (
        _texte(ligne.get("École")).upper(), _texte(ligne.get("Période_facture")), _cle(ligne.get("N°_Facture")),
        jour(ligne.get("Date_séance")), heure(ligne.get("Début")), heure(ligne.get("Fin")), nombre(ligne.get("Durée_h")),
        _texte(ligne.get("Promotion")), _texte(ligne.get("Module / UE")), nombre(ligne.get("Taux")),
        nombre(ligne.get("Total HT")), _texte(ligne.get("Summary calendrier verbatim")),
    )


def _date_lue(valeur: Any) -> date | None:
    if isinstance(valeur, datetime):
        return valeur.date()
    if isinstance(valeur, date):
        return valeur
    return None


def _etat_master(profil: "Profil", brouillon: prp.Brouillon, n_facture: str, *, statuts: Sequence[str],
                 lu: master.Master | None = None) -> tuple[str, list[str]]:
    """("absent", []) sans aucune ligne du N° ; ("conforme", []) si les lignes `Sessions` et la ligne
    `Factures` du N° sont présentes et conformes ; ("incoherent", écarts) sinon."""
    lu = lu if lu is not None else master.lire_master(profil.master)
    cle = _cle(n_facture)
    sessions = [l for l in lu.sessions if _cle(l.get("N°_Facture")) == cle]
    factures = [l for l in lu.factures if _cle(l.get("N° facture")) == cle]
    if not sessions and not factures:
        return "absent", []
    ecarts: list[str] = []
    attendues = lignes_sessions(brouillon, n_facture, date_log=date.today())
    if len(sessions) != len(attendues):
        ecarts.append(f"{len(sessions)} ligne(s) Sessions pour {n_facture}, {len(attendues)} attendue(s)")
    else:
        lues = sorted(_ligne_comparable(l) for l in sessions)
        voulues = sorted(_ligne_comparable(l) for l in attendues)
        if lues != voulues:
            differentes = sum(1 for a, b in zip(lues, voulues) if a != b)
            ecarts.append(f"{differentes} ligne(s) Sessions de {n_facture} différente(s) des séances de la facture")
        somme = sum((Decimal(repr(float(l["Total HT"]))) for l in sessions if isinstance(l.get("Total HT"), (int, float))),
                    Decimal(0))
        attendue = sum((arrondi_centime(l.montant) for l in brouillon.lignes if l.montant is not None), Decimal(0))
        if arrondi_centime(somme) != attendue:
            ecarts.append(f"Σ Total HT des lignes Sessions de {n_facture} : {somme} au lieu de {attendue}")
    if len(factures) != 1:
        ecarts.append(f"{len(factures)} ligne(s) Factures pour {n_facture}, 1 attendue")
    else:
        ligne = factures[0]
        voulu = {
            "École": brouillon.ecole, "Contrat": brouillon.contrat or "", "Période": _periode_sessions(brouillon.mois),
        }
        for colonne, valeur in voulu.items():
            if _texte(ligne.get(colonne)).upper() != _texte(valeur).upper():
                ecarts.append(f"Factures, colonne « {colonne} » de {n_facture} : « {_texte(ligne.get(colonne))} » au lieu de "
                              f"« {valeur} »")
        echeance = facture.echeance_de_la_spec(brouillon.spec(n_facture))
        for colonne, valeur in (("Date d'émission", brouillon.date_emission), ("Échéance", echeance)):
            if _date_lue(ligne.get(colonne)) != valeur:
                ecarts.append(f"Factures, colonne « {colonne} » de {n_facture} : « {_texte(ligne.get(colonne))} » au lieu "
                              f"de {valeur:%d/%m/%Y}")
        total = ligne.get("Total HT")
        if not isinstance(total, (int, float)) or isinstance(total, bool) or \
                arrondi_centime(Decimal(repr(float(total)))) != brouillon.total_ht:
            ecarts.append(f"Factures, colonne « Total HT » de {n_facture} : « {_texte(total)} » au lieu de "
                          f"{brouillon.total_ht}")
        if _forme(ligne.get("Statut")) not in {_forme(s) for s in statuts}:
            ecarts.append(f"Factures, colonne « Statut » de {n_facture} : « {_texte(ligne.get('Statut'))} » (attendu : "
                          f"{' ou '.join(statuts)})")
    return ("conforme" if not ecarts else "incoherent"), ecarts


def _statut_registre(lu: master.Master, n_facture: str) -> str | None:
    cle = _cle(n_facture)
    lignes = [l for l in lu.factures if _cle(l.get("N° facture")) == cle]
    return _forme(lignes[0].get("Statut")) if len(lignes) == 1 else None


def _sonde_finalisation(profil: "Profil", brouillon: prp.Brouillon, n_facture: str, onglet: str,
                        lu: master.Master | None = None) -> bool:
    finale = chemins.piece_finale(profil, n_facture)
    if not finale.is_file():
        return False
    try:
        donnees = fichiers.lire_json(finale)
    except (OSError, ValueError):
        return False
    final_pdf = chemins.pdf_facture(profil, brouillon.ecole, onglet)
    if not isinstance(donnees, dict) or not final_pdf.is_file() or _sha256(final_pdf) != donnees.get("pdf_sha256"):
        return False
    lu = lu if lu is not None else master.lire_master(profil.master)
    return _statut_registre(lu, n_facture) in {_forme(s) for s in STATUTS_REGISTRE_EMIS}


# ──────────────────────────────────────────────────────────────────────
# Situation du mois : préparation, validations, pièces
# ──────────────────────────────────────────────────────────────────────


@dataclass
class _Situation:
    preparation: prp.Preparation
    validations: dict[str, list[dict[str, Any]]]
    actives: dict[str, journal.PieceEmission]
    abandonnees: dict[str, list[journal.PieceEmission]]
    brouillons: dict[str, prp.Brouillon] = field(default_factory=dict)


def _situation(profil: "Profil", mois: str, preparation: prp.Preparation) -> _Situation:
    validations: dict[str, list[dict[str, Any]]] = {}
    for evenement in journal.lire_evenements(chemins.journal_mois(profil, mois), types=["validation"]):
        validations.setdefault(str(evenement.get("identifiant")), []).append(evenement)
    actives: dict[str, journal.PieceEmission] = {}
    abandonnees: dict[str, list[journal.PieceEmission]] = {}
    for piece in journal.pieces_emission(profil):
        if piece.mois != mois:
            continue
        if piece.statut == journal.ABANDONNEE:
            abandonnees.setdefault(piece.identifiant, []).append(piece)
        else:
            actives[piece.identifiant] = piece
    return _Situation(preparation=preparation, validations=validations, actives=actives, abandonnees=abandonnees,
                      brouillons={b.identifiant: b for b in preparation.brouillons})


def _validation_de_la_piece(profil: "Profil", piece: journal.PieceEmission) -> dict[str, Any]:
    dossier = chemins.dossier_abandonnees(profil) if piece.statut == journal.ABANDONNEE else chemins.dossier_emissions(profil)
    try:
        donnees = fichiers.lire_json(dossier / f"{piece.n_facture}.json")
    except (OSError, ValueError):
        return {}
    validation = donnees.get("validation") if isinstance(donnees, dict) else None
    return validation if isinstance(validation, dict) else {}


def _revalidee(profil: "Profil", validations: Sequence[Mapping[str, Any]],
               abandonnees: Sequence[journal.PieceEmission]) -> bool:
    """Une validation a-t-elle été enregistrée après celles qu'ont consommées les pièces abandonnées ?"""
    for piece in abandonnees:
        consommee = _validation_de_la_piece(profil, piece)
        rang = consommee.get("rang")
        if isinstance(rang, int) and not isinstance(rang, bool):
            if len(validations) <= rang:
                return False
            continue
        horodatage = str(consommee.get("horodatage") or "")
        if not any(str(v.get("horodatage") or "") > horodatage for v in validations):
            return False
    return True


def _statut_sans_piece(profil: "Profil", situation: _Situation, brouillon: prp.Brouillon) -> tuple[str, str]:
    """(statut de la facture, état de validation) d'un brouillon sans pièce active."""
    evenements = situation.validations.get(brouillon.identifiant, [])
    etat = journal.etat_validation(bloque=brouillon.statut == prp.BLOQUE, empreinte=brouillon.empreinte,
                                   derniere=evenements[-1] if evenements else None, piece=None)
    if etat == journal.VALIDEE:
        abandonnees = situation.abandonnees.get(brouillon.identifiant, [])
        if abandonnees and not _revalidee(profil, evenements, abandonnees):
            return ABANDONNEE, etat
        return PRETE, etat
    return etat, etat


def _motif_saut(statut: str, brouillon: prp.Brouillon, situation: _Situation, numeros: Mapping[str, str]) -> str:
    mois = brouillon.mois
    court = next((k for k, v in numeros.items() if k.startswith("F") and v == brouillon.identifiant), brouillon.identifiant)
    if statut == journal.A_VALIDER:
        return (f"à valider : relisez l'aperçu, puis `facturation valider --mois {mois} --facture {court} --oui "
                "--empreinte <8 caractères>`")
    if statut == journal.A_REVALIDER:
        return "à revalider : le brouillon a changé depuis la validation ; relisez l'aperçu, puis revalidez"
    if statut == journal.REFUSEE:
        return "refusée (validation « non ») : pas d'émission"
    if statut == journal.A_CORRIGER:
        derniere = (situation.validations.get(brouillon.identifiant) or [{}])[-1]
        return (f"à corriger : {_texte(derniere.get('commentaire')) or '(sans commentaire)'} — corrigez, relancez "
                "`facturation preparer`, puis revalidez")
    if statut == journal.BLOQUEE:
        return f"bloquée : {brouillon.blocages[0] if brouillon.blocages else 'voir l’aperçu'}"
    if statut == ABANDONNEE:
        numeros_abandonnes = ", ".join(p.n_facture for p in situation.abandonnees.get(brouillon.identifiant, []))
        return (f"abandonnée ({numeros_abandonnes}) : revalidez le brouillon pour l'émettre sous un nouveau numéro "
                "(le numéro abandonné n'est jamais réutilisé)")
    return statut


# ──────────────────────────────────────────────────────────────────────
# État du mois et plan
# ──────────────────────────────────────────────────────────────────────


def _etat_journal(statut: str | None) -> str:
    return {EV_ECHEC: EN_ECHEC, EV_BLOQUEE: BLOQUEE}.get(statut or "", A_FAIRE)


def _etat_cours(statut: str | None) -> str:
    """L'étape `cours` d'après son dernier événement : « faite » si elle a écrit dans `Cours`, sinon
    « sans objet » (rien d'écrit, ou pas encore jouée : elle ne bloque jamais la facture)."""
    return FAITE if statut == EV_FAITE else SANS_OBJET


def _etat_d_une_piece(profil: "Profil", piece: journal.PieceEmission, brouillon: prp.Brouillon,
                      evenements: Sequence[Mapping[str, Any]], lu: master.Master | None) -> tuple[dict[str, str], str, str, Path | None]:
    """(étapes, statut, message, PDF final) d'une facture qui a une pièce active."""
    n = piece.n_facture
    etapes = {etape: A_FAIRE for etape in ETAPES}
    etapes["numero"] = FAITE
    propres = _du_numero(evenements, n)
    emissions = [e for e in propres if e.get("type") == "emission"]
    derniers = {e.get("etape"): e.get("statut") for e in emissions}
    etapes["cours"] = _etat_cours(derniers.get("cours"))

    if piece.statut == journal.EMISE:
        etapes = {etape: FAITE for etape in ETAPES}
        etapes["cours"] = _etat_cours(derniers.get("cours"))
        final = chemins.pdf_facture(profil, brouillon.ecole, piece.onglet)
        attendu = (piece.final or {}).get("pdf_sha256")
        if not final.is_file():
            return etapes, INCOHERENTE, f"le fichier {final.name} a disparu depuis l'émission ({_relatif(profil, final)})", None
        if _sha256(final) != attendu:
            return etapes, INCOHERENTE, (f"le fichier {final.name} a changé depuis l'émission (sha256 différent de la "
                                         "pièce finale) : ne l'envoyez pas sans l'avoir vérifié"), final
        statut_registre = _statut_registre(lu, n) if lu is not None else None
        if lu is not None and statut_registre not in {_forme(s) for s in STATUTS_REGISTRE_EMIS}:
            return etapes, INCOHERENTE, f"la ligne Factures de {n} manque ou n'est pas « émise » au registre", final
        return etapes, EMISE, f"émise : {_relatif(profil, final)}", final

    incoherences: list[str] = []
    try:
        etat, raisons = _sonde_classeur(profil, brouillon, n)
    except Exception as exc:  # sonde impossible : l'état le dit, sans lever
        etat, raisons = BLOQUEE, [_message(exc)]
    if etat in (FAITE, BLOQUEE):
        etapes["classeur"] = etat
    else:
        etapes["classeur"] = _etat_journal(derniers.get("classeur"))
        indices = [i for i, e in enumerate(propres) if e.get("type") == "emission" and e.get("etape") == "classeur"
                   and e.get("statut") == EV_FAITE]
        refaits = [i for i, e in enumerate(propres) if e.get("type") == "onglet_refait"]
        if indices and (not refaits or refaits[-1] < indices[-1]):
            incoherences.append(f"l'onglet « {piece.onglet} » journalisé comme écrit a disparu du classeur")
    try:
        etat_m, ecarts = _etat_master(profil, brouillon, n, statuts=(registre.EN_EMISSION, registre.EMISE), lu=lu)
    except Exception as exc:
        etat_m, ecarts = "incoherent", [_message(exc)]
    if etat_m == "conforme":
        etapes["master"] = FAITE
    elif etat_m == "incoherent":
        etapes["master"] = BLOQUEE
        incoherences.append(f"MASTER incohérent pour {n} : {' ; '.join(ecarts)}")
    else:
        etapes["master"] = _etat_journal(derniers.get("master"))
        if derniers.get("master") == EV_FAITE:
            incoherences.append(f"les lignes Sessions et Factures de {n}, journalisées comme écrites, ont disparu du MASTER")
    produit, _ = _pdf_produit(profil, n, brouillon.ecole, piece.onglet, evenements)
    etapes["pdf"] = FAITE if produit is not None else _etat_journal(derniers.get("pdf"))
    if derniers.get("controle") == EV_FAITE and etapes["pdf"] == FAITE:
        etapes["controle"] = FAITE
    else:
        etapes["controle"] = _etat_journal(derniers.get("controle"))
    etapes["finalisation"] = _etat_journal(derniers.get("finalisation"))

    if incoherences:
        return etapes, INCOHERENTE, " ; ".join(incoherences), None
    dernier = emissions[-1] if emissions else None
    if dernier is not None and dernier.get("statut") in (EV_ECHEC, EV_BLOQUEE):
        message = f"étape {dernier.get('etape')} : {dernier.get('detail')}"
    else:
        restantes = [e for e, s in etapes.items() if s not in (FAITE, SANS_OBJET)]
        message = f"en émission : étape(s) restante(s) : {', '.join(restantes) or 'aucune'} — relancez `facturation emettre`"
    return etapes, EN_EMISSION, message, None


def etat_du_mois(profil: "Profil", mois: str) -> list[EtatFacture]:
    """Où en est chaque facture du mois : préparation, validations, pièces, journal et sondes sur le
    disque. Lecture seule ; sans préparation du mois, seules les pièces d'émission sont montrées.

    Raises:
        preparation.PreparationIllisible: préparation abîmée ou d'une autre entité.
    """
    chemins.mois_valide(mois)
    fmt.set_data_root(profil.racine)
    preparation = prp.lire_preparation(profil, mois)
    if preparation is None:
        preparation = prp.Preparation(
            format=prp.FORMAT_PREPARATION, entite=profil.entite, mois=mois, prepare_le=datetime.now(), version_outil="",
            fenetre=chemins.mois_valide(mois), empreinte_agenda="", brouillons=(), a_classer=(), hors_lot=(),
            ecoles_sans_regle=(), deja_facturees=(), deja_emises=(), non_facturees_periode_emise=(),
            ecoles_sans_seance=(), ecoles_non_preparees=(), differences=(),
        )
    situation = _situation(profil, mois, preparation)
    evenements = _evenements(profil)
    try:
        lu = master.lire_master(profil.master)
    except (OSError, ValueError, master.MasterVerrouille):
        lu = None
    etats: list[EtatFacture] = []
    identifiants = list(situation.brouillons) + [i for i in situation.actives if i not in situation.brouillons]
    identifiants += [i for i in situation.abandonnees if i not in identifiants]
    for identifiant in identifiants:
        brouillon = situation.brouillons.get(identifiant)
        piece = situation.actives.get(identifiant)
        validation = journal.VALIDEE
        if brouillon is not None:
            evenements_v = situation.validations.get(identifiant, [])
            validation = journal.etat_validation(bloque=brouillon.statut == prp.BLOQUE, empreinte=brouillon.empreinte,
                                                 derniere=evenements_v[-1] if evenements_v else None, piece=None)
        if piece is not None:
            try:
                fige = _brouillon_de_la_piece(piece)
            except ValueError as exc:
                etapes = {etape: A_FAIRE for etape in ETAPES}
                etapes.update(numero=FAITE, cours=SANS_OBJET)
                etats.append(EtatFacture(identifiant, piece.identifiant.split("-")[0], piece.n_facture, validation,
                                         etapes, INCOHERENTE, _message(exc), None))
                continue
            etapes, statut, message, pdf_final = _etat_d_une_piece(profil, piece, fige, evenements, lu)
            etats.append(EtatFacture(identifiant, fige.ecole, piece.n_facture, validation, etapes, statut, message,
                                     pdf_final))
            continue
        etapes = {etape: A_FAIRE for etape in ETAPES}
        etapes["cours"] = SANS_OBJET
        if brouillon is None:  # seulement des pièces abandonnées
            dernieres = situation.abandonnees[identifiant]
            etats.append(EtatFacture(identifiant, identifiant.split("-")[0], dernieres[-1].n_facture, validation, etapes,
                                     ABANDONNEE, f"abandonnée ({', '.join(p.n_facture for p in dernieres)})", None))
            continue
        statut, validation = _statut_sans_piece(profil, situation, brouillon)
        n_abandonne = None
        if statut == ABANDONNEE:
            n_abandonne = situation.abandonnees[identifiant][-1].n_facture
            message = _motif_saut(statut, brouillon, situation, {})
        elif statut == PRETE:
            message = f"prête à émettre (N° probable : {brouillon.numero_probable or '—'})"
        else:
            message = _motif_saut(statut, brouillon, situation, prp.numeros_courts(preparation))
        etats.append(EtatFacture(identifiant, brouillon.ecole, n_abandonne, validation, etapes, statut, message, None))
    return sorted(etats, key=lambda e: (e.ecole, e.identifiant))


def _selection(identifiants: Sequence[str] | None, situation: _Situation) -> set[str] | None:
    """Identifiants retenus par `identifiants` (identifiant ou N° d'une pièce active) ; None : tous.

    Raises:
        ValueError: facture inconnue du mois (le message la cite).
    """
    if identifiants is None:
        return None
    retenus: set[str] = set()
    par_numero = {_cle(p.n_facture): i for i, p in situation.actives.items()}
    connus = set(situation.brouillons) | set(situation.actives)
    for demande in identifiants:
        texte = _texte(demande)
        trouve = next((i for i in connus if i.casefold() == texte.casefold()), None) or par_numero.get(_cle(texte))
        if trouve is None:
            raise ValueError(f"facture « {demande} » inconnue pour ce mois (identifiant de brouillon ou N° en émission)")
        retenus.add(trouve)
    return retenus


@dataclass
class _Candidate:
    identifiant: str
    brouillon: prp.Brouillon
    piece: journal.PieceEmission | None
    validation: dict[str, Any] | None = None
    rang: int = 0


def _candidates(profil: "Profil", situation: _Situation, selection: set[str] | None
                ) -> tuple[list[_Candidate], list[str], list[tuple[str, str]], list[tuple[str, str]]]:
    """(candidates dans l'ordre école puis identifiant, N° déjà émis, sautées, pièces illisibles)."""
    candidates: list[_Candidate] = []
    deja: list[str] = []
    sautees: list[tuple[str, str]] = []
    illisibles: list[tuple[str, str]] = []
    numeros = prp.numeros_courts(situation.preparation)
    identifiants = list(situation.brouillons) + [i for i in situation.actives if i not in situation.brouillons]
    for identifiant in identifiants:
        if selection is not None and identifiant not in selection:
            continue
        piece = situation.actives.get(identifiant)
        if piece is not None:
            if piece.statut == journal.EMISE:
                deja.append(piece.n_facture)
                continue
            try:
                candidates.append(_Candidate(identifiant, _brouillon_de_la_piece(piece), piece))
            except ValueError as exc:
                illisibles.append((identifiant, _message(exc)))
            continue
        brouillon = situation.brouillons[identifiant]
        statut, _ = _statut_sans_piece(profil, situation, brouillon)
        if statut != PRETE:
            sautees.append((identifiant, _motif_saut(statut, brouillon, situation, numeros)))
            continue
        evenements = situation.validations.get(identifiant, [])
        candidates.append(_Candidate(identifiant, brouillon, None, validation=evenements[-1], rang=len(evenements)))
    candidates.sort(key=lambda c: (c.brouillon.ecole, c.identifiant))
    return candidates, deja, sautees, illisibles


def plan_emission(profil: "Profil", mois: str, *, identifiants: Sequence[str] | None = None) -> str:
    """Ce qu'`emettre` ferait : factures à émettre avec leur numéro probable, reprises avec leurs étapes
    restantes, factures déjà émises et sautées. N'écrit rien.

    Raises:
        preparation.PreparationIllisible: préparation absente, abîmée ou d'une autre entité.
        ValueError: facture inconnue dans `identifiants`.
    """
    chemins.mois_valide(mois)
    fmt.set_data_root(profil.racine)
    preparation = prp.lire_preparation(profil, mois)
    if preparation is None:
        raise prp.PreparationIllisible(f"aucune préparation pour {_libelle_mois(mois)} : lancez `facturation preparer "
                                       f"--mois {mois}`")
    situation = _situation(profil, mois, preparation)
    candidates, deja, sautees, illisibles = _candidates(profil, situation, _selection(identifiants, situation))
    etats = {e.identifiant: e for e in etat_du_mois(profil, mois)} if any(c.piece for c in candidates) else {}
    lignes = [f"PLAN D'ÉMISSION — {_libelle_mois(mois)} — entité {profil.entite}"]
    if not candidates:
        lignes.append("  Aucune facture à émettre.")
    connus: dict[str, set[str]] = {}
    for c in candidates:
        if c.piece is not None:
            etat = etats.get(c.identifiant)
            restantes = [e for e, s in (etat.etapes.items() if etat else []) if s not in (FAITE, SANS_OBJET)]
            lignes.append(f"  - {c.identifiant} ({c.brouillon.ecole}) : reprise de {c.piece.n_facture}, étape(s) restante(s) : "
                          f"{', '.join(restantes) or 'contrôle et finalisation'}")
            continue
        ecole = c.brouillon.ecole
        try:
            if ecole not in connus:
                connus[ecole] = numeros_connus(profil, ecole)
            probable = prochain_numero(connus[ecole], prefixe=profil.prefixe_facture, code_ecole=ecole)
            connus[ecole].add(probable)
        except (OSError, ValueError) as exc:
            probable = f"? ({_message(exc)})"
        lignes.append(f"  - {c.identifiant} ({ecole}) : N° probable {probable}, total HT {_euros(c.brouillon.total_ht)} ; "
                      f"étapes : {', '.join(ETAPES)}")
        try:
            alerte = alerte_classeur(profil, ecole)
        except (OSError, ValueError):
            alerte = ""  # déjà dit par le N° probable inconnu
        if alerte:
            lignes.append(f"    {alerte}")
    if deja:
        lignes.append(f"  Déjà émise(s) : {', '.join(deja)}")
    for identifiant, motif in sautees:
        lignes.append(f"  Sautée : {identifiant} — {motif}")
    for identifiant, motif in illisibles:
        lignes.append(f"  Bloquée : {identifiant} — {motif}")
    return "\n".join(lignes)


# ──────────────────────────────────────────────────────────────────────
# Émission
# ──────────────────────────────────────────────────────────────────────


def _charger_master(chemin: Path) -> Workbook:
    try:
        return load_workbook(chemin, data_only=False)
    except PermissionError as exc:
        raise master.MasterVerrouille(
            f"Le MASTER {chemin.name} ne s'ouvre pas (accès refusé) : fermez-le s'il est ouvert dans Excel, puis relancez."
        ) from exc


def _ecrire_valeur(cellule: Any, valeur: Any) -> None:
    """Écrit une valeur, jamais une formule : un texte qui commence par « = » reste un texte."""
    cellule.value = valeur
    if isinstance(valeur, str) and valeur.startswith("="):
        cellule.data_type = "s"
    if isinstance(valeur, date):
        cellule.number_format = FORMAT_DATE


@dataclass
class _Relu:
    """Classeur d'école relu juste après l'écriture d'un onglet (F-29) : son sha256, le classeur chargé
    (jamais enregistré), que l'étape `pdf` réduit à l'onglet, et les écarts de l'onglet pour l'étape
    `controle`. Ne sert que si le fichier a toujours ce sha256 ; sinon, il est rechargé."""

    n_facture: str
    sha256: str
    wb: Workbook | None
    ecarts_controle: list[str]


class _Emission:
    """Une exécution d'`emettre`."""

    def __init__(self, profil: "Profil", mois: str, preparation: prp.Preparation, *, contenu_ics: bytes | None,
                 recontrole: bool, maintenant: datetime):
        self.profil = profil
        self.mois = mois
        self.preparation = preparation
        self.contenu_ics = contenu_ics
        self.recontrole = recontrole
        self.maintenant = maintenant
        self.poste = master.poste_courant()
        self.execution = f"{datetime.now():%Y%m%dT%H%M%S}-{secrets.token_hex(3)}"
        self.chemin_journal = chemins.journal_ecritures(profil)
        self.emises: list[str] = []
        self.deja_emises: list[str] = []
        self.sautees: list[tuple[str, str]] = []
        self.bloquees: list[tuple[str, str]] = []
        self.en_echec: list[tuple[str, str, str]] = []
        self.non_conformes: list[str] = []
        self.avertissements: list[tuple[str, str]] = []
        self._entrees: prp.EntreesPreparation | None = None
        self._recalcules: dict[str, prp.Brouillon] = {}
        self._erreur_entrees: BaseException | None = None
        self._pertes_master: list[str] | None = None
        self.sauvegardes: list[Path] = []
        # F-29 : contrôle de fidélité d'un classeur d'école, par chemin : (sha256 contrôlé, pertes).
        self._fidelites: dict[Path, tuple[str, list[str]]] = {}
        self._relu: _Relu | None = None
        self._debut_etape = perf_counter()

    # ── journal ──

    def _journaliser(self, c: _Candidate, n_facture: str | None, etape: str, statut: str, detail: str = "",
                     **extra: Any) -> None:
        if statut != EV_DEBUT:
            extra.setdefault("duree_ms", _ms(self._debut_etape))  # F-29 : durée de l'étape
        journal.ajouter_evenement(
            self.chemin_journal, "emission", poste=self.poste, entite=self.profil.entite, execution=self.execution,
            mois=self.mois, identifiant=c.identifiant, empreinte=c.brouillon.empreinte, n_facture=n_facture,
            etape=etape, statut=statut, detail=detail, **extra,
        )

    # ── contrôles sans écriture ──

    def _pertes_du_master(self) -> list[str]:
        if self._pertes_master is None:
            self._pertes_master = master.fidelite_aller_retour(self.profil.master)
        return self._pertes_master

    def _refuser_perte_master(self, etape: str) -> None:
        pertes = self._pertes_du_master()
        if pertes:
            raise EmissionBloquee(etape, [
                f"écriture du MASTER {self.profil.master.name} refusée : un enregistrement par l'outil perdrait : "
                f"{' ; '.join(pertes)} — corrigez le MASTER dans Excel, puis relancez ; rien n'a été modifié"
            ])

    def _refuser_perte_classeur(self, classeur: Path, etape: str) -> str:
        """Refuse l'écriture si un enregistrement perdrait quelque chose ; rend le sha256 contrôlé.

        Un contrôle par classeur et par exécution, refait dès que le fichier a changé (F-29)."""
        sha = _sha256(classeur)
        connu = self._fidelites.get(classeur)
        if connu is not None and connu[0] == sha:
            pertes = connu[1]
        else:
            try:
                pertes = master.fidelite_aller_retour(classeur)
            except master.MasterInvalide as exc:
                raise EmissionBloquee(etape, [_message(exc)]) from exc
            if _sha256(classeur) == sha:  # inchangé pendant le contrôle : le résultat vaut pour ce sha256
                self._fidelites[classeur] = (sha, pertes)
        if pertes:
            raise EmissionBloquee(etape, [
                f"écriture refusée dans le classeur {classeur.name} : un enregistrement par l'outil perdrait : "
                f"{' ; '.join(pertes)} — rien n'a été modifié ; faites cette facture à la main dans ce classeur, ou "
                "retirez l'objet concerné, puis relancez"
            ])
        return sha

    def _charger_entrees(self) -> None:
        if self._entrees is not None or self._erreur_entrees is not None:
            return
        try:
            if self.recontrole:
                entrees = prp.charger_entrees(self.profil, self.mois, contenu_ics=self.contenu_ics)
                recalculee = prp.preparer(entite=self.profil.entite, mois=self.mois, entrees=entrees,
                                          prefixe=self.profil.prefixe_facture, maintenant=self.maintenant,
                                          date_emission=prp.date_emission_du_mois(self.profil, self.mois))
                self._recalcules = {b.identifiant: b for b in recalculee.brouillons}
            else:
                entrees = prp.charger_entrees(self.profil, self.mois, contenu_ics=_ICS_VIDE)
        except (agenda.AgendaIndisponible, ValueError) as exc:
            self._erreur_entrees = exc
            return
        self._entrees = entrees

    def _recontroler(self, c: _Candidate) -> None:
        """Recontrôle d'une facture sans pièce : rien n'est écrit, aucun numéro n'est consommé."""
        self._charger_entrees()
        if self._erreur_entrees is not None:
            exc = self._erreur_entrees
            if isinstance(exc, agenda.AgendaIndisponible):
                raise EmissionBloquee("numero", [
                    f"recontrôle de l'agenda impossible : {_message(exc)} ; relancez avec --fichier AGENDA.ics, ou "
                    "--sans-recontrole"
                ])
            raise EmissionBloquee("numero", [f"recontrôle impossible : {_message(exc)}"])
        assert self._entrees is not None
        motifs = fraicheur_master(c.brouillon, self._entrees)
        if motifs:
            raise EmissionBloquee("numero", [
                f"le MASTER a changé depuis la validation : {' ; '.join(motifs)} — relancez `facturation preparer --mois "
                f"{self.mois}`, puis revalidez"
            ])
        if self.recontrole:
            recalcule = self._recalcules.get(c.identifiant)
            if recalcule is None:
                raise EmissionBloquee("numero", [
                    f"{c.identifiant} n'existe plus d'après l'agenda et le MASTER : relancez `facturation preparer --mois "
                    f"{self.mois}`, puis revalidez"
                ])
            if recalcule.blocages:
                raise EmissionBloquee("numero", [f"bloquée au recontrôle : {' ; '.join(recalcule.blocages)}"])
            if recalcule.empreinte != c.brouillon.empreinte:
                raise EmissionBloquee("numero", [
                    f"{c.identifiant} a changé depuis la validation (agenda ou MASTER) : relancez `facturation preparer "
                    f"--mois {self.mois}`, puis revalidez"
                ])
        else:
            blocages = _blocages_sans_agenda(c.brouillon, self._entrees)
            if blocages:
                raise EmissionBloquee("numero", [f"bloquée au recontrôle : {' ; '.join(blocages)}"])
        self._refuser_perte_master("numero")
        try:
            classeur = chemins.classeur_ecole(self.profil, c.brouillon.ecole)
        except ValueError as exc:  # dossier invalide, série dans plusieurs classeurs (F-28) : avant tout N°
            raise EmissionBloquee("numero", [_message(exc)]) from exc
        master.verifier_classeur_non_ouvert(classeur)
        if classeur.is_file():
            self._refuser_perte_classeur(classeur, "numero")

    def _relu_inchange(self, n: str, classeur: Path) -> _Relu | None:
        """Le classeur relu après l'écriture de `n` dans cette exécution, si le fichier n'a pas changé depuis."""
        relu = self._relu
        if relu is not None and relu.n_facture == n and _sha256(classeur) == relu.sha256:
            return relu
        return None

    def _liberer_relu(self) -> None:
        if self._relu is not None and self._relu.wb is not None:
            self._relu.wb.close()
        self._relu = None

    def _etape(self, nom: str) -> str:
        """Début d'une étape : sa durée court jusqu'à son événement final (F-29)."""
        self._debut_etape = perf_counter()
        return nom

    # ── étapes ──

    def _numero(self, c: _Candidate) -> str:
        if c.piece is None:
            # Sonde relue sous le verrou : une émission qui chevauche celle-ci a pu réserver un numéro pour ce
            # brouillon depuis la lecture des candidates ; il est repris, jamais doublé (T-EMI-30).
            c.piece = next((p for p in journal.pieces_emission(self.profil) if p.mois == self.mois
                            and p.identifiant == c.identifiant and p.statut != journal.ABANDONNEE), None)
            if c.piece is not None and c.piece.statut != journal.EMISE:
                c.brouillon = _brouillon_de_la_piece(c.piece)
        if c.piece is not None:
            if c.piece.statut != journal.EMISE:
                self._journaliser(c, c.piece.n_facture, "numero", EV_FAITE, "pièce d'émission présente : N° réutilisé")
            return c.piece.n_facture
        note = f" ; {MESSAGE_SANS_RECONTROLE}" if not self.recontrole else ""
        self._journaliser(c, None, "numero", EV_DEBUT, f"attribution du numéro{note}")
        b = c.brouillon
        try:
            n = prochain_numero(numeros_connus(self.profil, b.ecole), prefixe=self.profil.prefixe_facture,
                                code_ecole=b.ecole)
            spec = b.spec(n)
        except ValueError as exc:
            raise EmissionBloquee("numero", [_message(exc)]) from exc
        classeur = chemins.classeur_ecole(self.profil, b.ecole)
        validation = c.validation or {}
        donnees = {
            "format": journal.FORMAT_PIECE, "entite": self.profil.entite, "n_facture": n, "identifiant": c.identifiant,
            "mois": self.mois, "empreinte": b.empreinte, "onglet": spec["onglet"],
            "classeur": _relatif(self.profil, classeur),
            "validation": {"horodatage": validation.get("horodatage"), "poste": validation.get("poste"),
                           "rang": c.rang},
            "brouillon": fichiers.en_json(b),
        }
        piece = chemins.piece_emission(self.profil, n)
        if not fichiers.creer_json_exclusif(piece, donnees):
            raise EmissionBloquee("numero", [
                f"la pièce d'émission {n} existe déjà ({_relatif(self.profil, piece)}) : elle réserve ce numéro pour une "
                "autre facture ; relancez, le numéro suivant sera pris"
            ])
        c.piece = journal.PieceEmission(
            n_facture=n, identifiant=c.identifiant, mois=self.mois, entite=self.profil.entite, empreinte=b.empreinte,
            onglet=spec["onglet"], classeur=donnees["classeur"], statut=journal.EN_EMISSION, brouillon=donnees["brouillon"],
            final=None,
        )
        self._journaliser(c, n, "numero", EV_FAITE, f"N° {n} réservé (pièce {_relatif(self.profil, piece)}){note}")
        return n

    def _classeur(self, c: _Candidate, n: str) -> None:
        b = c.brouillon
        spec = b.spec(n)
        onglet = spec["onglet"]
        debut_sonde = perf_counter()
        classeur = chemins.classeur_ecole(self.profil, b.ecole)
        # F-29 : un seul chargement pour la sonde et l'écriture ; le sha256 dit si le fichier a changé entre les deux.
        sha_charge = _sha256(classeur) if classeur.is_file() else None
        wb = load_workbook(classeur) if sha_charge is not None else None
        try:
            etat, raisons = _sonde_dans(wb, classeur, b, n) if wb is not None else (A_FAIRE, [])
            sonde_ms = _ms(debut_sonde)
            if etat == FAITE:
                self._journaliser(c, n, "classeur", EV_FAITE, "onglet présent et conforme", sonde_ms=sonde_ms)
                return
            if etat == BLOQUEE:
                raise EmissionBloquee("classeur", raisons)
            try:
                alerte = alerte_classeur(self.profil, b.ecole)
            except ValueError as exc:
                raise EmissionBloquee("classeur", [_message(exc)]) from exc
            reserve = c.piece.classeur if c.piece is not None else ""
            if reserve and reserve != _relatif(self.profil, classeur):
                # F-28 : le N° a été attribué sans lire ce classeur ; il n'est pas écrit à la suite d'une autre série.
                raise EmissionBloquee("classeur", [
                    f"{n} a été réservé pour le classeur {reserve}, mais les factures de {b.ecole} vont désormais dans "
                    f"{_relatif(self.profil, classeur)} : rien n'est écrit ailleurs que là où le N° a été attribué ; "
                    f"rétablissez le classeur, ou abandonnez la facture (`facturation emettre --abandonner {n} --raison "
                    "…`) puis relancez (ADR029)"
                ])
            note = f" ; {alerte}" if alerte else ""
            self._journaliser(c, n, "classeur", EV_DEBUT,
                              f"écriture de l'onglet « {onglet} » dans {classeur.name}{note}", sonde_ms=sonde_ms)
            master.verifier_classeur_non_ouvert(classeur)
            if classeur.is_file():
                sha_controle = self._refuser_perte_classeur(classeur, "classeur")
                self.sauvegardes.append(fichiers.sauvegarder_fichier(classeur))
                if wb is None or sha_controle != sha_charge:  # changé depuis la sonde : rechargé, comme avant F-29
                    if wb is not None:
                        wb.close()
                    wb = load_workbook(classeur)
            else:
                if wb is not None:
                    wb.close()
                classeur.parent.mkdir(parents=True, exist_ok=True)
                wb = Workbook()
                wb.remove(wb.active)
            facture.ecrire_onglet(wb, spec, b.destinataire, entite=self.profil.entite)
            fichiers.enregistrer_classeur_atomique(wb, classeur)
        finally:
            if wb is not None:
                wb.close()
        sha_ecrit = _sha256(classeur)
        relu = load_workbook(classeur)
        garde = False
        try:
            if onglet in relu.sheetnames:
                ws = relu[onglet]
                ecarts = _ecarts_onglet(ws, b, spec)
                if not ecarts:
                    # Calculés ici, avant que l'étape `pdf` ne réduise ce classeur à l'onglet.
                    self._relu = _Relu(n, sha_ecrit, relu, ecarts + _ecarts_montant(ws, b))
                    garde = True
            else:
                ecarts = [f"onglet « {onglet} » absent du classeur relu"]
        finally:
            if not garde:
                relu.close()
        if ecarts:
            raise ControleNonConforme([f"{n} : onglet « {onglet} » écrit mais non conforme"] + ecarts)
        self._journaliser(c, n, "classeur", EV_FAITE, f"onglet « {onglet} » écrit et relu conforme")

    def _master(self, c: _Candidate, n: str) -> None:
        b = c.brouillon
        statuts = (registre.EN_EMISSION, *STATUTS_REGISTRE_EMIS)
        etat, ecarts = _etat_master(self.profil, b, n, statuts=statuts)
        if etat == "conforme":
            self._journaliser(c, n, "master", EV_FAITE, "lignes Sessions et Factures présentes et conformes")
            return
        if etat == "incoherent":
            raise EmissionBloquee("master", [
                f"MASTER incohérent pour {n} : {' ; '.join(ecarts)} ; rien n'est remplacé d'office : corrigez les onglets "
                f"Sessions et Factures, ou abandonnez la facture (`facturation emettre --abandonner {n}`)"
            ])
        self._journaliser(c, n, "master", EV_DEBUT, "écriture des lignes Sessions et de la ligne Factures")
        self._refuser_perte_master("master")
        lignes = lignes_sessions(b, n, date_log=self.maintenant.date())
        wb = _charger_master(self.profil.master)
        try:
            ws = wb["Sessions"]
            index = master.index_colonnes(ws, COLONNES_SESSIONS, onglet="Sessions")
            # Les cellules cibles sont vides : une formule compte comme une valeur pour
            # `derniere_ligne_remplie`, et le contrôle de fidélité refuse déjà un MASTER à formules (§ 1.4).
            premier = master.derniere_ligne_remplie(ws) + 1
            for decalage, ligne in enumerate(lignes):
                for colonne, valeur in ligne.items():
                    _ecrire_valeur(ws.cell(row=premier + decalage, column=index[colonne]), valeur)
            if registre.ONGLET not in wb.sheetnames:
                registre.creer_onglet(wb)
            echeance = facture.echeance_de_la_spec(b.spec(n))
            try:
                registre.ajouter_ligne(wb[registre.ONGLET], registre.ligne_pour_emission(
                    n_facture=n, ecole=b.ecole, contrat=b.contrat, periode=_periode_sessions(b.mois),
                    date_emission=b.date_emission, echeance=echeance, total_ht=b.total_ht,
                ))
            except registre.RegistreInvalide as exc:
                raise EmissionBloquee("master", [_message(exc)]) from exc
            fichiers.enregistrer_classeur_atomique(wb, self.profil.master)
        finally:
            wb.close()
        etat, ecarts = _etat_master(self.profil, b, n, statuts=(registre.EN_EMISSION,))
        if etat != "conforme":
            raise ControleNonConforme([f"{n} : MASTER écrit mais non conforme à la relecture"] + ecarts)
        self._journaliser(c, n, "master", EV_FAITE,
                          f"{len(lignes)} ligne(s) Sessions et la ligne Factures « {registre.EN_EMISSION} » écrites")

    def _pdf(self, c: _Candidate, n: str) -> None:
        b = c.brouillon
        onglet = c.piece.onglet if c.piece else b.spec(n)["onglet"]
        produit, sha = _pdf_produit(self.profil, n, b.ecole, onglet, _evenements(self.profil))
        if produit is not None:
            self._journaliser(c, n, "pdf", EV_FAITE, f"PDF déjà produit : {_relatif(self.profil, produit)}", pdf_sha256=sha)
            return
        self._journaliser(c, n, "pdf", EV_DEBUT, f"export PDF de l'onglet « {onglet} »")
        if self.profil.pdf_moteur != "libreoffice":
            raise pdf_.PdfImpossible(
                f"moteur {self.profil.pdf_moteur} pas encore disponible (Q7) : réglez pdf_moteur = \"libreoffice\" dans le "
                "profil, puis relancez `facturation emettre`"
            )
        destination = chemins.pdf_en_attente(self.profil, n)
        classeur = chemins.classeur_ecole(self.profil, b.ecole)
        relu, charge = self._relu_inchange(n, classeur), None
        if relu is not None:  # F-29 : la copie à un onglet part du classeur relu, sans le recharger
            charge, relu.wb = relu.wb, None
        sha = pdf_.exporter_onglet_pdf(classeur, onglet, destination, charge=charge)
        if not destination.is_file() or _sha256(destination) != sha:
            raise pdf_.PdfImpossible(f"le PDF déposé ({_relatif(self.profil, destination)}) ne correspond pas à celui produit")
        self._journaliser(c, n, "pdf", EV_FAITE,
                          f"PDF en attente du contrôle : {_relatif(self.profil, destination)} (sha256 {sha[:12]})",
                          pdf_sha256=sha)

    def _controle(self, c: _Candidate, n: str) -> None:
        b = c.brouillon
        spec = b.spec(n)
        onglet = spec["onglet"]
        self._journaliser(c, n, "controle", EV_DEBUT, "contrôle de l'onglet, du MASTER et du PDF")
        ecarts: list[str] = []
        classeur = chemins.classeur_ecole(self.profil, b.ecole)
        if not classeur.is_file():
            ecarts.append(f"classeur {classeur.name} absent")
        elif (relu := self._relu_inchange(n, classeur)) is not None:
            # F-29 : fichier identique (sha256) à celui relu après l'écriture : mêmes écarts, sans le recharger.
            ecarts += relu.ecarts_controle
        else:
            wb = load_workbook(classeur)
            try:
                if onglet not in wb.sheetnames:
                    ecarts.append(f"onglet « {onglet} » absent de {classeur.name}")
                else:
                    ws = wb[onglet]
                    ecarts += _ecarts_onglet(ws, b, spec) + _ecarts_montant(ws, b)
            finally:
                wb.close()
        etat, ecarts_master = _etat_master(self.profil, b, n, statuts=(registre.EN_EMISSION, registre.EMISE))
        if etat != "conforme":
            ecarts += ecarts_master or [f"aucune ligne Sessions ni Factures pour {n}"]
        produit, sha = _pdf_produit(self.profil, n, b.ecole, onglet, _evenements(self.profil))
        if produit is None:
            ecarts.append(f"PDF de {n} absent, ou différent de celui produit (sha256 {sha[:12] if sha else '—'})")
        else:
            contenu = produit.read_bytes()
            if len(contenu) <= TAILLE_MIN_PDF:
                ecarts.append(f"PDF trop petit ({len(contenu)} octets, plus de {TAILLE_MIN_PDF} attendus)")
            if not contenu.startswith(b"%PDF-"):
                ecarts.append("le fichier produit n'est pas un PDF (début « %PDF- » absent)")
            if b"%%EOF" not in contenu:
                ecarts.append("PDF incomplet (« %%EOF » absent)")
        if ecarts:
            raise ControleNonConforme([f"{n}"] + ecarts)
        self._journaliser(c, n, "controle", EV_FAITE, "onglet, montant, MASTER et PDF conformes")

    def _finalisation(self, c: _Candidate, n: str) -> None:
        b = c.brouillon
        onglet = b.spec(n)["onglet"]
        if _sonde_finalisation(self.profil, b, n, onglet):
            self._journaliser(c, n, "finalisation", EV_FAITE, "déjà finalisée")
            return
        self._journaliser(c, n, "finalisation", EV_DEBUT, "dépôt du PDF et registre « émise »")
        final = chemins.pdf_facture(self.profil, b.ecole, onglet)
        produit, sha = _pdf_produit(self.profil, n, b.ecole, onglet, _evenements(self.profil))
        if produit is None or sha is None:
            raise EmissionBloquee("finalisation", [f"PDF de {n} introuvable au sha256 attendu : relancez `facturation emettre`"])
        if final.exists() and produit != final and _sha256(final) != sha:
            raise EmissionBloquee("finalisation", [
                f"un PDF final différent existe déjà : {_relatif(self.profil, final)} ; il n'est jamais remplacé d'office : "
                "vérifiez-le, puis déplacez-le avant de relancer"
            ])
        self._refuser_perte_master("finalisation")
        if produit != final:
            os.replace(produit, final)
        wb = _charger_master(self.profil.master)
        try:
            if registre.ONGLET not in wb.sheetnames:
                raise EmissionBloquee("finalisation", [f"onglet « {registre.ONGLET} » absent du MASTER : ligne de {n} introuvable"])
            try:
                changements = registre.modifier_ligne(wb[registre.ONGLET], n, statut=registre.EMISE)
            except (registre.RegistreInvalide, ValueError) as exc:
                raise EmissionBloquee("finalisation", [_message(exc)]) from exc
            if changements:
                fichiers.enregistrer_classeur_atomique(wb, self.profil.master)
        finally:
            wb.close()
        donnees = {
            "format": journal.FORMAT_PIECE, "n_facture": n, "pdf": _relatif(self.profil, final), "pdf_sha256": sha,
            "sauvegardes": [_relatif(self.profil, s) for s in self.sauvegardes], "emise_le": self.maintenant,
        }
        fichiers.creer_json_exclusif(chemins.piece_finale(self.profil, n), donnees)
        journal.ajouter_evenement(self.chemin_journal, "emise", poste=self.poste, entite=self.profil.entite,
                                  n_facture=n, identifiant=c.identifiant, pdf=_relatif(self.profil, final), pdf_sha256=sha)
        self._journaliser(c, n, "finalisation", EV_FAITE, f"émise : {_relatif(self.profil, final)}")

    # ── une facture ──

    def _signaler(self, c: _Candidate, n: str | None, etape: str, statut: str, message: str) -> None:
        """Journalise l'échec ou le blocage d'une étape, sans jamais masquer l'erreur d'origine."""
        try:
            self._journaliser(c, n, etape, statut, message)
        except (OSError, ValueError, TypeError):
            pass

    def traiter(self, c: _Candidate) -> None:
        n = c.piece.n_facture if c.piece is not None else None
        etape = self._etape("numero")
        self.sauvegardes = []
        self._liberer_relu()
        try:
            if c.piece is None:
                self._recontroler(c)
                self._journaliser(c, None, "recontrole", EV_FAITE,
                                  "recontrôle sans écriture (agenda, MASTER, classeur de l'école)")
                etape = self._etape("numero")
            with master.ecriture_master(self.profil.master, poste=self.poste) as sauvegarde:
                self.sauvegardes.append(sauvegarde)
                n = self._numero(c)
                if c.piece.statut == journal.EMISE:  # émise entre-temps par une autre exécution
                    self.deja_emises.append(n)
                    return
                etape = self._etape("classeur")
                self._classeur(c, n)
                etape = self._etape("master")
                self._master(c, n)
                etape = self._etape("cours")
                statut_cours, detail_cours = cours.etape_cours(self.profil, c.brouillon, n, pertes=self._pertes_du_master())
                self._journaliser(c, n, "cours", statut_cours, detail_cours)
                if cours.action_requise(statut_cours, detail_cours):
                    self.avertissements.append((n, detail_cours))
            etape = self._etape("pdf")
            self._pdf(c, n)
            etape = self._etape("controle")
            with master.ecriture_master(self.profil.master, poste=self.poste) as sauvegarde:
                self.sauvegardes.append(sauvegarde)
                self._controle(c, n)
                etape = self._etape("finalisation")
                self._finalisation(c, n)
        except master.MasterVerrouille as exc:
            self._signaler(c, n, etape, EV_BLOQUEE, _message(exc))
            raise
        except EmissionBloquee as exc:
            motif = _message(exc)
            self._signaler(c, n, exc.etape or etape, EV_BLOQUEE, motif)
            self.bloquees.append((c.identifiant, f"{n} : {motif}" if n and n not in motif else motif))
            return
        except fichiers.ClasseurVerrouille as exc:
            motif = _message(exc)
            self._signaler(c, n, etape, EV_BLOQUEE, motif)
            self.bloquees.append((c.identifiant, f"{n} : {motif}" if n else motif))
            return
        except ControleNonConforme as exc:
            self._signaler(c, n, etape, EV_ECHEC, _message(exc))
            self.non_conformes.append(n or c.identifiant)
            return
        except OSError as exc:
            self._signaler(c, n, etape, EV_ECHEC, _message(exc))
            raise
        except Exception as exc:  # une facture n'en retient jamais une autre (ADR031)
            motif = _message(exc)
            self._signaler(c, n, etape, EV_ECHEC, motif)
            self.en_echec.append((c.identifiant, etape, f"{n} : {motif}" if n else motif))
            return
        finally:
            self._liberer_relu()
        self.emises.append(n)

    def rapport(self) -> RapportEmission:
        return RapportEmission(
            execution=self.execution, emises=tuple(self.emises), deja_emises=tuple(self.deja_emises),
            sautees=tuple(self.sautees), bloquees=tuple(self.bloquees), en_echec=tuple(self.en_echec),
            non_conformes=tuple(self.non_conformes), avertissements=tuple(self.avertissements),
        )


def emettre(profil: "Profil", mois: str, *, identifiants: Sequence[str] | None = None,
            contenu_ics: bytes | None = None, recontrole: bool = True,
            maintenant: datetime | None = None) -> RapportEmission:
    """Émet les factures validées du mois et reprend celles « en émission » (§ 8.5 à 8.7).

    Args:
        identifiants: factures à traiter (identifiant de brouillon, ou N° d'une facture en émission) ;
            None pour toutes.
        contenu_ics: contenu de l'agenda (`--fichier`) ; None pour le télécharger, une seule fois.
        recontrole: False (`--sans-recontrole`) : l'agenda n'est pas relu, et c'est noté au journal.
        maintenant: l'instant de l'émission (avec fuseau) ; None pour maintenant.

    Returns:
        Le rapport de l'exécution (son `code_retour` est celui de la commande).

    Raises:
        preparation.PreparationIllisible: préparation absente, abîmée ou d'une autre entité ; rien n'est écrit.
        ValueError: mois invalide, racine dans un dépôt, facture inconnue dans `identifiants`.
        master.MasterVerrouille: MASTER ouvert ou verrou d'un autre poste à l'entrée d'un bloc : toute
            l'exécution s'arrête, l'état reste cohérent pour la reprise.
        OSError: disque plein ou fichier impossible à écrire : toute l'exécution s'arrête.
    """
    chemins.mois_valide(mois)
    chemins.refuser_racine_dans_un_depot(profil.racine)
    fmt.set_data_root(profil.racine)
    preparation = prp.lire_preparation(profil, mois)
    if preparation is None:
        raise prp.PreparationIllisible(
            f"aucune préparation pour {_libelle_mois(mois)} : lancez `facturation preparer --mois {mois}`, relisez et "
            "validez les factures, puis émettez"
        )
    if maintenant is None:
        maintenant = datetime.now(ZoneInfo(profil.fuseau))
    situation = _situation(profil, mois, preparation)
    candidates, deja, sautees, illisibles = _candidates(profil, situation, _selection(identifiants, situation))
    execution = _Emission(profil, mois, preparation, contenu_ics=contenu_ics, recontrole=recontrole,
                          maintenant=maintenant)
    execution.deja_emises = list(deja)
    execution.sautees = list(sautees)
    execution.bloquees = list(illisibles)
    for candidate in candidates:
        execution.traiter(candidate)
    return execution.rapport()


# ──────────────────────────────────────────────────────────────────────
# Abandon, onglet refait, factures à envoyer
# ──────────────────────────────────────────────────────────────────────


def _confirmation(confirme: bool, action: str) -> None:
    if confirme is not True:
        raise ValueError(f"validation explicite requise : confirmez {action} (--oui, ou « oui » à la question)")


def _piece_en_emission(profil: "Profil", n_facture: str) -> journal.PieceEmission:
    """La pièce « en émission » du N° ; refus pour une facture émise, abandonnée ou inconnue."""
    numero = _texte(n_facture)
    for piece in journal.pieces_emission(profil):
        if _cle(piece.n_facture) != _cle(numero):
            continue
        if piece.statut == journal.EMISE:
            raise ValueError(
                f"{piece.n_facture} est émise : une facture émise ne s'abandonne pas et ne se refait pas (§ 16) ; elle "
                "se corrige par un avoir"
            )
        if piece.statut == journal.ABANDONNEE:
            raise ValueError(f"{piece.n_facture} est déjà abandonnée : son numéro n'est jamais réutilisé (ADR029)")
        return piece
    raise ValueError(f"aucune pièce d'émission pour {numero} : ce numéro n'est pas en émission")


def _diagnostic_onglet(profil: "Profil", n_facture: str) -> tuple[journal.PieceEmission, prp.Brouillon, Path, list[str]]:
    """Contrôles de `refaire_onglet`, sans rien écrire ; rend (pièce, brouillon, classeur, écarts)."""
    piece = _piece_en_emission(profil, n_facture)
    brouillon = _brouillon_de_la_piece(piece)
    n = piece.n_facture
    if chemins.pdf_facture(profil, brouillon.ecole, piece.onglet).exists():
        raise ValueError(f"{n} : un PDF final existe déjà ({piece.onglet}.pdf) : l'onglet ne se refait plus")
    etat_m, _ = _etat_master(profil, brouillon, n, statuts=(registre.EN_EMISSION, *STATUTS_REGISTRE_EMIS))
    if etat_m != "absent":
        raise ValueError(
            f"{n} : l'étape master est faite (lignes Sessions ou Factures présentes) : l'onglet ne se refait plus ; "
            f"abandonnez la facture (`facturation emettre --abandonner {n}`)"
        )
    classeur = chemins.classeur_ecole(profil, brouillon.ecole)
    if not classeur.is_file():
        raise ValueError(f"{n} : classeur {classeur.name} absent : rien à refaire, relancez `facturation emettre`")
    wb = load_workbook(classeur)
    try:
        if piece.onglet not in wb.sheetnames:
            raise ValueError(f"{n} : onglet « {piece.onglet} » absent de {classeur.name} : rien à refaire")
        ecarts = _ecarts_onglet(wb[piece.onglet], brouillon, brouillon.spec(n))
    finally:
        wb.close()
    if not ecarts:
        raise ValueError(f"{n} : l'onglet « {piece.onglet} » est conforme : rien à refaire, relancez `facturation emettre`")
    return piece, brouillon, classeur, ecarts


def apercu_refaire_onglet(profil: "Profil", n_facture: str) -> str:
    """Ce que ferait `refaire_onglet` : onglet visé, écarts, sauvegarde prévue. N'écrit rien.

    Raises:
        ValueError: comme `refaire_onglet`.
    """
    fmt.set_data_root(profil.racine)
    piece, _, classeur, ecarts = _diagnostic_onglet(profil, n_facture)
    return "\n".join([
        f"Onglet à refaire : « {piece.onglet} » de {_relatif(profil, classeur)} ({piece.identifiant})",
        "Écarts :", *(f"  - {e}" for e in ecarts),
        f"Sauvegarde prévue : {_relatif(profil, classeur.parent / fichiers.DOSSIER_SAUVEGARDES)}/",
        f"L'émission suivante réécrit l'onglet sous le même numéro ({piece.n_facture}).",
    ])


def refaire_onglet(profil: "Profil", n_facture: str, *, confirme: bool) -> Path:
    """Retire l'onglet non conforme d'une facture « en émission » dont l'étape `master` n'est pas faite
    (Q-E2) : l'émission suivante le réécrit sous le même numéro, sans trou.

    Returns:
        La sauvegarde du classeur, faite avant le retrait.

    Raises:
        ValueError: sans confirmation ; facture émise, abandonnée ou inconnue ; PDF final présent ;
            étape `master` faite ; onglet absent ou conforme ; classeur qui perdrait une partie.
        fichiers.ClasseurVerrouille: classeur ouvert.
        master.MasterVerrouille: verrou d'un autre poste.
    """
    _confirmation(confirme, f"le retrait de l'onglet de {n_facture}")
    chemins.refuser_racine_dans_un_depot(profil.racine)
    fmt.set_data_root(profil.racine)
    piece, _, classeur, _ = _diagnostic_onglet(profil, n_facture)
    master.verifier_classeur_non_ouvert(classeur)
    pertes = master.fidelite_aller_retour(classeur)
    if pertes:
        raise ValueError(f"onglet non retiré : un enregistrement de {classeur.name} par l'outil perdrait : {' ; '.join(pertes)}")
    poste = master.poste_courant()
    with master.ecriture_master(profil.master, poste=poste):
        _diagnostic_onglet(profil, n_facture)  # sous le verrou : rien n'a changé entre-temps
        master.verifier_classeur_non_ouvert(classeur)
        sauvegarde = fichiers.sauvegarder_fichier(classeur)
        wb = load_workbook(classeur)
        try:
            wb.remove(wb[piece.onglet])
            seul = not wb.sheetnames
            if not seul:
                fichiers.enregistrer_classeur_atomique(wb, classeur)
        finally:
            wb.close()
        if seul:  # le classeur, créé pour cette facture, n'avait que cet onglet : il part, sa sauvegarde reste
            classeur.unlink()
        journal.ajouter_evenement(chemins.journal_ecritures(profil), "onglet_refait", poste=poste, entite=profil.entite,
                                  n_facture=piece.n_facture, sauvegarde=_relatif(profil, sauvegarde))
    return sauvegarde


def apercu_abandon(profil: "Profil", n_facture: str, *, raison: str) -> str:
    """Ce que ferait `abandonner`. N'écrit rien.

    Raises:
        ValueError: comme `abandonner`.
    """
    piece = _piece_en_emission(profil, n_facture)
    return "\n".join([
        f"Facture à abandonner : {piece.n_facture} ({piece.identifiant}), « en émission »",
        f"Raison : {raison}",
        "Registre : ligne Factures passée « abandonnée » (ou numéro manquant noté), raison en note.",
        "Pièce et PDF en attente rangés dans emissions/abandonnees/ ; onglet et lignes Sessions laissés tels quels.",
        "Le numéro n'est jamais réutilisé (ADR029) ; revalidez le brouillon pour l'émettre sous le numéro suivant.",
    ])


def abandonner(profil: "Profil", n_facture: str, *, raison: str, confirme: bool) -> None:
    """Abandonne une facture « en émission » (numéro attribué, jamais envoyée), sans réutiliser son numéro.

    Sous `ecriture_master` : la ligne `Factures` passe « abandonnée » avec la raison en note (ou le
    numéro manquant est noté si la ligne n'existe pas) ; la pièce et le PDF en attente (ou celui qu'une
    finalisation interrompue a déjà déposé dans le dossier de l'école) partent dans `abandonnees/` ;
    événement `abandon`. L'onglet et les lignes `Sessions` restent (piste d'audit), ignorés par
    l'anti-doublon. Relancé après une interruption, il reprend sans réécrire une ligne déjà abandonnée.

    Raises:
        ValueError: sans confirmation, sans raison, facture émise, abandonnée ou inconnue, MASTER
            qu'un enregistrement abîmerait.
        master.MasterVerrouille: MASTER ouvert ou verrou d'un autre poste.
    """
    _confirmation(confirme, f"l'abandon de {n_facture}")
    raison = _texte(raison)
    if not raison:
        raise ValueError("la raison de l'abandon est obligatoire (--raison « … ») : elle est notée au registre (ADR029)")
    chemins.refuser_racine_dans_un_depot(profil.racine)
    fmt.set_data_root(profil.racine)
    piece = _piece_en_emission(profil, n_facture)
    n = piece.n_facture
    pertes = master.fidelite_aller_retour(profil.master)
    if pertes:
        raise ValueError(f"abandon refusé : un enregistrement du MASTER par l'outil perdrait : {' ; '.join(pertes)}")
    cible = chemins.dossier_abandonnees(profil) / f"{n}.json"
    if cible.exists():
        raise ValueError(f"{n} : une pièce abandonnée porte déjà ce numéro ({_relatif(profil, cible)}) : vérifiez le dossier")
    poste = master.poste_courant()
    with master.ecriture_master(profil.master, poste=poste) as sauvegarde:
        piece = _piece_en_emission(profil, n)
        wb = _charger_master(profil.master)
        try:
            if registre.ONGLET not in wb.sheetnames:
                registre.creer_onglet(wb)
            ws = wb[registre.ONGLET]
            index = master.index_colonnes(ws, registre.COLONNES, onglet=registre.ONGLET)
            rangs = [r for r in range(2, master.derniere_ligne_remplie(ws) + 1)
                     if _cle(ws.cell(row=r, column=index[registre.COL_NUMERO]).value) == _cle(n)]
            # Relance d'un abandon interrompu après l'enregistrement du MASTER : la ligne reste telle quelle.
            deja = any(_forme(ws.cell(row=r, column=index[registre.COL_STATUT]).value) == _forme(registre.ABANDONNEE)
                       for r in rangs)
            if not deja:
                if rangs:
                    registre.modifier_ligne(ws, n, statut=registre.ABANDONNEE, note=raison)
                else:
                    registre.noter_numero_manquant(ws, n, ecole=piece.identifiant.split("-")[0], raison=raison)
                fichiers.enregistrer_classeur_atomique(wb, profil.master)
        finally:
            wb.close()
        cible.parent.mkdir(parents=True, exist_ok=True)
        os.replace(chemins.piece_emission(profil, n), cible)
        en_attente = chemins.pdf_en_attente(profil, n)
        final = chemins.pdf_facture(profil, piece.identifiant.split("-")[0], piece.onglet)
        sha = _dernier_sha_pdf(_evenements(profil), n)
        destination = cible.with_suffix(".pdf")
        # Le PDF qu'une finalisation interrompue a déjà déposé dans le dossier de l'école part aussi : jamais
        # un PDF d'apparence valide ne reste à côté du classeur sous un numéro abandonné (T-EMI-15c).
        for fichier in (final, en_attente):
            if fichier.is_file() and not destination.exists() and (fichier == en_attente or _sha256(fichier) == sha):
                os.replace(fichier, destination)
        journal.ajouter_evenement(chemins.journal_ecritures(profil), "abandon", poste=poste, entite=profil.entite,
                                  n_facture=n, identifiant=piece.identifiant, raison=raison,
                                  sauvegarde=_relatif(profil, sauvegarde))


def ecrire_a_envoyer(profil: "Profil", mois: str) -> Path:
    """Écrit `_sorties/<mois>/a_envoyer.txt` : pour chaque facture émise du mois, N°, école, total HT,
    échéance, chemin du PDF, canal d'envoi et pièces jointes (`Règles_facturation`), date limite
    d'envoi et email de contact (`Écoles`) ; une facture « incohérente » (PDF final changé ou disparu,
    registre) est signalée. Jamais d'envoi : le fichier finit par « Rien n'a été envoyé : programmez
    l'envoi vous-même ».

    Returns:
        Le chemin du fichier.
    """
    chemins.mois_valide(mois)
    pieces = sorted((p for p in journal.pieces_emission(profil) if p.mois == mois and p.statut == journal.EMISE),
                    key=lambda p: (p.identifiant.split("-")[0], p.n_facture))
    lu: master.Master | None = None
    try:
        lu = master.lire_master(profil.master)
        ecoles = lu.ecoles
        try:
            regles = regles_par_ecole(lu.regles_facturation)
        except ValueError:
            regles = {}
    except (OSError, ValueError, master.MasterVerrouille):
        ecoles, regles = [], {}
    lignes = [f"FACTURES À ENVOYER — {_libelle_mois(mois)} — entité {profil.entite}", ""]
    if not pieces:
        lignes += ["Aucune facture émise pour ce mois.", ""]
    for piece in pieces:
        try:
            b = _brouillon_de_la_piece(piece)
        except ValueError as exc:
            lignes += [f"{piece.n_facture} — pièce illisible : {_message(exc)}", ""]
            continue
        regle = _regle_du_brouillon(b, regles)
        pdf_final = profil.dossier_entite / str((piece.final or {}).get("pdf") or "")
        echeance = facture.echeance_de_la_spec(b.spec(piece.n_facture))
        lignes += [
            f"{piece.n_facture} — {b.ecole_label} ({b.ecole})",
            f"  Total HT          : {_euros(b.total_ht)}",
            f"  Échéance          : {echeance:%d/%m/%Y}",
            f"  PDF               : {pdf_final}",
            f"  Canal d'envoi     : {(regle.canal if regle else '') or '—'}",
            f"  Pièces jointes    : {(regle.pieces_jointes if regle else '') or '—'}",
            f"  Date limite envoi : {(regle.date_limite if regle else '') or '—'}",
            f"  Email de contact  : {_email_ecole(b.ecole, ecoles) or '—'}",
        ]
        _, statut, message, _ = _etat_d_une_piece(profil, piece, b, (), lu)
        if statut == INCOHERENTE:
            lignes.append(f"  INCOHÉRENTE       : {message} (`facturation etat`)")
        lignes.append("")
    lignes.append(MESSAGE_RIEN_ENVOYE)
    chemin = chemins.dossier_mois(profil, mois) / NOM_A_ENVOYER
    fichiers.ecrire_texte_atomique(chemin, "\n".join(lignes) + "\n")
    return chemin
