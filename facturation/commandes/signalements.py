"""Commandes `facturation recontroler` et `facturation signalements` (F-23).

    facturation recontroler [--mois AAAA-MM | --du JJ/MM/AAAA --au JJ/MM/AAAA] [--fichier AGENDA.ics]
                            [--profil CHEMIN]
    facturation signalements [--tous] [--profil CHEMIN]
    facturation signalements traiter ID --suite "avoir à faire" [--commentaire "…"] [--profil CHEMIN]

`recontroler` relit l'agenda, signale les séances facturées qui ont changé depuis l'émission et liste
les signalements ouverts (les nouveaux sont marqués) ; pour une facture pas encore envoyée (ni date
d'envoi ni date de paiement au MASTER, relu à chaque fois), il dit « ne pas envoyer en l'état ».
Rien n'est écrit dans le MASTER ni dans les classeurs : seulement
`_sorties/signalements.jsonl` et `_sorties/signalements.txt`.

Codes (contrats des vagues 3 à 5, § 1.6) : `recontroler` et `signalements` rendent 3 s'il reste un
signalement ouvert, 0 sinon ; `traiter` rend 0 quand la suite est enregistrée ; 1 pour une erreur
(profil, MASTER, agenda, verrou, id ou suite inconnus) ; 2 pour une erreur d'usage.

Lectures retenues (Décidé : choix mineurs, `AGENTS.md` §0, règle du 10/12/2026) : `--mois` désigne la période examinée (du 1er au
dernier jour du mois), comme pour `audit`, et ne se combine pas avec `--du` / `--au`, qui vont
ensemble ; sans période, la fenêtre va du 1er du mois M−2 à la fin du mois M+1 (date du poste) ;
`--tous` montre aussi les signalements traités (avec leur suite), disparus et remplacés.
`signalements --json` (F-61) : les mêmes signalements et le même code, en JSON (`version_format`).
"""

from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

from facturation import chemins, fichiers
from facturation.commandes import ERREUR, ETIQUETTES, argument_date, argument_mois, charger_profil
from facturation.fichiers import masquer_secrets

_AIDE_PROFIL = "Profil à utiliser (défaut : emplacement standard)"


def ajouter(sous) -> None:
    """Déclare `recontroler` et `signalements` dans les sous-commandes de `facturation`."""
    recontroler = sous.add_parser(
        "recontroler", help="Signaler les séances modifiées depuis l'émission (sans avoir)",
        description=("Relit l'agenda et signale les séances facturées supprimées, déplacées, raccourcies, reclassées "
                     "ou ajoutées depuis l'émission, sans modifier aucune facture. Fenêtre par défaut : du 1er du "
                     "mois M-2 à la fin du mois M+1."),
    )
    recontroler.add_argument("--mois", type=argument_mois, default=None, help="Mois examiné, AAAA-MM (ex. 2026-12)")
    recontroler.add_argument("--du", type=argument_date, default=None, help="Premier jour examiné, avec --au")
    recontroler.add_argument("--au", type=argument_date, default=None, help="Dernier jour examiné, avec --du")
    recontroler.add_argument("--fichier", type=Path, default=None,
                             help="Lire un fichier .ics local au lieu de télécharger l'agenda")
    recontroler.add_argument("--profil", type=Path, default=None, help=_AIDE_PROFIL)
    recontroler.set_defaults(func=_recontroler, analyseur_recontroler=recontroler)

    signalements = sous.add_parser("signalements", help="Lister les signalements après émission, ou leur donner une suite")
    signalements.add_argument("--tous", action="store_true", help="Montrer aussi les signalements traités ou disparus")
    signalements.add_argument("--profil", type=Path, default=None, help=_AIDE_PROFIL)
    signalements.add_argument("--json", action="store_true", help="Sortie JSON (F-61), sans rien écrire")
    signalements.set_defaults(func=_lister)
    actions = signalements.add_subparsers(dest="action", metavar="ACTION")
    traiter = actions.add_parser("traiter", help="Enregistrer la suite donnée à un signalement")
    traiter.add_argument("id", metavar="ID", help="Identifiant du signalement (12 caractères)")
    traiter.add_argument("--suite", required=True, help="« avoir à faire », « refaite avant envoi » ou « sans suite »")
    traiter.add_argument("--commentaire", default="", help="Commentaire libre")
    # Sans valeur par défaut : un --profil donné avant l'action n'est pas effacé.
    traiter.add_argument("--profil", type=Path, default=argparse.SUPPRESS, help=_AIDE_PROFIL)
    traiter.set_defaults(func=_traiter)


def _erreur(sujet: str, exc: BaseException | str) -> int:
    print(f"{ETIQUETTES[ERREUR]}{sujet} — {masquer_secrets(str(exc))}", file=sys.stderr)
    return 1


def _recontroler(args: argparse.Namespace) -> int:
    analyseur: argparse.ArgumentParser = args.analyseur_recontroler
    if args.mois is not None and (args.du is not None or args.au is not None):
        analyseur.error("--mois ne se combine pas avec --du / --au : choisissez un mois, ou une période")
    if (args.du is None) != (args.au is None):
        analyseur.error("--du et --au s'emploient ensemble")
    if args.du is not None and args.du > args.au:
        analyseur.error(f"période inversée : du {args.du:%d/%m/%Y} au {args.au:%d/%m/%Y}")

    profil = charger_profil(args.profil)
    if profil is None:
        return 1

    # Imports différés : les commandes `profil` restent utilisables sans les bibliothèques iCal.
    from facturation import agenda, apres_emission, master
    from facturation import pcf_format as fmt

    if args.mois is not None:
        du, au = chemins.mois_valide(args.mois)
    elif args.du is not None:
        du, au = args.du, args.au
    else:
        du, au = apres_emission.fenetre(date.today())

    contenu = None
    if args.fichier is not None:
        try:
            contenu = args.fichier.read_bytes()
        except OSError as exc:
            raison = "fichier introuvable" if isinstance(exc, FileNotFoundError) else (exc.strerror or str(exc))
            return _erreur("Agenda", f"impossible de lire {args.fichier} : {raison}")

    fmt.set_data_root(profil.racine)  # § 1.1
    try:
        nouveaux = apres_emission.lancer_recontrole(profil, du=du, au=au, contenu_ics=contenu)
        ouverts = apres_emission.signalements_ouverts(profil)
        non_envoyees = apres_emission.a_ne_pas_envoyer(profil, ouverts)  # statut d'aujourd'hui, pas du constat
    except agenda.AgendaIndisponible as exc:
        return _erreur("Agenda", exc)
    except (ValueError, OSError, master.MasterVerrouille) as exc:
        return _erreur("Recontrôle", exc)

    ids_nouveaux = {s.id for s in nouveaux}
    print(f"Recontrôle du {du:%d/%m/%Y} au {au:%d/%m/%Y} — entité {profil.entite}")
    print(f"Signalements nouveaux : {len(nouveaux)} ; ouverts : {len(ouverts)}")
    for s in ouverts:
        description = apres_emission.decrire(s, ne_pas_envoyer=s.id in non_envoyees)
        print(f"  - {'[nouveau] ' if s.id in ids_nouveaux else ''}{description}")
    if ouverts:
        print("Aucune facture n'a été modifiée. Pour donner une suite : "
              'facturation signalements traiter ID --suite "avoir à faire" | "refaite avant envoi" | "sans suite"')
    return 3 if ouverts else 0


def _lister(args: argparse.Namespace) -> int:
    profil = charger_profil(args.profil)
    if profil is None:
        return 1
    from facturation import apres_emission

    try:
        suivis = apres_emission.suivis(profil)
    except (ValueError, OSError) as exc:
        code = _erreur("Signalements", exc)
        if getattr(args, "json", False):
            from facturation import sorties_json

            return sorties_json.erreur("signalements", profil.entite, f"Signalements — {exc}", code)
        return code
    ouverts = [s for s in suivis if s.etat == apres_emission.OUVERT]
    if getattr(args, "json", False):
        from facturation import sorties_json

        montres = suivis if args.tous else ouverts
        return sorties_json.sortir("signalements", profil.entite, 3 if ouverts else 0, ouverts=len(ouverts),
                                   tous=args.tous, signalements=[{
                                       "etat": suivi.etat, "suite": suivi.suite, "commentaire": suivi.commentaire,
                                       "description": apres_emission.decrire(suivi.signalement),
                                       **fichiers.en_json(suivi.signalement),
                                   } for suivi in montres])
    print(f"Signalements ouverts — entité {profil.entite} : {len(ouverts)}")
    montres = suivis if args.tous else ouverts
    for suivi in montres:
        etat = suivi.etat
        if etat == apres_emission.TRAITE:
            etat += f" : {suivi.suite}" + (f" ({suivi.commentaire})" if suivi.commentaire else "")
        print(masquer_secrets(f"  - [{etat}] {apres_emission.decrire(suivi.signalement)}"))
    if not montres:
        print("Aucun signalement à montrer.")
    return 3 if ouverts else 0


def _traiter(args: argparse.Namespace) -> int:
    profil = charger_profil(args.profil)
    if profil is None:
        return 1
    from facturation import apres_emission, master

    try:
        apres_emission.traiter(profil, args.id, suite=args.suite, commentaire=args.commentaire)
    except (ValueError, OSError, master.MasterVerrouille) as exc:
        return _erreur("Signalements", exc)
    print(f"Suite enregistrée pour le signalement {args.id.strip()} : {args.suite.strip()}")
    return 0
