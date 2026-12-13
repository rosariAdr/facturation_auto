"""Commande `facturation regles` : règles du MASTER proposées par un LLM à partir des pièces (F-60, F-63).

    facturation regles proposer --fichier F.json [--dry-run | --oui] [--seuil 0.90] [--mois AAAA-MM]
                                [--agenda AGENDA.ics] [--json] [--profil CHEMIN]

`proposer` lit un fichier de règles proposées (`references/FORMAT_DECISIONS.md` § 11), le contrôle
(onglets et colonnes du schéma, clés existantes pour une modification, aucune valeur bancaire,
pièce source exigée et valeurs citées dans son extrait), puis l'essaie sur une copie de travail hors
dépôt : le mois y est préparé avant et après chaque proposition, et chaque brouillon dit si un
montant change. Par défaut, c'est le mois des brouillons en cours (`mois_controle`) : le mois suivant
celui de `mois_par_defaut` s'il est déjà préparé, sinon celui-là. Détail : `facturation/proposed_rules.py`.

- `--dry-run` : l'aperçu seulement ; rien n'est écrit, ni au MASTER ni dans la racine.
- `--oui` : écrit au vrai MASTER, sans question, les propositions de confiance ≥ seuil, qui ne
  reviennent pas toujours à Adrian (taux ou montant existant modifié, taux tiré d'une autre pièce qu'un
  contrat ou un bon de commande, montant de devis, conflit de pièces ; ADR042) et dont l'aperçu ne change
  aucun montant ; sauvegarde datée, verrou, relecture ; un événement `regle_proposee` par ligne
  écrite au journal des écritures, avec sa pièce.
- sans l'un ni l'autre : l'aperçu, puis la question « oui » / « non ».

Codes : 0 tout est appliqué (ou applicable, avec `--dry-run`) ; 7 (`TO_ASK`) des propositions sont à
demander à Adrian (les autres sont appliquées, sauf `--dry-run`) ; 1 fichier ou proposition refusés,
aperçu sur copie impossible, réponse autre que « oui », ou erreur : rien n'est écrit ; 2 erreur
d'usage (`--json` sans `--dry-run` ni `--oui`, seuil sous 0,90), ou MASTER écrit mais contrôle ou
journal en échec (le message cite la sauvegarde ; ne pas relancer avant d'avoir vérifié).

Décidé (F-60, F-63) : le code 7 est nouveau, distinct de 3 (« À FAIRE »), 4 (décisions à demander),
5 et 6 (rejeu) ; une seule proposition refusée bloque tout le fichier, comme pour les décisions.
"""

from __future__ import annotations

import argparse
import sys
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from facturation.commandes import ERREUR, ETIQUETTES, argument_mois, charger_profil, demander, entete, mois_par_defaut
from facturation.fichiers import ClasseurVerrouille, masquer_secrets

TO_ASK = 7
_AIDE_PROFIL = "Profil à utiliser (défaut : emplacement standard)"


def _threshold(texte: str) -> float:
    from facturation.proposed_rules import DEFAULT_THRESHOLD

    try:
        valeur = float(texte.replace(",", "."))
    except ValueError:
        raise argparse.ArgumentTypeError(f"seuil {texte!r} illisible (nombre de 0,90 à 1)") from None
    if not DEFAULT_THRESHOLD <= valeur <= 1:
        raise argparse.ArgumentTypeError(f"seuil {texte} hors de [0,90 ; 1] : il ne descend jamais sous 0,90 (ADR040)")
    return valeur


def ajouter(sous) -> None:
    """Déclare `regles` et son action `proposer` dans les sous-commandes de `facturation`."""
    regles = sous.add_parser("regles", help="Règles du MASTER proposées à partir des pièces (F-60, F-63)")
    actions = regles.add_subparsers(dest="action", metavar="ACTION", required=True)
    proposer = actions.add_parser(
        "proposer", help="Contrôler un fichier de règles proposées, l'essayer sur copie, puis l'écrire au MASTER",
        description="Aperçu sur une copie hors dépôt ; n'écrit au MASTER que ce qui ne change aucun montant.",
    )
    proposer.add_argument("--fichier", type=Path, required=True, metavar="F", help="Fichier de règles proposées (JSON)")
    proposer.add_argument("--dry-run", dest="dry_run", action="store_true", help="Aperçu seulement, rien n'est écrit")
    proposer.add_argument("--oui", action="store_true", help="Écrire sans poser la question (accord donné d'avance)")
    proposer.add_argument("--seuil", type=_threshold, default=None, help="Seuil de confiance (0,90 à 1, défaut 0,90)")
    proposer.add_argument("--mois", type=argument_mois, default=None,
                          help="Mois préparé pour l'aperçu (défaut : celui des brouillons en cours)")
    proposer.add_argument("--agenda", type=Path, default=None, metavar="AGENDA.ics",
                          help="Lire un fichier .ics local au lieu de télécharger l'agenda")
    proposer.add_argument("--json", action="store_true", help="Sortie JSON (avec --dry-run ou --oui)")
    proposer.add_argument("--profil", type=Path, default=None, help=_AIDE_PROFIL)
    proposer.set_defaults(func=_proposer, analyseur=proposer)


def mois_controle(profil, aujourd_hui) -> str:
    """Mois préparé pour l'aperçu quand `--mois` manque : celui des brouillons en cours.

    Avant le jour de lancement du profil, `mois_par_defaut` rend le mois précédent, souvent déjà émis :
    son aperçu ne contrôlerait aucun brouillon en cours (constat du 13/12/2026, une adresse écrite au
    MASTER avec le contrôle des montants porté sur novembre). Le mois suivant est donc retenu dès qu'il
    a sa préparation (`_sorties/<AAAA-MM>/preparation.json`).
    """
    from facturation import chemins
    from facturation.preparation import NOM_PREPARATION

    mois = mois_par_defaut(profil, aujourd_hui)
    suivant = chemins.mois_suivant(mois)
    return suivant if (chemins.dossier_mois(profil, suivant) / NOM_PREPARATION).is_file() else mois


def _erreur(message: str) -> None:
    print(f"{ETIQUETTES[ERREUR]}{masquer_secrets(message)}", file=sys.stderr)


def _ligne(r) -> str:
    p = r.proposal
    cle = f" [{', '.join(f'{c} = {v}' for c, v in p.key.items())}]" if p.key else ""
    quoi = ", ".join(f"{c} = {v}" for c, v in p.values.items())
    s = p.source
    confiance = f"{p.confidence:.2f}".replace(".", ",")
    return (f"{p.id} — {p.sheet}, {p.action}{cle} : {quoi} — pièce : {s.get('type')} {s.get('reference')} du "
            f"{s.get('date')} — confiance {confiance} — modèle {p.model}")


def _proposer(args: argparse.Namespace) -> int:
    from facturation import master, sorties_json
    from facturation import proposed_rules as PR

    if args.json and not (args.dry_run or args.oui):
        args.analyseur.error("--json exige --dry-run (aperçu) ou --oui (accord donné d'avance)")
    if args.dry_run and args.oui:
        args.analyseur.error("--dry-run et --oui ne vont pas ensemble")
    seuil = args.seuil if args.seuil is not None else PR.DEFAULT_THRESHOLD
    profil = charger_profil(args.profil)
    if profil is None:
        return 1
    maintenant = datetime.now(ZoneInfo(profil.fuseau))
    mois = args.mois or mois_controle(profil, maintenant.date())
    rapport: dict[str, Any] = {"action": "proposer", "fichier": args.fichier, "mois": mois, "dry_run": args.dry_run,
                               "seuil_confiance": seuil}

    def echec(message: str, code: int = 1, **plus: Any) -> int:
        _erreur(message)
        if args.json:
            return sorties_json.sortir("regles", profil.entite, code, **rapport, erreur=message, **plus)
        return code

    if not args.json:
        print(entete(profil, mois))
    contenu = None
    if args.agenda is not None:
        try:
            contenu = args.agenda.read_bytes()
        except OSError as exc:
            return echec(f"Agenda — impossible de lire {args.agenda} : {exc.strerror or exc}")
    try:
        lu = master.lire_master(profil.master)
        document = PR.read_file(args.fichier, secrets=PR.emitter_secrets(lu, profil.entite))
        reviews = PR.examine(profil, document, threshold=seuil)
    except PR.ProposalFileRefused as exc:
        return echec(str(exc), motifs=exc.motifs)
    except (ValueError, OSError, master.MasterVerrouille) as exc:
        return echec(f"Règles proposées — {exc}")
    simulation = None
    if not any(r.status == PR.REFUSED for r in reviews):
        try:
            simulation = PR.simulate(profil, reviews, mois, contenu_ics=contenu, maintenant=maintenant,
                                     threshold=seuil)
        except PR.SimulationImpossible as exc:
            return echec(f"Aperçu sur copie — {exc}")
    a_appliquer = [r for r in reviews if r.status == PR.TO_APPLY]
    a_demander = [r for r in reviews if r.status == PR.TO_ASK]
    refusees = [r for r in reviews if r.status == PR.REFUSED]

    def remplir() -> None:
        rapport.update({
            "master_empreinte": simulation.master_fingerprint if simulation else None,
            "propositions": [r.en_json() for r in reviews],
            "a_appliquer": [r.proposal.id for r in reviews if r.status == PR.TO_APPLY],
            "a_demander": [r.proposal.id for r in a_demander],
            "refusees": [{"id": r.proposal.id, "motif": r.refusal} for r in refusees],
            "appliquees": [r.proposal.id for r in reviews if r.status == PR.APPLIED],
            "apercu": {"brouillons": [c.en_json() for c in simulation.drafts] if simulation else [],
                       "erreur": simulation.all_error if simulation else None,
                       "montant_change": any(c.amount_changed for c in simulation.drafts) if simulation else None},
            "questions": PR.questions_for_adrian(reviews),
        })

    if not args.json:
        seuil_texte = f"{seuil:.2f}".replace(".", ",")
        print(f"Fichier de règles proposées : {args.fichier} — {len(reviews)} proposition(s), seuil de confiance "
              f"{seuil_texte}")
        if simulation is not None:
            print(f"Aperçu sur copie ({mois}), tout appliqué :")
            if simulation.all_error:
                print(f"  préparation impossible : {simulation.all_error}")
            for c in simulation.drafts:
                etat = "MONTANT CHANGÉ" if c.amount_changed else "montant inchangé"
                autres = f" ({' ; '.join(c.other_changes)})" if c.other_changes else ""
                print(f"  {c.identifier} : {etat} — {c.total_before} → {c.total_after}{autres}")
        for titre, elements in (("À APPLIQUER", [_ligne(r) for r in a_appliquer]),
                                ("À DEMANDER À ADRIAN", [f"{_ligne(r)}\n     motif : {' ; '.join(r.reasons)}"
                                                         for r in a_demander]),
                                ("REFUSÉES", [f"{_ligne(r)}\n     motif : {r.refusal}" for r in refusees])):
            print(f"{titre} : {len(elements)}")
            for element in elements:
                print(masquer_secrets(f"  {element}"))
    if refusees:
        remplir()
        return echec(f"Règles proposées — {len(refusees)} proposition(s) refusée(s) : rien n'est écrit ; corrigez le "
                     "fichier, puis relancez")
    code_final = TO_ASK if a_demander else 0
    if args.dry_run or not a_appliquer:
        remplir()
        if not args.json:
            print("Aperçu seulement (--dry-run) : rien n'est écrit." if args.dry_run else
                  "Aucune proposition à appliquer : rien n'est écrit.")
            _questions(PR.questions_for_adrian(reviews))
        return sorties_json.sortir("regles", profil.entite, code_final, **rapport) if args.json else code_final
    if not args.oui:
        reponse = demander(f"Écrire ces {len(a_appliquer)} proposition(s) au MASTER (sauvegarde datée avant) ?",
                           ("oui", "non"))
        if reponse != "oui":
            print("Rien n'est écrit.")
            return 1
    try:
        sauvegarde = PR.write_to_master(profil, reviews, expected_fingerprint=simulation.master_fingerprint,
                                        today=maintenant.date())
    except PR.WriteNotConform as exc:   # le MASTER est écrit : pas le code 1, qui dit « rien n'est écrit »
        rapport["sauvegarde"] = exc.backup
        remplir()
        return echec(f"Règles proposées — {exc}", code=2)
    except (PR.WriteRefused, master.MasterVerrouille, ClasseurVerrouille, ValueError, OSError) as exc:
        remplir()
        return echec(f"Règles proposées — {exc}")
    rapport["sauvegarde"] = sauvegarde
    remplir()
    if args.json:
        return sorties_json.sortir("regles", profil.entite, code_final, **rapport)
    ecrites = [r.proposal.id for r in reviews if r.status == PR.APPLIED]
    print(f"{len(ecrites)} proposition(s) écrite(s) au MASTER : {', '.join(ecrites)}. Sauvegarde d'avant : {sauvegarde}")
    _questions(PR.questions_for_adrian(reviews))
    print(f"Relancez `facturation preparer --mois {mois}` pour mettre les aperçus à jour.")
    return code_final


def _questions(questions: list[str]) -> None:
    if questions:
        print(f"Questions pour Adrian ({len(questions)}), à poser en une fois :")
        for q in questions:
            print(masquer_secrets(f"  - {q}"))
