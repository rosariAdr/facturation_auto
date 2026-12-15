"""brouillons.py — Brouillons de mail des factures émises et relances de paiement (F-32, F-66).

Le moteur ne parle pas à Gmail (ADR040) : il **prépare** les brouillons, et c'est le LLM (Claude, avec
le connecteur Gmail) qui les crée dans la boîte de l'utilisateur, en brouillon seulement (ADR037).
Rien n'est jamais envoyé, et rien n'est écrit dans le MASTER : seul `_sorties/<AAAA-MM>/brouillons.json`
(ou `relances.json`) est écrit.

Brouillons de facture (`brouillons_factures`) : un par facture émise du mois (pièce d'émission
finale) qui n'est pas encore notée envoyée au registre `Factures` (date d'envoi, statut « envoyée »
ou « payée »). Pour chacun :
- destinataire(s) : la colonne « Email contact » de l'onglet `Écoles` (ADR037 D6 : l'email de
  contact se lit dans le seul onglet `Écoles`) ; plusieurs adresses se séparent par « ; » ou « , ».
  Sans adresse valable, le brouillon est **bloqué** avec la raison : aucune adresse n'est inventée ;
- objet et corps : gabarits `[mails]` du profil s'ils existent, sinon les gabarits par défaut ;
- pièce jointe : le PDF émis ; un PDF disparu ou changé depuis l'émission bloque le brouillon ;
- canal d'envoi de la règle de l'école (`Règles_facturation`) : s'il n'est pas un mail (« plateforme »,
  « portail », « courrier »…), le brouillon est marqué « pas de mail : déposer sur <canal> », sans
  destinataire. Décidé : un canal vide vaut « mail », avec un avertissement.

Relances (`relances`) : une par facture envoyée, non payée, non abandonnée, dont l'échéance est
dépassée d'au moins 30 jours (niveau 1) ou 45 jours (niveau 2), d'après le registre. Décidé : une
relance part toujours par mail au contact de l'école, quel que soit le canal de dépôt de la facture ;
le PDF émis est joint s'il est retrouvé.

Format JSON : `references/FORMAT_DECISIONS.md`, section « Brouillons de mail ».
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import TYPE_CHECKING, Any

from facturation import chemins, fichiers, journal, master, registre

if TYPE_CHECKING:
    from facturation.config import Profil

FACTURE, RELANCE = "facture", "relance"
PRET, BLOQUE, PAS_DE_MAIL = "pret", "bloque", "pas_de_mail"
NOM_FICHIER_FACTURES = "brouillons.json"
NOM_FICHIER_RELANCES = "relances.json"
SEUIL_RELANCE_1, SEUIL_RELANCE_2 = 30, 45   # jours de retard après l'échéance (F-66)
MESSAGE_RIEN_ENVOYE = ("Rien n'a été envoyé : ces brouillons sont à créer dans Gmail (brouillons seulement), "
                       "puis à relire et envoyer vous-même.")

# Gabarits par défaut, neutres ; le profil peut les remplacer (`[mails]`, `config.VARIABLES_MAIL_*`).
# Règle d'écriture (F-79, Adrian le 14/12/2026) : aucun montant dans le corps d'un mail, et aucune date
# d'échéance dans le mail d'envoi d'une facture (le ton paraît comminatoire) ; le PDF joint porte les deux.
# Une relance cite l'échéance, qui est son objet, mais pas le montant.
GABARITS_DEFAUT = {
    "objet_facture": "Facture {numero} — {mois}",
    "corps_facture": (
        "Bonjour,\n\n"
        "Veuillez trouver ci-joint la facture {numero} pour {mois}.\n\n"
        "Je reste à votre disposition pour toute question.\n\n"
        "Bien cordialement,"
    ),
    "objet_relance_1": "Relance — facture {numero} ({mois})",
    "corps_relance_1": (
        "Bonjour,\n\n"
        "Sauf erreur de ma part, la facture {numero} ({mois}), arrivée à échéance le {echeance}, "
        "n'a pas encore été réglée. Pourriez-vous m'indiquer la date prévue de son "
        "règlement ?\n\n"
        "Si le paiement a été fait entre-temps, merci de ne pas tenir compte de ce message.\n\n"
        "Bien cordialement,"
    ),
    "objet_relance_2": "Relance — facture {numero} ({mois}), {jours_retard} jours de retard",
    "corps_relance_2": (
        "Bonjour,\n\n"
        "Je me permets de revenir vers vous au sujet de la facture {numero} ({mois}), échue depuis le "
        "{echeance}, qui reste impayée à ce jour. "
        "Merci de bien vouloir procéder à son règlement dans les meilleurs délais, ou de me dire ce qui le "
        "retient.\n\n"
        "Bien cordialement,"
    ),
}

_CANAUX_MAIL = {"", "mail", "email", "e-mail", "courriel", "mel"}
_ADRESSE_RE = re.compile(r"[^@\s<>,;]+@[^@\s<>,;]+\.[^@\s<>,;]+")
_SEPARATEURS_RE = re.compile(r"[;,\s]+")


@dataclass(frozen=True)
class BrouillonMail:
    """Un brouillon de mail préparé par le moteur (jamais envoyé)."""

    type: str                         # FACTURE ou RELANCE
    n_facture: str
    ecole: str
    ecole_label: str
    statut: str                       # PRET, BLOQUE ou PAS_DE_MAIL
    destinataires: tuple[str, ...]
    objet: str
    corps: str
    pieces_jointes: tuple[str, ...]   # chemins des fichiers à joindre (le PDF émis)
    canal: str                        # canal d'envoi de la règle de l'école, tel qu'écrit au MASTER
    pieces_demandees: str             # colonne « Pièces jointes » de la règle (à joindre à la main)
    montant: Decimal | None
    echeance: date | None
    periode: str
    raison: str = ""                  # blocage, ou consigne « pas de mail : déposer sur … »
    niveau: int | None = None         # relance : 1 ou 2
    jours_retard: int | None = None   # relance
    avertissements: tuple[str, ...] = field(default_factory=tuple)


# ──────────────────────────────────────────────────────────────────────
# Fonctions pures
# ──────────────────────────────────────────────────────────────────────


def _texte(valeur: Any) -> str:
    return "" if valeur is None else " ".join(str(valeur).split())


def _sans_accents(texte: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", texte) if not unicodedata.combining(c))


def canal_est_mail(canal: str) -> bool:
    """Vrai si le canal d'envoi de la règle est un mail (vide compris) ; casse et accents ignorés."""
    return _sans_accents(_texte(canal).casefold()) in _CANAUX_MAIL


def adresses(texte: Any) -> tuple[list[str], list[str]]:
    """(adresses valables, morceaux refusés) d'une cellule « Email contact » ; séparateurs « ; », « , »
    ou espaces. Une adresse valable a la forme `nom@domaine.ext` ; aucune n'est complétée ni devinée."""
    valables, refusees = [], []
    for morceau in _SEPARATEURS_RE.split(_texte(texte)):
        if not morceau:
            continue
        (valables if _ADRESSE_RE.fullmatch(morceau) else refusees).append(morceau)
    return list(dict.fromkeys(valables)), refusees


def euros(montant: Decimal | None) -> str:
    """Montant à la française : « 1 234,56 € » ; « — » s'il est inconnu."""
    if montant is None:
        return "—"
    arrondi = Decimal(montant).quantize(Decimal("0.01"))
    entier, _, decimales = f"{abs(arrondi):.2f}".partition(".")
    return f"{'-' if arrondi < 0 else ''}{int(entier):,}".replace(",", " ") + f",{decimales} €"


def remplir(gabarit: str, variables: Mapping[str, Any]) -> str:
    """Gabarit rempli ; les variables sont celles admises par `config.VARIABLES_MAIL_*` (contrôlées au
    chargement du profil)."""
    return gabarit.format_map(dict(variables))


def gabarit(profil: "Profil", cle: str, niveau: int | None = None) -> str:
    """Gabarit `cle` (`objet_facture`, `corps_facture`, `objet_relance`, `corps_relance`) : celui du
    profil, sinon celui par défaut (par niveau pour une relance)."""
    propre = profil.gabarit_mail(cle) if hasattr(profil, "gabarit_mail") else None
    if propre:
        return propre
    return GABARITS_DEFAUT[f"{cle}_{niveau}" if niveau is not None else cle]


def niveau_relance(jours_retard: int) -> int | None:
    """2 à partir de 45 jours après l'échéance, 1 à partir de 30, sinon None."""
    if jours_retard >= SEUIL_RELANCE_2:
        return 2
    if jours_retard >= SEUIL_RELANCE_1:
        return 1
    return None


def _jj(jour: date | None) -> str:
    return f"{jour:%d/%m/%Y}" if jour is not None else "—"


# ──────────────────────────────────────────────────────────────────────
# Lectures
# ──────────────────────────────────────────────────────────────────────


def _ecole_ligne(code: str, ecoles: Sequence[Mapping[str, Any]]) -> Mapping[str, Any] | None:
    for ligne in ecoles:
        if _texte(ligne.get("Code facturation")).upper() == code.upper():
            return ligne
    return None


def _libelle(code: str, ecoles: Sequence[Mapping[str, Any]]) -> str:
    ligne = _ecole_ligne(code, ecoles)
    return (_texte(ligne.get("École")) if ligne else "") or code


def _destinataires(code: str, ecoles: Sequence[Mapping[str, Any]]) -> tuple[list[str], str]:
    """(adresses, raison du blocage) ; la raison est vide quand au moins une adresse est valable et
    qu'aucun morceau n'est refusé."""
    ligne = _ecole_ligne(code, ecoles)
    if ligne is None:
        return [], f"école {code} absente de l'onglet « Écoles » : aucune adresse de contact"
    valables, refusees = adresses(ligne.get("Email contact"))
    if refusees:
        return [], (f"« Email contact » de {code} illisible ({', '.join(refusees)}) : corrigez l'onglet « Écoles » ; "
                    "aucune adresse n'est devinée")
    if not valables:
        return [], f"« Email contact » de {code} vide dans l'onglet « Écoles » : renseignez-le, aucune adresse n'est inventée"
    return valables, ""


def _lire(profil: "Profil") -> tuple[master.Master, dict[str, registre.LigneRegistre]]:
    """MASTER et registre indexé par N°.

    Raises:
        ValueError, OSError, master.MasterVerrouille: MASTER illisible ; registre.RegistreInvalide :
            registre illisible (on ne saurait pas quelles factures sont déjà envoyées).
    """
    lu = master.lire_master(profil.master)
    return lu, {registre.cle_numero(l.n_facture): l for l in registre.lire_registre(lu)}


def _regles(lu: master.Master):
    from facturation.regles import regles_par_ecole

    try:
        return regles_par_ecole(lu.regles_facturation), ""
    except ValueError as exc:
        return None, f"onglet « Règles_facturation » illisible : {fichiers.masquer_secrets(str(exc))}"


def _deja_envoyee(ligne: registre.LigneRegistre | None) -> bool:
    return ligne is not None and (
        ligne.date_envoi is not None or ligne.date_paiement is not None
        or ligne.statut_saisi in (registre.ENVOYEE, registre.PAYEE, registre.ABANDONNEE)
    )


def _pieces_emises(profil: "Profil") -> list[journal.PieceEmission]:
    return [p for p in journal.pieces_emission(profil) if p.statut == journal.EMISE]


# ──────────────────────────────────────────────────────────────────────
# Brouillons de facture (F-32)
# ──────────────────────────────────────────────────────────────────────


def brouillons_factures(profil: "Profil", mois: str) -> list[BrouillonMail]:
    """Un brouillon par facture émise du mois, pas encore notée envoyée au registre, trié par école et N°.

    Raises:
        ValueError (dont `registre.RegistreInvalide`), OSError, master.MasterVerrouille : MASTER ou
            registre illisible, mois invalide ; rien n'est préparé.
    """
    from facturation import emission, facture

    chemins.mois_valide(mois)
    lu, au_registre = _lire(profil)
    regles, raison_regles = _regles(lu)
    pieces = sorted((p for p in _pieces_emises(profil) if p.mois == mois),
                    key=lambda p: (p.identifiant.split("-")[0], registre.cle_numero(p.n_facture)))
    resultat: list[BrouillonMail] = []
    for piece in pieces:
        if _deja_envoyee(au_registre.get(registre.cle_numero(piece.n_facture))):
            continue
        ecole = piece.identifiant.split("-")[0].upper()
        try:
            b = emission._brouillon_de_la_piece(piece)
        except ValueError as exc:
            resultat.append(BrouillonMail(
                type=FACTURE, n_facture=piece.n_facture, ecole=ecole, ecole_label=_libelle(ecole, lu.ecoles),
                statut=BLOQUE, destinataires=(), objet="", corps="", pieces_jointes=(), canal="", pieces_demandees="",
                montant=None, echeance=None, periode=emission._libelle_mois(mois),
                raison=f"pièce d'émission illisible : {fichiers.masquer_secrets(str(exc))}"))
            continue
        ecole = b.ecole
        regle = emission._regle_du_brouillon(b, regles) if regles is not None else None
        canal = regle.canal if regle else ""
        echeance = facture.echeance_de_la_spec(b.spec(piece.n_facture))
        periode = emission._libelle_mois(mois)
        variables = {"numero": piece.n_facture, "ecole": b.ecole_label or ecole, "mois": periode,
                     "montant": euros(b.total_ht), "echeance": _jj(echeance)}
        avertissements: list[str] = []
        raisons: list[str] = []
        if raison_regles:
            raisons.append(raison_regles + " : canal d'envoi inconnu")
        elif regle is None:
            avertissements.append(f"aucune ligne de « Règles_facturation » pour {ecole} : canal d'envoi inconnu, "
                                  "mail par défaut")
        elif not _texte(canal):
            avertissements.append(f"« Canal d'envoi » de {ecole} vide dans « Règles_facturation » : mail par défaut")
        _, etat, message, pdf = emission._etat_d_une_piece(profil, piece, b, (), lu)
        if etat == emission.INCOHERENTE or pdf is None:
            raisons.append(f"PDF à vérifier : {message}")
        par_mail = canal_est_mail(canal)
        destinataires: list[str] = []
        if par_mail and not raisons:
            destinataires, raison = _destinataires(ecole, lu.ecoles)
            if raison:
                raisons.append(raison)
        if raisons:
            statut, raison = BLOQUE, " ; ".join(raisons)
        elif not par_mail:
            statut, raison = PAS_DE_MAIL, f"pas de mail : déposer sur {_texte(canal)}"
        else:
            statut, raison = PRET, ""
        resultat.append(BrouillonMail(
            type=FACTURE, n_facture=piece.n_facture, ecole=ecole, ecole_label=b.ecole_label or ecole, statut=statut,
            destinataires=tuple(destinataires) if statut == PRET else (),
            objet=remplir(gabarit(profil, "objet_facture"), variables),
            corps=remplir(gabarit(profil, "corps_facture"), variables),
            pieces_jointes=(str(pdf),) if pdf is not None else (), canal=_texte(canal),
            pieces_demandees=_texte(regle.pieces_jointes) if regle else "", montant=b.total_ht, echeance=echeance,
            periode=periode, raison=raison, avertissements=tuple(avertissements),
        ))
    return resultat


# ──────────────────────────────────────────────────────────────────────
# Relances de paiement (F-66)
# ──────────────────────────────────────────────────────────────────────


def _pdf_emis(profil: "Profil", pieces: Mapping[str, journal.PieceEmission], n_facture: str) -> Path | None:
    piece = pieces.get(registre.cle_numero(n_facture))
    if piece is None:
        return None
    relatif = (piece.final or {}).get("pdf")
    chemin = profil.dossier_entite / str(relatif) if relatif else None
    return chemin if chemin is not None and chemin.is_file() else None


def relances(profil: "Profil", *, aujourd_hui: date) -> list[BrouillonMail]:
    """Une relance par facture envoyée, non payée, non abandonnée, échue depuis au moins 30 jours
    (niveau 1) ou 45 jours (niveau 2) au jour donné ; triées par retard décroissant, puis par N°.

    Raises:
        ValueError (dont `registre.RegistreInvalide`), OSError, master.MasterVerrouille : MASTER ou
            registre illisible ; rien n'est préparé.
    """
    lu, au_registre = _lire(profil)
    regles, _ = _regles(lu)
    try:
        pieces = {registre.cle_numero(p.n_facture): p for p in _pieces_emises(profil)}
    except (ValueError, OSError):
        pieces = {}
    resultat: list[BrouillonMail] = []
    for ligne in au_registre.values():
        if (ligne.statut_saisi in (registre.ABANDONNEE, registre.EN_EMISSION, registre.PAYEE)
                or ligne.date_paiement is not None or ligne.date_envoi is None or ligne.echeance is None):
            continue
        retard = (aujourd_hui - ligne.echeance).days
        niveau = niveau_relance(retard)
        if niveau is None:
            continue
        ecole = ligne.ecole.upper()
        label = _libelle(ecole, lu.ecoles)
        variables = {"numero": ligne.n_facture, "ecole": label, "mois": ligne.periode or "—",
                     "montant": euros(ligne.total_ht), "echeance": _jj(ligne.echeance), "niveau": niveau,
                     "jours_retard": retard}
        destinataires, raison = _destinataires(ecole, lu.ecoles)
        avertissements: list[str] = []
        if ligne.total_ht is None:
            avertissements.append("Total HT absent du registre : montant à compléter dans le texte avant envoi")
        pdf = _pdf_emis(profil, pieces, ligne.n_facture)
        if pdf is None:
            avertissements.append("PDF émis non retrouvé : joignez-le à la main si besoin")
        canal = ""
        if regles is not None:
            de_l_ecole = [r for r in regles.values() if r.ecole == ecole]
            canal = de_l_ecole[0].canal if len(de_l_ecole) == 1 else ""
        resultat.append(BrouillonMail(
            type=RELANCE, n_facture=ligne.n_facture, ecole=ecole, ecole_label=label,
            statut=BLOQUE if raison else PRET, destinataires=tuple(destinataires),
            objet=remplir(gabarit(profil, "objet_relance", niveau), variables),
            corps=remplir(gabarit(profil, "corps_relance", niveau), variables),
            pieces_jointes=(str(pdf),) if pdf is not None else (), canal=_texte(canal), pieces_demandees="",
            montant=ligne.total_ht, echeance=ligne.echeance, periode=ligne.periode, raison=raison, niveau=niveau,
            jours_retard=retard, avertissements=tuple(avertissements),
        ))
    return sorted(resultat, key=lambda r: (-(r.jours_retard or 0), registre.cle_numero(r.n_facture)))


# ──────────────────────────────────────────────────────────────────────
# Sorties
# ──────────────────────────────────────────────────────────────────────


def code_de_sortie(brouillons: Sequence[BrouillonMail]) -> int:
    """3 si un brouillon est bloqué (Adrian doit compléter le MASTER ou vérifier un PDF), 0 sinon."""
    return 3 if any(b.statut == BLOQUE for b in brouillons) else 0


def champs_json(brouillons: Sequence[BrouillonMail], *, vue: str, mois: str, aujourd_hui: date,
                fichier: Path) -> dict[str, Any]:
    """Champs propres à `brouillons --json` (après l'enveloppe de `sorties_json.document`)."""
    return {
        "vue": vue, "mois": mois, "aujourd_hui": aujourd_hui, "envoye": False, "message": MESSAGE_RIEN_ENVOYE,
        "fichier": fichier,
        "brouillons": [{
            "type": b.type, "n_facture": b.n_facture, "ecole": b.ecole, "ecole_label": b.ecole_label,
            "statut": b.statut, "raison": b.raison, "destinataires": list(b.destinataires), "objet": b.objet,
            "corps": b.corps, "pieces_jointes": list(b.pieces_jointes), "canal": b.canal,
            "pieces_demandees": b.pieces_demandees, "montant": b.montant, "echeance": b.echeance,
            "periode": b.periode, "niveau": b.niveau, "jours_retard": b.jours_retard,
            "avertissements": list(b.avertissements),
        } for b in brouillons],
    }


def chemin_fichier(profil: "Profil", mois: str, vue: str) -> Path:
    return chemins.dossier_mois(profil, mois) / (NOM_FICHIER_RELANCES if vue == "relances" else NOM_FICHIER_FACTURES)


def ecrire_fichier(chemin: Path, document: Mapping[str, Any]) -> None:
    """Écrit le document JSON (celui de `--json`) de façon atomique, sous `_sorties/<mois>/`."""
    import json

    fichiers.ecrire_texte_atomique(chemin, json.dumps(document, ensure_ascii=False, indent=2) + "\n")


_ETIQUETTES_STATUT = {PRET: "PRÊT", BLOQUE: "BLOQUÉ", PAS_DE_MAIL: "PAS DE MAIL"}


def texte(brouillons: Sequence[BrouillonMail], *, vue: str, fichier: Path) -> list[str]:
    """Affichage lisible des brouillons (sortie texte de la commande)."""
    titre = ("RELANCES DE PAIEMENT (30 jours et plus après l'échéance)" if vue == "relances"
             else "BROUILLONS DE MAIL — factures émises pas encore envoyées")
    lignes = [f"{titre} : {len(brouillons)}", ""]
    if not brouillons:
        lignes += ["Aucune relance à préparer." if vue == "relances" else
                   "Aucune facture émise à envoyer pour ce mois (ou toutes sont notées envoyées au registre).", ""]
    for b in brouillons:
        entete = f"{b.n_facture} — {b.ecole_label} ({b.ecole}) — {_ETIQUETTES_STATUT[b.statut]}"
        if b.niveau is not None:
            entete += f" — relance niveau {b.niveau}, {b.jours_retard} jours après l'échéance"
        lignes.append(entete)
        if b.raison:
            lignes.append(f"  {'Raison' if b.statut == BLOQUE else 'Consigne'} : {b.raison}")
        lignes.append(f"  À              : {', '.join(b.destinataires) or '—'}")
        lignes.append(f"  Objet          : {b.objet or '—'}")
        lignes.append(f"  Pièce jointe   : {', '.join(b.pieces_jointes) or '—'}")
        if b.pieces_demandees:
            lignes.append(f"  Demandées      : {b.pieces_demandees}")
        lignes.append(f"  Montant        : {euros(b.montant)} ; échéance {_jj(b.echeance)}")
        for avertissement in b.avertissements:
            lignes.append(f"  [ATTENTION] {avertissement}")
        if b.corps:
            lignes.append("  Corps :")
            lignes += [f"    | {l}" if l else "    |" for l in b.corps.splitlines()]
        lignes.append("")
    lignes += [f"Fichier : {fichier}", MESSAGE_RIEN_ENVOYE]
    return lignes
