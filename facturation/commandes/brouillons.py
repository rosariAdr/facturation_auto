"""Commande `facturation brouillons` : brouillons de mail des factures et relances (F-32, F-66).

    facturation brouillons [--mois AAAA-MM] [--relances] [--json] [--profil CHEMIN]

Sans `--relances` : un brouillon par facture émise du mois et pas encore notée envoyée au registre
(destinataires de l'onglet `Écoles`, objet, corps, PDF émis, canal d'envoi de la règle de l'école).
Avec `--relances` : une relance par facture envoyée, non payée, échue depuis 30 jours (niveau 1) ou
45 jours (niveau 2), sur tout le registre.

La commande ne parle pas à Gmail et **n'envoie rien** (ADR037, ADR040) : elle prépare les brouillons,
que le LLM crée ensuite dans Gmail, en brouillon seulement. Elle n'écrit rien dans le MASTER ; elle
écrit `_sorties/<AAAA-MM>/brouillons.json` (ou `relances.json`), le même document que `--json`.

Codes de sortie : 0 si chaque brouillon est prêt (ou « pas de mail »), 3 si l'un est bloqué
(adresse absente, PDF à vérifier…), 1 en cas d'erreur (profil, MASTER, registre illisible).

Décidé (F-66) : avec `--relances`, `--mois` (défaut : le mois du jour) ne choisit que le dossier
du fichier `relances.json` ; toutes les factures du registre sont examinées.
"""

from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

from facturation.commandes import ERREUR, ETIQUETTES, argument_mois, charger_profil, entete, mois_par_defaut
from facturation.fichiers import masquer_secrets


def ajouter(sous) -> None:
    """Déclare `brouillons` dans les sous-commandes de `facturation`."""
    commande = sous.add_parser(
        "brouillons",
        help="Brouillons de mail des factures émises, ou relances de paiement (rien n'est envoyé)",
        description=(
            "Prépare les brouillons de mail des factures émises du mois, ou avec --relances les relances des "
            "factures échues depuis 30 ou 45 jours. Rien n'est envoyé ni écrit dans le MASTER."
        ),
    )
    commande.add_argument("--mois", type=argument_mois, default=None, help="Mois des factures (AAAA-MM)")
    commande.add_argument("--relances", action="store_true",
                          help="Relances de paiement (30 jours et plus après l'échéance) au lieu des factures")
    commande.add_argument("--json", action="store_true", help="Sortie JSON (version_format 1) pour le pilote LLM")
    commande.add_argument("--profil", type=Path, default=None, help="Profil à utiliser (défaut : emplacement standard)")
    commande.set_defaults(func=_brouillons)


def _brouillons(args: argparse.Namespace) -> int:
    profil = charger_profil(args.profil)
    if profil is None:
        return 1

    from facturation import brouillons, chemins, master, sorties_json
    from facturation import pcf_format as fmt

    aujourd_hui = date.today()
    vue = "relances" if args.relances else "factures"
    if args.mois:
        mois = args.mois
    elif args.relances:
        mois = f"{aujourd_hui.year}-{aujourd_hui.month:02d}"
    else:
        mois = mois_par_defaut(profil, aujourd_hui)

    fmt.set_data_root(profil.racine)
    try:
        chemins.refuser_racine_dans_un_depot(profil.racine)
        liste = (brouillons.relances(profil, aujourd_hui=aujourd_hui) if args.relances
                 else brouillons.brouillons_factures(profil, mois))
        chemin = brouillons.chemin_fichier(profil, mois, vue)
        code = brouillons.code_de_sortie(liste)
        document = sorties_json.document("brouillons", profil.entite, code, **brouillons.champs_json(
            liste, vue=vue, mois=mois, aujourd_hui=aujourd_hui, fichier=chemin))
        for brouillon, b in zip(document["brouillons"], liste):   # texte du mail à créer : jamais masqué
            brouillon.update(objet=b.objet, corps=b.corps)
        brouillons.ecrire_fichier(chemin, document)
    except (ValueError, OSError, master.MasterVerrouille) as exc:
        message = f"Brouillons — {masquer_secrets(str(exc))}"
        print(f"{ETIQUETTES[ERREUR]}{message}", file=sys.stderr)
        if args.json:
            return sorties_json.erreur("brouillons", profil.entite, message)
        return 1

    if args.json:
        sorties_json.ecrire(document)
        return code
    print(entete(profil, mois))
    print("\n".join(brouillons.texte(liste, vue=vue, fichier=chemin)))
    return code
