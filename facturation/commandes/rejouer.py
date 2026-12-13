"""Commande `facturation rejouer` : les mois déjà facturés comme suite de non-régression (F-64).

    facturation rejouer figer --mois AAAA-MM [--remplacer] [--json] [--profil CHEMIN]
    facturation rejouer --mois AAAA-MM [--decisions FICHIER.json] [--fichier AGENDA.ics] [--garder-copie]
                        [--json] [--profil CHEMIN]

`figer` lit les factures émises du mois (registre `Factures`, `Sessions`, pièces d'émission), sans
rien écrire dans le MASTER, et écrit leurs attendus dans `<racine>/<ENTITE>/_recette/attendus/<AAAA-MM>.json`,
hors du dépôt. Un fichier déjà figé n'est remplacé qu'avec `--remplacer`.

Sans action, `rejouer` copie le dossier de l'entité dans un dossier temporaire hors de tout dépôt git,
retire dans la copie seulement ce qui fait dire « déjà émise » aux factures du mois, prépare le mois
sur la copie (même chemin que `facturation preparer`, agenda du profil ou `--fichier`), applique au
besoin le fichier de décisions (`--decisions`, comme `facturation decisions appliquer --oui`), puis
compare chaque brouillon aux attendus. Il s'arrête à l'aperçu : jamais de `valider` ni d'`emettre`.
Le rapport va dans `_recette/rapports/<AAAA-MM>_<horodatage>.json` ; la vraie racine ne reçoit rien
d'autre. Détail : `facturation/rejeu.py` et `references/FORMAT_DECISIONS.md` § 8.

Codes : 0 identique aux factures émises (ou attendus figés) ; 5 écarts (`ECARTS`) ; 6 attendus absents
(`ATTENDUS_ABSENTS`) ; 1 erreur ou refus (attendus déjà figés sans `--remplacer`, aucune facture émise,
copie ou préparation impossibles, fichier de décisions refusé) ; 2 erreur d'usage.

Décidé (F-64) : les codes 5 et 6 sont nouveaux, distincts du 3 (« À FAIRE ») et du 4 (« à demander à
Adrian ») des autres commandes ; `--json` suit l'enveloppe de `sorties_json`.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from facturation.commandes import ERREUR, ETIQUETTES, argument_mois, charger_profil, entete

ECARTS = 5
ATTENDUS_ABSENTS = 6
_AIDE_PROFIL = "Profil à utiliser (défaut : emplacement standard)"


def ajouter(sous) -> None:
    """Déclare `rejouer` dans les sous-commandes de `facturation`."""
    rejouer = sous.add_parser(
        "rejouer", help="Rejouer un mois déjà facturé sur une copie et le comparer aux factures émises (F-64)",
        description="Sans action : rejeu du mois sur une copie, jusqu'à l'aperçu. Action `figer` : écrire les "
                    "attendus du mois, sans toucher au MASTER.",
    )
    rejouer.add_argument("action", nargs="?", choices=["figer"], default=None,
                         help="« figer » : écrire les attendus du mois ; sans action : rejouer le mois")
    rejouer.add_argument("--mois", type=argument_mois, required=True, help="Mois déjà facturé, AAAA-MM")
    rejouer.add_argument("--remplacer", action="store_true", help="Avec figer : remplacer des attendus déjà figés")
    rejouer.add_argument("--decisions", type=Path, default=None,
                         help="Fichier de décisions à appliquer à la copie (remplace les décisions du mois)")
    rejouer.add_argument("--fichier", type=Path, default=None,
                         help="Lire un fichier .ics local au lieu de télécharger l'agenda")
    rejouer.add_argument("--garder-copie", dest="garder_copie", action="store_true",
                         help="Garder la copie de travail (dossier temporaire) pour l'examiner")
    rejouer.add_argument("--a-la-main", dest="a_la_main", action="append", default=[], metavar="N°",
                         help="Facture faite à la main à chaque fois : info, pas d'écart (répétable ; voir aussi "
                              "_recette/a_la_main.txt)")
    rejouer.add_argument("--json", action="store_true", help="Sortie JSON (enveloppe des sorties --json)")
    rejouer.add_argument("--profil", type=Path, default=None, help=_AIDE_PROFIL)
    rejouer.set_defaults(func=_rejouer, analyseur=rejouer)


def _erreur(message: str) -> None:
    print(f"{ETIQUETTES[ERREUR]}{message}", file=sys.stderr)


def _echec(args: argparse.Namespace, profil, message: str, code: int = 1) -> int:
    from facturation import sorties_json
    from facturation.fichiers import masquer_secrets

    message = masquer_secrets(message)
    _erreur(message)
    if args.json:
        return sorties_json.erreur("rejouer", profil.entite, message, code)
    return code


def _rejouer(args: argparse.Namespace) -> int:
    from facturation import rejeu, sorties_json

    if args.action == "figer":
        inutiles = [nom for nom, donne in (("--decisions", args.decisions), ("--fichier", args.fichier),
                                           ("--garder-copie", args.garder_copie),
                                           ("--a-la-main", args.a_la_main)) if donne]
        if inutiles:
            args.analyseur.error(f"{', '.join(inutiles)} ne va pas avec `figer`")
    elif args.remplacer:
        args.analyseur.error("--remplacer ne va qu'avec `figer`")
    profil = charger_profil(args.profil)
    if profil is None:
        return 1
    if not args.json:
        print(entete(profil, args.mois))
    if args.action == "figer":
        try:
            chemin, attendus = rejeu.figer(profil, args.mois, remplacer=args.remplacer)
        except rejeu.RejeuImpossible as exc:
            return _echec(args, profil, f"Rejeu — {exc}")
        if args.json:
            return sorties_json.sortir("rejouer", profil.entite, 0, action="figer", mois=args.mois, fichier=chemin,
                                       factures=[{"n_facture": f["n_facture"], "ecole": f["ecole"],
                                                  "seances": len(f["seances"]), "total_ht": f["total_ht"],
                                                  "non_rejouable": f.get("non_rejouable")}
                                                 for f in attendus["factures"]],
                                       ignorees=attendus["ignorees"])
        print(f"{len(attendus['factures'])} facture(s) figée(s) : "
              f"{', '.join(f['n_facture'] for f in attendus['factures'])}")
        for f in attendus["factures"]:
            if f.get("non_rejouable"):
                print(f"  non rejouable : {f['n_facture']} ({f['non_rejouable']}) — info au rejeu, pas un écart")
        for ignoree in attendus["ignorees"]:
            print(f"  ignorée : {ignoree['n_facture']} ({ignoree['statut']})")
        print(f"Attendus : {chemin}")
        print("Le MASTER n'a pas été modifié.")
        return 0

    contenu = None
    if args.fichier is not None:
        try:
            contenu = args.fichier.read_bytes()
        except OSError as exc:
            raison = "fichier introuvable" if isinstance(exc, FileNotFoundError) else (exc.strerror or str(exc))
            return _echec(args, profil, f"Agenda — impossible de lire {args.fichier} : {raison}")
    try:
        rapport = rejeu.rejouer(profil, args.mois, contenu_ics=contenu, decisions=args.decisions,
                                garder_copie=args.garder_copie, a_la_main=args.a_la_main)
    except rejeu.AttendusAbsents as exc:
        return _echec(args, profil, f"Rejeu — {exc}", ATTENDUS_ABSENTS)
    except rejeu.RejeuImpossible as exc:
        return _echec(args, profil, f"Rejeu — {exc}")
    code = 0 if rapport.identique else ECARTS
    if args.json:
        donnees = {cle: valeur for cle, valeur in rapport.en_donnees().items() if cle != "entite"}
        return sorties_json.sortir("rejouer", profil.entite, code, action="rejouer", fichier=rapport.fichier,
                                   **donnees)
    print(rejeu.resume_texte(rapport), end="")
    return code
