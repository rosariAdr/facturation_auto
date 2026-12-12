"""validation.py — Validation des brouillons de facture (F-17, PROC00 étape 4 ; contrats des vagues 3 à 5, § 8.2).

Une validation porte sur une empreinte, jamais sur un nom (§ 1.3) : ce qui sera écrit est exactement
ce qui a été relu. `valider` fait tout sous le verrou d'entité (`master.verrou_ecriture`) :

1. il relit `preparation.json` : la validation porte sur le brouillon courant ;
2. il refuse (`ValidationRefusee`) un brouillon absent, bloqué (le message liste les blocages), en
   émission ou émis ; pour `oui`, une empreinte absente ou qui n'est pas un préfixe d'au moins
   8 caractères de l'empreinte courante (« l'aperçu validé n'est pas celui-ci : relisez-le »), ou
   des créneaux à classer dans la période sans `accepter_a_classer` (Q-D1) ; pour `corriger`, un
   commentaire vide ;
3. il ne reprend jamais le statut de `preparation.json` (T-VAL-07) : il recalcule le brouillon à
   partir des entrées (MASTER, agenda, décisions), refuse s'il est bloqué, et compare l'empreinte
   recalculée à celle du fichier ;
4. il ajoute l'événement `validation` au journal du mois. Aucun numéro n'est attribué, rien n'est
   écrit dans le MASTER. Si l'empreinte change ensuite, la validation est périmée : le brouillon
   passe « à revalider » (`journal.etat_validation`).

Lectures retenues (validées par Adrian le 28/11/2026) :
- le refus d'un brouillon bloqué, en émission ou émis vaut pour toute décision (le premier point
  des refus du § 8.2 ne porte pas « pour oui ») ;
- `valider` reçoit en plus `contenu_ics` (argument nommé, facultatif) : la commande interactive lit
  l'agenda une seule fois pour toutes ses validations ; sans lui, l'agenda est téléchargé ; agenda
  injoignable : la validation est refusée, puisqu'elle ne peut pas recalculer le brouillon ;
- `Validation.horodatage` est l'instant `maintenant` reçu (noté au journal sous `valide_le`) ;
  `Validation.empreinte` est l'empreinte complète du brouillon, même quand la saisie n'en donne que
  le préfixe ; une saisie se compare sans tenir compte de la casse ni des espaces autour ;
- une empreinte saisie avec `non` ou `corriger` est contrôlée comme pour `oui` : le mode interactif
  passe toujours celle de l'aperçu affiché ;
- `a_classer_acceptes` compte les créneaux à classer dont la date tombe dans la période du
  brouillon, acceptés par un `oui` ; il vaut 0 pour `non` et `corriger` ;
- `Reste.a_classer` est le nombre de créneaux à classer de la préparation du mois ; sans
  préparation, tout est vide.
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING, Any
from zoneinfo import ZoneInfo

from facturation import agenda, chemins, fichiers, journal, master
from facturation import pcf_format as fmt
from facturation import preparation as prp

if TYPE_CHECKING:
    from facturation.config import Profil

DECISIONS = ("oui", "non", "corriger")
LONGUEUR_MIN_EMPREINTE = 8

# Erreurs du recalcul du brouillon (lecture du MASTER, de l'agenda, des décisions, des pièces).
_ECHECS_DU_RECALCUL = (agenda.AgendaIndisponible, ValueError, OSError, master.MasterInvalide, master.MasterVerrouille)


class ValidationRefusee(ValueError):
    """La validation n'est pas enregistrée : le message dit pourquoi et quoi faire."""


@dataclass(frozen=True)
class Validation:
    """Une validation enregistrée au journal du mois."""

    mois: str
    identifiant: str
    empreinte: str
    decision: str
    commentaire: str
    horodatage: datetime
    poste: str
    a_classer_acceptes: int


@dataclass(frozen=True)
class Reste:
    """Ce qui reste à traiter dans le mois, par état de validation."""

    a_valider: tuple[str, ...]
    a_revalider: tuple[str, ...]
    a_corriger: tuple[str, ...]
    bloquees: tuple[str, ...]
    refusees: tuple[str, ...]
    a_classer: int

    @property
    def en_attente(self) -> int:
        """Factures qui attendent une action d'Adrian : à valider, à revalider, à corriger et
        bloquées (Q-H1) ; les refusées n'en font pas partie."""
        return len(self.a_valider) + len(self.a_revalider) + len(self.a_corriger) + len(self.bloquees)


# ──────────────────────────────────────────────────────────────────────
# Outils
# ──────────────────────────────────────────────────────────────────────


def _decision(decision: Any) -> str:
    texte = unicodedata.normalize("NFC", str(decision)).strip().casefold() if isinstance(decision, str) else None
    if texte not in DECISIONS:
        raise ValueError(f"Décision « {decision} » inconnue : attendu {', '.join(DECISIONS)}.")
    return texte


def _libelle_mois(mois: str) -> str:
    debut, _ = chemins.mois_valide(mois)
    return f"{chemins.NOMS_MOIS[debut.month - 1]} {debut.year}"


def _brouillon_du_fichier(profil: "Profil", mois: str, identifiant: str) -> prp.Brouillon:
    """Le brouillon courant, relu dans `preparation.json`."""
    try:
        preparation = prp.lire_preparation(profil, mois)
    except prp.PreparationIllisible as exc:
        raise ValidationRefusee(str(exc)) from exc
    if preparation is None:
        raise ValidationRefusee(
            f"Aucune préparation pour {_libelle_mois(mois)} : lancez `facturation preparer --mois {mois}`, relisez "
            f"l'aperçu, puis validez ; {identifiant} n'est pas validée."
        )
    for brouillon in preparation.brouillons:
        if brouillon.identifiant == identifiant:
            return brouillon
    connus = ", ".join(b.identifiant for b in preparation.brouillons) or "aucun"
    raise ValidationRefusee(
        f"Brouillon {identifiant} absent de la préparation de {_libelle_mois(mois)} (brouillons : {connus}) : rien "
        "n'est enregistré."
    )


def _refuser_si_engage(profil: "Profil", mois: str, identifiant: str) -> None:
    """Refus d'un brouillon dont la pièce d'émission existe (hors abandon) : il est en émission ou émis."""
    for piece in journal.pieces_emission(profil):
        if piece.mois != mois or piece.identifiant != identifiant or piece.statut == journal.ABANDONNEE:
            continue
        if piece.statut == journal.EMISE:
            raise ValidationRefusee(
                f"{identifiant} est déjà émise sous le n° {piece.n_facture} : une facture émise ne se valide plus "
                "(elle se corrige par un avoir) ; rien n'est enregistré."
            )
        raise ValidationRefusee(
            f"{identifiant} est en émission sous le n° {piece.n_facture} : terminez l'émission (`facturation emettre`) "
            f"ou abandonnez-la (`facturation emettre --abandonner {piece.n_facture}`) ; rien n'est enregistré."
        )


def _refuser_si_bloque(brouillon: prp.Brouillon, origine: str) -> None:
    if brouillon.blocages:
        detail = " ; ".join(brouillon.blocages)
        raise ValidationRefusee(
            f"{brouillon.identifiant} est bloquée ({origine}) : {detail}. Levez les blocages, relancez "
            "`facturation preparer`, puis validez ; rien n'est enregistré."
        )


def _verifier_empreinte(saisie: str | None, brouillon: prp.Brouillon) -> None:
    texte = (saisie or "").strip().lower()
    if not texte:
        raise ValidationRefusee(
            f"« oui » demande l'empreinte de l'aperçu relu de {brouillon.identifiant} (au moins "
            f"{LONGUEUR_MIN_EMPREINTE} caractères, ligne « Empreinte » de l'aperçu) : --empreinte XXXXXXXX ; rien "
            "n'est enregistré."
        )
    if len(texte) < LONGUEUR_MIN_EMPREINTE:
        raise ValidationRefusee(
            f"Empreinte « {texte} » trop courte : donnez au moins ses {LONGUEUR_MIN_EMPREINTE} premiers caractères "
            "(ligne « Empreinte » de l'aperçu) ; rien n'est enregistré."
        )
    if not brouillon.empreinte.lower().startswith(texte):
        raise ValidationRefusee(
            f"L'aperçu validé n'est pas celui-ci : l'empreinte « {texte} » n'est pas celle de {brouillon.identifiant} "
            f"(« {brouillon.empreinte[:LONGUEUR_MIN_EMPREINTE]}… »). Relisez-le (`facturation apercu --mois "
            f"{brouillon.mois} --facture {brouillon.identifiant}`), puis validez avec son empreinte ; rien n'est "
            "enregistré."
        )


def _recalculer(profil: "Profil", mois: str, identifiant: str, *, contenu_ics: bytes | None,
                maintenant: datetime) -> tuple[prp.Brouillon | None, prp.Preparation]:
    """Brouillon recalculé à partir des entrées (MASTER, agenda, décisions), sans rien écrire."""
    try:
        entrees = prp.charger_entrees(profil, mois, contenu_ics=contenu_ics)
        recalculee = prp.preparer(entite=profil.entite, mois=mois, entrees=entrees, prefixe=profil.prefixe_facture,
                                  maintenant=maintenant, date_emission=prp.date_emission_du_mois(profil, mois))
    except _ECHECS_DU_RECALCUL as exc:
        message = fichiers.masquer_secrets(str(exc)) or type(exc).__name__
        raise ValidationRefusee(
            f"La validation recalcule {identifiant} à partir du MASTER, de l'agenda et des décisions, et ce recalcul "
            f"est impossible : {message}. Relancez quand la cause est levée ; rien n'est enregistré."
        ) from exc
    return next((b for b in recalculee.brouillons if b.identifiant == identifiant), None), recalculee


def _nombre_acceptes(valeur: Any) -> int:
    """`a_classer_acceptes` relu du journal : un nombre, ou une liste de créneaux (son nombre)."""
    if isinstance(valeur, bool) or valeur is None:
        return 0
    if isinstance(valeur, int):
        return valeur
    if isinstance(valeur, (list, tuple)):
        return len(valeur)
    return 0


def _horodatage(evenement: dict) -> datetime:
    for cle in ("valide_le", "horodatage"):
        texte = evenement.get(cle)
        if texte:
            try:
                return datetime.fromisoformat(str(texte))
            except ValueError:
                continue
    return datetime.min


# ──────────────────────────────────────────────────────────────────────
# API publique
# ──────────────────────────────────────────────────────────────────────


def valider(profil: "Profil", mois: str, identifiant: str, *, decision: str, empreinte_saisie: str | None = None,
            commentaire: str = "", accepter_a_classer: bool = False, maintenant: datetime | None = None,
            contenu_ics: bytes | None = None) -> Validation:
    """Enregistre la décision d'Adrian sur un brouillon (oui, non ou corriger).

    Args:
        decision: `oui` (valider), `non` (refuser) ou `corriger` (demander une correction).
        empreinte_saisie: pour `oui`, l'empreinte de l'aperçu relu (au moins ses 8 premiers caractères).
        commentaire: obligatoire pour `corriger`.
        accepter_a_classer: pour `oui`, accepte de laisser hors facture les créneaux encore à classer
            dans la période (Q-D1).
        maintenant: l'instant de la validation (avec fuseau) ; None pour maintenant.
        contenu_ics: contenu de l'agenda déjà lu ; None pour le télécharger.

    Returns:
        La validation enregistrée.

    Raises:
        ValueError: décision inconnue (le message la cite), mois invalide.
        ValidationRefusee: brouillon absent, bloqué, en émission ou émis ; empreinte absente, trop
            courte ou fausse ; créneaux à classer non acceptés ; commentaire vide pour `corriger` ;
            préparation d'une autre entité ; brouillon recalculé bloqué ou différent ; recalcul
            impossible. Rien n'est enregistré.
        master.MasterVerrouille: verrou d'un autre poste (le message le nomme) ; rien n'est enregistré.
    """
    decision = _decision(decision)
    chemins.mois_valide(mois)
    commentaire = (commentaire or "").strip()
    if decision == "corriger" and not commentaire:
        raise ValidationRefusee(
            f"« corriger » demande un commentaire qui dit quoi corriger sur {identifiant} (--commentaire « … ») ; "
            "rien n'est enregistré."
        )
    chemins.refuser_racine_dans_un_depot(profil.racine)
    fmt.set_data_root(profil.racine)
    if maintenant is None:
        maintenant = datetime.now(ZoneInfo(profil.fuseau))
    poste = master.poste_courant()
    with master.verrou_ecriture(profil.master, poste=poste):
        brouillon = _brouillon_du_fichier(profil, mois, identifiant)
        _refuser_si_engage(profil, mois, identifiant)
        _refuser_si_bloque(brouillon, "preparation.json")
        # Une empreinte donnée (mode interactif : celle de l'aperçu affiché) vaut pour toute décision :
        # « non » ou « corriger » ne s'enregistrent pas sur un aperçu qu'Adrian n'a jamais vu (T-VAL-06).
        if decision == "oui" or empreinte_saisie is not None:
            _verifier_empreinte(empreinte_saisie, brouillon)
        recalcule, recalculee = _recalculer(profil, mois, identifiant, contenu_ics=contenu_ics, maintenant=maintenant)
        if recalcule is None:
            raise ValidationRefusee(
                f"{identifiant} n'existe plus d'après le MASTER, l'agenda et les décisions du mois : relancez "
                f"`facturation preparer --mois {mois}`, puis relisez l'aperçu ; rien n'est enregistré."
            )
        _refuser_si_bloque(recalcule, "recalculée à partir du MASTER, de l'agenda et des décisions")
        if recalcule.empreinte != brouillon.empreinte:
            raise ValidationRefusee(
                f"{identifiant} a changé depuis la préparation (MASTER, agenda ou décisions) : preparation.json n'est "
                f"plus à jour. Relancez `facturation preparer --mois {mois}`, relisez le nouvel aperçu, puis validez ; "
                "rien n'est enregistré."
            )
        du, au = brouillon.periode
        creneaux = sum(1 for a in recalculee.a_classer if du <= a.seance.date <= au)
        acceptes = 0
        if decision == "oui" and creneaux:
            if not accepter_a_classer:
                raise ValidationRefusee(
                    f"{creneaux} créneau(x) à classer dans la période de {identifiant} : classez-les "
                    f"(`facturation classer --mois {mois}`) puis relancez la préparation, ou validez avec "
                    "--accepter-a-classer pour les laisser hors facture ; rien n'est enregistré."
                )
            acceptes = creneaux
        journal.ajouter_evenement(
            chemins.journal_mois(profil, mois), "validation", poste=poste, entite=profil.entite,
            mois=mois, identifiant=identifiant, empreinte=brouillon.empreinte, decision=decision,
            commentaire=commentaire, a_classer_acceptes=acceptes, valide_le=maintenant,
        )
    return Validation(mois=mois, identifiant=identifiant, empreinte=brouillon.empreinte, decision=decision,
                      commentaire=commentaire, horodatage=maintenant, poste=poste, a_classer_acceptes=acceptes)


def validations(profil: "Profil", mois: str) -> dict[str, Validation]:
    """Dernière validation de chaque brouillon du mois, lue au journal du mois (périmée ou non)."""
    evenements = journal.lire_evenements(chemins.journal_mois(profil, mois), types=["validation"])
    return {
        identifiant: Validation(
            mois=str(evenement.get("mois") or mois), identifiant=identifiant, empreinte=str(evenement.get("empreinte")),
            decision=str(evenement.get("decision")), commentaire=str(evenement.get("commentaire") or ""),
            horodatage=_horodatage(evenement), poste=str(evenement.get("poste") or ""),
            a_classer_acceptes=_nombre_acceptes(evenement.get("a_classer_acceptes")),
        )
        for identifiant, evenement in journal.dernieres_validations(evenements).items()
    }


def reste_a_valider(profil: "Profil", mois: str) -> Reste:
    """Factures du mois par état de validation, d'après la préparation, le journal et les pièces."""
    preparation = prp.lire_preparation(profil, mois)
    if preparation is None:
        return Reste(a_valider=(), a_revalider=(), a_corriger=(), bloquees=(), refusees=(), a_classer=0)
    etats = prp.etats_de_validation(profil, preparation)

    def dans(etat: str) -> tuple[str, ...]:
        return tuple(b.identifiant for b in preparation.brouillons if etats.get(b.identifiant) == etat)

    return Reste(
        a_valider=dans(journal.A_VALIDER), a_revalider=dans(journal.A_REVALIDER), a_corriger=dans(journal.A_CORRIGER),
        bloquees=dans(journal.BLOQUEE), refusees=dans(journal.REFUSEE), a_classer=len(preparation.a_classer),
    )
