"""Commande `facturation decisions` : fichier de décisions d'un LLM, et rejeu du journal (F-61).

    facturation decisions appliquer FICHIER.json [--dry-run] [--oui] [--json] [--profil CHEMIN]
    facturation decisions journal [--mois AAAA-MM] [--profil CHEMIN]

`appliquer` lit un fichier de décisions (`references/FORMAT_DECISIONS.md`), l'examine contre la
préparation courante du mois du fichier et le MASTER (`fichier_decisions.examiner`), affiche
l'aperçu (à appliquer, à demander à Adrian, refusées), puis, après « oui » (ou `--oui`), ajoute
les décisions de confiance ≥ 0,90 au journal du mois, avec leur source, leur confiance et leur
modèle. Rien n'est écrit dans le MASTER ni dans un classeur. Relancer ensuite `facturation preparer`.

`journal` rend en JSON les décisions actives du mois, au format du fichier de décisions : appliqué
à une copie préparée sur les mêmes données, il rejoue le mois.

Codes : 0 (tout est appliqué, ou applicable avec `--dry-run`) ; 4 s'il reste des décisions à
demander à Adrian (confiance < 0,90, jamais appliquées) ; 1 pour un fichier ou une décision
refusés (rien n'est écrit), une réponse autre que « oui », ou une erreur ; 2 pour une erreur d'usage.

Décidé (F-61) : le code 4 est distinct du code 3 des autres commandes (« À FAIRE ») ; une seule
décision refusée bloque tout le fichier ; `--json` exige `--dry-run` ou `--oui` (aucune question
posée sur une sortie JSON) ; la règle gardée (`decisions.garder_regle`) n'est pas proposée ici.
"""

from __future__ import annotations

import argparse
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from facturation.commandes import ERREUR, ETIQUETTES, argument_mois, charger_profil, demander, entete, mois_par_defaut
from facturation.fichiers import masquer_secrets

A_DEMANDER = 4
_AIDE_PROFIL = "Profil à utiliser (défaut : emplacement standard)"


def ajouter(sous) -> None:
    """Déclare `decisions` et ses actions dans les sous-commandes de `facturation`."""
    decisions = sous.add_parser("decisions", help="Appliquer un fichier de décisions (LLM), ou exporter le journal")
    actions = decisions.add_subparsers(dest="action", metavar="ACTION", required=True)

    appliquer = actions.add_parser(
        "appliquer", help="Examiner puis appliquer un fichier de décisions (confiance ≥ 0,90)",
        description="Aucune écriture dans le MASTER : les décisions vont au journal du mois.",
    )
    appliquer.add_argument("fichier", type=Path, metavar="FICHIER", help="Fichier de décisions JSON")
    appliquer.add_argument("--dry-run", dest="dry_run", action="store_true", help="Aperçu seulement, rien n'est écrit")
    appliquer.add_argument("--oui", action="store_true", help="Appliquer sans poser la question (validation d'avance)")
    appliquer.add_argument("--json", action="store_true", help="Sortie JSON (avec --dry-run ou --oui)")
    appliquer.add_argument("--profil", type=Path, default=None, help=_AIDE_PROFIL)
    appliquer.set_defaults(func=_appliquer, analyseur=appliquer)

    export = actions.add_parser("journal", help="Décisions actives du mois, en JSON rejouable")
    export.add_argument("--mois", type=argument_mois, default=None, help="Mois, AAAA-MM")
    export.add_argument("--profil", type=Path, default=None, help=_AIDE_PROFIL)
    export.set_defaults(func=_journal)


def _erreur(message: str) -> None:
    print(f"{ETIQUETTES[ERREUR]}{masquer_secrets(message)}", file=sys.stderr)


def _source(source: Any) -> str:
    if isinstance(source, dict):
        morceaux = [str(source.get("piece") or ""), f"p. {source['page']}" if source.get("page") else "",
                    str(source.get("raisonnement") or "")]
        return ", ".join(m for m in morceaux if m)
    return str(source or "")


def _confiance(valeur: float) -> str:
    return f"{valeur:.2f}".replace(".", ",")


def _decrire(d, decision=None) -> str:
    quoi = {"classer": f"→ ligne {d.ligne}", "exclure": f"raison : {d.raison}", "inclure": "",
            "bon_commande": f"bon de commande « {d.bon_commande} »"}[d.nature]
    if decision is not None and d.nature == "classer":
        v = decision.valeurs
        quoi += f" ({v['ecole']} — {v['module']} / {v['promotion']})"
    return (f"{d.rang}. {d.nature} {d.cible} {quoi} — confiance {_confiance(d.confiance)} — modèle {d.modele} — "
            f"source : {_source(d.source)}").replace("  ", " ")


def _en_json(d, decision=None, motif: str | None = None) -> dict[str, Any]:
    donnees: dict[str, Any] = {"rang": d.rang, "nature": d.nature, "cible": d.cible, "confiance": d.confiance,
                               "modele": d.modele, "source": d.source}
    if d.ligne:
        donnees["ligne"] = d.ligne
    if decision is not None:
        donnees |= {"id": decision.id, "valeurs": decision.valeurs}
    if motif is not None:
        donnees["motif"] = motif
    return donnees


def _appliquer(args: argparse.Namespace) -> int:
    from facturation import fichier_decisions as FD
    from facturation import master, sorties_json
    from facturation import preparation as prp

    if args.json and not (args.dry_run or args.oui):
        args.analyseur.error("--json exige --dry-run (aperçu) ou --oui (validation donnée d'avance)")
    if args.dry_run and args.oui:
        args.analyseur.error("--dry-run et --oui ne vont pas ensemble")
    profil = charger_profil(args.profil)
    if profil is None:
        return 1
    rapport: dict[str, Any] = {"action": "appliquer", "fichier": args.fichier, "dry_run": args.dry_run,
                               "seuil_confiance": FD.SEUIL_CONFIANCE}

    def echec(message: str, **plus: Any) -> int:
        _erreur(message)
        if args.json:
            return sorties_json.sortir("decisions", profil.entite, 1, **rapport, erreur=message, **plus)
        return 1

    try:
        document = FD.lire_fichier(args.fichier)
    except FD.FichierRefuse as exc:
        return echec(str(exc), motifs=exc.motifs)
    mois = document.mois
    rapport["mois"] = mois
    if not args.json:
        print(entete(profil, mois))
    try:
        preparation = prp.lire_preparation(profil, mois)
        if preparation is None:
            return echec(f"Préparation — aucune préparation pour {mois} : lancez `facturation preparer --mois {mois}`")
        lu = master.lire_master(profil.master)
        examen = FD.examiner(profil, document, preparation, lu, maintenant=datetime.now(ZoneInfo(profil.fuseau)),
                             poste=master.poste_courant())
    except FD.FichierRefuse as exc:
        return echec(str(exc), motifs=exc.motifs)
    except (ValueError, OSError, master.MasterVerrouille) as exc:
        return echec(f"Décisions — {exc}")

    rapport |= {
        "a_appliquer": [_en_json(d, dec) for d, dec in examen.a_appliquer],
        "a_demander": [_en_json(d, dec) for d, dec in examen.a_demander],
        "refusees": [_en_json(d, motif=motif) for d, motif in examen.refusees],
        "appliquees": [],
    }
    if not args.json:
        print(f"Fichier de décisions : {args.fichier} — {len(document.decisions)} décision(s), seuil de confiance "
              f"{_confiance(FD.SEUIL_CONFIANCE)}")
        for titre, elements in (("À APPLIQUER", [_decrire(d, dec) for d, dec in examen.a_appliquer]),
                                ("À DEMANDER À ADRIAN (confiance < seuil, jamais appliquées)",
                                 [_decrire(d, dec) for d, dec in examen.a_demander]),
                                ("REFUSÉES", [f"{_decrire(d)}\n     motif : {motif}" for d, motif in examen.refusees])):
            print(f"{titre} : {len(elements)}")
            for element in elements:
                print(masquer_secrets(f"  {element}"))
    code_final = A_DEMANDER if examen.a_demander else 0
    if examen.refusees:
        return echec(f"Décisions — {len(examen.refusees)} décision(s) refusée(s) : rien n'est appliqué ; corrigez le "
                     "fichier, puis relancez")
    if args.dry_run or not examen.a_appliquer:
        if not args.json:
            print("Aperçu seulement (--dry-run) : rien n'est écrit." if args.dry_run else "Aucune décision à appliquer.")
        return sorties_json.sortir("decisions", profil.entite, code_final, **rapport) if args.json else code_final
    if not args.oui:
        reponse = demander(f"Ajouter ces {len(examen.a_appliquer)} décision(s) au journal de {mois} ?", ("oui", "non"))
        if reponse != "oui":
            print("Rien n'est écrit.")
            return 1
    try:
        appliquees = FD.appliquer(profil, examen, preparation)
    except FD.ApplicationInterrompue as exc:
        rapport["appliquees"] = [d.id for d in exc.appliquees]
        return echec(f"Décisions — {exc}")
    except (ValueError, OSError, master.MasterVerrouille) as exc:
        return echec(f"Décisions — {exc}")
    rapport["appliquees"] = [d.id for d in appliquees]
    if args.json:
        return sorties_json.sortir("decisions", profil.entite, code_final, **rapport)
    print(f"{len(appliquees)} décision(s) ajoutée(s) au journal de {mois} : {', '.join(d.id for d in appliquees)}. "
          f"Pour en annuler une : facturation corriger --mois {mois} --annuler ID")
    if examen.a_demander:
        print(f"{len(examen.a_demander)} décision(s) à demander à Adrian : non appliquées.")
    print(f"Relancez `facturation preparer --mois {mois}` pour mettre les aperçus à jour.")
    return code_final


def _journal(args: argparse.Namespace) -> int:
    from facturation import fichier_decisions as FD
    from facturation import journal, master, sorties_json

    profil = charger_profil(args.profil)
    if profil is None:
        return 1
    mois = args.mois or mois_par_defaut(profil, date.today())
    try:
        donnees = FD.exporter(profil, mois, master.lire_master(profil.master))
    except (ValueError, OSError, master.MasterVerrouille) as exc:
        _erreur(f"Journal du mois — {exc}")
        return sorties_json.erreur("decisions", profil.entite, f"Journal du mois — {exc}")
    # Le format du fichier de décisions, rejouable tel quel (`non_rejouables` est ignoré à la relecture).
    sorties_json.ecrire(journal.masquer({"version_format": FD.VERSION_FORMAT, **donnees}))
    if donnees["non_rejouables"]:
        _erreur(f"{len(donnees['non_rejouables'])} décision(s) non rejouable(s) : leur ligne n'existe plus dans le MASTER")
        return 1
    return 0
