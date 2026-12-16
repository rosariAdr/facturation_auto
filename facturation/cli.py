"""cli.py — Commande `facturation`.

Lot 0 :
    facturation profil chemin                      # où le profil est cherché
    facturation profil init --nom … --entite … --racine …
    facturation profil verifier [--profil CHEMIN]
    facturation profil agenda [--profil CHEMIN]    # enregistre l'adresse iCal secrète

Lot 1 :
    facturation agenda lire --mois AAAA-MM [--profil CHEMIN] [--fichier AGENDA.ics]
    facturation preparer [--mois AAAA-MM] [--ecoles ABC,ECO] [--fichier AGENDA.ics]   # F-16a
    facturation apercu [--mois AAAA-MM] [--facture ID|F<n>] [--ouvrir]   # F-16a, lecture seule
    facturation audit [--mois AAAA-MM | --du JJ/MM/AAAA --au JJ/MM/AAAA] [--ecoles ABC,ECO]   # F-19
    facturation registre [--ecole X] [--mois AAAA-MM] [--echues] [--trous]   # F-25
    facturation registre initialiser | envoyee | payee | note | manquant …   # F-25, écritures
    facturation classer [--mois AAAA-MM]                # F-16b, créneau par créneau
    facturation corriger (--exclure S<n> --raison … | --inclure S<n>|F<n> | --bon-commande F<n>=REF | --annuler DEC_ID)   # F-16b
    facturation valider [--mois AAAA-MM] [--facture ID|F<n> (--oui --empreinte X | --non | --corriger --commentaire …)] [--fichier AGENDA.ics]   # F-17
    facturation emettre [--mois AAAA-MM] [--facture ID …] [--sans-recontrole] [--dry-run] [--oui]   # F-17, avec reprise
    facturation emettre --abandonner N° --raison … | --refaire-onglet N°   # F-17
    facturation etat [--mois AAAA-MM]   # F-17, lecture seule
    facturation recontroler [--mois AAAA-MM | --du … --au …] [--fichier AGENDA.ics]   # F-23, sans rien modifier
    facturation signalements [--tous] | signalements traiter ID --suite …   # F-23
    facturation tache installer | desinstaller | etat | executer [--simuler --date JJ/MM/AAAA]   # F-20
    facturation decisions appliquer FICHIER.json [--dry-run | --oui] [--json] | decisions journal [--mois AAAA-MM]   # F-61
    (--json, F-61 : preparer, apercu, classer, registre, signalements ; voir references/FORMAT_DECISIONS.md)
    facturation suivi [--mois AAAA-MM] [--ouvrir] [--fichier AGENDA.ics]   # F-35, page HTML, lecture seule
    facturation brouillons [--mois AAAA-MM] [--relances] [--json]   # F-32, F-66, brouillons de mail, rien n'est envoyé
    facturation rejouer figer --mois AAAA-MM [--remplacer] | rejouer --mois AAAA-MM [--decisions F] [--fichier AGENDA.ics]   # F-64, rejeu sur copie
    facturation taux [--json] [--exporter]   # F-67, taux du MASTER, export _sorties/taux/taux.json
    facturation registre --notion   # F-68, lignes de la base Notion « Registre des factures » (JSON)
    facturation regles proposer --fichier F.json [--dry-run | --oui] [--seuil 0.90] [--mois AAAA-MM] [--agenda AGENDA.ics] [--json]   # F-60, F-63
    facturation interface --mois AAAA-MM (--json | --html) [--decisions F.json] | interface clics --fichier C.json   # F-80, lecture seule
Toutes acceptent `--profil CHEMIN`.

`preparer` écrit les brouillons et les aperçus sous `_sorties/<AAAA-MM>/`, `audit` son rapport
sous `_sorties/audits/` : ni l'une ni l'autre n'écrit dans le MASTER. Les actions de `registre`
écrivent l'onglet `Factures` du MASTER, après validation (« oui » ou `--oui`), avec sauvegarde et
verrou. `classer` et `corriger` écrivent leurs décisions au journal du mois ; seule une règle gardée
écrit le MASTER (onglet `Correspondances`, sauvegarde et verrou). `valider` écrit ses décisions au journal
du mois ; `emettre` écrit le classeur de l'école, les onglets `Sessions` et `Factures` du MASTER et le PDF,
sous verrou et avec sauvegardes, et n'envoie rien.

Répartition (P-0b) : chaque sous-commande vit dans un module de `facturation.commandes` qui
expose `ajouter(sous)` ; `_COMMANDES` les liste, un par ligne (ajouter en fin de liste), et
`main` appelle la fonction que l'analyseur a retenue (`args.func`).
"""

from __future__ import annotations

import argparse
import sys

from facturation import __version__
from facturation.commandes import agenda, classer, preparer, profil
from facturation.commandes import audit
from facturation.commandes import registre
from facturation.commandes import emettre
from facturation.commandes import signalements
from facturation.commandes import tache
from facturation.commandes import decisions
from facturation.commandes import suivi
from facturation.commandes import brouillons
from facturation.commandes import rejouer
from facturation.commandes import rates
from facturation.commandes import rules
from facturation.commandes import interface

_COMMANDES = [
    profil,
    agenda,
    preparer,
    audit,
    registre,
    classer,
    emettre,
    signalements,
    tache,
    decisions,
    suivi,
    brouillons,
    rejouer,
    rates,
    rules,
    interface,
]


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="facturation",
        description="Factures mensuelles à partir de l'agenda de cours.",
    )
    parser.add_argument("--version", action="version", version=f"facturation {__version__}")
    sous = parser.add_subparsers(dest="commande", required=True)
    for module in _COMMANDES:
        module.ajouter(sous)
    return parser


def main(argv: list[str] | None = None) -> int:
    # Une console Windows redirigée (tâche planifiée) peut ne pas être en UTF-8.
    for flux in (sys.stdout, sys.stderr):
        if hasattr(flux, "reconfigure"):
            flux.reconfigure(errors="replace")
    args = _parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
