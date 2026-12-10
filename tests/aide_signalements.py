"""Données et outils fictifs partagés par les tests des signalements après émission (F-23, banque
T-SIG).

Aucune donnée réelle : le jeu d'émission de F-17 (`tests.aide_emission`), écoles `ABC` et `ECO`,
entité `ROSARI`. Aucun accès réseau : l'agenda est fait de séances fictives (`agenda.Seance`) passées
à `detecter`, ou d'un contenu .ics fictif injecté (`contenu_ics`, `--fichier`).

État « émis » fictif (`emettre_fictif`), sans passer par `emission.emettre` (une émission complète
prend une dizaine de secondes ; T-SIG-06 en fait une vraie) :

1. MASTER du jeu standard, puis préparation du mois 2026-12 (pure) sur l'agenda d'émission ;
2. une pièce `<N°>.json` et une pièce finale par facture, au format de F-17 (`brouillon` = le
   brouillon validé, sérialisé par `fichiers.en_json`, comme `emission.py` l'écrit) ;
3. MASTER réécrit avec les lignes `Sessions` que F-17 écrit (`emission.lignes_sessions`) et une ligne
   `Factures` « émise » par facture.

| Facture | Séances (agenda d'émission) | Taux | Total |
|---|---|---|---|
| R_ABC001 (ABC-2026-12) | abc-1 03/12, abc-2 10/12, abc-3 22/12, 9 h–12 h | 12,34 | 111,06 € |
| R_ECO001 (ECO-2026-12) | eco-1 08/12, eco-2 28/12, 14 h–17 h | « 45 €/h » | 270,00 € |

Facture historique (sans pièce) : R_ABC007, séances hist-1 06/10/2026 et hist-2 13/10/2026,
9 h–12 h, journalisées dans `Sessions` sous les formes historiques du § 15 (heures vides, « 9h »).

Ce module n'importe pas `facturation.apres_emission` : son absence fait échouer les tests qui s'en
servent, sans bloquer la collecte des autres.
"""

from __future__ import annotations

import copy
import importlib
import re
import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from facturation import chemins, config, journal
from tests import aide_preparation as aide
from tests.aide_emission import ABC, ECO, N_ABC, N_ECO, SEANCES_EMISSION
from tests.aide_preparation import (
    PARIS,
    SeanceFictive,
    correspondance,
    correspondances_standard,
    regle,
    standard,
    tarif,
    tarifs_standard,
)

MAINTENANT_RECONTROLE = datetime(2027, 1, 15, 10, 0, tzinfo=PARIS)
DATE_LOG = date(2026, 12, 31)
EMISES = ((ABC, N_ABC), (ECO, N_ECO))

# Les six natures du contrat, puis « non reconnue » (F-26 : la ligne facturée retrouve, même jour et
# mêmes heures, une séance que `Correspondances` ne reconnaît pas).
NATURES = ("supprimée", "déplacée dans la période", "déplacée hors période", "durée modifiée",
           "reclassée", "ajoutée dans une période facturée", "non reconnue")
SUPPRIMEE, DEPLACEE_DANS, DEPLACEE_HORS, DUREE_MODIFIEE, RECLASSEE, AJOUTEE, NON_RECONNUE = NATURES
SUITES = ("avoir à faire", "refaite avant envoi", "sans suite")
SOURCE_PIECE = "pièce d'émission"
SOURCE_SESSIONS = "Sessions (rapprochement approché)"
NE_PAS_ENVOYER = "ne pas envoyer en l'état"

# Facture historique, sans pièce d'émission.
N_HIST = "R_ABC007"
HIST_1 = SeanceFictive("hist-1", "2026-10-06", "09:00", "12:00", "Statistiques M1", "#ABC-M1-STATS")
HIST_2 = SeanceFictive("hist-2", "2026-10-13", "09:00", "12:00", "Statistiques M1", "#ABC-M1-STATS")
# hist-2 au même jour et aux mêmes heures, sous un intitulé qu'aucune ligne de `Correspondances` ne
# reconnaît (F-26).
HIST_2_SANS_REGLE = HIST_2._replace(uid="hist-2-sans-regle", intitule="Atelier fictif sans règle", description="")

# Second cours d'ABC (autre clé tarif), pour une séance « reclassée » dans la même école.
SEANCE_ECONO = "#ABC-M2-ECONO"


def ae():
    """Module testé, importé dans le test : son absence fait échouer le test, pas la collecte."""
    return importlib.import_module("facturation.apres_emission")


# ──────────────────────────────────────────────────────────────────────
# MASTER et état émis fictifs
# ──────────────────────────────────────────────────────────────────────


def avec_cours_econometrie() -> dict[str, Any]:
    """Surcharges du MASTER : ABC a un second cours, « Économétrie M2 » à 23,45 €/h (code #ABC-M2-ECONO)."""
    return {
        "correspondances": [*correspondances_standard(),
                            correspondance(SEANCE_ECONO, "code", "ABC", "Économétrie", "M2")],
        "tarifs": [*tarifs_standard(), tarif("ABC", "Économétrie", "M2", 23.45)],
    }


def ligne_historique(s: SeanceFictive, *, debut: Any, fin: Any, n_facture: str = N_HIST) -> dict[str, Any]:
    """Ligne `Sessions` d'une facture historique (sans pièce), aux formes du § 15."""
    return {
        "Date_log": "2026-10-31", "École": "ABC", "Période_facture": "Octobre 2026", "N°_Facture": n_facture,
        "Date_séance": datetime.strptime(s.jour, "%Y-%m-%d"), "Début": debut, "Fin": fin, "Durée_h": 3,
        "Promotion": "M1", "Module / UE": "Statistiques", "Taux": 12.34, "Total HT": 37.02,
        "Summary calendrier verbatim": s.intitule,
    }


def historique(statut: str = "payée") -> dict[str, Any]:
    """Arguments d'`emettre_fictif` pour la facture historique R_ABC007 : lignes `Sessions` (heures
    vides pour hist-1, « 9h »–« 12h » pour hist-2) et ligne `Factures` au statut donné."""
    ligne = {"N° facture": N_HIST, "École": "ABC", "Période": "Octobre 2026", "Date d'émission": date(2026, 10, 31),
             "Échéance": date(2026, 12, 15), "Total HT": 74.04, "Statut": statut}
    if statut == "payée":
        ligne["Date d'envoi"] = date(2026, 11, 2)
        ligne["Date de paiement"] = date(2026, 11, 20)
    return {
        "sessions_en_plus": [ligne_historique(HIST_1, debut=None, fin=None),
                             ligne_historique(HIST_2, debut="9h", fin="12h")],
        "factures_en_plus": [ligne],
    }


def emettre_fictif(tmp_path: Path, *, seances: Iterable[SeanceFictive] = SEANCES_EMISSION,
                   emises: Sequence[tuple[str, str]] = EMISES,
                   factures: Mapping[str, Mapping[str, Any]] | None = None,
                   pieces: Mapping[str, Mapping[str, Any]] | None = None,
                   sessions_en_plus: Sequence[Mapping[str, Any]] = (),
                   factures_en_plus: Sequence[Mapping[str, Any]] = (),
                   decisions: Sequence[tuple[str, str, Mapping[str, str]]] = (),
                   entite: str = "ROSARI", **surcharges: Any) -> config.Profil:
    """Racine fictive sous `tmp_path` dans l'état « émis » (voir l'en-tête du module) ; rend le profil.

    Args:
        emises: (identifiant, N°) des factures émises.
        factures: N° → colonnes de `Factures` qui remplacent celles par défaut (statut « émise »).
        pieces: N° → options de `aide_preparation.ecrire_piece` (`finale`, `abandonnee`).
        sessions_en_plus, factures_en_plus: lignes ajoutées après celles des factures émises.
        decisions: (nature, cible, valeurs) écrites au journal de 2026-12 avant la préparation (F-16b).
        surcharges: onglets du MASTER remplacés (`correspondances=`, `tarifs=`…), avant et après.
    """
    from facturation import emission  # F-17 : les lignes `Sessions` telles que l'émission les écrit

    p = aide.installer(tmp_path, entite, **surcharges)
    for nature, cible, valeurs in decisions:
        aide.ecrire_decision(p, nature, cible, valeurs)
    preparation = aide.preparer(p, aide.ics(seances))
    lignes: list[dict[str, Any]] = []
    registre: list[dict[str, Any]] = []
    for identifiant, n_facture in emises:
        b = aide.brouillon(preparation, identifiant)
        options = {"finale": True, **dict((pieces or {}).get(n_facture, {}))}
        aide.ecrire_piece(p, n_facture, identifiant=identifiant, empreinte=b.empreinte, brouillon_=b, **options)
        lignes += emission.lignes_sessions(b, n_facture, date_log=DATE_LOG)
        ligne = {"N° facture": n_facture, "École": b.ecole, "Période": "Décembre 2026",
                 "Date d'émission": b.date_emission, "Échéance": b.echeance, "Total HT": float(b.total_ht),
                 "Statut": "émise"}
        ligne.update((factures or {}).get(n_facture, {}))
        registre.append(ligne)
    aide.master_standard(p.racine, entite, sessions=[*lignes, *sessions_en_plus],
                         factures=[*registre, *factures_en_plus], **surcharges)
    return p


def ecrire_piece_copiee(p: config.Profil, n_facture: str, seances_: Iterable[SeanceFictive], *,
                        periode: tuple[date, date], modele: str = N_ABC) -> None:
    """Pièce finale fictive `<N°>`, copie de celle de `modele` : une ligne par séance (champs de la
    première ligne du modèle : école, clé tarif, heures, taux), période et mois remplacés."""
    b = copy.deepcopy(next(pc for pc in journal.pieces_emission(p) if pc.n_facture == modele).brouillon)
    gabarit = b["lignes"][0]
    b["lignes"] = [
        {**gabarit, "cle_seance": aide.cle(s), "uid": s.uid, "date": s.jour, "intitule": s.intitule,
         "debut": aide.seance_agenda(s).debut.isoformat(), "fin": aide.seance_agenda(s).fin.isoformat()}
        for s in seances_
    ]
    mois = f"{periode[0]:%Y-%m}"
    b.update(periode=[periode[0].isoformat(), periode[1].isoformat()], mois=mois, identifiant=f"{b['ecole']}-{mois}")
    aide.ecrire_piece(p, n_facture, identifiant=b["identifiant"], mois=mois, brouillon_=b, finale=True)


def contrats_abc() -> dict[str, Any]:
    """Surcharges du MASTER de T-PRP-02 : deux contrats pour ABC (« Une facture par contrat »),
    CT-0001 (Statistiques M1, 12,34 €/h) et CT-0002 (Économétrie M2, 23,45 €/h), et ECO sans contrat."""
    return {
        "regles": [regle("ABC", **{"N° de contrat": "CT-0001", "Une facture par contrat": "oui"}),
                   regle("ABC", **{"N° de contrat": "CT-0002", "Une facture par contrat": "oui"}),
                   regle("ECO")],
        "tarifs": [tarif("ABC", "Statistiques", "M1", 12.34, "CT-0001"), tarif("ABC", "Économétrie", "M2", 23.45, "CT-0002"),
                   tarif("ECO", "Économie", "L3", 45)],
        "correspondances": [correspondance("#ABC-M1-STATS", "code", "ABC", "Statistiques", "M1"),
                            correspondance(SEANCE_ECONO, "code", "ABC", "Économétrie", "M2"),
                            correspondance("Économie L3", "exact", "ECO", "Économie", "L3")],
    }


def entrees_detecter(p: config.Profil) -> dict[str, Any]:
    """Arguments de `detecter` lus sur le disque, sauf `seances` et `maintenant`."""
    from facturation import master, registre, sessions

    lu = master.lire_master(p.master)
    lignes, illisibles = sessions.lire_sessions(lu)
    assert not illisibles, illisibles  # garde : le jeu fictif se relit en entier
    return {"entite": p.entite, "pieces": journal.pieces_emission(p), "sessions": lignes, "master": lu,
            "registre": registre.lire_registre(lu)}


def seances(fictives: Iterable[SeanceFictive]) -> list:
    """`agenda.Seance` des séances fictives (heures de Paris)."""
    return [aide.seance_agenda(s) for s in fictives]


def detecter(p: config.Profil, agenda_apres: Iterable[SeanceFictive], *,
             maintenant: datetime = MAINTENANT_RECONTROLE, entrees: Mapping[str, Any] | None = None):
    """`apres_emission.detecter` sur l'état de `p` et l'agenda donné."""
    arguments = dict(entrees if entrees is not None else entrees_detecter(p))
    return ae().detecter(**arguments, seances=seances(agenda_apres), maintenant=maintenant)


# ──────────────────────────────────────────────────────────────────────
# Agendas modifiés
# ──────────────────────────────────────────────────────────────────────


def sans(*uids: str, base: Iterable[SeanceFictive] = SEANCES_EMISSION) -> list[SeanceFictive]:
    return [s for s in base if s.uid not in uids]


def remplacee(uid: str, nouvelle: SeanceFictive, *, base: Iterable[SeanceFictive] = SEANCES_EMISSION) -> list[SeanceFictive]:
    return [nouvelle if s.uid == uid else s for s in base]


def deplacee(uid: str, jour: str, *, debut: str | None = None, fin: str | None = None) -> SeanceFictive:
    """La séance standard `uid`, au jour (et aux heures) donnés, même UID."""
    s = standard(uid)
    return s._replace(jour=jour, debut=debut or s.debut, fin=fin or s.fin)


def ics_annule(seances_: Iterable[SeanceFictive], uid: str) -> bytes:
    """Contenu .ics fictif où l'événement `uid` est annulé (STATUS:CANCELLED)."""
    contenu = aide.ics(seances_)
    marque = f"UID:{uid}\r\n".encode()
    assert contenu.count(marque) == 1  # garde : l'annulation porte bien sur un événement
    return contenu.replace(marque, marque + b"STATUS:CANCELLED\r\n")


# ──────────────────────────────────────────────────────────────────────
# Lecture des signalements
# ──────────────────────────────────────────────────────────────────────


def _cle_de_champ(nom: str) -> str:
    texte = unicodedata.normalize("NFKD", str(nom))
    return "".join(c for c in texte if not unicodedata.combining(c)).casefold().strip()


def champ(donnees: Mapping[str, Any] | None, nom: str) -> str:
    """Valeur du champ `nom` d'un état `avant` / `apres`, sans tenir compte des accents ni de la casse
    du nom (« début » ou « debut ») : le contrat nomme les champs sans fixer leur graphie."""
    assert donnees, f"état vide : {donnees!r}"
    voulu = _cle_de_champ(nom)
    for cle, valeur in donnees.items():
        if _cle_de_champ(cle) == voulu:
            return str(valeur)
    raise AssertionError(f"champ « {nom} » absent de {dict(donnees)!r}")


def nombre(texte: str) -> Decimal:
    """Premier nombre d'un texte (« 3 », « 3.0 », « 2,5 », « 12,34 €/h »), en `Decimal`."""
    trouve = re.search(r"-?\d+(?:[.,]\d+)?", str(texte))
    assert trouve, f"aucun nombre dans {texte!r}"
    return Decimal(trouve.group(0).replace(",", "."))


def mentionne_jour(texte: str, jour: str) -> bool:
    """Le texte cite le jour « AAAA-MM-JJ », en ISO ou en JJ/MM/AAAA."""
    j = datetime.strptime(jour, "%Y-%m-%d").date()
    return j.isoformat() in str(texte) or f"{j:%d/%m/%Y}" in str(texte)


def heure(texte: str) -> str:
    """Heure « HH:MM » d'un texte (« 09:00 », « 9:00 », « 9h », « 9h30 », ISO complet)."""
    trouve = re.search(r"(?<!\d)(\d{1,2})(?::|h)(\d{2})?", str(texte).split("T")[-1])
    assert trouve, f"aucune heure dans {texte!r}"
    return f"{int(trouve.group(1)):02d}:{trouve.group(2) or '00'}"


def fichier_signalements(p: config.Profil) -> Path:
    return chemins.fichier_signalements(p)


def fichier_texte(p: config.Profil) -> Path:
    """`_sorties/signalements.txt` (§ 1.7)."""
    return chemins.fichier_signalements(p).with_name("signalements.txt")


def evenements(p: config.Profil, *types: str) -> list[dict[str, Any]]:
    """Événements de `signalements.jsonl`, de ces types s'il y en a."""
    return journal.lire_evenements(fichier_signalements(p), types=types or None)


def de_la_facture(signalements: Iterable[Any], n_facture: str) -> list[Any]:
    return [s for s in signalements if s.n_facture == n_facture]


def un_seul(signalements: Sequence[Any], n_facture: str | None = None) -> Any:
    """Le seul signalement de la liste (et de la facture `n_facture` si elle est donnée)."""
    assert len(signalements) == 1, signalements
    (s,) = signalements
    if n_facture is not None:
        assert s.n_facture == n_facture, s
    return s
