"""decisions.py — Décisions ponctuelles d'Adrian sur un mois préparé, et règles gardées (F-16a, F-16b).

Une décision est un événement `decision` du journal du mois (`_sorties/<AAAA-MM>/journal.jsonl`,
schéma figé par `facturation.journal`). Elle vaut pour ce mois seulement ; la règle gardée, qui
vaut pour les mois suivants, s'écrit dans l'onglet `Correspondances` (F-16b, ADR028).

Natures (`NATURES`) et cible :
- `classer` : une séance (`cle_seance`) reconnue pour ce mois ; `valeurs` porte `ecole`, `module`,
  `promotion`, `cle_tarif`, `mode_heures` et `valeur`, en texte (`valeur` vide en mode agenda) ;
- `exclure` : une séance retirée de la préparation, ni facturée ni à classer ; `valeurs["raison"]` ;
- `inclure` : une séance « même jour sans heure » réintégrée (cible `cle_seance`), ou le blocage
  « période déjà facturée hors outil » levé (cible : identifiant de brouillon) ;
- `bon_commande` : la référence du bon de commande d'un brouillon, `valeurs["bon_commande"]` ;
- `annuler` : une décision précédente annulée (cible : son `id`).

Lecture (F-16a) : `decisions_actives(profil, mois)`.

Provenance (F-61) : une décision venue d'un fichier de décisions (`facturation decisions appliquer`)
porte aussi `source`, `confiance`, `modele` et `ligne` (`Decision.provenance`), écrits au journal
comme champs facultatifs (`journal.FACULTATIFS`) ; ils ne changent ni l'id ni l'effet de la décision.

Écriture (F-16b, contrats des vagues 3 à 5, § 1.4, 1.5 et 5) :
- `nouvelle_decision(...)` construit une décision ; son id vaut les 12 premiers caractères du
  sha256 de son contenu (nature, cible, valeurs, mois, horodatage, poste) ;
- `enregistrer_decision(profil, decision, preparation=...)` la contrôle contre la préparation
  courante, puis ajoute l'événement `decision` au journal du mois, sous `master.verrou_ecriture`
  (aucune écriture dans le MASTER, donc ni refus d'un classeur ouvert ni sauvegarde) ;
- `garder_regle(profil, seance, ..., confirme=True)` ajoute la ligne de
  `classement.ligne_correspondance` en fin d'onglet `Correspondances`, sous `master.ecriture_master`
  (refus d'un MASTER ouvert, verrou, sauvegarde), puis l'événement `correspondance` au journal des
  écritures ; c'est la seule écriture de F-16b dans le MASTER. Elle rend la sauvegarde.

Lectures retenues (validées par Adrian le 28/11/2026) : une décision `annuler` n'est pas rendue parmi les
décisions actives (elle a produit son effet) ; une décision rendue deux fois sous le même `id`
compte une fois, avec son dernier contenu ; une nature inconnue est rendue telle quelle (la
préparation l'ignore) ; un événement d'une autre entité que le profil est refusé (`ValueError`,
§ 1.1) ; `Decision` porte aussi le `commentaire` de l'événement (champ facultatif, en dernier).

Lectures retenues pour l'écriture (F-16b, validées par Adrian le 28/11/2026) :
- la cible se contrôle selon la nature : une séance de la préparation (facturée, déjà facturée, à
  classer, hors lot, d'une période émise ou exclue) pour `classer` et `exclure` ; un identifiant de
  brouillon pour `bon_commande` ; l'un ou l'autre pour `inclure` ; l'id d'une décision active du
  mois pour `annuler` ; une décision d'un autre mois que la préparation est refusée ;
- une raison ou une référence faite d'espaces est vide ; une `valeur` de `classer` s'écrit comme un
  nombre (« 0,875 », « 7.5 »), sinon elle est refusée ;
- `classer` et `garder_regle` exigent une clé tarif qui désigne une ligne existante de `Tarifs`, au
  taux lisible, et de la même école que la décision ou la règle : jamais un taux ni une école
  saisis librement, jamais le taux d'une autre école ;
- un refus n'écrit rien ; tous les contrôles d'une décision ont lieu sous le verrou, avant
  l'écriture ; une préparation d'une autre entité que le profil est refusée (§ 1.1) ;
- `garder_regle` : sans confirmation, elle ne touche à rien (ni sauvegarde, ni verrou, ni journal) ;
  la ligne, la clé tarif et le doublon (Clé, Type de clé), casse et forme Unicode ignorées, sont
  contrôlés avant de prendre le verrou, puis le doublon l'est de nouveau sous le verrou ; la règle
  est refusée, sans rien écrire, si un enregistrement par openpyxl perdait quelque chose du MASTER
  (`master.fidelite_aller_retour` : « garder le contrôle de fidélité à l'écriture », § 15) ; « Gardée
  le » vaut la date du jour dans le fuseau du profil, écrite en date (format JJ/MM/AAAA) ; un onglet
  `Correspondances` absent est créé en dernier onglet ; l'événement `correspondance` porte la ligne
  écrite (`ligne`, colonne → valeur), son rang Excel (`rang`, champ en plus du schéma) et la
  sauvegarde, relative au dossier de l'entité.

Constats de revue de F-16b (validés par Adrian le 28/11/2026) : une décision sans effet, ou qui perdrait
une séance ou la facturerait deux fois, est refusée (`ValueError`, rien d'écrit) :
- `classer` vers une école dont la période du mois (lignes du lot, comme `preparer` ; le mois civil
  pour une école hors lot ou sans règle) ne contient pas la séance : le message cite la période et
  le mois où la classer ; `classer` d'une séance déjà facturée exactement (le message cite le N°),
  d'une séance exclue par une décision active (il cite son id), ou déjà classée par une décision
  active (la seconde est refusée : l'annulation de l'une ne réveille jamais l'autre) ;
- `inclure` sur une facture qui ne porte ni le blocage « période déjà facturée hors outil » ni
  l'avertissement « période peut-être déjà facturée » ; sur une séance qui n'est pas « même jour
  sans heure » (renvoi à `facturation classer` pour un créneau à classer, à `--annuler <id>` pour
  une séance exclue) ;
- une cible que le masquage du journal (§ 1.6) altérerait.
`garder_regle` : une clé qui commence par « = » s'écrit en texte, jamais en formule ; un caractère
de contrôle, ou un onglet « correspondances » d'une autre casse, est refusé ; un échec après le
remplacement du MASTER (relecture, journal) le remet comme avant, ou, si c'est impossible, lève
`RegleNonJournalisee`, qui dit que la règle est écrite sans être journalisée.
"""

from __future__ import annotations

import re
import unicodedata
import warnings
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any
from zoneinfo import ZoneInfo

from facturation import chemins, fichiers, journal, master

if TYPE_CHECKING:
    from facturation.agenda import Seance
    from facturation.config import Profil
    from facturation.preparation import Preparation

NATURES = ("classer", "exclure", "inclure", "bon_commande", "annuler")
CLASSER, EXCLURE, INCLURE, BON_COMMANDE, ANNULER = NATURES

ONGLET_CORRESPONDANCES = "Correspondances"
FORMAT_DATE_GARDEE = "DD/MM/YYYY"
# Valeur d'un mode d'heures écrite en texte dans une décision (le signe est lu pour être refusé
# avec le message de `classement.ligne_correspondance`, « nombre positif ou nul »).
_NOMBRE_RE = re.compile(r"-?[0-9]+(?:[.,][0-9]+)?")


class RegleNonJournalisee(RuntimeError):
    """Règle écrite dans `Correspondances`, sans événement au journal des écritures : l'étape
    d'après l'enregistrement a échoué et le MASTER n'a pas pu être remis comme avant."""


@dataclass(frozen=True)
class Decision:
    """Une décision du journal du mois.

    `cible` : une `cle_seance`, un identifiant de brouillon ou l'`id` d'une décision, selon la
    nature ; `valeurs` : les valeurs de la décision, en texte.
    """

    id: str
    nature: str
    cible: str
    valeurs: dict[str, str]
    mois: str
    horodatage: datetime
    poste: str
    commentaire: str = ""
    # Provenance d'une décision venue d'un fichier de décisions (F-61, `facturation.fichier_decisions`) ;
    # vide pour une décision saisie par Adrian et pour un journal écrit avant F-61.
    source: Any = None
    confiance: float | None = None
    modele: str = ""
    ligne: str = ""

    @property
    def provenance(self) -> dict[str, Any]:
        """Champs facultatifs de l'événement `decision` (`journal.FACULTATIFS`) : seulement ceux remplis."""
        champs = {"source": self.source, "confiance": self.confiance, "modele": self.modele, "ligne": self.ligne}
        return {cle: valeur for cle, valeur in champs.items() if valeur not in (None, "")}


def _texte(valeur) -> str:
    return "" if valeur is None else str(valeur)


def _decision(evenement: dict, chemin) -> Decision:
    """Une décision lue d'un événement ; `ValueError` qui nomme le journal si elle ne se lit pas."""
    try:
        horodatage = datetime.fromisoformat(str(evenement["horodatage"]))
    except (KeyError, ValueError) as exc:
        raise ValueError(
            f"Journal {chemin} : décision « {evenement.get('id')} » à l'horodatage illisible "
            f"({evenement.get('horodatage')!r})."
        ) from exc
    valeurs = evenement.get("valeurs") or {}
    if not isinstance(valeurs, dict):
        raise ValueError(f"Journal {chemin} : décision « {evenement.get('id')} » aux valeurs illisibles ({valeurs!r}).")
    return Decision(
        id=_texte(evenement.get("id")),
        nature=_texte(evenement.get("nature")),
        cible=_texte(evenement.get("cible")),
        valeurs={str(cle): _texte(valeur) for cle, valeur in valeurs.items()},
        mois=_texte(evenement.get("mois")),
        horodatage=horodatage,
        poste=_texte(evenement.get("poste")),
        commentaire=_texte(evenement.get("commentaire")),
        source=evenement.get("source"),
        confiance=_confiance(evenement.get("confiance")),
        modele=_texte(evenement.get("modele")),
        ligne=_texte(evenement.get("ligne")),
    )


def _confiance(valeur: Any) -> float | None:
    """Confiance relue du journal ; None si absente ou illisible (champ facultatif, jamais bloquant)."""
    if isinstance(valeur, bool) or not isinstance(valeur, (int, float)):
        return None
    return float(valeur)


def decisions_actives(profil: "Profil", mois: str) -> list[Decision]:
    """Décisions du journal du mois, dans l'ordre du journal, moins les décisions annulées.

    Seules comptent les décisions dont le champ `mois` est `mois`. Journal absent → [].

    Raises:
        ValueError: mois invalide ; événement d'une autre entité que le profil ; décision illisible.
        fichiers.FichierAbime: ligne illisible au milieu du journal.
    """
    chemin = chemins.journal_mois(profil, mois)
    actives: dict[str, Decision] = {}
    for evenement in journal.lire_evenements(chemin, types=["decision"]):
        entite = evenement.get("entite")
        if entite is not None and entite != profil.entite:
            raise ValueError(
                f"Journal {chemin} : décision de l'entité « {entite} », alors que le profil est celui de "
                f"« {profil.entite} ». Les entités ne se mélangent jamais (ADR001)."
            )
        if evenement.get("mois") != mois:
            continue
        decision = _decision(evenement, chemin)
        if decision.nature == ANNULER:
            actives.pop(decision.cible, None)
            continue
        actives.pop(decision.id, None)
        actives[decision.id] = decision
    return list(actives.values())


# ──────────────────────────────────────────────────────────────────────
# Écriture des décisions (F-16b)
# ──────────────────────────────────────────────────────────────────────


def nouvelle_decision(nature: str, cible: str, valeurs: Mapping[str, str], *, mois: str,
                      maintenant: datetime, poste: str) -> Decision:
    """Une décision prête à enregistrer ; rien n'est contrôlé ni écrit ici.

    Les valeurs sont copiées en dictionnaire de textes. L'id vaut les 12 premiers caractères
    hexadécimaux du sha256 du contenu (nature, cible, valeurs, mois, horodatage, poste) : les mêmes
    arguments donnent le même id, un autre contenu un autre id.
    """
    copie = {str(cle): _texte(valeur) for cle, valeur in valeurs.items()}
    contenu = {
        "nature": nature, "cible": cible, "valeurs": copie, "mois": mois,
        "horodatage": maintenant.isoformat(), "poste": poste,
    }
    return Decision(
        id=fichiers.empreinte(contenu)[:12],
        nature=nature,
        cible=cible,
        valeurs=copie,
        mois=mois,
        horodatage=maintenant,
        poste=poste,
    )


def _vide(valeur: Any) -> bool:
    return not _texte(valeur).strip()


def _dates_seances(preparation: "Preparation") -> dict[str, date]:
    """`cle_seance` → date, pour toutes les séances que montre la préparation."""
    dates = {ligne.cle_seance: ligne.date for b in preparation.brouillons for ligne in b.lignes}
    dates |= {d.cle_seance: d.date for d in preparation.deja_facturees}
    dates |= {e.cle_seance: e.seance.date for e in getattr(preparation, "exclues", ())}
    for groupe in (preparation.a_classer, preparation.hors_lot, preparation.non_facturees_periode_emise):
        dates |= {chemins.cle_seance(element.seance): element.seance.date for element in groupe}
    return dates


def cles_seances(preparation: "Preparation") -> set[str]:
    """`cle_seance` de toutes les séances que montre la préparation : facturées, déjà facturées,
    exclues, à classer, hors lot et d'une période émise (cibles possibles d'une décision)."""
    return set(_dates_seances(preparation))


def _absente(decision: Decision, sorte: str) -> ValueError:
    mois = decision.mois
    return ValueError(
        f"Décision « {decision.nature} » : « {decision.cible} » n'est pas {sorte} de la préparation de {mois} "
        f"(cible absente de la préparation courante). Relancez `facturation preparer --mois {mois}`, puis "
        "choisissez la cible dans son aperçu (numéros courts S… pour une séance, F… pour une facture)."
    )


def _valeur_nombre(texte: str, mode: str, cible: str) -> float | None:
    """La valeur d'un mode d'heures, écrite en texte dans la décision ; None si elle est vide."""
    texte = _texte(texte).strip()
    if not texte:
        return None
    if not _NOMBRE_RE.fullmatch(texte):
        raise ValueError(
            f"Décision « {CLASSER} » de la séance « {cible} » : valeur « {texte} » du mode d'heures "
            f"« {mode or 'agenda'} », qui n'est pas un nombre (ex. 0,875 ou 7,5)."
        )
    return float(texte.replace(",", "."))


def _seance_neutre(maintenant: datetime) -> "Seance":
    """Séance sans code ni intitulé particulier : `ligne_correspondance` n'y contrôle que les
    valeurs de la décision (mode, valeur, école, clé tarif), jamais la forme d'une règle."""
    from facturation.agenda import Seance

    return Seance(uid="decision-ponctuelle", date=maintenant.date(), debut=maintenant,
                  fin=maintenant + timedelta(hours=1), duree_h=1.0, intitule="décision ponctuelle",
                  description="")


def _controler_tarif(lu: master.Master, *, ecole: str, cle_tarif: str, quoi: str) -> None:
    """La clé tarif désigne une ligne existante de `Tarifs`, au taux lisible, de la même école.

    Raises:
        ValueError: clé mal formée ou introuvable, taux illisible, école inconnue, ou ligne de
            Tarifs d'une autre école ; le message nomme la clé et commence par `quoi`.
    """
    from facturation.heures import ligne_tarif, taux_horaire
    from facturation.sessions import code_ecole

    try:
        ligne = ligne_tarif(cle_tarif, lu.tarifs, ecoles=lu.ecoles)
        taux_horaire(cle_tarif, lu.tarifs, ecoles=lu.ecoles)
    except ValueError as exc:
        invalide = lu.suivi_invalide.get("Tarifs")
        raise ValueError(
            f"{quoi} : {exc}{f' ({invalide})' if invalide else ''} Choisissez une ligne existante de "
            "Tarifs : aucun taux n'est saisi librement."
        ) from exc
    try:
        code = code_ecole(ecole, lu.ecoles)
        code_tarif = code_ecole(ligne.get("École"), lu.ecoles)
    except ValueError as exc:
        raise ValueError(f"{quoi} : {exc}") from exc
    if not code or code != code_tarif:
        raise ValueError(
            f"{quoi} : école « {_texte(ecole).strip()} », alors que la clé tarif « {cle_tarif} » désigne une "
            f"ligne de Tarifs de l'école « {code_tarif or '(sans école)'} » : jamais le taux d'une autre école."
        )


def _periodes(lu: master.Master, code: str, annee: int, mois: int) -> list[tuple[date, date]] | None:
    """Périodes de l'école pour ce mois, comme les calcule `preparation.preparer` (lignes du lot ; le
    mois civil pour une école hors lot ou sans règle) ; None si elles ne se calculent pas."""
    from facturation.regles import RegleEcartee, ecoles_du_lot, periode_a_facturer, regles_par_ecole

    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RegleEcartee)   # déjà signalées par la préparation
            regles = regles_par_ecole(lu.regles_facturation)
        du_lot = [r for r in regles.values() if r.ecole == code and ecoles_du_lot([r])]
        if not du_lot:
            return [chemins.mois_valide(f"{annee}-{mois:02d}")]
        return [periode_a_facturer(r, annee, mois) for r in du_lot]
    except (ValueError, NotImplementedError):   # école non préparée : la préparation le dit déjà
        return None


def _controler_periode(lu: master.Master, decision: Decision, jour: date, quoi: str) -> None:
    """La période de l'école pour le mois de la décision contient la séance ; sinon, classée ici, la
    séance ne serait facturée nulle part (`preparer` l'écarte, et le journal de son mois l'ignore)."""
    from facturation.sessions import code_ecole

    code = code_ecole(decision.valeurs.get("ecole"), lu.ecoles)   # déjà contrôlée par `_controler_tarif`
    debut, _ = chemins.mois_valide(decision.mois)
    periodes = _periodes(lu, code, debut.year, debut.month)
    if periodes is None or any(du <= jour <= au for du, au in periodes):
        return
    rang = jour.year * 12 + jour.month - 1
    ou = next((f"{r // 12}-{r % 12 + 1:02d}" for r in range(rang - 1, rang + 2)
               if any(du <= jour <= au for du, au in _periodes(lu, code, r // 12, r % 12 + 1) or ())), None)
    suite = (f"classez-la dans la préparation de {ou} (`facturation preparer --mois {ou}`, puis "
             f"`facturation classer --mois {ou}`)" if ou else "classez-la dans le mois dont la période la contient")
    texte = " ; ".join(f"du {du:%d/%m/%Y} au {au:%d/%m/%Y}" for du, au in periodes)
    raise ValueError(
        f"{quoi} : séance du {jour:%d/%m/%Y}, hors de la période de l'école {code} pour {decision.mois} ({texte}) : "
        f"classée ici, elle ne serait facturée nulle part ; {suite}."
    )


def _controler_seance(decision: Decision, preparation: "Preparation", actives: list[Decision]) -> None:
    """`classer` ou `inclure` d'une séance : refus d'une décision sans effet, ou qui perdrait la séance
    ou la facturerait deux fois (ADR005)."""
    from facturation.preparation import EXACTE, MEME_JOUR

    cible, mois, nature = decision.cible, decision.mois, decision.nature
    quoi = f"Décision « {nature} » de la séance « {cible} »"
    for d in actives:
        if d.cible == cible and d.nature == EXCLURE:
            raise ValueError(
                f"{quoi} : séance exclue par la décision {d.id} ; annulez d'abord cette exclusion "
                f"(`facturation corriger --mois {mois} --annuler {d.id}`). Rien n'a été écrit."
            )
        if d.cible == cible and d.nature == CLASSER and nature == CLASSER:
            raise ValueError(
                f"{quoi} : séance déjà classée par la décision {d.id} (vers {d.valeurs.get('ecole', '?')}) ; "
                f"annulez-la d'abord (`facturation corriger --mois {mois} --annuler {d.id}`), puis classez de "
                "nouveau : deux décisions actives sur une séance ne se remplacent pas en silence. Rien n'a été écrit."
            )
    deja = next((d for d in preparation.deja_facturees if d.cle_seance == cible), None)
    exacte = f"séance déjà facturée exactement sur {deja.n_facture} (Sessions, mêmes heures)" if deja else ""
    if nature == CLASSER:
        if deja is not None and deja.certitude == EXACTE:
            raise ValueError(f"{quoi} : {exacte} ; la classer ailleurs la ferait facturer deux fois (ADR005). "
                             "Si la ligne de Sessions est fausse, corrigez-la dans le MASTER. Rien n'a été écrit.")
        return
    if deja is not None and deja.certitude == MEME_JOUR:
        return
    if deja is not None:
        raise ValueError(f"{quoi} : {exacte}, jamais réintégrée (ADR005). Rien n'a été écrit.")
    if cible in {chemins.cle_seance(a.seance) for a in preparation.a_classer}:
        raise ValueError(f"{quoi} : créneau à classer ; `inclure` ne réintègre qu'une séance « même jour sans "
                         f"heure ». Classez-le (`facturation classer --mois {mois}`). Rien n'a été écrit.")
    raise ValueError(f"{quoi} : ce n'est pas une séance « même jour sans heure » de Sessions, la décision serait "
                     "sans effet. Rien n'a été écrit.")


def _controler_classer(profil: "Profil", decision: Decision, jour: date) -> None:
    from facturation.classement import ligne_correspondance

    valeurs = decision.valeurs
    quoi = f"Décision « {CLASSER} » de la séance « {decision.cible} »"
    mode = _texte(valeurs.get("mode_heures")).strip()
    valeur = _valeur_nombre(valeurs.get("valeur", ""), mode, decision.cible)
    try:
        ligne_correspondance(
            _seance_neutre(decision.horodatage), ecole=_texte(valeurs.get("ecole")),
            module=_texte(valeurs.get("module")), promotion=_texte(valeurs.get("promotion")),
            cle_tarif=_texte(valeurs.get("cle_tarif")), mode_heures=mode, valeur=valeur, type_cle="exact",
            garde_le=decision.horodatage.date(),
        )
    except ValueError as exc:
        raise ValueError(f"{quoi} : {exc}") from exc
    lu = master.lire_master(profil.master)
    _controler_tarif(lu, ecole=_texte(valeurs.get("ecole")), cle_tarif=_texte(valeurs.get("cle_tarif")).strip(),
                     quoi=quoi)
    _controler_periode(lu, decision, jour, quoi)


def _controler(profil: "Profil", decision: Decision, preparation: "Preparation") -> None:
    """Contrôle la décision contre la préparation courante ; `ValueError` qui nomme la cause."""
    if preparation.entite != profil.entite:
        raise ValueError(
            f"Préparation de l'entité « {preparation.entite} », alors que le profil est celui de "
            f"« {profil.entite} » : les entités ne se mélangent jamais (ADR001)."
        )
    chemins.mois_valide(decision.mois)
    if decision.mois != preparation.mois:
        raise ValueError(
            f"Décision du mois {decision.mois}, alors que la préparation est celle de {preparation.mois} : "
            "une décision vaut pour le mois de sa préparation."
        )
    if decision.nature not in NATURES:
        raise ValueError(
            f"Nature de décision inconnue : « {decision.nature} » (attendu : {', '.join(NATURES)})."
        )
    masquee = fichiers.masquer_secrets(decision.cible)
    if masquee != decision.cible:
        raise ValueError(
            f"Décision « {decision.nature} » : la cible « {masquee} » contient une adresse, que le journal masque "
            "toujours (§ 1.6) : la décision ne désignerait plus rien. Pour cette séance, gardez une règle par code "
            "d'événement dans Correspondances, ou corrigez son UID dans l'agenda. Rien n'a été écrit."
        )
    dates = _dates_seances(preparation)
    brouillons = {b.identifiant: b for b in preparation.brouillons}
    if decision.nature in (CLASSER, EXCLURE) and decision.cible not in dates:
        raise _absente(decision, "une séance")
    if decision.nature == BON_COMMANDE and decision.cible not in brouillons:
        raise _absente(decision, "une facture")
    if decision.nature == INCLURE and decision.cible not in dates.keys() | brouillons.keys():
        raise _absente(decision, "une séance ni une facture")

    if decision.nature in (CLASSER, INCLURE) and decision.cible in dates:
        _controler_seance(decision, preparation, decisions_actives(profil, decision.mois))
    if decision.nature == CLASSER:
        _controler_classer(profil, decision, dates[decision.cible])
    elif decision.nature == INCLURE and decision.cible in brouillons:
        b = brouillons[decision.cible]
        if not any("déjà facturée hors outil" in texte for texte in (*b.blocages, *b.avertissements)):
            raise ValueError(
                f"Décision « {INCLURE} » de la facture « {decision.cible} » : elle ne porte ni le blocage « période "
                "déjà facturée hors outil » ni l'avertissement « période peut-être déjà facturée hors outil » ; "
                "`inclure` lèverait pour tout le mois la garde contre une facture faite hors de l'outil. Rien n'a été "
                "écrit."
            )
    elif decision.nature == EXCLURE and _vide(decision.valeurs.get("raison")):
        raise ValueError(
            f"Décision « {EXCLURE} » de la séance « {decision.cible} » : raison absente. Dites pourquoi la "
            "séance n'est pas facturée (--raison « … »)."
        )
    elif decision.nature == BON_COMMANDE and _vide(decision.valeurs.get("bon_commande")):
        raise ValueError(
            f"Décision « {BON_COMMANDE} » de la facture « {decision.cible} » : référence du bon de commande vide."
        )
    elif decision.nature == ANNULER:
        actives = {d.id for d in decisions_actives(profil, decision.mois)}
        if decision.cible not in actives:
            raise ValueError(
                f"Décision « {ANNULER} » : aucune décision active d'id « {decision.cible} » dans le journal de "
                f"{decision.mois} (id inconnu, ou décision déjà annulée)."
            )


def controler_decision(profil: "Profil", decision: Decision, *, preparation: "Preparation") -> None:
    """Les contrôles d'`enregistrer_decision`, sans verrou ni écriture : pour l'aperçu d'un fichier de
    décisions (F-61). `enregistrer_decision` les refait sous le verrou au moment d'écrire.

    Raises:
        ValueError: comme `enregistrer_decision`.
    """
    _controler(profil, decision, preparation)


def enregistrer_decision(profil: "Profil", decision: Decision, *, preparation: "Preparation") -> None:
    """Contrôle la décision, puis ajoute l'événement `decision` au journal du mois.

    Le tout se fait sous le verrou d'entité (`master.verrou_ecriture`) : aucune écriture dans le
    MASTER, donc un classeur ouvert dans Excel n'empêche pas d'enregistrer. Un refus n'écrit rien.

    Raises:
        ValueError: préparation d'une autre entité ou d'un autre mois ; nature inconnue ; cible
            absente de la préparation courante, d'une autre sorte que la nature, ou que le masquage
            du journal altérerait ; `classer` dont la clé tarif est introuvable (aucun taux n'est
            saisi librement), d'une autre école, dont le mode ou la valeur sont invalides, hors de
            la période de l'école, d'une séance déjà facturée exactement, exclue ou déjà classée
            par décision ; `inclure` sans effet ; `exclure` sans raison ; `annuler` d'un id
            inconnu ; `bon_commande` vide. Le message nomme la cause.
        master.MasterVerrouille: verrou d'entité tenu par un autre poste ou une autre instance.
    """
    chemins.refuser_racine_dans_un_depot(profil.racine)
    with master.verrou_ecriture(profil.master, poste=master.poste_courant()):
        _controler(profil, decision, preparation)
        journal.ajouter_evenement(
            chemins.journal_mois(profil, decision.mois), "decision", poste=decision.poste, entite=profil.entite,
            mois=decision.mois, id=decision.id, nature=decision.nature, cible=decision.cible,
            valeurs=dict(decision.valeurs), commentaire=decision.commentaire, **decision.provenance,
        )


# ──────────────────────────────────────────────────────────────────────
# Règles gardées (F-16b, ADR028)
# ──────────────────────────────────────────────────────────────────────


def forme_regle(valeur: Any) -> str:
    """Forme de comparaison d'une clé ou d'un type de clé : NFC, sans espaces autour, sans casse."""
    texte = unicodedata.normalize("NFC", _texte(valeur)).strip().casefold()
    return "préfixe" if texte == "prefixe" else texte   # même tolérance que `classement`


def _refuser_doublon(ligne: Mapping[str, Any], existantes: Iterable[tuple[Any, Any]]) -> None:
    """Refuse une règle dont le couple (Clé, Type de clé) existe déjà, casse ignorée."""
    from facturation.classement import COL_CLE, COL_TYPE

    cherche = (forme_regle(ligne[COL_CLE]), forme_regle(ligne[COL_TYPE]))
    for cle, type_cle in existantes:
        if (forme_regle(cle), forme_regle(type_cle)) == cherche:
            raise ValueError(
                f"Règle déjà présente dans Correspondances : clé « {_texte(cle).strip()} », type "
                f"« {_texte(type_cle).strip()} » (la règle « {ligne[COL_CLE]} » / « {ligne[COL_TYPE]} » ferait "
                "doublon). Corrigez la ligne existante dans le MASTER si elle ne convient plus ; rien n'a été écrit."
            )


def _feuille_correspondances(wb) -> Any:
    """L'onglet `Correspondances`, créé (en dernier, avec les en-têtes du schéma) s'il manque."""
    from facturation.classement import COLONNES_CORRESPONDANCES

    if ONGLET_CORRESPONDANCES in wb.sheetnames:
        return wb[ONGLET_CORRESPONDANCES]
    voisin = next((nom for nom in wb.sheetnames if nom.casefold() == ONGLET_CORRESPONDANCES.casefold()), None)
    if voisin is not None:   # openpyxl créerait « Correspondances1 », que l'outil ne lit pas
        raise ValueError(
            f"Onglet « {voisin} » : l'outil ne lit que « {ONGLET_CORRESPONDANCES} », casse comprise. Renommez-le "
            "dans le MASTER, puis relancez ; rien n'a été écrit."
        )
    ws = wb.create_sheet(ONGLET_CORRESPONDANCES)
    ws.append(list(COLONNES_CORRESPONDANCES))
    return ws


def _ecrire_ligne(ws, ligne: Mapping[str, Any], index: Mapping[str, int]) -> int:
    """Écrit la ligne sous la dernière ligne remplie, par nom de colonne ; rend son rang Excel.

    Une valeur qui commence par « = » s'écrit en texte : l'outil n'écrit jamais de formule (§ 1.4).
    """
    from facturation.classement import COL_GARDEE_LE

    rang = max(master.derniere_ligne_remplie(ws), 1) + 1
    for colonne, valeur in ligne.items():
        cellule = ws.cell(row=rang, column=index[colonne])
        cellule.value = valeur
        if cellule.data_type == "f":
            cellule.data_type = "s"
        if colonne == COL_GARDEE_LE:
            cellule.number_format = FORMAT_DATE_GARDEE
    return rang


def _relire(profil: "Profil", ligne: Mapping[str, Any], sauvegarde: Path) -> None:
    """Relit le MASTER enregistré : la règle doit s'y lire, avec sa clé tarif."""
    from facturation.classement import COL_CLE, COL_CLE_TARIF, COL_TYPE

    cherche = (forme_regle(ligne[COL_CLE]), forme_regle(ligne[COL_TYPE]), forme_regle(ligne[COL_CLE_TARIF]))
    relues = master.lire_master(profil.master).correspondances
    if not any((forme_regle(r.get(COL_CLE)), forme_regle(r.get(COL_TYPE)), forme_regle(r.get(COL_CLE_TARIF)))
               == cherche for r in relues):
        raise RuntimeError(
            f"Relecture du MASTER {profil.master.name} : la règle « {ligne[COL_CLE]} » ne s'y lit pas après "
            f"l'enregistrement. Le MASTER d'avant est intact dans {sauvegarde}."
        )


def _remettre_master(profil: "Profil", sauvegarde: Path, quoi: str, cause: BaseException) -> None:
    """Remet le MASTER d'avant l'écriture (sa sauvegarde) après un échec ; sinon `RegleNonJournalisee`."""
    try:
        fichiers._ecrire_octets_atomique(profil.master, sauvegarde.read_bytes())
    except OSError as exc:
        raise RegleNonJournalisee(
            f"{quoi} écrite dans Correspondances, mais l'étape suivante a échoué ({cause}) et le MASTER n'a pas pu "
            f"être remis comme avant ({exc}) : la règle s'applique, sans événement au journal des écritures. Le "
            f"MASTER d'avant est dans {sauvegarde}."
        ) from cause


def garder_regle(profil: "Profil", seance: "Seance", *, ecole: str, module: str, promotion: str, cle_tarif: str,
                 mode_heures: str = "agenda", valeur: float | None = None, type_cle: str = "exact",
                 confirme: bool) -> Path:
    """Garde une règle : ajoute la ligne de `classement.ligne_correspondance` à `Correspondances`.

    La ligne (clé tirée de la séance, « Gardée le » = aujourd'hui dans le fuseau du profil) est
    ajoutée sous la dernière ligne remplie, par nom de colonne, sous `master.ecriture_master` (refus
    d'un MASTER ouvert, verrou, sauvegarde) ; le classeur est enregistré de façon atomique et relu,
    puis l'événement `correspondance` est ajouté au journal des écritures. Elle s'applique au
    lancement suivant de la préparation (ADR028).

    Returns:
        Le chemin de la sauvegarde du MASTER faite avant l'écriture.

    Raises:
        ValueError: « validation explicite requise » sans `confirme=True` (rien n'est touché) ; ligne
            que `ligne_correspondance` refuse ; clé tarif introuvable ou d'une autre école ; règle
            (Clé, Type de clé) déjà présente, casse ignorée ; caractère de contrôle ; perte à
            l'enregistrement ; onglet « correspondances » d'une autre casse. Rien n'est écrit.
        master.MasterVerrouille: MASTER ouvert dans Excel ou LibreOffice, ou verrou d'un autre poste ;
            rien n'est écrit.
        master.MasterInvalide: MASTER abîmé, ou onglet `Correspondances` sans ses colonnes.
        fichiers.ClasseurVerrouille: le système refuse le remplacement du MASTER ; il est intact.
        RegleNonJournalisee: relecture ou journal en échec après le remplacement, et MASTER impossible
            à remettre comme avant (toute autre erreur à cette étape le remet comme avant).
    """
    from openpyxl import load_workbook
    from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE

    from facturation.classement import COL_CLE, COL_TYPE, COLONNES_CORRESPONDANCES, ligne_correspondance

    if confirme is not True:
        raise ValueError(
            "Règle non gardée : validation explicite requise (confirme=True, après l'aperçu de la ligne à "
            "ajouter dans Correspondances) ; rien n'a été écrit."
        )
    chemins.refuser_racine_dans_un_depot(profil.racine)
    aujourd_hui = datetime.now(ZoneInfo(profil.fuseau)).date()
    ligne = ligne_correspondance(seance, ecole=ecole, module=module, promotion=promotion, cle_tarif=cle_tarif,
                                 mode_heures=mode_heures, valeur=valeur, type_cle=type_cle, garde_le=aujourd_hui)
    quoi = f"Règle « {ligne[COL_CLE]} » ({ligne[COL_TYPE]})"
    illisible = next((c for c, v in ligne.items() if isinstance(v, str) and ILLEGAL_CHARACTERS_RE.search(v)), None)
    if illisible is not None:
        raise ValueError(
            f"Règle non gardée : caractère de contrôle (invisible) dans la colonne « {illisible} » "
            f"({ligne[illisible]!r}), que le MASTER ne peut pas enregistrer. Corrigez l'intitulé dans l'agenda, ou "
            "gardez la règle à la main ; rien n'a été écrit."
        )
    lu = master.lire_master(profil.master)
    _controler_tarif(lu, ecole=ligne["École"], cle_tarif=ligne["Clé tarif"], quoi=quoi)
    _refuser_doublon(ligne, ((r.get(COL_CLE), r.get(COL_TYPE)) for r in lu.correspondances))
    pertes = master.fidelite_aller_retour(profil.master)
    if pertes:
        raise ValueError(
            f"{quoi} non gardée : un enregistrement du MASTER {profil.master.name} par l'outil perdrait "
            f"{' ; '.join(pertes)}. Rien n'a été écrit : gardez la règle à la main dans Correspondances, ou "
            "retirez d'abord ce que l'outil ne sait pas conserver (`facturation profil verifier`)."
        )

    poste = master.poste_courant()
    with master.ecriture_master(profil.master, poste=poste) as sauvegarde:
        wb = load_workbook(profil.master)
        try:
            ws = _feuille_correspondances(wb)
            index = master.index_colonnes(ws, COLONNES_CORRESPONDANCES, onglet=ONGLET_CORRESPONDANCES)
            colonne_cle, colonne_type = index[COL_CLE] - 1, index[COL_TYPE] - 1
            _refuser_doublon(ligne, ((valeurs[colonne_cle] if colonne_cle < len(valeurs) else None,
                                      valeurs[colonne_type] if colonne_type < len(valeurs) else None)
                                     for valeurs in ws.iter_rows(min_row=2, values_only=True)))
            rang = _ecrire_ligne(ws, ligne, index)
            fichiers.enregistrer_classeur_atomique(wb, profil.master)
        finally:
            wb.close()
        try:
            _relire(profil, ligne, sauvegarde)
            try:
                emplacement: Path = sauvegarde.relative_to(profil.dossier_entite)
            except ValueError:
                emplacement = sauvegarde
            journal.ajouter_evenement(
                chemins.journal_ecritures(profil), "correspondance", poste=poste, entite=profil.entite,
                ligne=dict(ligne), rang=rang, sauvegarde=emplacement,
            )
        except BaseException as exc:   # jamais un MASTER modifié en silence, sans événement
            _remettre_master(profil, sauvegarde, quoi, exc)
            raise
    return sauvegarde
