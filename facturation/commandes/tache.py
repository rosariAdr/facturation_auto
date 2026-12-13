"""Commande `facturation tache` : tâche planifiée de Windows, préparation le 20 et rappels (F-20).

    facturation tache installer [--oui] [--profil CHEMIN]
    facturation tache desinstaller [--oui] [--profil CHEMIN]
    facturation tache etat [--profil CHEMIN]
    facturation tache executer [--simuler [--date JJ/MM/AAAA]] [--profil CHEMIN]

`installer` et `desinstaller` montrent ce qui va changer, puis demandent « oui » (ou `--oui`).
`executer` est la commande lancée par la tâche : elle rend le code de l'exécution (0, 1 ou 3,
§ 1.6). Avec `--simuler`, elle affiche les actions du jour (ou de `--date`) sans rien exécuter,
notifier ni journaliser, et rend 0.
"""

from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

from facturation.commandes import ERREUR, ETIQUETTES, argument_date, charger_profil, demander
from facturation.fichiers import masquer_secrets


def ajouter(sous) -> None:
    """Déclare `tache` et ses actions dans les sous-commandes de `facturation`."""
    tache = sous.add_parser("tache", help="Tâche planifiée de Windows : préparation le 20 et rappels de validation")
    actions = tache.add_subparsers(dest="action", required=True)

    installer = actions.add_parser("installer", help="Installer (ou remplacer) la tâche planifiée de l'entité")
    installer.add_argument("--oui", action="store_true", help="Installer sans poser la question")
    desinstaller = actions.add_parser("desinstaller", help="Supprimer la tâche planifiée de l'entité")
    desinstaller.add_argument("--oui", action="store_true", help="Supprimer sans poser la question")
    etat = actions.add_parser("etat", help="Afficher l'état de la tâche planifiée")
    executer = actions.add_parser("executer", help="Exécution de la tâche (commande lancée par le Planificateur)")
    executer.add_argument("--simuler", action="store_true", help="Afficher les actions sans rien exécuter")
    executer.add_argument("--date", type=argument_date, default=None, help="Jour simulé (JJ/MM/AAAA), avec --simuler")
    for analyseur, fonction in ((installer, _installer), (desinstaller, _desinstaller), (etat, _etat),
                                (executer, _executer)):
        analyseur.add_argument("--profil", type=Path, default=None, help="Profil à utiliser (défaut : emplacement standard)")
        analyseur.set_defaults(func=fonction, analyseur_tache=analyseur)


def _erreur(exc: BaseException | str) -> int:
    print(f"{ETIQUETTES[ERREUR]}Tâche planifiée — {masquer_secrets(str(exc))}", file=sys.stderr)
    return 1


def _installer(args: argparse.Namespace) -> int:
    from facturation import planification

    profil = charger_profil(args.profil)
    if profil is None:
        return 1
    try:
        if not args.oui:
            print(planification.apercu_installation(profil))
            if demander("Installer cette tâche ?", ("oui", "non")) != "oui":
                print("Rien n'a été installé.")
                return 1
        print(planification.installer(profil, confirme=True))
    except (planification.PlanificationImpossible, ValueError, OSError) as exc:
        return _erreur(exc)
    return 0


def _desinstaller(args: argparse.Namespace) -> int:
    from facturation import planification

    profil = charger_profil(args.profil)
    if profil is None:
        return 1
    nom = planification.NOM_TACHE.format(entite=profil.entite)
    try:
        if not args.oui and demander(f"Supprimer la tâche « {nom} » ?", ("oui", "non")) != "oui":
            print("Rien n'a été supprimé.")
            return 1
        planification.desinstaller(profil, confirme=True)
    except (planification.PlanificationImpossible, ValueError, OSError) as exc:
        return _erreur(exc)
    print(f"Tâche « {nom} » supprimée.")
    return 0


def _etat(args: argparse.Namespace) -> int:
    from facturation import planification

    profil = charger_profil(args.profil)
    if profil is None:
        return 1
    try:
        etat = planification.etat_tache(profil)
    except (planification.PlanificationImpossible, OSError) as exc:
        return _erreur(exc)
    for cle, valeur in etat.items():
        print(f"{cle} : {valeur}")
    return 0


def _executer(args: argparse.Namespace) -> int:
    from facturation import planification

    if args.date is not None and not args.simuler:
        args.analyseur_tache.error("--date s'emploie avec --simuler")
    if not args.simuler:
        resultat = planification.executer_tache(args.profil)
        for action in resultat.actions:
            print(f"{action.nature} {action.mois} ({action.motif})")
        if resultat.erreur:
            _erreur(resultat.erreur)
        return resultat.code
    profil = charger_profil(args.profil)
    if profil is None:
        return 1
    jour = args.date or date.today()
    try:
        actions = planification.actions_prevues(profil, aujourd_hui=jour)
    except Exception as exc:  # noqa: BLE001 — MASTER, règles ou journal illisibles
        return _erreur(exc)
    print(f"Simulation du {jour:%d/%m/%Y} — entité {profil.entite} (rien n'est exécuté, notifié ni journalisé)")
    for action in actions:
        print(f"  {action.nature} {action.mois} ({action.motif})")
    if not actions:
        print("  aucune action")
    return 0
