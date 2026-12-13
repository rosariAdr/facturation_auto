"""Commandes `facturation preparer` et `facturation apercu` : préparation du mois (F-16a).

    facturation preparer [--mois AAAA-MM] [--ecoles ABC,ECO] [--fichier AGENDA.ics] [--profil CHEMIN]
    facturation apercu [--mois AAAA-MM] [--facture ID|F<n>] [--ouvrir] [--profil CHEMIN]

`preparer` lit l'agenda et le MASTER, écrit les brouillons et les aperçus sous
`_sorties/<AAAA-MM>/` (jamais dans le MASTER), puis affiche l'aperçu global et le dossier.
Codes : 3 si une facture est à valider, à revalider, à corriger ou bloquée, si un créneau est à
classer, ou plus généralement tant que « À FAIRE » demande une action (§ 1.6) ; 0 sinon ; 1 si la
préparation est impossible ou le profil invalide ; 2 pour `--ecoles` sans aucun code.

`apercu` relit `preparation.json` et le journal du mois, sans relire l'agenda ni rien écrire.
Codes : 1 sans préparation du mois (« lancez `facturation preparer --mois …` »), 0 sinon.

`--json` (F-61, `facturation.sorties_json`) : mêmes écritures et mêmes codes, mais le mois préparé
est rendu en JSON (`version_format`) au lieu de l'aperçu texte ; `apercu --json` ignore `--facture`
et `--ouvrir`. Décidé : une erreur donne aussi un document JSON avec `erreur`.

Lectures retenues (validées par Adrian le 28/11/2026) : le mois par défaut se calcule sur la date du jour
de la machine ; `--ecoles` accepte des codes séparés par des virgules (casse et espaces ignorés) ;
`apercu --ouvrir` ouvre le dossier du mois sans afficher l'aperçu, et affiche seulement son chemin
hors de Windows ; une facture inconnue de `--facture` est une erreur (code 1). Constats de revue :
`--ecoles` prépare ces écoles seulement et garde les autres telles quelles ; le code 3 suit le § 1.6
(« À FAIRE » non vide), au-delà des seuls cas que cite le § 4.
"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import date
from pathlib import Path

from facturation import chemins
from facturation.commandes import ERREUR, ETIQUETTES, argument_mois, charger_profil, entete, mois_par_defaut


def ajouter(sous) -> None:
    """Déclare `preparer` et `apercu` dans les sous-commandes de `facturation`."""
    preparer = sous.add_parser("preparer", help="Préparer les brouillons de facture du mois")
    preparer.add_argument("--mois", type=argument_mois, default=None,
                          help="Mois à préparer, AAAA-MM (défaut : selon le jour de lancement du profil)")
    preparer.add_argument("--ecoles", default=None, help="Codes des écoles à préparer, séparés par des virgules")
    preparer.add_argument("--fichier", type=Path, default=None,
                          help="Lire un fichier .ics local au lieu de télécharger l'agenda")
    preparer.add_argument("--profil", type=Path, default=None, help="Profil à utiliser (défaut : emplacement standard)")
    preparer.add_argument("--json", action="store_true", help="Sortie JSON (F-61) au lieu de l'aperçu texte")
    preparer.add_argument("--date-emission", type=_argument_date_emission, default=None, dest="date_emission",
                          help="Date d'émission des factures du mois (JJ/MM/AAAA), gardée aux préparations "
                               "suivantes ; « defaut » revient au 1er du mois suivant (F-75)")
    preparer.set_defaults(func=_preparer)

    apercu = sous.add_parser("apercu", help="Relire l'aperçu du mois préparé, sans relire l'agenda")
    apercu.add_argument("--mois", type=argument_mois, default=None, help="Mois préparé, AAAA-MM")
    apercu.add_argument("--facture", default=None, help="Une facture : son identifiant ou son numéro court (F1…)")
    apercu.add_argument("--ouvrir", action="store_true", help="Ouvrir le dossier du mois")
    apercu.add_argument("--profil", type=Path, default=None, help="Profil à utiliser (défaut : emplacement standard)")
    apercu.add_argument("--json", action="store_true", help="Sortie JSON (F-61) du mois préparé, sans rien écrire")
    apercu.set_defaults(func=_apercu)


def _argument_date_emission(valeur: str):
    """Type argparse de `--date-emission` : une date (JJ/MM/AAAA ou AAAA-MM-JJ) ou « defaut »."""
    from facturation.commandes import argument_date
    from facturation.preparation import DATE_PAR_DEFAUT

    if valeur.strip().casefold() in (DATE_PAR_DEFAUT, "défaut"):
        return DATE_PAR_DEFAUT
    return argument_date(valeur)


def _erreur(message: str) -> None:
    print(f"{ETIQUETTES[ERREUR]}{message}", file=sys.stderr)


def _echec(args: argparse.Namespace, profil, mois: str, message: str, code: int = 1) -> int:
    """L'erreur sur la sortie d'erreur (et l'en-tête), ou, avec `--json`, aussi le document d'erreur."""
    if getattr(args, "json", False):
        from facturation import sorties_json

        _erreur(message)
        return sorties_json.erreur(args.commande, profil.entite, message, code)
    print(entete(profil, mois))
    _erreur(message)
    return code


def _json(args: argparse.Namespace, profil, preparation, etats, code: int) -> int:
    from facturation import preparation as prp
    from facturation import sorties_json

    donnees = sorties_json.preparation(preparation, etats=etats, taches=prp.taches_a_faire(preparation, etats=etats),
                                       dossier=chemins.dossier_mois(profil, preparation.mois))
    return sorties_json.sortir(args.commande, profil.entite, code, **donnees)


def _code_de_retour(preparation, etats) -> int:
    """3 tant que « À FAIRE » demande une action d'Adrian (§ 1.6), 0 quand il n'y a rien à faire."""
    from facturation import preparation as prp

    if preparation.a_classer or any(etats.get(b.identifiant) in prp.ETATS_A_TRAITER for b in preparation.brouillons):
        return 3
    return 3 if prp.taches_a_faire(preparation, etats=etats) else 0


def _preparer(args: argparse.Namespace) -> int:
    from facturation import preparation as prp

    profil = charger_profil(args.profil)
    if profil is None:
        return 1
    mois = args.mois or mois_par_defaut(profil, date.today())
    ecoles = None
    if args.ecoles is not None:
        ecoles = [code.strip().upper() for code in args.ecoles.split(",") if code.strip()]
        if not ecoles:  # erreur d'usage (§ 1.6) : la préparation précédente n'est pas remplacée
            return _echec(args, profil, mois,
                          f"Préparation — --ecoles « {args.ecoles} » ne donne aucun code d'école (ex. --ecoles ABC,ECO)", 2)
    if isinstance(args.date_emission, date):
        try:
            prp.date_emission_valide(mois, args.date_emission)
        except ValueError as exc:  # erreur d'usage (§ 1.6) : la préparation précédente n'est pas remplacée
            return _echec(args, profil, mois, f"Préparation — {exc}", 2)
    contenu = None
    if args.fichier is not None:
        try:
            contenu = args.fichier.read_bytes()
        except OSError as exc:
            raison = "fichier introuvable" if isinstance(exc, FileNotFoundError) else (exc.strerror or str(exc))
            return _echec(args, profil, mois, f"Agenda — impossible de lire {args.fichier} : {raison}")
    try:
        preparation = prp.lancer_preparation(profil, mois, contenu_ics=contenu, ecoles=ecoles,
                                             date_emission=args.date_emission)
        etats = prp.etats_de_validation(profil, preparation)
        sections = prp.sections_annexes(profil, aujourd_hui=preparation.prepare_le.date())
    except (prp.PreparationImpossible, ValueError, OSError) as exc:
        return _echec(args, profil, mois, f"Préparation — {exc}")
    if args.json:
        return _json(args, profil, preparation, etats, _code_de_retour(preparation, etats))
    print(prp.apercu_global(preparation, etats=etats, sections=sections), end="")
    print(f"\nDossier : {chemins.dossier_mois(profil, mois)}")
    return _code_de_retour(preparation, etats)


def _apercu(args: argparse.Namespace) -> int:
    from facturation import preparation as prp

    profil = charger_profil(args.profil)
    if profil is None:
        return 1
    mois = args.mois or mois_par_defaut(profil, date.today())
    dossier = chemins.dossier_mois(profil, mois)
    try:
        preparation = prp.lire_preparation(profil, mois)
    except ValueError as exc:
        return _echec(args, profil, mois, f"Aperçu — {exc}")
    if preparation is None:
        return _echec(args, profil, mois,
                      f"Aperçu — aucune préparation pour ce mois : lancez `facturation preparer --mois {mois}`")
    if args.json:
        try:
            etats = prp.etats_de_validation(profil, preparation)
        except (ValueError, OSError) as exc:
            return _echec(args, profil, mois, f"Aperçu — {exc}")
        return _json(args, profil, preparation, etats, 0)
    if args.facture is not None or args.ouvrir:
        print(entete(profil, mois))
    if args.ouvrir:
        ouvrir = getattr(os, "startfile", None)
        if ouvrir is None:
            print(f"Dossier : {dossier}")
        else:
            ouvrir(str(dossier))
            print(f"Dossier ouvert : {dossier}")
        return 0
    try:
        etats = prp.etats_de_validation(profil, preparation)
    except (ValueError, OSError) as exc:
        _erreur(f"Aperçu — {exc}")
        return 1
    numeros = prp.numeros_courts(preparation)
    if args.facture is not None:
        demande = args.facture.strip()
        identifiant = numeros.get(demande.upper(), demande.upper())
        brouillon = next((b for b in preparation.brouillons if b.identifiant == identifiant), None)
        if brouillon is None:
            connues = ", ".join(f"{k} = {v}" for k, v in numeros.items() if k.startswith("F")) or "aucune"
            _erreur(f"Aperçu — facture « {demande} » inconnue dans la préparation du mois (factures : {connues})")
            return 1
        propres = [d for d in preparation.differences if d.identifiant == identifiant]
        print(prp.apercu_facture(brouillon, differences=None if preparation.precedente_le is None else propres,
                                 etat=etats.get(identifiant), numeros=numeros))
        return 0
    sections = prp.sections_annexes(profil, aujourd_hui=date.today())
    print(prp.apercu_global(preparation, etats=etats, sections=sections), end="")
    print(f"\nDossier : {dossier}")
    return 0
