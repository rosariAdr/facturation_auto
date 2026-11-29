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

Lectures retenues (`💡 [proposé — à valider]`), là où le contrat se tait :
- écarts « après − avant », exacts (`Decimal`) : au taux facturé pour une séance déplacée dans la
  période ou de durée modifiée ; −(heures, montant facturés) pour une séance supprimée, déplacée
  hors période ou reclassée (la ligne facturée n'est plus juste) ; +(heures × taux de `Tarifs`)
  pour une séance ajoutée ; des heures qui ne se calculent plus valent 0 ;
- une séance ne donne qu'un signalement ; une séance retrouvée par sa clé mais devenue « à
  classer » est « reclassée » (école « à classer ») ; une séance « non facturée » n'est ni dans une
  pièce engagée (émise ou en émission) ni dans `Sessions` ;
- une facture est examinée si sa pièce est finale et son statut affiché (`registre.statut_affiche`
  au jour de `maintenant`) est émise, envoyée, payée ou échue ; une pièce sans ligne `Factures`
  vaut « émise » ; une facture historique est une ligne `Factures` sans pièce : un N° de `Sessions`
  absent du registre n'est pas examiné ;
- facture historique : une ligne rapprochée autrement qu'à l'identique, dont les heures diffèrent
  des heures recalculées, est « durée modifiée » (taux de la ligne) ; une ligne seule est
  « supprimée », de clé « Sessions ligne <rang> » ; une ligne sans date est ignorée ;
- fenêtre : M est le mois de `maintenant` ; `du` et `au` vont ensemble ; une facture n'est
  examinée que si toutes ses séances facturées tombent dans la fenêtre (une séance hors de l'agenda
  lu passerait sinon pour supprimée) ;
- un constat est écrit pour un id jamais vu, ou revu après « disparu » ; « disparu » ne vise que
  les signalements d'une facture examinée par ce recontrôle ; un signalement traité ne rouvre pas ;
- `traiter` reconnaît la suite sans tenir compte de la casse ni des espaces, refuse un id inconnu,
  et réécrit `signalements.txt` ;
- « ne pas envoyer en l'état » : pour une facture au statut « émise » lors du constat.
"""

from __future__ import annotations

import dataclasses
import hashlib
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import TYPE_CHECKING, Any
from zoneinfo import ZoneInfo

from facturation import agenda, audit, chemins, fichiers, journal, master, registre, sessions
from facturation.agenda import Seance
from facturation.classement import SeanceClassee, classer
from facturation.heures import arrondi_centime, heures_facturables, montant, taux_horaire
from facturation.journal import PieceEmission
from facturation.master import Master
from facturation.registre import LigneRegistre, cle_numero
from facturation.sessions import LigneSessions

if TYPE_CHECKING:
    from facturation.config import Profil

NATURES = ("supprimée", "déplacée dans la période", "déplacée hors période", "durée modifiée",
           "reclassée", "ajoutée dans une période facturée")
SUPPRIMEE, DEPLACEE_DANS, DEPLACEE_HORS, DUREE_MODIFIEE, RECLASSEE, AJOUTEE = NATURES
SUITES = ("avoir à faire", "refaite avant envoi", "sans suite")
SOURCE_PIECE = "pièce d'émission"
SOURCE_SESSIONS = "Sessions (rapprochement approché)"
NE_PAS_ENVOYER = "ne pas envoyer en l'état"
OUVERT, TRAITE, DISPARU = "ouvert", "traité", "disparu"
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
    """💡 Un signalement enregistré et ce qu'il est devenu : ouvert, traité (suite, commentaire) ou
    disparu (pour `facturation signalements --tous`)."""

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


def _brouillon(piece: PieceEmission) -> tuple[str, tuple[date, date], list[Mapping[str, Any]]]:
    """(école, période, lignes) du brouillon figé dans la pièce.

    Raises:
        ValueError: brouillon illisible ; le message nomme la pièce.
    """
    try:
        b = piece.brouillon
        lignes = list(b["lignes"])
        for ligne in lignes:
            for champ in ("cle_seance", "uid", "date", "debut", "fin"):
                ligne[champ]  # noqa: B018 — présence vérifiée ici, plutôt qu'une KeyError plus loin
        return str(b["ecole"]), (date.fromisoformat(b["periode"][0]), date.fromisoformat(b["periode"][1])), lignes
    except (KeyError, TypeError, IndexError, ValueError) as exc:
        raise ValueError(
            f"pièce d'émission {piece.n_facture} : brouillon illisible ({type(exc).__name__} : {exc}) ; gardez-la à "
            "sa place et restaurez-la depuis une copie du dossier"
        ) from None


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


def _classees(seances: Sequence[Seance], lu: Master) -> dict[str, SeanceClassee]:
    """Séances classées, par clé de séance, l'école ramenée à son code (§ 15)."""
    classees, _ = classer(seances, lu.correspondances)
    index: dict[str, SeanceClassee] = {}
    for c in classees:
        code = sessions.code_ecole(c.ecole, lu.ecoles) or c.ecole
        index.setdefault(chemins.cle_seance(c.seance), dataclasses.replace(c, ecole=code))
    return index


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
             maintenant: datetime) -> list[Signalement]:
    """Signalements des séances facturées qui ont changé dans l'agenda. Fonction pure.

    Args:
        pieces: pièces d'émission de l'entité (`journal.pieces_emission`), toutes statuts confondus.
        sessions: lignes lues de `Sessions` (`sessions.lire_sessions`).
        seances: séances de l'agenda (fenêtre déjà choisie par l'appelant).
        master: MASTER lu ; `Correspondances`, `Écoles` et `Tarifs` servent.
        registre: lignes de `Factures` (`registre.lire_registre`).
        maintenant: date du statut affiché, et `premier_constat` des signalements rendus.

    Raises:
        ValueError: pièce d'une autre entité (le message la nomme), brouillon illisible, ligne mal
            formée de `Correspondances`, école inconnue de `Écoles`.
    """
    lignes_sessions = sessions
    for piece in pieces:
        if piece.entite != entite:
            raise ValueError(
                f"pièce d'émission {piece.n_facture} de l'entité « {piece.entite} », alors que le profil est celui "
                f"de « {entite} » : les entités ne se mélangent jamais (ADR001)"
            )
    a_piece, historiques = _examinees(pieces, registre, maintenant.date())
    classees = _classees(seances, master)
    par_cle: dict[str, Seance] = {}
    for s in seances:
        par_cle.setdefault(chemins.cle_seance(s), s)
    engagees = {
        str(ligne["cle_seance"]) for piece in pieces if piece.statut in (journal.EMISE, journal.EN_EMISSION)
        for ligne in _brouillon(piece)[2]
    }
    vues: set[str] = set()   # séances déjà rattachées à une ligne facturée
    resultat: list[Signalement] = []

    for piece, statut in a_piece:
        ecole, (debut_p, fin_p), lignes = _brouillon(piece)

        def signaler(cle: str, nature: str, avant: dict[str, str], apres: dict[str, str] | None,
                     ecarts: tuple[Decimal, Decimal]) -> None:
            resultat.append(_signalement(piece.n_facture, ecole, cle, nature, avant, apres, ecarts, statut,
                                         SOURCE_PIECE, maintenant))

        for ligne in lignes:
            cle = str(ligne["cle_seance"])
            h0, t0 = ligne.get("heures"), ligne.get("taux")
            m0 = _montant(h0, t0)
            ecole_l, cle_tarif = str(ligne.get("ecole") or ecole), str(ligne.get("cle_tarif", ""))
            avant = _etat(date.fromisoformat(ligne["date"]), f"{datetime.fromisoformat(ligne['debut']):%H:%M}",
                          f"{datetime.fromisoformat(ligne['fin']):%H:%M}", h0, t0, str(ligne.get("intitule", "")),
                          ecole_l, cle_tarif)
            seance = par_cle.get(cle)
            if seance is not None:
                vues.add(cle)
                c = classees.get(cle)
                if c is None or c.ecole != ecole_l or c.cle_tarif != cle_tarif:
                    apres = _apres(seance, _heures(c), _taux(c, master) if c else None,
                                   c.ecole if c else A_CLASSER, c.cle_tarif if c else "")
                    signaler(cle, RECLASSEE, avant, apres, (-_d(h0), -m0))
                    continue
                h = _heures(c)
                if h is None or _d(h) != _d(h0):
                    signaler(cle, DUREE_MODIFIEE, avant, _apres(seance, h, t0, c.ecole, c.cle_tarif),
                             (_d(h) - _d(h0), _montant(h, t0) - m0))
                continue
            candidates = [
                s for s in seances
                if s.uid == ligne["uid"] and chemins.cle_seance(s) not in engagees | vues
                and not (chemins.cle_seance(s) in classees and _dans_sessions(classees[chemins.cle_seance(s)],
                                                                               lignes_sessions))
            ]
            if len(candidates) != 1:
                signaler(cle, SUPPRIMEE, avant, None, (-_d(h0), -m0))
                continue
            (deplacee,) = candidates
            vues.add(chemins.cle_seance(deplacee))
            c = classees.get(chemins.cle_seance(deplacee))
            h = _heures(c)
            apres = _apres(deplacee, h, t0, c.ecole if c else A_CLASSER, c.cle_tarif if c else "")
            if debut_p <= deplacee.date <= fin_p:
                signaler(cle, DEPLACEE_DANS, avant, apres, (_d(h) - _d(h0), _montant(h, t0) - m0))
            else:
                signaler(cle, DEPLACEE_HORS, avant, apres, (-_d(h0), -m0))

    # Séances nouvelles dans la période d'une facture émise de leur école.
    for cle, c in classees.items():
        if cle in vues or cle in engagees or _dans_sessions(c, lignes_sessions):
            continue
        for piece, statut in a_piece:
            ecole, (debut_p, fin_p), _ = _brouillon(piece)
            if ecole == c.ecole and debut_p <= c.seance.date <= fin_p:
                h, taux = _heures(c), _taux(c, master)
                resultat.append(_signalement(
                    piece.n_facture, ecole, cle, AJOUTEE, {}, _apres(c.seance, h, taux, c.ecole, c.cle_tarif),
                    (_d(h), _montant(h, taux)), statut, SOURCE_PIECE, maintenant,
                ))
                break

    # Factures historiques : rapprochement approché par `Sessions`.
    lignes_hist = [l for l in lignes_sessions
                   if not l.abandonnee and l.date_seance is not None and cle_numero(l.n_facture) in historiques]
    if lignes_hist:
        rapprochement = audit.apparier([c for cle, c in classees.items() if cle not in engagees], lignes_hist)

        def avant_sessions(l: LigneSessions) -> dict[str, str]:
            return _etat(l.date_seance, _hm(l.debut), _hm(l.fin), l.duree_h, l.taux, l.summary, l.ecole, "")

        def montant_ligne(l: LigneSessions) -> Decimal:
            return _montant(l.duree_h, l.taux) if l.taux is not None and l.duree_h is not None else (l.total_ht or Decimal(0))

        for l in rapprochement.sessions_seules:
            ligne_reg, statut = historiques[cle_numero(l.n_facture)]
            resultat.append(_signalement(
                ligne_reg.n_facture, l.ecole, f"Sessions ligne {l.rang}", SUPPRIMEE, avant_sessions(l), None,
                (-_d(l.duree_h), -montant_ligne(l)), statut, SOURCE_SESSIONS, maintenant,
            ))
        for a in rapprochement.appariements:
            if a.niveau == audit.NIVEAU_EXACT:
                continue  # mêmes heures qu'à la facturation : rien n'a bougé
            (l,) = a.lignes
            h = _heures(a.seance)
            if l.duree_h is None or (h is not None and _d(h) == _d(l.duree_h)):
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
    return Signalement(
        id=str(d["id"]), n_facture=str(d["n_facture"]), ecole=str(d["ecole"]), cle_seance=str(d["cle_seance"]),
        nature=str(d["nature"]), avant={str(k): str(v) for k, v in dict(d["avant"]).items()},
        apres=None if d["apres"] is None else {str(k): str(v) for k, v in dict(d["apres"]).items()},
        delta_heures=Decimal(str(d["delta_heures"])), delta_ht=Decimal(str(d["delta_ht"])),
        statut_facture=str(d["statut_facture"]), source=str(d["source"]),
        premier_constat=datetime.fromisoformat(str(d["premier_constat"])),
    )


def suivis(profil: Profil) -> list[Suivi]:
    """💡 Chaque signalement enregistré et ce qu'il est devenu, dans l'ordre des constats.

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
                etats[ident] = Suivi(_de_dict(e["signalement"]), OUVERT)
            except (KeyError, TypeError, ValueError, InvalidOperation) as exc:
                raise ValueError(f"{chemin} : constat {ident} illisible ({type(exc).__name__} : {exc})") from None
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


def decrire(s: Signalement) -> str:
    """💡 Une ligne lisible : N°, école, nature, séance (avant → après), écarts, statut, source, id."""
    if s.nature == AJOUTEE and s.apres:
        seance = _seance(s.apres)
    else:
        seance = _seance(s.avant)
        if s.apres and s.nature == RECLASSEE:
            seance += f" → {s.apres.get('école')} ({s.apres.get('clé tarif') or 'aucune clé tarif'})"
        elif s.apres and s.nature == DUREE_MODIFIEE:
            heures = (s.apres.get("heures") or "?").replace(".", ",")
            seance += f" → {s.apres.get('début')}–{s.apres.get('fin')} ({heures} h)"
        elif s.apres:
            seance += f" → {_jj(s.apres.get('date', ''))} {s.apres.get('début')}–{s.apres.get('fin')}"
    avertissement = f" : {NE_PAS_ENVOYER}" if s.statut_facture == registre.EMISE else ""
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
    contenu = contenu_ics if contenu_ics is not None else agenda.telecharger_ics(profil)
    seances = agenda.lire_ics(contenu, debut=du - MARGE_AGENDA, fin=au + MARGE_AGENDA, fuseau=profil.fuseau)
    detectes = detecter(entite=profil.entite, pieces=pieces, sessions=lignes, seances=seances, master=lu,
                        registre=lignes_registre, maintenant=maintenant)

    # Factures de la fenêtre : toutes leurs séances facturées y tombent.
    a_piece, historiques = _examinees(pieces, lignes_registre, maintenant.date())
    dates: dict[str, list[date | None]] = {
        cle_numero(p.n_facture): [date.fromisoformat(l["date"]) for l in _brouillon(p)[2]] for p, _ in a_piece
    }
    for l in lignes:
        if cle_numero(l.n_facture) in historiques and not l.abandonnee:
            dates.setdefault(cle_numero(l.n_facture), []).append(l.date_seance)
    examinees = {n for n, jours in dates.items() if jours and all(j is not None and du <= j <= au for j in jours)}
    detectes = [s for s in detectes if cle_numero(s.n_facture) in examinees]

    chemin = chemins.fichier_signalements(profil)
    poste = master.poste_courant()
    with master.verrou_ecriture(profil.master, poste=poste):
        connus = {s.signalement.id: s for s in suivis(profil)}
        nouveaux = [s for s in detectes if s.id not in connus or connus[s.id].etat == DISPARU]
        vus = {s.id for s in detectes}
        for s in nouveaux:
            journal.ajouter_evenement(chemin, "constat", poste=poste, entite=profil.entite, id=s.id, signalement=s)
        for ident, suivi in connus.items():
            if suivi.etat == OUVERT and ident not in vus and cle_numero(suivi.signalement.n_facture) in examinees:
                journal.ajouter_evenement(chemin, "disparu", poste=poste, entite=profil.entite, id=ident)
        _ecrire_texte(profil)
    return nouveaux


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
