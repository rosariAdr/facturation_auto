"""Commandes `facturation valider`, `facturation emettre` et `facturation etat` (F-17, PROC00 étapes 4 à 7).

    facturation valider [--mois AAAA-MM] [--facture ID|F<n> (--oui --empreinte XXXXXXXX [--accepter-a-classer]
                        | --non [--commentaire "…"] | --corriger --commentaire "…")] [--fichier AGENDA.ics]
                        [--profil CHEMIN]
    facturation emettre [--mois AAAA-MM] [--facture ID …] [--fichier AGENDA.ics] [--sans-recontrole] [--dry-run]
                        [--oui] [--profil CHEMIN]
    facturation emettre --abandonner N° --raison "…" [--dry-run] [--oui]
    facturation emettre --refaire-onglet N° [--dry-run] [--oui]
    facturation etat [--mois AAAA-MM] [--profil CHEMIN]

`valider` sans décision relit chaque facture à valider ou à revalider (aperçu complet, différences,
état), puis demande « Valider cette facture ? (oui / non / corriger / passer / quitter) » : réponse en
mot entier, sans défaut ; une réponse invalide est redemandée ; la fin de la saisie arrête sans rien
enregistrer. L'empreinte validée est celle de l'aperçu affiché. Les factures bloquées sont montrées
avec leurs blocages, sans être proposées ; il n'y a pas d'option « tout valider ». Codes : 3 s'il
reste des factures à valider ou à revalider, 0 sinon, 1 en cas d'erreur ou de refus.

`emettre` affiche où on en est (`etat_du_mois`), puis le plan ; il demande « oui » pour lancer (ou
`--oui` : une confirmation de lancement, pas une validation, Q-E5) ; `--dry-run` n'écrit rien,
journaux compris. À la fin : rapport, `a_envoyer.txt` et « Rien n'a été envoyé ». Codes : ceux du
rapport (`code_retour`), ou 1 sur une erreur globale.

Lectures retenues (validées par Adrian le 28/11/2026) : en mode interactif, l'agenda est lu une seule fois,
à la première décision, pour toutes les validations ; une facture dont des créneaux sont à classer
dans la période demande une seconde confirmation avant `oui` ; « non » à la question de lancement, ou
la fin de la saisie, n'écrivent rien et rendent 3 s'il restait des factures à émettre (0 sinon) ;
`--dry-run` rend 0, et avec `--abandonner` ou `--refaire-onglet` n'affiche que leur aperçu (F-17c) ; `etat` rend 3 tant qu'une facture demande une action (à valider, à revalider, à
corriger, bloquée, prête à émettre, en émission, incohérente), 0 sinon, 1 sans préparation du mois ;
`--abandonner` sans `--raison` est une erreur d'usage (code 2).
"""

from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

from facturation import chemins
from facturation.commandes import ERREUR, ETIQUETTES, argument_mois, charger_profil, demander, entete, mois_par_defaut

QUESTION_VALIDER = "Valider cette facture ?"
REPONSES_VALIDER = ("oui", "non", "corriger", "passer", "quitter")


def ajouter(sous) -> None:
    """Déclare `valider`, `emettre` et `etat` dans les sous-commandes de `facturation`."""
    valider = sous.add_parser("valider", help="Valider, refuser ou faire corriger les brouillons du mois")
    valider.add_argument("--mois", type=argument_mois, default=None, help="Mois préparé, AAAA-MM")
    valider.add_argument("--facture", default=None, help="Une facture : son identifiant ou son numéro court (F1…)")
    decision = valider.add_mutually_exclusive_group()
    decision.add_argument("--oui", action="store_true", help="Valider l'aperçu relu (avec --empreinte)")
    decision.add_argument("--non", action="store_true", help="Refuser : pas de facture")
    decision.add_argument("--corriger", action="store_true", help="Demander une correction (avec --commentaire)")
    valider.add_argument("--empreinte", default=None, help="Au moins les 8 premiers caractères de l'empreinte de l'aperçu")
    valider.add_argument("--accepter-a-classer", action="store_true",
                         help="Laisser hors facture les créneaux encore à classer dans la période")
    valider.add_argument("--commentaire", default="", help="Commentaire (obligatoire avec --corriger)")
    valider.add_argument("--fichier", type=Path, default=None,
                         help="Lire un fichier .ics local au lieu de télécharger l'agenda pour le recalcul")
    valider.add_argument("--profil", type=Path, default=None, help="Profil à utiliser (défaut : emplacement standard)")
    valider.set_defaults(func=_valider)

    emettre = sous.add_parser("emettre", help="Émettre les factures validées du mois (reprise comprise)")
    emettre.add_argument("--mois", type=argument_mois, default=None, help="Mois préparé, AAAA-MM")
    emettre.add_argument("--facture", nargs="+", default=None, help="Factures à émettre (identifiant, F<n> ou N°)")
    emettre.add_argument("--fichier", type=Path, default=None,
                         help="Lire un fichier .ics local au lieu de télécharger l'agenda pour le recontrôle")
    emettre.add_argument("--sans-recontrole", action="store_true",
                         help="Ne pas relire l'agenda avant d'émettre (noté au journal)")
    emettre.add_argument("--dry-run", action="store_true", help="Afficher l'état et le plan, sans rien écrire")
    emettre.add_argument("--oui", action="store_true", help="Lancer sans poser la question de confirmation")
    emettre.add_argument("--abandonner", metavar="N°", default=None,
                         help="Abandonner une facture en émission (son numéro n'est jamais réutilisé)")
    emettre.add_argument("--raison", default=None, help="Raison de l'abandon (obligatoire avec --abandonner)")
    emettre.add_argument("--refaire-onglet", metavar="N°", default=None,
                         help="Retirer l'onglet non conforme d'une facture en émission, pour le réécrire au même numéro")
    emettre.add_argument("--profil", type=Path, default=None, help="Profil à utiliser (défaut : emplacement standard)")
    emettre.set_defaults(func=_emettre)

    etat = sous.add_parser("etat", help="Où en est chaque facture du mois")
    etat.add_argument("--mois", type=argument_mois, default=None, help="Mois préparé, AAAA-MM")
    etat.add_argument("--profil", type=Path, default=None, help="Profil à utiliser (défaut : emplacement standard)")
    etat.set_defaults(func=_etat)


def _erreur(message: str) -> None:
    print(f"{ETIQUETTES[ERREUR]}{message}", file=sys.stderr)


def _contexte(args: argparse.Namespace):
    """(profil, mois), entête affichée ; None si le profil est invalide."""
    profil = charger_profil(args.profil)
    if profil is None:
        return None
    mois = args.mois or mois_par_defaut(profil, date.today())
    print(entete(profil, mois))
    return profil, mois


# ──────────────────────────────────────────────────────────────────────
# valider
# ──────────────────────────────────────────────────────────────────────


def _resoudre(demande: str, preparation, numeros) -> str | None:
    texte = demande.strip()
    identifiant = numeros.get(texte.upper(), texte)
    for brouillon in preparation.brouillons:
        if brouillon.identifiant.casefold() == identifiant.casefold():
            return brouillon.identifiant
    return None


class _Agenda:
    """Contenu de l'agenda (lu par `--fichier`, sinon téléchargé au premier besoin), gardé pour les
    validations suivantes."""

    def __init__(self, profil, contenu: bytes | None = None):
        self.profil = profil
        self.contenu = contenu

    def lire(self) -> bytes:
        if self.contenu is None:
            from facturation import agenda

            self.contenu = agenda.telecharger_ics(self.profil)
        return self.contenu


def _reste(profil, mois) -> int:
    from facturation import validation

    reste = validation.reste_a_valider(profil, mois)
    morceaux = []
    for libelle, liste in (("à valider", reste.a_valider), ("à revalider", reste.a_revalider),
                           ("à corriger", reste.a_corriger), ("bloquée(s)", reste.bloquees)):
        if liste:
            morceaux.append(f"{libelle} : {', '.join(liste)}")
    print(f"Reste : {' ; '.join(morceaux) if morceaux else 'rien à valider'}")
    return 3 if reste.a_valider or reste.a_revalider else 0


def _interactif(profil, mois, preparation, numeros, *, seule: str | None, contenu: bytes | None = None) -> int:
    """Boucle de validation sur les factures à valider ou à revalider ; rend 1 si l'agenda manque."""
    from facturation import agenda, journal, master
    from facturation import preparation as prp
    from facturation import validation

    etats = prp.etats_de_validation(profil, preparation)
    lecteur = _Agenda(profil, contenu)
    for brouillon in preparation.brouillons:
        if seule is not None and brouillon.identifiant != seule:
            continue
        etat = etats.get(brouillon.identifiant)
        propres = [d for d in preparation.differences if d.identifiant == brouillon.identifiant]
        differences = None if preparation.precedente_le is None else propres
        if etat == journal.BLOQUEE:
            print(prp.apercu_facture(brouillon, differences=differences, etat=etat, numeros=numeros))
            print(f"→ {brouillon.identifiant} bloquée : non proposée à la validation.\n")
            continue
        if etat not in (journal.A_VALIDER, journal.A_REVALIDER):
            continue
        print(prp.apercu_facture(brouillon, differences=differences, etat=etat, numeros=numeros))
        reponse = demander(QUESTION_VALIDER, REPONSES_VALIDER)
        if reponse is None:
            print("\nFin de la saisie : rien n'est enregistré pour cette facture.")
            break
        if reponse == "quitter":
            break
        if reponse == "passer":
            print()
            continue
        commentaire, accepter = "", False
        if reponse == "corriger":
            try:
                commentaire = input("Commentaire (ce qu'il faut corriger) : ")
            except EOFError:
                print("\nFin de la saisie : rien n'est enregistré pour cette facture.")
                break
        if reponse == "oui":
            du, au = brouillon.periode
            creneaux = sum(1 for a in preparation.a_classer if du <= a.seance.date <= au)
            if creneaux:
                accord = demander(f"{creneaux} créneau(x) à classer dans la période ne seront pas facturés : "
                                  "valider quand même ?", ("oui", "non"))
                if accord is None:
                    print("\nFin de la saisie : rien n'est enregistré pour cette facture.")
                    break
                if accord != "oui":
                    print()
                    continue
                accepter = True
        try:
            enregistree = validation.valider(
                profil, mois, brouillon.identifiant, decision=reponse, empreinte_saisie=brouillon.empreinte,
                commentaire=commentaire, accepter_a_classer=accepter, contenu_ics=lecteur.lire(),
            )
        except agenda.AgendaIndisponible as exc:
            _erreur(f"Validation — {exc}")
            return 1
        except (validation.ValidationRefusee, ValueError, master.MasterVerrouille, OSError) as exc:
            _erreur(f"Validation — {exc}")
            print(f"→ {brouillon.identifiant} : rien n'est enregistré.\n")
            continue
        print(f"→ {brouillon.identifiant} : « {enregistree.decision} » enregistré (empreinte "
              f"{enregistree.empreinte[:12]}).\n")
    return 0


def _lire_fichier_agenda(chemin: Path | None) -> tuple[bool, bytes | None]:
    """Contenu de `--fichier` (None sans l'option) ; (False, None) après un `[ERREUR]` qui nomme le fichier."""
    if chemin is None:
        return True, None
    try:
        return True, chemin.read_bytes()
    except OSError as exc:
        raison = "fichier introuvable" if isinstance(exc, FileNotFoundError) else (exc.strerror or str(exc))
        _erreur(f"Agenda — impossible de lire {chemin} : {raison}")
        return False, None


def _valider(args: argparse.Namespace) -> int:
    from facturation import agenda, master
    from facturation import preparation as prp
    from facturation import validation

    contexte = _contexte(args)
    if contexte is None:
        return 1
    profil, mois = contexte
    try:
        preparation = prp.lire_preparation(profil, mois)
    except ValueError as exc:
        _erreur(f"Validation — {exc}")
        return 1
    if preparation is None:
        _erreur(f"Validation — aucune préparation pour ce mois : lancez `facturation preparer --mois {mois}`")
        return 1
    numeros = prp.numeros_courts(preparation)
    seule = None
    if args.facture is not None:
        seule = _resoudre(args.facture, preparation, numeros)
        if seule is None:
            connues = ", ".join(f"{k} = {v}" for k, v in numeros.items() if k.startswith("F")) or "aucune"
            _erreur(f"Validation — facture « {args.facture} » inconnue dans la préparation du mois (factures : {connues})")
            return 1
    lu, contenu = _lire_fichier_agenda(args.fichier)
    if not lu:
        return 1
    decision = "oui" if args.oui else "non" if args.non else "corriger" if args.corriger else None
    if decision is None:
        if _interactif(profil, mois, preparation, numeros, seule=seule, contenu=contenu) != 0:
            return 1
        return _reste(profil, mois)
    if seule is None:
        _erreur("Validation — --oui, --non et --corriger s'appliquent à une facture : ajoutez --facture ID ou F<n>")
        return 2
    try:
        enregistree = validation.valider(
            profil, mois, seule, decision=decision, empreinte_saisie=args.empreinte, commentaire=args.commentaire,
            accepter_a_classer=args.accepter_a_classer, contenu_ics=contenu,
        )
    except (validation.ValidationRefusee, ValueError, master.MasterVerrouille, agenda.AgendaIndisponible,
            OSError) as exc:
        _erreur(f"Validation — {exc}")
        return 1
    print(f"{seule} : « {enregistree.decision} » enregistré (empreinte {enregistree.empreinte[:12]}).")
    return _reste(profil, mois)


# ──────────────────────────────────────────────────────────────────────
# emettre
# ──────────────────────────────────────────────────────────────────────


def _afficher_etat(etats) -> None:
    if not etats:
        print("  Aucune facture préparée.")
    for e in etats:
        numero = e.n_facture or "—"
        restantes = [f"{etape} {statut}" for etape, statut in e.etapes.items() if statut not in ("faite", "sans objet")]
        detail = f" — étapes : {', '.join(restantes)}" if restantes and e.statut in ("en émission", "incohérente") else ""
        print(f"  {e.identifiant:<24} {numero:<10} {e.statut}{detail}")
        if e.message and e.statut not in ("prête à émettre",):
            print(f"      {e.message}")


def _confirmer(oui: bool, question: str) -> bool:
    if oui:
        return True
    return demander(question, ("oui", "non")) == "oui"


def _abandonner(args, profil, mois) -> int:
    from facturation import cours, emission, master

    if not args.raison or not args.raison.strip():
        _erreur("Abandon — --raison « … » est obligatoire avec --abandonner (la raison est notée au registre)")
        return 2
    try:
        print(emission.apercu_abandon(profil, args.abandonner, raison=args.raison))
    except (ValueError, OSError) as exc:
        _erreur(f"Abandon — {exc}")
        return 1
    if args.dry_run:
        print("\n[dry-run] Rien n'a été écrit.")
        return 0
    if not _confirmer(args.oui, f"Abandonner la facture {args.abandonner} ?"):
        print("Abandon annulé : rien n'a été écrit.")
        return 0
    try:
        rappel = cours.rappel_abandon(profil, args.abandonner)  # lu avant d'écrire : un échec n'abandonne rien
        emission.abandonner(profil, args.abandonner, raison=args.raison, confirme=True)
    except (ValueError, RuntimeError, OSError) as exc:
        _erreur(f"Abandon — {exc}")
        return 1
    print(f"{args.abandonner} abandonnée : son numéro n'est jamais réutilisé ; revalidez le brouillon pour l'émettre "
          "sous le numéro suivant.")
    if rappel:
        print(rappel)
    return 0


def _refaire_onglet(args, profil, mois) -> int:
    from facturation import emission

    try:
        print(emission.apercu_refaire_onglet(profil, args.refaire_onglet))
    except (ValueError, OSError) as exc:
        _erreur(f"Onglet — {exc}")
        return 1
    if args.dry_run:
        print("\n[dry-run] Rien n'a été écrit.")
        return 0
    if not _confirmer(args.oui, f"Retirer cet onglet de {args.refaire_onglet} ?"):
        print("Rien n'a été modifié.")
        return 0
    try:
        sauvegarde = emission.refaire_onglet(profil, args.refaire_onglet, confirme=True)
    except (ValueError, RuntimeError, OSError) as exc:
        _erreur(f"Onglet — {exc}")
        return 1
    print(f"Onglet retiré (sauvegarde : {sauvegarde}) : relancez `facturation emettre --mois {mois}`, il sera réécrit "
          f"sous le même numéro.")
    return 0


def _afficher_rapport(rapport) -> None:
    print(f"\nRAPPORT D'ÉMISSION (exécution {rapport.execution})")
    lignes = [f"  émise         : {n}" for n in rapport.emises]
    lignes += [f"  déjà émise    : {n}" for n in rapport.deja_emises]
    lignes += [f"  NON CONFORME  : {n} — ne pas envoyer" for n in rapport.non_conformes]
    lignes += [f"  bloquée       : {i} — {motif}" for i, motif in rapport.bloquees]
    lignes += [f"  en échec      : {i} — étape {etape} : {motif}" for i, etape, motif in rapport.en_echec]
    lignes += [f"  sautée        : {i} — {motif}" for i, motif in rapport.sautees]
    lignes += [f"  Cours         : {n} — {detail}" for n, detail in rapport.avertissements]
    print("\n".join(lignes) if lignes else "  Rien à émettre.")


def _emettre(args: argparse.Namespace) -> int:
    from facturation import emission, master
    from facturation import preparation as prp

    contexte = _contexte(args)
    if contexte is None:
        return 1
    profil, mois = contexte
    if args.abandonner is not None:
        return _abandonner(args, profil, mois)
    if args.refaire_onglet is not None:
        return _refaire_onglet(args, profil, mois)

    try:
        preparation = prp.lire_preparation(profil, mois)
    except ValueError as exc:
        _erreur(f"Émission — {exc}")
        return 1
    if preparation is None:
        _erreur(f"Émission — aucune préparation pour ce mois : lancez `facturation preparer --mois {mois}`")
        return 1
    identifiants = None
    if args.facture:
        numeros = prp.numeros_courts(preparation)
        identifiants = [numeros.get(f.strip().upper(), f.strip()) for f in args.facture]
    try:
        master.lire_master(profil.master)  # MASTER abîmé : un refus clair, avant l'état et le plan (T-EMI-33)
        etats = emission.etat_du_mois(profil, mois)
        print("\nOÙ ON EN EST :")
        _afficher_etat(etats)
        print()
        print(emission.plan_emission(profil, mois, identifiants=identifiants))
    except (ValueError, OSError, master.MasterVerrouille) as exc:
        _erreur(f"Émission — {exc}")
        return 1
    if args.dry_run:
        print("\n[dry-run] Rien n'a été écrit.")
        return 0
    a_emettre = any(e.statut in ("prête à émettre", "en émission") for e in etats)
    if not _confirmer(args.oui, "\nLancer l'émission ?"):
        print("Émission non lancée : rien n'a été écrit.")
        return 3 if a_emettre else 0
    lu, contenu = _lire_fichier_agenda(args.fichier)
    if not lu:
        return 1
    try:
        rapport = emission.emettre(profil, mois, identifiants=identifiants, contenu_ics=contenu,
                                   recontrole=not args.sans_recontrole)
    except (ValueError, OSError, master.MasterVerrouille) as exc:
        _erreur(f"Émission — {exc} (relancez `facturation emettre` : seules les étapes restantes seront refaites)")
        return 1
    _afficher_rapport(rapport)
    try:
        chemin = emission.ecrire_a_envoyer(profil, mois)
        print(f"\nÀ envoyer : {chemin}")
    except (ValueError, OSError) as exc:
        _erreur(f"À envoyer — {exc}")
    print(emission.MESSAGE_RIEN_ENVOYE)
    return rapport.code_retour


# ──────────────────────────────────────────────────────────────────────
# etat
# ──────────────────────────────────────────────────────────────────────


_STATUTS_SANS_ACTION = ("émise", "refusée", "abandonnée")


def _etat(args: argparse.Namespace) -> int:
    from facturation import emission
    from facturation import preparation as prp

    contexte = _contexte(args)
    if contexte is None:
        return 1
    profil, mois = contexte
    try:
        if prp.lire_preparation(profil, mois) is None:
            _erreur(f"État — aucune préparation pour ce mois : lancez `facturation preparer --mois {mois}`")
            return 1
        etats = emission.etat_du_mois(profil, mois)
    except (ValueError, OSError) as exc:
        _erreur(f"État — {exc}")
        return 1
    _afficher_etat(etats)
    print(f"\nDossier : {chemins.dossier_mois(profil, mois)}")
    return 3 if any(e.statut not in _STATUTS_SANS_ACTION for e in etats) else 0
