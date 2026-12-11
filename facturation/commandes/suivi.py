"""Commande `facturation suivi` : page de suivi HTML régénérée par le moteur (F-35).

    facturation suivi [--mois AAAA-MM] [--ouvrir] [--fichier AGENDA.ics] [--profil CHEMIN]

Lit le MASTER (registre `Factures`, `Sessions`, `Cours`, `Devis`) et l'agenda, sans rien y écrire, puis
écrit une page HTML autonome sous `<racine>/<ENTITE>/_sorties/suivi/` et affiche son chemin.
`--ouvrir` l'ouvre dans le navigateur par défaut (fichier local, sans serveur).

Codes de sortie : 0 si rien n'attend Adrian, 3 si une facture est échue, une anomalie est relevée
ou un bloc est bloqué (la page est écrite dans les deux cas, § 1.6), 1 en cas d'erreur (profil,
MASTER, racine, écriture de la page).

Décidé (F-35) : `--fichier` (agenda .ics local), comme `audit` et `preparer` ; un agenda
indisponible ne bloque pas la page : les blocs qui en dépendent sont « bloqués » avec la raison.
"""

from __future__ import annotations

import argparse
import sys
import warnings
import webbrowser
from pathlib import Path

from facturation.commandes import ATTENTION, ERREUR, ETIQUETTES, argument_mois, charger_profil
from facturation.fichiers import masquer_secrets


def ajouter(sous) -> None:
    """Déclare `suivi` dans les sous-commandes de `facturation`."""
    commande = sous.add_parser(
        "suivi",
        help="Page de suivi HTML : factures, heures non facturées, anomalies, CA par école, bons de commande",
        description=(
            "Écrit une page HTML autonome sous _sorties/suivi/, lue dans le MASTER et l'agenda sans rien y "
            "écrire, et affiche son chemin."
        ),
    )
    commande.add_argument("--mois", type=argument_mois, default=None,
                          help="Seulement ce mois (AAAA-MM) ; défaut : tout le registre, audit des trois derniers mois")
    commande.add_argument("--ouvrir", action="store_true", help="Ouvrir la page dans le navigateur")
    commande.add_argument("--fichier", type=Path, default=None,
                          help="Lire un fichier .ics local au lieu de télécharger l'agenda")
    commande.add_argument("--profil", type=Path, default=None, help="Profil à utiliser (défaut : emplacement standard)")
    commande.set_defaults(func=_suivi)


def _erreur(sujet: str, exc: BaseException | str) -> int:
    print(f"{ETIQUETTES[ERREUR]}{sujet} — {masquer_secrets(str(exc))}", file=sys.stderr)
    return 1


def _suivi(args: argparse.Namespace) -> int:
    profil = charger_profil(args.profil)
    if profil is None:
        return 1

    from facturation import master, suivi
    from facturation import pcf_format as fmt

    contenu = None
    if args.fichier is not None:
        try:
            contenu = args.fichier.read_bytes()
        except OSError as exc:
            raison = "fichier introuvable" if isinstance(exc, FileNotFoundError) else (exc.strerror or str(exc))
            return _erreur("Agenda", f"impossible de lire {args.fichier} : {raison}")

    fmt.set_data_root(profil.racine)
    with warnings.catch_warnings(record=True) as avertissements:
        warnings.simplefilter("always")
        try:
            modele = suivi.construire_modele(profil, mois=args.mois, contenu_ics=contenu)
            chemin = suivi.ecrire_page(profil, modele)
        except (ValueError, OSError, master.MasterVerrouille) as exc:
            return _erreur("Suivi", exc)
        finally:
            for avertissement in avertissements:
                print(f"{ETIQUETTES[ATTENTION]}{masquer_secrets(str(avertissement.message))}", file=sys.stderr)

    print(f"Suivi — entité {profil.entite}" + (f" — mois {args.mois}" if args.mois else ""))
    print(f"Factures : {len(modele.factures)}, dont {len(modele.echues)} échue(s) ; "
          f"anomalies : {len(modele.anomalies)} ; créneaux non reconnus : {len(modele.non_reconnus)}")
    print(f"Page écrite : {chemin}")
    if args.ouvrir:
        if webbrowser.open(chemin.resolve().as_uri()):
            print("Page ouverte dans le navigateur.")
        else:
            print("Navigateur introuvable : ouvrez la page à la main.")
    return 3 if modele.attend_adrian else 0
