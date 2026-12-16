"""Commande `facturation interface` : interface de validation du mois (F-80).

    facturation interface --mois AAAA-MM (--json | --html) [--decisions FICHIER.json] [--profil CHEMIN]
    facturation interface clics --fichier CLICS.json --mois AAAA-MM [--sortie DECISIONS.json] [--profil CHEMIN]

`--json` rend en un seul objet ce que montre la page : bandeau, factures (blocages traduits),
créneaux à classer, questions. `--html` écrit la page autonome `_sorties/<AAAA-MM>/interface.html`
(jamais dans le dépôt) et affiche son chemin. Lecture seule : rien n'est écrit dans le MASTER, les
classeurs ni le journal ; seul `--html` écrit sa page sous `_sorties/`.

`clics` transforme les clics relus de la base de l'Artifact en fichier de décisions (écrit seulement
avec `--sortie`) et en validations à faire, chacune avec l'empreinte vue (`interface.clics_vers_decisions`).

Codes : 0 ; 1 sans préparation du mois, pour un MASTER, un journal, un fichier de décisions ou de
clics illisibles ; 2 pour une erreur d'usage.

Décidé (F-80) : les questions viennent d'un fichier de décisions passé par `--decisions` (aucun
emplacement fixe n'existe) ; sans lui, la liste est vide. Une facture est « prête » quand elle n'a
aucun blocage et attend une validation (à valider, à revalider).
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from facturation import chemins
from facturation.commandes import ERREUR, ETIQUETTES, argument_mois, charger_profil, mois_par_defaut

_AIDE_PROFIL = "Profil à utiliser (défaut : emplacement standard)"


def ajouter(sous) -> None:
    """Déclare `interface` dans les sous-commandes de `facturation`."""
    p = sous.add_parser("interface", help="Interface de validation du mois (JSON, page HTML, retour des clics)")
    p.add_argument("action", nargs="?", choices=["clics"], help="clics : transformer les clics relus en décisions")
    p.add_argument("--mois", type=argument_mois, default=None, help="Mois préparé, AAAA-MM")
    sortie = p.add_mutually_exclusive_group()
    sortie.add_argument("--json", action="store_true", help="Données de la page, en JSON")
    sortie.add_argument("--html", action="store_true", help="Écrire la page sous _sorties/<AAAA-MM>/")
    p.add_argument("--decisions", type=Path, default=None, help="Fichier de décisions du mois (questions < 0,90)")
    p.add_argument("--fichier", type=Path, default=None, help="clics : fichier JSON des clics relus")
    p.add_argument("--sortie", type=Path, default=None, help="clics : où écrire le fichier de décisions")
    p.add_argument("--profil", type=Path, default=None, help=_AIDE_PROFIL)
    p.set_defaults(func=_interface, analyseur=p)


def _echec(profil, message: str, code: int = 1) -> int:
    from facturation import sorties_json
    from facturation.fichiers import masquer_secrets

    print(f"{ETIQUETTES[ERREUR]}{masquer_secrets(message)}", file=sys.stderr)
    return sorties_json.erreur("interface", profil.entite, message, code)


def document(profil, mois: str, fichier_decisions: Path | None = None) -> dict:
    """Le document `interface --json` (enveloppe comprise, masqué).

    Raises:
        ValueError, OSError, MasterVerrouille, FichierRefuse : préparation absente ou illisible,
            MASTER, journal ou fichier de décisions illisibles.
    """
    from facturation import decisions as D
    from facturation import fichier_decisions as FD
    from facturation import interface, master, sorties_json
    from facturation import preparation as prp

    preparation = prp.lire_preparation(profil, mois)
    if preparation is None:
        raise ValueError(f"aucune préparation pour ce mois : lancez `facturation preparer --mois {mois}`")
    etats = prp.etats_de_validation(profil, preparation)
    lu = master.lire_master(profil.master)
    questions = FD.questions(preparation, lu, D.decisions_actives(profil, mois))
    a_demander = []
    if fichier_decisions is not None:
        examen = FD.examiner(profil, FD.lire_fichier(fichier_decisions), preparation, lu,
                             maintenant=datetime.now(ZoneInfo(profil.fuseau)), poste=master.poste_courant())
        a_demander = examen.a_demander
    donnees = interface.donnees(preparation, etats=etats, questions_moteur=questions, a_demander=a_demander)
    return sorties_json.document("interface", profil.entite, 0, **donnees)


def _interface(args: argparse.Namespace) -> int:
    from facturation import fichier_decisions as FD
    from facturation import fichiers, interface, master, sorties_json

    if args.action == "clics":
        if args.fichier is None:
            args.analyseur.error("interface clics exige --fichier CLICS.json")
    elif not (args.json or args.html):
        args.analyseur.error("indiquez --json ou --html")
    profil = charger_profil(args.profil)
    if profil is None:
        return 1
    mois = args.mois or mois_par_defaut(profil, date.today())
    if args.action == "clics":
        return _clics(args, profil, mois)
    try:
        doc = document(profil, mois, args.decisions)
    except FD.FichierRefuse as exc:
        return _echec(profil, f"Décisions — {exc}")
    except (ValueError, OSError, master.MasterVerrouille) as exc:
        return _echec(profil, f"Interface — {exc}")
    if args.json:
        sorties_json.ecrire(doc)
        return 0
    chemins.refuser_racine_dans_un_depot(profil.racine)
    chemin = chemins.dossier_mois(profil, mois) / interface.NOM_PAGE
    fichiers.ecrire_texte_atomique(chemin, interface.page_html(doc))
    print(f"Page : {chemin}")
    return 0


def _clics(args: argparse.Namespace, profil, mois: str) -> int:
    from facturation import fichiers, interface, sorties_json
    from facturation import preparation as prp

    try:
        preparation = prp.lire_preparation(profil, mois)
        if preparation is None:
            raise ValueError(f"aucune préparation pour ce mois : lancez `facturation preparer --mois {mois}`")
        clics = json.loads(args.fichier.read_text(encoding="utf-8"))
        if isinstance(clics, dict):
            clics = clics.get("clics", [])
        if not isinstance(clics, list):
            raise interface.ClicsRefuses("une liste de clics est attendue")
        resultat = interface.clics_vers_decisions(clics, preparation, profil.entite)
    except (ValueError, OSError) as exc:
        return _echec(profil, f"Clics — {exc}")
    if args.sortie is not None and resultat["fichier_decisions"] is not None:
        fichiers.ecrire_json_atomique(args.sortie, resultat["fichier_decisions"])
        resultat["sortie"] = args.sortie
    return sorties_json.sortir("interface", profil.entite, 0, mois=mois, **resultat)
