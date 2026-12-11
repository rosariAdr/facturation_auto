"""Commande `facturation taux` : les taux du MASTER, seule source des taux (F-67, ADR040).

    facturation taux [--json] [--exporter] [--profil CHEMIN]

Lit l'onglet `Tarifs` du MASTER, sans jamais y écrire, et affiche chaque taux avec ce qui le
qualifie (école, module, classe, clé tarif, unité, base HT, référence de contrat, notes). Avec
`--exporter`, écrit le même document que `--json` dans `<racine>/<ENTITE>/_sorties/taux/taux.json`,
de façon atomique : c'est le fichier que lisent les autres récapitulatifs (tâches dans le cloud, sur
Google Drive) au lieu de garder leur propre copie des taux. Format : `references/FORMAT_DECISIONS.md` § 9.

Codes de sortie : 0 si chaque taux se lit ; 3 si un taux est vide ou illisible (exporté à `null`,
jamais deviné) ; 1 si les taux ne peuvent pas être lus (MASTER introuvable ou illisible, onglet
`Tarifs` absent ou ignoré, racine dans un dépôt git) : rien n'est écrit.
"""

from __future__ import annotations

import argparse
import sys
from datetime import datetime
from pathlib import Path

from facturation.commandes import ERREUR, ETIQUETTES, charger_profil
from facturation.fichiers import masquer_secrets


def ajouter(sous) -> None:
    """Déclare `taux` dans les sous-commandes de `facturation`."""
    commande = sous.add_parser(
        "taux",
        help="Taux du MASTER (onglet Tarifs), et leur export pour les autres récapitulatifs",
        description=("Affiche les taux de l'onglet Tarifs du MASTER, sans rien y écrire. Avec --exporter, écrit "
                     "_sorties/taux/taux.json, la copie que lisent les autres récapitulatifs."),
    )
    commande.add_argument("--json", action="store_true", help="Sortie JSON (version_format 1)")
    commande.add_argument("--exporter", action="store_true",
                          help="Écrire _sorties/taux/taux.json (écriture atomique ; le MASTER n'est pas modifié)")
    commande.add_argument("--profil", type=Path, default=None, help="Profil à utiliser (défaut : emplacement standard)")
    commande.set_defaults(func=_rates)


def _rates(args: argparse.Namespace) -> int:
    profil = charger_profil(args.profil)
    if profil is None:
        return 1

    from facturation import __version__, master, rates, sorties_json

    maintenant = datetime.now().astimezone()
    try:
        if args.exporter:
            fichier, export = rates.refresh_export(profil, now=maintenant)
        else:
            fichier, export = None, rates.read_rates(profil)
    except (ValueError, OSError, master.MasterVerrouille) as exc:
        message = f"Taux — {masquer_secrets(str(exc))}"
        print(f"{ETIQUETTES[ERREUR]}{message}", file=sys.stderr)
        if args.json:
            return sorties_json.erreur("taux", profil.entite, message)
        return 1
    code = rates.exit_code(export)
    if args.json:
        return sorties_json.sortir("taux", profil.entite, code, **rates.export_fields(
            export, exported_at=maintenant, version=__version__, fichier=fichier))
    for ligne in rates.text_lines(export, fichier=fichier):
        print(masquer_secrets(ligne))
    return code
