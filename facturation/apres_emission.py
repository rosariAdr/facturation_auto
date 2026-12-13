"""apres_emission.py — Séance modifiée après émission : signalement, sans avoir (F-23).

Une facture émise ne se modifie jamais (§ 16 : avoir pour toute séance modifiée après émission).
Ce module relit l'agenda, le compare à ce qui a été facturé et signale chaque écart ; il n'écrit
ni dans le MASTER ni dans les classeurs.

- `detecter(...)` (pure) : pour chaque ligne d'une pièce d'émission, la séance est retrouvée par sa
  clé, ou par son `uid` (une seule séance non facturée) ; sinon elle est « supprimée ». Une séance
  retrouvée est reclassée et ses heures recalculées. Une séance nouvelle de la même école, dans la
  période d'une facture émise, absente de la pièce et de `Sessions`, est « ajoutée ». Les factures
  sans pièce (historiques) sont rapprochées de l'agenda par `audit.apparier`.
- `lancer_recontrole(profil, …)` lit le MASTER, les pièces et l'agenda de la fenêtre (2 jours de
  marge), puis enregistre sous le verrou d'entité, dans `_sorties/signalements.jsonl` (ajout seul) :
  `constat` pour un id nouveau, `disparu` quand l'agenda est revenu à l'état facturé. Il réécrit
  `_sorties/signalements.txt` (atomique) et rend les signalements nouveaux.
- `signalements_ouverts`, `suivis`, `traiter`, `section_apercu` : lecture, suite donnée par Adrian
  (`traitement`), section de l'aperçu (sans relire l'agenda).

Contrat : contrats des vagues 3 à 5, § 1 et § 10, avec les § 15 et 16, qui priment.

Lectures retenues (Décidé : choix mineurs, `AGENTS.md` §0, règle du 10/12/2026), là où le contrat se tait :
- écarts « après − avant », exacts (`Decimal`) : au taux facturé pour une séance déplacée dans la
  période ou de durée modifiée ; −(heures, montant facturés) pour une séance supprimée, déplacée
  hors période ou reclassée (la ligne facturée n'est plus juste) ; +(heures × taux de `Tarifs`)
  pour une séance ajoutée ; des heures qui ne se calculent plus valent 0 ;
- une séance ne donne qu'un signalement ; une séance retrouvée par sa clé mais devenue « à
  classer » est « reclassée » (école « à classer ») ; une séance « non facturée » n'est ni dans une
  pièce engagée (émise ou en émission) ni dans `Sessions` ;
- séance d'une série (même `uid`) : la séance non facturée va d'abord à la ligne dont elle est
  dans la période, puis aux autres lignes ;
- les décisions du mois des factures examinées (F-16b) s'appliquent comme à la préparation : une
  séance exclue est retirée de l'agenda, une séance classée par décision l'est ainsi
  (`detecter(…, decisions=…)`, paramètre ajouté au contrat) ;
- séance ajoutée : rattachée à la facture de son école dont la période la contient ; s'il y en a
  plusieurs (une facture par contrat), à celle de son contrat (« Réf. contrat » de Tarifs) ;
- une ligne de pièce sans `date`, `debut`, `fin`, `heures` ou `taux` lisibles est une `ValueError`
  qui nomme la pièce, la ligne et le champ ;
- une facture est examinée si sa pièce est finale et son statut affiché (`registre.statut_affiche`
  au jour de `maintenant`) est émise, envoyée, payée ou échue ; une pièce sans ligne `Factures`
  vaut « émise » ; une facture historique est une ligne `Factures` sans pièce : un N° de `Sessions`
  absent du registre n'est pas examiné ;
- facture historique : une ligne rapprochée autrement qu'à l'identique, dont les heures diffèrent
  des heures recalculées de plus que la tolérance de l'audit (`audit.TOLERANCE_HEURES`), est
  « durée modifiée » (taux de la ligne) ; une ligne seule est « supprimée », sauf une ligne sans
  heure couverte par une séance restée seule le même jour ; sa clé décrit la ligne (date, heures,
  intitulé, rang parmi les lignes identiques du N°), jamais son rang Excel ; une ligne sans date est
  ignorée ;
- F-26 : avant de dire « supprimée », la ligne seule d'une facture historique est cherchée parmi les
  séances non reconnues (ni classées ni dans une pièce engagée), sans école, par date, début et fin à
  la minute ; trouvée, elle est « non reconnue », écarts nuls (rien ne dit que la ligne est fausse),
  état après « à classer » ; une séance ne couvre qu'une ligne ; une ligne sans heure n'est pas
  cherchée ;
- fenêtre : M est le mois de `maintenant` ; `du` et `au` vont ensemble ; une facture est examinée
  dès qu'une de ses séances facturées tombe dans la fenêtre, et l'agenda est alors lu sur toutes ses
  séances, avec la marge (une facture à cheval sur la période n'est jamais écartée en silence) ;
- un constat est écrit pour un id jamais vu, ou revu après « disparu » ou « remplacé » ; il
  remplace le constat encore ouvert de la même ligne facturée (N°, clé de séance), qui devient
  « remplacé » à la lecture (le journal n'a pas d'événement pour cela) ; « disparu » : plus aucun
  écart sur la ligne, pour une facture examinée par ce recontrôle ; un signalement traité ne rouvre
  pas, ni sous une autre nature quand la ligne et les écarts sont les mêmes ;
- `traiter` reconnaît la suite sans tenir compte de la casse ni des espaces, refuse un id inconnu,
  et réécrit `signalements.txt` ;
- « ne pas envoyer en l'état » : dans `recontroler`, pour une facture sans date d'envoi ni date de
  paiement au MASTER relu (`a_ne_pas_envoyer`) ; `signalements.txt` et l'aperçu, qui ne relisent pas
  le MASTER, ne le disent pas.
"""

from __future__ import annotations

import dataclasses
import hashlib
import unicodedata
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import TYPE_CHECKING, Any
from zoneinfo import ZoneInfo

from facturation import agenda, audit, chemins, fichiers, journal, master, registre, sessions
from facturation import preparation as prp
from facturation.agenda import Seance
from facturation.classement import SeanceClassee, classer
from facturation.decisions import Decision, decisions_actives
from facturation.heures import arrondi_centime, heures_facturables, ligne_tarif, montant, taux_horaire
from facturation.journal import PieceEmission
from facturation.master import Master
from facturation.registre import LigneRegistre, cle_numero
from facturation.sessions import LigneSessions

if TYPE_CHECKING:
    from facturation.config import Profil

# Les six natures du contrat, puis « non reconnue » (F-26).
NATURES = ("supprimée", "déplacée dans la période", "déplacée hors période", "durée modifiée",
           "reclassée", "ajoutée dans une période facturée", "non reconnue")
SUPPRIMEE, DEPLACEE_DANS, DEPLACEE_HORS, DUREE_MODIFIEE, RECLASSEE, AJOUTEE, NON_RECONNUE = NATURES
SUITES = ("avoir à faire", "refaite avant envoi", "sans suite")
SOURCE_PIECE = "pièce d'émission"
SOURCE_SESSIONS = "Sessions (rapprochement approché)"
NE_PAS_ENVOYER = "ne pas envoyer en l'état"
OUVERT, TRAITE, DISPARU, REMPLACE = "ouvert", "traité", "disparu", "remplacé"
STATUTS_EXAMINES = (registre.EMISE, registre.ENVOYEE, registre.PAYEE, registre.ECHUE)
MARGE_AGENDA = timedelta(days=2)
NOM_TEXTE = "signalements.txt"
A_CLASSER = "à classer"


@dataclass(frozen=True)
class Signalement:
    """Une séance facturée qui a changé dans l'agenda depuis l'émission (nature : `NATURES`)."""

    id: str                    # sha256(n_facture|cle_seance|nature|empreinte de l'état après)[:12]
    n_facture: str
    ecole: str
    cle_seance: str
    nature: str
    avant: dict[str, str]      # date, début, fin, heures, taux, intitulé tels que facturés
    apres: dict[str, str] | None
    delta_heures: Decimal
    delta_ht: Decimal
    statut_facture: str        # statut_affiche (émise, envoyée, payée, échue)
    source: str                # SOURCE_PIECE | SOURCE_SESSIONS
    premier_constat: datetime


@dataclass(frozen=True)
class Suivi:
    """Un signalement enregistré et ce qu'il est devenu : ouvert, traité (suite, commentaire),
    disparu, ou remplacé par un constat plus récent de la même ligne facturée (pour
    `facturation signalements --tous`)."""

    signalement: Signalement
    etat: str
    suite: str = ""
    commentaire: str = ""


# ──────────────────────────────────────────────────────────────────────
# Outils
# ──────────────────────────────────────────────────────────────────────


def _txt(nombre: float | None) -> str:
    """Heures ou taux en texte, sans « .0 » final ; "" s'ils sont inconnus."""
    if nombre is None:
        return ""
    texte = repr(float(nombre))
    return texte[:-2] if texte.endswith(".0") else texte


def _d(nombre: float | None) -> Decimal:
    """Valeur exacte d'un nombre tel qu'il s'écrit (§ 1.2) ; 0 s'il est inconnu."""
    return Decimal(0) if nombre is None else Decimal(repr(float(nombre)))


def _montant(heures: float | None, taux: float | None) -> Decimal:
    return montant(float(heures), float(taux)) if heures is not None and taux is not None else Decimal(0)


def _etat(jour: date, debut: str, fin: str, heures: float | None, taux: float | None, intitule: str,
          ecole: str, cle_tarif: str) -> dict[str, str]:
    return {"date": jour.isoformat(), "début": debut, "fin": fin, "heures": _txt(heures), "taux": _txt(taux),
            "intitulé": intitule, "école": ecole, "clé tarif": cle_tarif}


def _apres(seance: Seance, heures: float | None, taux: float | None, ecole: str, cle_tarif: str) -> dict[str, str]:
    return _etat(seance.date, f"{seance.debut:%H:%M}", f"{seance.fin:%H:%M}", heures, taux, seance.intitule,
                 ecole, cle_tarif)


def _hm(heure: Any) -> str:
    return "" if heure is None else f"{heure:%H:%M}"


def _forme(texte: Any) -> str:
    return " ".join(unicodedata.normalize("NFC", str(texte)).casefold().split())


_CHAMPS_LIGNE = (("cle_seance", str), ("uid", str), ("date", date.fromisoformat), ("debut", datetime.fromisoformat),
                 ("fin", datetime.fromisoformat), ("heures", float), ("taux", float))


def _brouillon(piece: PieceEmission) -> tuple[str, tuple[date, date], list[Mapping[str, Any]]]:
    """(école, période, lignes) du brouillon figé dans la pièce.

    Raises:
        ValueError: brouillon illisible, ou ligne dont un champ manque ou ne se lit pas ; le message
            nomme la pièce (et la ligne et le champ).
    """
    def illisible(quoi: str, exc: Exception) -> ValueError:
        return ValueError(
            f"pièce d'émission {piece.n_facture} : {quoi} ({type(exc).__name__} : {exc}) ; gardez-la à sa place et "
            "restaurez-la depuis une copie du dossier"
        )

    try:
        b = piece.brouillon
        lignes = list(b["lignes"])
        periode = (date.fromisoformat(b["periode"][0]), date.fromisoformat(b["periode"][1]))
        ecole = str(b["ecole"])
    except (KeyError, TypeError, IndexError, ValueError) as exc:
        raise illisible("brouillon illisible", exc) from None
    for rang, ligne in enumerate(lignes, start=1):
        for champ, lire in _CHAMPS_LIGNE:
            try:
                lire(ligne[champ])
            except (KeyError, TypeError, ValueError) as exc:
                raise illisible(f"ligne {rang}, champ « {champ} » absent ou illisible", exc) from None
    return ecole, periode, lignes


def _examinees(pieces: Sequence[PieceEmission], lignes_registre: Sequence[LigneRegistre], aujourd_hui: date
               ) -> tuple[list[tuple[PieceEmission, str]], dict[str, tuple[LigneRegistre, str]]]:
    """Factures examinées : (pièce, statut affiché) des factures à pièce, et N° → (ligne, statut
    affiché) des factures historiques (ligne `Factures` sans pièce)."""
    statuts = {cle_numero(l.n_facture): registre.statut_affiche(l, aujourd_hui=aujourd_hui) for l in lignes_registre}
    avec_piece = {cle_numero(p.n_facture) for p in pieces}
    a_piece = []
    for piece in sorted(pieces, key=lambda p: p.n_facture):
        statut = statuts.get(cle_numero(piece.n_facture), registre.EMISE)
        if piece.statut == journal.EMISE and statut in STATUTS_EXAMINES:
            a_piece.append((piece, statut))
    historiques = {}
    for ligne in lignes_registre:
        cle = cle_numero(ligne.n_facture)
        if cle not in avec_piece and statuts[cle] in STATUTS_EXAMINES:
            historiques[cle] = (ligne, statuts[cle])
    return a_piece, historiques


def _classees(seances: Sequence[Seance], lu: Master, par_decision: Mapping[str, Decision]) -> dict[str, SeanceClassee]:
    """Séances classées, par clé de séance, l'école ramenée à son code (§ 15) ; une décision
    `classer` du mois l'emporte sur `Correspondances`, comme à la préparation (F-16b)."""
    classees, _ = classer(seances, lu.correspondances, regles_facturation=lu.regles_facturation, ecoles=lu.ecoles)
    reconnues = {id(c.seance): c for c in classees}
    index: dict[str, SeanceClassee] = {}
    for s in seances:
        cle = chemins.cle_seance(s)
        if cle in par_decision:
            try:
                index.setdefault(cle, prp._classee_par_decision(
                    s, par_decision[cle], lu.ecoles, regles_facturation=lu.regles_facturation))
            except ValueError:
                pass  # décision inapplicable : la préparation renvoie la séance à classer
        elif id(s) in reconnues:
            c = reconnues[id(s)]
            index.setdefault(cle, dataclasses.replace(c, ecole=sessions.code_ecole(c.ecole, lu.ecoles) or c.ecole))
    return index


def _contrat(c: SeanceClassee, lu: Master) -> str:
    """« Réf. contrat » de Tarifs de la séance, en forme comparable ; "" sans référence."""
    try:
        return _forme(ligne_tarif(c.cle_tarif, lu.tarifs, ecoles=lu.ecoles).get("Réf. contrat") or "")
    except ValueError:
        return ""


def _cles_sessions(lignes: Sequence[LigneSessions]) -> dict[int, str]:
    """Clé de chaque ligne `Sessions` (par `id`) : date, heures et intitulé, numérotée parmi les
    lignes identiques du même N° ; jamais le rang Excel, qui change quand on insère une ligne."""
    vues: Counter[tuple[str, str]] = Counter()
    cles: dict[int, str] = {}
    for l in sorted(lignes, key=lambda l: l.rang):
        heures = f" {_hm(l.debut)}–{_hm(l.fin)}" if l.debut is not None and l.fin is not None else ""
        base = f"Sessions {l.date_seance:%d/%m/%Y}{heures} « {l.summary} »"
        vues[(cle_numero(l.n_facture), base)] += 1
        n = vues[(cle_numero(l.n_facture), base)]
        cles[id(l)] = base if n == 1 else f"{base} ({n}e)"
    return cles


def _heures(c: SeanceClassee | None) -> float | None:
    if c is None:
        return None
    try:
        return heures_facturables(c.seance, c.correspondance)
    except (ValueError, TypeError):
        return None


def _taux(c: SeanceClassee, lu: Master) -> float | None:
    try:
        return taux_horaire(c.cle_tarif, lu.tarifs, ecoles=lu.ecoles)
    except ValueError:
        return None  # jamais inventé


def _dans_sessions(c: SeanceClassee, lignes: Sequence[LigneSessions]) -> bool:
    exactes, sans_heure = sessions.chercher(c.ecole, c.seance.debut, c.seance.fin, lignes)
    return bool(exactes or sans_heure)


def _signalement(n_facture: str, ecole: str, cle: str, nature: str, avant: dict[str, str],
                 apres: dict[str, str] | None, ecarts: tuple[Decimal, Decimal], statut: str, source: str,
                 maintenant: datetime) -> Signalement:
    empreinte = fichiers.empreinte(apres) if apres is not None else ""
    ident = hashlib.sha256(f"{n_facture}|{cle}|{nature}|{empreinte}".encode()).hexdigest()[:12]
    return Signalement(id=ident, n_facture=n_facture, ecole=ecole, cle_seance=cle, nature=nature, avant=avant,
                       apres=apres, delta_heures=ecarts[0], delta_ht=ecarts[1], statut_facture=statut,
                       source=source, premier_constat=maintenant)


# ──────────────────────────────────────────────────────────────────────
# Détection
# ──────────────────────────────────────────────────────────────────────


def detecter(*, entite: str, pieces: Sequence[PieceEmission], sessions: Sequence[LigneSessions],
             seances: Sequence[Seance], master: Master, registre: Sequence[LigneRegistre],
             maintenant: datetime, decisions: Sequence[Decision] = ()) -> list[Signalement]:
    """Signalements des séances facturées qui ont changé dans l'agenda. Fonction pure.

    Args:
        pieces: pièces d'émission de l'entité (`journal.pieces_emission`), toutes statuts confondus.
        sessions: lignes lues de `Sessions` (`sessions.lire_sessions`).
        seances: séances de l'agenda (fenêtre déjà choisie par l'appelant).
        master: MASTER lu ; `Correspondances`, `Écoles` et `Tarifs` servent.
        registre: lignes de `Factures` (`registre.lire_registre`).
        maintenant: date du statut affiché, et `premier_constat` des signalements rendus.
        decisions: décisions du mois des factures examinées (F-16b), appliquées comme à la
            préparation : une séance exclue est retirée de l'agenda, une séance classée par
            décision l'est ainsi (paramètre ajouté au contrat).

    Raises:
        ValueError: pièce d'une autre entité (le message la nomme), brouillon ou ligne de pièce
            illisible (le message nomme la pièce et le champ), ligne mal formée de
            `Correspondances`, école inconnue de `Écoles`.
    """
    lignes_sessions = sessions
    for piece in pieces:
        if piece.entite != entite:
            raise ValueError(
                f"pièce d'émission {piece.n_facture} de l'entité « {piece.entite} », alors que le profil est celui "
                f"de « {entite} » : les entités ne se mélangent jamais (ADR001)"
            )
    choix = prp._Decisions.depuis(decisions)
    seances = [s for s in seances if chemins.cle_seance(s) not in choix.exclure]
    a_piece, historiques = _examinees(pieces, registre, maintenant.date())
    classees = _classees(seances, master, choix.classer)
    par_cle: dict[str, Seance] = {}
    for s in seances:
        par_cle.setdefault(chemins.cle_seance(s), s)
    engagees = {
        str(ligne["cle_seance"]) for piece in pieces if piece.statut in (journal.EMISE, journal.EN_EMISSION)
        for ligne in _brouillon(piece)[2]
    }
    vues: set[str] = set()   # séances déjà rattachées à une ligne facturée
    resultat: list[Signalement] = []
    manquantes = []          # lignes dont la séance n'est plus à sa place

    for piece, statut in a_piece:
        ecole, periode, lignes = _brouillon(piece)
        for ligne in lignes:
            cle = str(ligne["cle_seance"])
            h0, t0 = float(ligne["heures"]), float(ligne["taux"])
            m0 = _montant(h0, t0)
            ecole_l, cle_tarif = str(ligne.get("ecole") or ecole), str(ligne.get("cle_tarif", ""))
            avant = _etat(date.fromisoformat(ligne["date"]), f"{datetime.fromisoformat(ligne['debut']):%H:%M}",
                          f"{datetime.fromisoformat(ligne['fin']):%H:%M}", h0, t0, str(ligne.get("intitule", "")),
                          ecole_l, cle_tarif)

            def signaler(nature: str, apres: dict[str, str] | None, ecarts: tuple[Decimal, Decimal], *,
                         piece=piece, statut=statut, ecole=ecole, cle=cle, avant=avant) -> None:
                resultat.append(_signalement(piece.n_facture, ecole, cle, nature, avant, apres, ecarts, statut,
                                             SOURCE_PIECE, maintenant))

            seance = par_cle.get(cle)
            if seance is None:
                manquantes.append((ligne, periode, h0, t0, m0, signaler))
                continue
            vues.add(cle)
            c = classees.get(cle)
            if c is None or c.ecole != ecole_l or c.cle_tarif != cle_tarif:
                apres = _apres(seance, _heures(c), _taux(c, master) if c else None,
                               c.ecole if c else A_CLASSER, c.cle_tarif if c else "")
                signaler(RECLASSEE, apres, (-_d(h0), -m0))
                continue
            h = _heures(c)
            if h is None or _d(h) != _d(h0):
                signaler(DUREE_MODIFIEE, _apres(seance, h, t0, c.ecole, c.cle_tarif),
                         (_d(h) - _d(h0), _montant(h, t0) - m0))

    def candidates(uid: str) -> list[Seance]:
        """Séances non facturées de même UID : ni dans une pièce engagée, ni rattachées, ni dans `Sessions`."""
        return [s for s in seances if s.uid == uid and (k := chemins.cle_seance(s)) not in engagees and k not in vues
                and not (k in classees and _dans_sessions(classees[k], lignes_sessions))]

    # Une séance de même UID (série) va d'abord à la ligne dont elle est dans la période.
    restantes = []
    for passe in (1, 2):
        for ligne, (debut_p, fin_p), h0, t0, m0, signaler in (manquantes if passe == 1 else restantes):
            trouvees = candidates(ligne["uid"])
            dans = len(trouvees) == 1 and debut_p <= trouvees[0].date <= fin_p
            if passe == 1 and not dans:
                restantes.append((ligne, (debut_p, fin_p), h0, t0, m0, signaler))
                continue
            if len(trouvees) != 1:
                signaler(SUPPRIMEE, None, (-_d(h0), -m0))
                continue
            (deplacee,) = trouvees
            vues.add(chemins.cle_seance(deplacee))
            c = classees.get(chemins.cle_seance(deplacee))
            h = _heures(c)
            apres = _apres(deplacee, h, t0, c.ecole if c else A_CLASSER, c.cle_tarif if c else "")
            if dans:
                signaler(DEPLACEE_DANS, apres, (_d(h) - _d(h0), _montant(h, t0) - m0))
            else:
                signaler(DEPLACEE_HORS, apres, (-_d(h0), -m0))

    # Séances nouvelles dans la période d'une facture émise de leur école ; une facture par contrat :
    # celle du contrat de la séance (« Réf. contrat » de Tarifs).
    for cle, c in classees.items():
        if cle in vues or cle in engagees or _dans_sessions(c, lignes_sessions):
            continue
        periode_ok = [(p, st) for p, st in a_piece
                      if (b := _brouillon(p))[0] == c.ecole and b[1][0] <= c.seance.date <= b[1][1]]
        if not periode_ok:
            continue
        contrat = _contrat(c, master)
        piece, statut = next(((p, st) for p, st in periode_ok if _forme(p.brouillon.get("contrat") or "") == contrat),
                             periode_ok[0])
        h, taux = _heures(c), _taux(c, master)
        resultat.append(_signalement(
            piece.n_facture, c.ecole, cle, AJOUTEE, {}, _apres(c.seance, h, taux, c.ecole, c.cle_tarif),
            (_d(h), _montant(h, taux)), statut, SOURCE_PIECE, maintenant,
        ))

    # Factures historiques : rapprochement approché par `Sessions`.
    lignes_hist = [l for l in lignes_sessions if l.date_seance is not None and cle_numero(l.n_facture) in historiques]
    if lignes_hist:
        rapprochement = audit.apparier([c for cle, c in classees.items() if cle not in engagees], lignes_hist)
        cles_sessions = _cles_sessions(lignes_hist)
        # Plus de lignes sans heure que de séances un jour : chaque séance restée seule ce jour-là en
        # couvre une ; seules les lignes en trop sont supprimées.
        seules_du_jour = Counter((c.ecole, c.seance.date) for c in rapprochement.agenda_seul)
        # F-26 : séances non reconnues et pas encore rattachées, par créneau ; une ligne seule qui
        # retrouve la sienne est « non reconnue », jamais « supprimée ».
        non_reconnues: dict[tuple[date, str, str], list[Seance]] = {}
        for s in seances:
            if (k := chemins.cle_seance(s)) not in classees and k not in engagees and k not in vues:
                non_reconnues.setdefault((s.date, _hm(s.debut), _hm(s.fin)), []).append(s)

        def avant_sessions(l: LigneSessions) -> dict[str, str]:
            return _etat(l.date_seance, _hm(l.debut), _hm(l.fin), l.duree_h, l.taux, l.summary, l.ecole, "")

        def montant_ligne(l: LigneSessions) -> Decimal:
            return _montant(l.duree_h, l.taux) if l.taux is not None and l.duree_h is not None else (l.total_ht or Decimal(0))

        for l in rapprochement.sessions_seules:
            if (l.debut is None or l.fin is None) and seules_du_jour[(l.ecole, l.date_seance)] > 0:
                seules_du_jour[(l.ecole, l.date_seance)] -= 1
                continue
            ligne_reg, statut = historiques[cle_numero(l.n_facture)]
            meme_creneau = non_reconnues.get((l.date_seance, _hm(l.debut), _hm(l.fin)))
            if meme_creneau:  # une ligne sans heure (clé « » – « ») n'en retrouve jamais
                resultat.append(_signalement(
                    ligne_reg.n_facture, l.ecole, cles_sessions[id(l)], NON_RECONNUE, avant_sessions(l),
                    _apres(meme_creneau.pop(0), None, None, A_CLASSER, ""), (Decimal(0), Decimal(0)), statut,
                    SOURCE_SESSIONS, maintenant,
                ))
                continue
            resultat.append(_signalement(
                ligne_reg.n_facture, l.ecole, cles_sessions[id(l)], SUPPRIMEE, avant_sessions(l), None,
                (-_d(l.duree_h), -montant_ligne(l)), statut, SOURCE_SESSIONS, maintenant,
            ))
        for a in rapprochement.appariements:
            if a.niveau == audit.NIVEAU_EXACT:
                continue  # mêmes heures qu'à la facturation : rien n'a bougé
            (l,) = a.lignes
            h = _heures(a.seance)
            # Durée_h d'Excel (140/60) contre heures à 2 décimales : la tolérance de l'audit.
            if l.duree_h is None or (h is not None and abs(_d(h) - _d(l.duree_h)) <= audit.TOLERANCE_HEURES):
                continue
            ligne_reg, statut = historiques[cle_numero(l.n_facture)]
            apres = _apres(a.seance.seance, h, l.taux, a.seance.ecole, a.seance.cle_tarif)
            resultat.append(_signalement(
                ligne_reg.n_facture, l.ecole, chemins.cle_seance(a.seance.seance), DUREE_MODIFIEE, avant_sessions(l),
                apres, (_d(h) - _d(l.duree_h), _montant(h, l.taux) - montant_ligne(l)), statut, SOURCE_SESSIONS,
                maintenant,
            ))

    def jour(s: Signalement) -> str:
        return s.avant.get("date") or (s.apres or {}).get("date", "")

    return sorted(resultat, key=lambda s: (s.n_facture, jour(s), s.cle_seance, s.nature))


# ──────────────────────────────────────────────────────────────────────
# Lecture et écriture des signalements
# ──────────────────────────────────────────────────────────────────────


def _de_dict(d: Mapping[str, Any]) -> Signalement:
    s = Signalement(
        id=str(d["id"]), n_facture=str(d["n_facture"]), ecole=str(d["ecole"]), cle_seance=str(d["cle_seance"]),
        nature=str(d["nature"]), avant={str(k): str(v) for k, v in dict(d["avant"]).items()},
        apres=None if d["apres"] is None else {str(k): str(v) for k, v in dict(d["apres"]).items()},
        delta_heures=Decimal(str(d["delta_heures"])), delta_ht=Decimal(str(d["delta_ht"])),
        statut_facture=str(d["statut_facture"]), source=str(d["source"]),
        premier_constat=datetime.fromisoformat(str(d["premier_constat"])),
    )
    for etat in (s.avant, s.apres or {}):
        if etat.get("date"):
            date.fromisoformat(etat["date"])  # une date retouchée à la main se signale ici, pas dans `decrire`
    return s


def _ligne(s: Signalement) -> tuple[str, str]:
    """La ligne facturée d'un signalement : (N°, clé de la séance)."""
    return cle_numero(s.n_facture), s.cle_seance


def suivis(profil: Profil) -> list[Suivi]:
    """Chaque signalement enregistré et ce qu'il est devenu, dans l'ordre des constats.

    Raises:
        ValueError: événement d'une autre entité (le message la nomme), constat illisible.
        fichiers.FichierAbime: `signalements.jsonl` abîmé.
    """
    chemin = chemins.fichier_signalements(profil)
    etats: dict[str, Suivi] = {}
    for e in journal.lire_evenements(chemin):
        if e.get("entite") != profil.entite:
            raise ValueError(
                f"{chemin} : événement de l'entité « {e.get('entite')} », alors que le profil est celui de "
                f"« {profil.entite} ». Les entités ne se mélangent jamais (ADR001) : rangez ce fichier sous la racine "
                "de son entité."
            )
        ident, type_ = str(e.get("id")), e.get("type")
        if type_ == "constat":
            try:
                signalement = _de_dict(e["signalement"])
            except (KeyError, TypeError, ValueError, InvalidOperation) as exc:
                raise ValueError(f"{chemin} : constat {ident} illisible ({type(exc).__name__} : {exc})") from None
            for autre, suivi in etats.items():  # la même ligne a encore changé : le nouveau constat la décrit
                if suivi.etat == OUVERT and _ligne(suivi.signalement) == _ligne(signalement):
                    etats[autre] = dataclasses.replace(suivi, etat=REMPLACE)
            etats[ident] = Suivi(signalement, OUVERT)
        elif type_ == "disparu" and ident in etats:
            etats[ident] = dataclasses.replace(etats[ident], etat=DISPARU)
        elif type_ == "traitement" and ident in etats:
            etats[ident] = dataclasses.replace(etats[ident], etat=TRAITE, suite=str(e.get("suite", "")),
                                               commentaire=str(e.get("commentaire", "")))
    return list(etats.values())


def signalements_ouverts(profil: Profil) -> list[Signalement]:
    """Signalements ouverts : un constat sans traitement ni disparition."""
    return [s.signalement for s in suivis(profil) if s.etat == OUVERT]


def _nombre_signe(valeur: Decimal) -> str:
    texte = format(valeur.normalize(), "f").replace(".", ",")
    return f"+{texte}" if valeur > 0 else texte


def _euros_signe(valeur: Decimal) -> str:
    arrondi = arrondi_centime(valeur)
    texte = f"{arrondi:.2f}".replace(".", ",")
    return f"+{texte} €" if arrondi > 0 else f"{texte} €"


def _jj(iso: str) -> str:
    return f"{date.fromisoformat(iso):%d/%m/%Y}" if iso else "?"


def _seance(etat: Mapping[str, str]) -> str:
    heures = f" {etat['début']}–{etat['fin']}" if etat.get("début") and etat.get("fin") else ""
    return f"séance du {_jj(etat.get('date', ''))}{heures} « {etat.get('intitulé', '')} »"


def decrire(s: Signalement, *, ne_pas_envoyer: bool = False) -> str:
    """Une ligne lisible : N°, école, nature, séance (avant → après), écarts, statut, source, id ;
    avec `ne_pas_envoyer`, l'avertissement « ne pas envoyer en l'état » (`a_ne_pas_envoyer`)."""
    if s.nature == AJOUTEE and s.apres:
        seance = _seance(s.apres)
    else:
        seance = _seance(s.avant)
        if s.apres and s.nature == RECLASSEE:
            seance += f" → {s.apres.get('école')} ({s.apres.get('clé tarif') or 'aucune clé tarif'})"
        elif s.apres and s.nature == NON_RECONNUE:
            seance += (f" → dans l'agenda au même créneau, « {s.apres.get('intitulé')} », à classer "
                       "(Correspondances)")
        elif s.apres and s.nature == DUREE_MODIFIEE:
            heures = (s.apres.get("heures") or "?").replace(".", ",")
            seance += f" → {s.apres.get('début')}–{s.apres.get('fin')} ({heures} h)"
        elif s.apres:
            seance += f" → {_jj(s.apres.get('date', ''))} {s.apres.get('début')}–{s.apres.get('fin')}"
    avertissement = f" : {NE_PAS_ENVOYER}" if ne_pas_envoyer else ""
    return fichiers.masquer_secrets(
        f"{s.n_facture} ({s.ecole}) — {s.nature} — {seance} — écart {_nombre_signe(s.delta_heures)} h, "
        f"{_euros_signe(s.delta_ht)} HT — facture {s.statut_facture}{avertissement} — source : {s.source} — id {s.id}"
    )


def _ecrire_texte(profil: Profil) -> None:
    """Réécrit `_sorties/signalements.txt` (atomique) : les signalements ouverts."""
    ouverts = signalements_ouverts(profil)
    lignes = [f"Signalements ouverts — entité {profil.entite} : {len(ouverts)}",
              "Aucune facture n'est modifiée : une facture émise se corrige par un avoir.", ""]
    lignes += [f"{i:>3}. {decrire(s)}" for i, s in enumerate(ouverts, start=1)] or ["Aucun signalement ouvert."]
    lignes += ["", f"Pour donner une suite : facturation signalements traiter ID --suite \"{SUITES[0]}\" "
                   f"(ou \"{SUITES[1]}\", \"{SUITES[2]}\")"]
    fichiers.ecrire_texte_atomique(chemins.fichier_signalements(profil).with_name(NOM_TEXTE), "\n".join(lignes) + "\n")


# ──────────────────────────────────────────────────────────────────────
# Recontrôle, traitement, aperçu
# ──────────────────────────────────────────────────────────────────────


def fenetre(jour: date) -> tuple[date, date]:
    """Fenêtre par défaut : du 1er du mois M−2 à la fin du mois M+1, M étant le mois du jour (Q-I2)."""
    mois = f"{jour.year}-{jour.month:02d}"
    debut, _ = chemins.mois_valide(chemins.mois_precedent(chemins.mois_precedent(mois)))
    _, fin = chemins.mois_valide(chemins.mois_suivant(mois))
    return debut, fin


def lancer_recontrole(profil: Profil, *, du: date | None = None, au: date | None = None,
                      contenu_ics: bytes | None = None, maintenant: datetime | None = None) -> list[Signalement]:
    """Recontrôle des factures émises de la fenêtre ; rend les signalements nouveaux.

    Lit le MASTER, les pièces d'émission et l'agenda (`contenu_ics`, ou téléchargement), sur la
    fenêtre avec 2 jours de marge ; puis, sous le verrou d'entité, ajoute à `signalements.jsonl` un
    `constat` par id nouveau et un `disparu` par signalement ouvert que l'agenda ne montre plus, et
    réécrit `signalements.txt`. Aucune écriture dans le MASTER ni dans les classeurs.

    Raises:
        ValueError: racine dans un dépôt git, `du` sans `au` (ou l'inverse), période inversée,
            MASTER ou registre illisible, pièce ou signalement d'une autre entité.
        agenda.AgendaIndisponible: agenda impossible à télécharger (rien n'est écrit).
        master.MasterVerrouille: verrou d'un autre poste (rien n'est écrit).
    """
    chemins.refuser_racine_dans_un_depot(profil.racine)
    if maintenant is None:
        maintenant = datetime.now(ZoneInfo(profil.fuseau))
    if (du is None) != (au is None):
        raise ValueError("« du » et « au » vont ensemble : donnez les deux, ou aucun (fenêtre par défaut)")
    if du is None:
        du, au = fenetre(maintenant.date())
    if du > au:
        raise ValueError(f"période inversée : du {du:%d/%m/%Y} au {au:%d/%m/%Y} (« du » doit précéder « au »)")
    lu = master.lire_master(profil.master)
    lignes, _ = sessions.lire_sessions(lu)  # une ligne illisible ne se rapproche de rien : l'audit la signale
    lignes_registre = registre.lire_registre(lu)
    pieces = journal.pieces_emission(profil)

    # Factures de la fenêtre : une séance facturée au moins y tombe ; l'agenda est lu sur toutes
    # leurs séances, pour qu'une séance hors de la fenêtre ne passe pas pour supprimée.
    a_piece, historiques = _examinees(pieces, lignes_registre, maintenant.date())
    dates: dict[str, list[date]] = {
        cle_numero(p.n_facture): [date.fromisoformat(l["date"]) for l in _brouillon(p)[2]] for p, _ in a_piece
    }
    for l in lignes:
        if cle_numero(l.n_facture) in historiques and l.date_seance is not None:
            dates.setdefault(cle_numero(l.n_facture), []).append(l.date_seance)
    examinees = {n: jours for n, jours in dates.items() if any(du <= j <= au for j in jours)}
    jours = [du, au, *(j for js in examinees.values() for j in js)]
    mois = sorted({p.mois for p, _ in a_piece if cle_numero(p.n_facture) in examinees})
    decisions = [d for m in mois for d in decisions_actives(profil, m)]
    contenu = contenu_ics if contenu_ics is not None else agenda.telecharger_ics(profil)
    seances = agenda.lire_ics(contenu, debut=min(jours) - MARGE_AGENDA, fin=max(jours) + MARGE_AGENDA,
                              fuseau=profil.fuseau)
    detectes = detecter(entite=profil.entite, pieces=pieces, sessions=lignes, seances=seances, master=lu,
                        registre=lignes_registre, maintenant=maintenant, decisions=decisions)
    detectes = [s for s in detectes if cle_numero(s.n_facture) in examinees]

    chemin = chemins.fichier_signalements(profil)
    poste = master.poste_courant()
    with master.verrou_ecriture(profil.master, poste=poste):
        connus = {s.signalement.id: s for s in suivis(profil)}
        # Même ligne, mêmes écarts, déjà traitée : le même fait, vu sous une autre nature (autre
        # fenêtre, séance facturée depuis) ; il ne rouvre pas.
        traites = {(_ligne(s.signalement), s.signalement.delta_heures, s.signalement.delta_ht)
                   for s in connus.values() if s.etat == TRAITE}
        nouveaux = [s for s in detectes if (s.id not in connus or connus[s.id].etat in (DISPARU, REMPLACE))
                    and (_ligne(s), s.delta_heures, s.delta_ht) not in traites]
        lignes_vues = {_ligne(s) for s in detectes}
        for s in nouveaux:
            journal.ajouter_evenement(chemin, "constat", poste=poste, entite=profil.entite, id=s.id, signalement=s)
        for ident, suivi in connus.items():
            # `disparu` : l'agenda est revenu à l'état facturé, plus aucun écart sur cette ligne.
            ligne = _ligne(suivi.signalement)
            if suivi.etat == OUVERT and ligne not in lignes_vues and ligne[0] in examinees:
                journal.ajouter_evenement(chemin, "disparu", poste=poste, entite=profil.entite, id=ident)
        _ecrire_texte(profil)
    return nouveaux


def a_ne_pas_envoyer(profil: Profil, signalements: Sequence[Signalement]) -> set[str]:
    """Ids des signalements dont la facture n'est pas encore envoyée d'après le MASTER relu : ni
    date d'envoi ni date de paiement dans `Factures` (une pièce sans ligne ne l'est pas).

    Raises:
        ValueError: MASTER ou onglet `Factures` illisible.
    """
    envoyees = {cle_numero(l.n_facture) for l in registre.lire_registre(master.lire_master(profil.master))
                if l.date_envoi is not None or l.date_paiement is not None}
    return {s.id for s in signalements if cle_numero(s.n_facture) not in envoyees}


def traiter(profil: Profil, id_signalement: str, *, suite: str, commentaire: str = "") -> None:
    """Enregistre la suite donnée par Adrian (`traitement`) ; le signalement n'est plus ouvert.

    Raises:
        ValueError: racine dans un dépôt, suite hors de `SUITES` (le message cite les suites
            admises), id inconnu ; rien n'est écrit.
        master.MasterVerrouille: verrou d'un autre poste.
    """
    chemins.refuser_racine_dans_un_depot(profil.racine)
    choisie = next((s for s in SUITES if _forme(s) == _forme(suite)), None)
    if choisie is None:
        raise ValueError(f"suite « {suite} » inconnue : choisissez " + ", ".join(f"« {s} »" for s in SUITES))
    ident = str(id_signalement).strip()
    chemin = chemins.fichier_signalements(profil)
    poste = master.poste_courant()
    with master.verrou_ecriture(profil.master, poste=poste):
        if ident not in {s.signalement.id for s in suivis(profil)}:
            raise ValueError(
                f"signalement « {id_signalement} » inconnu : `facturation signalements --tous` liste les identifiants"
            )
        journal.ajouter_evenement(chemin, "traitement", poste=poste, entite=profil.entite, id=ident, suite=choisie,
                                  commentaire=commentaire)
        _ecrire_texte(profil)


def section_apercu(profil: Profil, *, aujourd_hui: date) -> tuple[str, list[str]] | None:
    """Section de l'aperçu : les signalements ouverts enregistrés, sans relire l'agenda ; None s'il
    n'y en a pas. Le statut cité est celui du constat (`aujourd_hui` n'est pas relu)."""
    ouverts = signalements_ouverts(profil)
    if not ouverts:
        return None
    return (f"SIGNALEMENTS OUVERTS : {len(ouverts)} (séances modifiées après émission ; "
            "facturation signalements)", [decrire(s) for s in ouverts])
