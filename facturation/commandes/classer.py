"""Commandes `facturation classer` et `facturation corriger` : décisions sur le mois préparé (F-16b).

    facturation classer [--mois AAAA-MM] [--profil CHEMIN]
    facturation corriger [--mois AAAA-MM] (--exclure S12 --raison "…" | --inclure S12|F2
                         | --bon-commande F2=REF | --annuler DEC_ID) [--profil CHEMIN]

`classer` parcourt la file à classer de la préparation courante (`preparation.json`), créneau par
créneau, dans l'ordre chronologique. Pour chaque créneau, il propose les lignes de `Correspondances`
dont l'intitulé est proche, puis les lignes de `Tarifs` (école, module, classe), ou bien `exclure`,
`passer` et `quitter` ; la réponse se tape en mot entier, sans défaut (`commandes.demander`). Aucun
taux ni aucune école ne se saisit librement : seules des lignes existantes sont proposées. Après le
choix d'une ligne, la règle possible est montrée (aperçu avant toute écriture dans le MASTER), puis
« Garder comme règle ? (oui / non) » : la décision ponctuelle est toujours enregistrée
(`decisions.enregistrer_decision`), et avec « oui » la règle est gardée en plus
(`decisions.garder_regle`, seule écriture dans le MASTER). Fin : « Relancez `facturation preparer`
pour mettre les aperçus à jour ».

`classer --json` (F-61) n'interroge pas : il rend la file à classer en JSON, chaque créneau avec sa
clé de séance et les clés des lignes candidates du MASTER (`fichier_decisions.questions`), à
donner à un LLM, qui répond par un fichier de décisions (`facturation decisions appliquer`).

`corriger` enregistre une décision : il résout les numéros courts (`S<n>`, `F<n>`) dans la
préparation courante, affiche la décision, puis l'enregistre avec la clé complète.

Codes (§ 1.6 et 5) : 0, ou 1 en cas d'erreur ; 2 pour une erreur d'usage d'argparse (deux actions,
ou aucune, pour `corriger`). La première ligne est toujours « Mois : … — entité … ».

Lectures retenues (validées par Adrian le 28/11/2026), là où le contrat se tait :
- chaque proposition s'affiche sur une ligne qui commence par le mot à taper : `c1`, `c2`… pour les
  lignes de `Correspondances` (au plus 5, les plus proches de l'intitulé ou du code du créneau,
  proximité d'au moins 0,6 sans tenir compte de la casse ni des accents, ou l'un qui commence par
  l'autre), `t1`, `t2`… pour toutes les lignes de `Tarifs` dont la clé désigne un taux lisible (dans
  l'ordre de l'onglet, une fois par clé) ; une ligne dont la clé tarif, le mode ou la valeur seraient
  refusés n'est pas proposée ;
- une ligne de `Tarifs` donne le mode « agenda » ; une ligne de `Correspondances` donne son mode et
  sa valeur ; la règle gardée est de type « code » si la description du créneau porte un code
  d'événement valide, « exact » sinon ; quand aucune règle n'est possible (code mal formé, règle déjà
  présente), la raison s'affiche, la question n'est pas posée et la décision vaut pour le mois ;
- `exclure` demande la raison (obligatoire, redemandée si vide) et ne pose pas « Garder comme règle ? »
  (`Correspondances` ne garde pas d'exclusion) ;
- les décisions s'enregistrent créneau par créneau : « quitter » garde celles déjà prises et rend 0 ;
  la fin de l'entrée (EOF) ou Ctrl+C n'enregistre rien pour le créneau en cours et rend 1 ; une file
  vide rend 0 sans rien demander ; une erreur d'enregistrement arrête la commande (code 1) ;
- `corriger` : `--exclure` vise une séance, `--bon-commande` une facture, `--inclure` l'une ou
  l'autre ; la clé complète (cle_seance ou identifiant) est acceptée comme le numéro court ;
  `--raison` ne s'emploie qu'avec `--exclure` ; un id d'`--annuler` se lit sans tenir compte de la
  casse ; la commande rappelle comment annuler la décision enregistrée.

Constats de revue de F-16b (validés par Adrian le 28/11/2026) : une règle « existe déjà » se juge comme
`garder_regle` (`decisions.forme_regle` : accents et espaces internes comptent) ; un créneau déjà
décidé (`classer` ou `exclure` active) depuis la préparation n'est plus proposé : une ligne cite la
décision et comment l'annuler ; l'intitulé s'affiche masqué (`masquer_secrets`, § 1.6) ; une règle
écrite sans être journalisée (`decisions.RegleNonJournalisee`) n'est jamais dite « non gardée ».
"""

from __future__ import annotations

import argparse
import difflib
import re
import sys
import unicodedata
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from facturation import chemins, master
from facturation.commandes import ERREUR, ETIQUETTES, argument_mois, charger_profil, demander, entete, mois_par_defaut
from facturation.fichiers import masquer_secrets

QUESTION_CHOIX = "Votre choix"
QUESTION_GARDER = "Garder comme règle ?"
EXCLURE, PASSER, QUITTER = "exclure", "passer", "quitter"
OUI, NON = "oui", "non"

SEUIL_PROXIMITE = 0.6
PROCHES_MAX = 5

_JOURS = ("lun.", "mar.", "mer.", "jeu.", "ven.", "sam.", "dim.")
_NUMERO_COURT_RE = re.compile(r"([SF])([0-9]+)")
_JETON_CODE_RE = re.compile(r"#[\w-]+")
_SORTES = {"S": "séance", "F": "facture"}


class _Refus(ValueError):
    """Demande refusée avant tout enregistrement ; le message dit quoi corriger."""


class _Interruption(Exception):
    """Fin de l'entrée (EOF) ou Ctrl+C au milieu d'un créneau."""


def ajouter(sous) -> None:
    """Déclare `classer` et `corriger` dans les sous-commandes de `facturation`."""
    classer = sous.add_parser("classer", help="Classer un à un les créneaux à classer du mois préparé")
    classer.add_argument("--mois", type=argument_mois, default=None,
                         help="Mois préparé, AAAA-MM (défaut : selon le jour de lancement du profil)")
    classer.add_argument("--profil", type=Path, default=None, help="Profil à utiliser (défaut : emplacement standard)")
    classer.add_argument("--json", action="store_true",
                         help="Exporter la file à classer en JSON (questions du moteur, F-61), sans rien demander "
                              "ni écrire")
    classer.set_defaults(func=_classer)

    corriger = sous.add_parser("corriger", help="Enregistrer une décision sur le mois préparé")
    corriger.add_argument("--mois", type=argument_mois, default=None,
                          help="Mois préparé, AAAA-MM (défaut : selon le jour de lancement du profil)")
    action = corriger.add_mutually_exclusive_group(required=True)
    action.add_argument("--exclure", metavar="S<n>", default=None,
                        help="Retirer une séance de la facturation du mois (avec --raison)")
    action.add_argument("--inclure", metavar="S<n>|F<n>", default=None,
                        help="Réintégrer une séance « même jour sans heure », ou lever le blocage « période déjà "
                             "facturée hors outil » d'une facture")
    action.add_argument("--bon-commande", dest="bon_commande", metavar="F<n>=REF", default=None,
                        help="Référence du bon de commande d'une facture")
    action.add_argument("--annuler", metavar="DEC_ID", default=None, help="Annuler une décision par son id")
    corriger.add_argument("--raison", default=None, help="Raison de l'exclusion (obligatoire avec --exclure)")
    corriger.add_argument("--profil", type=Path, default=None, help="Profil à utiliser (défaut : emplacement standard)")
    corriger.set_defaults(func=_corriger)


# ──────────────────────────────────────────────────────────────────────
# Outils communs
# ──────────────────────────────────────────────────────────────────────


def _erreur(message: str) -> None:
    print(f"{ETIQUETTES[ERREUR]}{message}", file=sys.stderr)


def _texte(valeur: Any) -> str:
    if valeur is None:
        return ""
    if isinstance(valeur, float) and valeur.is_integer():
        valeur = int(valeur)
    return str(valeur).strip()


def _maintenant(profil) -> datetime:
    return datetime.now(ZoneInfo(profil.fuseau))


def _relancer(mois: str) -> str:
    return f"Relancez `facturation preparer --mois {mois}` pour mettre les aperçus à jour."


def _preparation(profil, mois: str):
    """La préparation du mois, ou None après avoir affiché pourquoi il n'y en a pas."""
    from facturation import preparation as prp

    try:
        preparation = prp.lire_preparation(profil, mois)
    except ValueError as exc:
        _erreur(f"Préparation — {exc}")
        return None
    if preparation is None:
        _erreur(f"Préparation — aucune préparation pour ce mois : lancez `facturation preparer --mois {mois}`")
    return preparation


def _horaire(debut: datetime, fin: datetime) -> str:
    return f"{_JOURS[debut.weekday()]} {debut:%d/%m/%Y}, {debut:%H:%M}–{fin:%H:%M}"


def _taux(valeur: float) -> str:
    texte = f"{valeur:.2f}".rstrip("0").rstrip(".").replace(".", ",")
    return f"{texte} €/h"


def _valeur_texte(valeur: float | None) -> str:
    """Valeur d'un mode d'heures, écrite en texte dans une décision (« 0.875 », « 7 »)."""
    if valeur is None:
        return ""
    nombre = float(valeur)
    return str(int(nombre)) if nombre.is_integer() else repr(nombre)


# ──────────────────────────────────────────────────────────────────────
# `facturation classer` : propositions
# ──────────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Proposition:
    """Une ligne existante du MASTER proposée pour classer un créneau."""

    mot: str
    libelle: str
    ecole: str
    module: str
    promotion: str
    cle_tarif: str
    mode_heures: str
    valeur: float | None


def _forme(texte: Any) -> str:
    """Forme de rapprochement : sans casse, sans accents, espaces réduits."""
    decompose = unicodedata.normalize("NFD", _texte(texte).casefold())
    return " ".join("".join(c for c in decompose if not unicodedata.combining(c)).split())


def _proximite(seance, cle: Any) -> float:
    """Proximité (0 à 1) entre une clé de `Correspondances` et l'intitulé ou un code du créneau."""
    cible = _forme(cle)
    if not cible:
        return 0.0
    candidats = [_forme(seance.intitule), *(_forme(code) for code in _JETON_CODE_RE.findall(seance.description or ""))]
    meilleure = 0.0
    for candidat in candidats:
        if not candidat:
            continue
        if candidat.startswith(cible) or cible.startswith(candidat):
            return 1.0
        meilleure = max(meilleure, difflib.SequenceMatcher(None, candidat, cible).ratio())
    return meilleure


def _taux_de(cle_tarif: str, ecole: str, lu) -> float | None:
    """Taux de la clé si elle désigne une ligne de Tarifs de cette école, au taux lisible ; sinon None."""
    from facturation.heures import ligne_tarif, taux_horaire
    from facturation.sessions import code_ecole

    try:
        ligne = ligne_tarif(cle_tarif, lu.tarifs, ecoles=lu.ecoles)
        taux = taux_horaire(cle_tarif, lu.tarifs, ecoles=lu.ecoles)
        if code_ecole(ecole, lu.ecoles) != code_ecole(ligne.get("École"), lu.ecoles):
            return None
    except ValueError:
        return None
    return taux


def _mode_et_valeur(ligne) -> tuple[str, float | None] | None:
    """Mode d'heures et valeur d'une ligne de `Correspondances`, ou None s'ils seraient refusés."""
    from facturation.classement import MODE_AGENDA, MODE_TRANCHES, MODES_HEURES

    mode = _forme(ligne.get("Mode heures")) or MODE_AGENDA
    if mode not in MODES_HEURES:
        return None
    if mode in (MODE_AGENDA, MODE_TRANCHES):
        return mode, None
    valeur = ligne.get("Valeur")
    if isinstance(valeur, bool) or not isinstance(valeur, (int, float)) or not valeur >= 0:
        return None
    return mode, float(valeur)


def mode_par_defaut(code: str, lu, cle_tarif: str = "") -> str | None:
    """Mode d'heures d'une ligne de `Tarifs` proposée pour l'école, ou None : pas de proposition (F-77).

    - `tranches` si l'école a une grille dans `Règles_facturation` ; None si sa grille est illisible ;
    - None si une règle de `Correspondances` de l'école sur cette clé tarif compte ses heures autrement
      que l'agenda (`coefficient`, `forfait`) : la valeur de la séance ne se devine pas, la question va
      à l'utilisateur, ou une de ces règles est proposée si elle est proche du créneau ;
    - `agenda` sinon.

    Une école facturée par tranches ne compte jamais la durée de l'agenda : proposer le mode `agenda`
    pour une de ses séances la ferait surfacturer (une séance de 9 h à 13 h 30 compterait 4,5 h au
    lieu des 4 h de ses deux tranches). De même pour une clé tarif comptée au coefficient.
    """
    from facturation.classement import MODE_AGENDA, MODE_TRANCHES
    from facturation.regles import tranches_de_l_ecole
    from facturation.sessions import code_ecole

    try:
        grille = tranches_de_l_ecole(getattr(lu, "regles_facturation", None) or [], code)
    except ValueError:
        return None
    if grille:
        return MODE_TRANCHES
    for ligne in getattr(lu, "correspondances", None) or []:
        if _forme(ligne.get("Clé tarif")) != _forme(cle_tarif):
            continue
        try:
            if (code_ecole(ligne.get("École"), lu.ecoles) or "") != code:
                continue
        except ValueError:
            continue
        if (_forme(ligne.get("Mode heures")) or MODE_AGENDA) != MODE_AGENDA:
            return None
    return MODE_AGENDA


def propositions_tarifs(lu) -> list[Proposition]:
    """Une proposition par ligne de `Tarifs` au taux lisible (`t1`, `t2`…), une fois par clé, au mode
    de l'école (`mode_par_defaut`) ; aucune quand ce mode ne se déduit pas."""
    from facturation.sessions import code_ecole

    propositions: list[Proposition] = []
    vues: set[str] = set()
    for ligne in lu.tarifs:
        module, classe = _texte(ligne.get("Module / Matière")), _texte(ligne.get("Classe / Programme"))
        try:
            code = code_ecole(ligne.get("École"), lu.ecoles)
        except ValueError:
            continue
        if not (code and module and classe):
            continue
        cle = f"{code}|{module}|{classe}"
        taux = _taux_de(cle, code, lu)
        mode = mode_par_defaut(code, lu, cle)
        if taux is None or mode is None or _forme(cle) in vues:
            continue
        vues.add(_forme(cle))
        mot = f"t{len(propositions) + 1}"
        contrat = _texte(ligne.get("Réf. contrat"))
        en_tranches = " — par tranches" if mode != "agenda" else ""
        libelle = (f"{mot}  {code} — {module} / {classe} — {_taux(taux)}{en_tranches}"
                   f"{f' — contrat {contrat}' if contrat else ''}")
        propositions.append(Proposition(mot, libelle, code, module, classe, cle, mode, None))
    return propositions


def propositions_correspondances(seance, lu) -> list[Proposition]:
    """Les lignes de `Correspondances` dont la clé est proche de l'intitulé ou du code du créneau
    (`c1`, `c2`…, au plus `PROCHES_MAX`, la plus proche d'abord)."""
    from facturation.sessions import code_ecole

    notees = []
    for rang, ligne in enumerate(lu.correspondances):
        score = _proximite(seance, ligne.get("Clé"))
        if score < SEUIL_PROXIMITE:
            continue
        mode_valeur = _mode_et_valeur(ligne)
        cle_tarif = _texte(ligne.get("Clé tarif"))
        try:
            ecole = code_ecole(ligne.get("École"), lu.ecoles) or ""
        except ValueError:
            continue
        if mode_valeur is None or not ecole or _taux_de(cle_tarif, ecole, lu) is None:
            continue
        notees.append((-score, rang, ligne, ecole, cle_tarif, mode_valeur))
    propositions: list[Proposition] = []
    vues: set[tuple] = set()
    for _, _, ligne, ecole, cle_tarif, (mode, valeur) in sorted(notees, key=lambda n: n[:2]):
        module, promotion = _texte(ligne.get("Module")), _texte(ligne.get("Promotion"))
        identite = (ecole, _forme(module), _forme(promotion), _forme(cle_tarif), mode, valeur)
        if identite in vues:
            continue
        vues.add(identite)
        mot = f"c{len(propositions) + 1}"
        heures = (" — par tranches" if mode == "tranches" else "") if valeur is None else \
            f" — {mode} {_valeur_texte(valeur).replace('.', ',')}"
        taux = _taux_de(cle_tarif, ecole, lu)
        libelle = (f"{mot}  « {_texte(ligne.get('Clé'))} » ({_texte(ligne.get('Type de clé'))}) → {ecole} — "
                   f"{module} / {promotion} — {_taux(taux)}{heures} (clé tarif {cle_tarif})")
        propositions.append(Proposition(mot, libelle, ecole, module, promotion, cle_tarif, mode, valeur))
        if len(propositions) == PROCHES_MAX:
            break
    return propositions


def _regle_possible(seance, choix: Proposition, existantes: list[tuple[Any, Any]], aujourd_hui: date):
    """(ligne de Correspondances à garder, None) ou (None, raison pour laquelle aucune règle n'est possible)."""
    from facturation import decisions as D
    from facturation.classement import ligne_correspondance

    erreur: ValueError | None = None
    for type_cle in ("code", "exact"):
        try:
            ligne = ligne_correspondance(seance, ecole=choix.ecole, module=choix.module, promotion=choix.promotion,
                                         cle_tarif=choix.cle_tarif, mode_heures=choix.mode_heures,
                                         valeur=choix.valeur, type_cle=type_cle, garde_le=aujourd_hui)
        except ValueError as exc:
            erreur = exc
            continue
        # même comparaison que `garder_regle` et le classement : accents et espaces internes comptent
        cherche = (D.forme_regle(ligne["Clé"]), D.forme_regle(ligne["Type de clé"]))
        if any((D.forme_regle(cle), D.forme_regle(type_)) == cherche for cle, type_ in existantes):
            return None, (f"la règle « {ligne['Clé']} » ({ligne['Type de clé']}) existe déjà dans Correspondances "
                          "(gardée plus tôt, elle s'applique au lancement suivant ; sinon, elle est en double : "
                          "corrigez-la dans le MASTER)")
        return ligne, None
    return None, str(erreur)


def _apercu_regle(ligne) -> str:
    valeur = "" if ligne["Valeur"] is None else f" {_valeur_texte(ligne['Valeur']).replace('.', ',')}"
    return (f"clé « {ligne['Clé']} », type {ligne['Type de clé']}, école {ligne['École']}, module "
            f"{ligne['Module'] or '—'}, promotion {ligne['Promotion'] or '—'}, clé tarif {ligne['Clé tarif']}, "
            f"mode {ligne['Mode heures']}{valeur}, gardée le {ligne['Gardée le']:%d/%m/%Y}")


# ──────────────────────────────────────────────────────────────────────
# `facturation classer` : boucle
# ──────────────────────────────────────────────────────────────────────


def _demander(question: str, reponses) -> str:
    try:
        reponse = demander(question, reponses)
    except KeyboardInterrupt:
        raise _Interruption from None
    if reponse is None:
        raise _Interruption
    return reponse


def _demander_raison() -> str:
    while True:
        try:
            raison = input("Raison de l'exclusion (obligatoire) : ").strip()
        except (EOFError, KeyboardInterrupt):
            raise _Interruption from None
        if raison:
            return raison


@dataclass
class _Bilan:
    decisions: int = 0
    regles: int = 0


def _afficher_creneau(numero: int, total: int, court: str, a_classer, proches, tarifs) -> None:
    seance = a_classer.seance
    print()
    print(f"Créneau {numero} / {total} — {court} — {_horaire(seance.debut, seance.fin)} — "
          f"« {masquer_secrets(seance.intitule)} » "
          f"({a_classer.raison})")
    description = " ".join(masquer_secrets(seance.description or "").split())
    if description:
        print(f"  Description : {description[:100]}{'…' if len(description) > 100 else ''}")
    print("  Règles proches (Correspondances) :" + ("" if proches else " aucune"))
    for p in proches:
        print(f"    {p.libelle}")
    print("  Lignes de Tarifs :" + ("" if tarifs else " aucune"))
    for p in tarifs:
        print(f"    {p.libelle}")
    print(f"  Ou : {EXCLURE} (pas facturé ce mois-ci), {PASSER} (laisser à classer), {QUITTER} (arrêter).")


def _enregistrer(profil, preparation, nature: str, cible: str, valeurs: dict[str, str], bilan: _Bilan) -> None:
    from facturation import decisions as D

    decision = D.nouvelle_decision(nature, cible, valeurs, mois=preparation.mois, maintenant=_maintenant(profil),
                                   poste=master.poste_courant())
    D.enregistrer_decision(profil, decision, preparation=preparation)
    bilan.decisions += 1
    print(f"  Décision enregistrée pour {preparation.mois} (id {decision.id}).")


def _traiter_creneau(profil, preparation, a_classer, choix: str, propositions: dict[str, Proposition],
                     existantes: list[tuple[Any, Any]], bilan: _Bilan) -> None:
    """Enregistre la décision du créneau (et la règle, sur « oui »). Les questions qui restent sont
    posées avant toute écriture : une interruption n'enregistre rien pour le créneau."""
    from facturation import decisions as D

    seance = a_classer.seance
    cle = chemins.cle_seance(seance)
    intitule = masquer_secrets(seance.intitule)
    if choix == EXCLURE:
        raison = _demander_raison()
        print(f"  Décision : exclure « {intitule} » du {seance.debut:%d/%m/%Y} ; raison : {raison}")
        _enregistrer(profil, preparation, D.EXCLURE, cle, {"raison": raison}, bilan)
        print("  Exclusion pour ce mois seulement : Correspondances ne garde pas d'exclusion.")
        return

    retenue = propositions[choix]
    valeurs = {"ecole": retenue.ecole, "module": retenue.module, "promotion": retenue.promotion,
               "cle_tarif": retenue.cle_tarif, "mode_heures": retenue.mode_heures,
               "valeur": _valeur_texte(retenue.valeur)}
    heures = "heures de l'agenda" if retenue.valeur is None else (
        f"{retenue.mode_heures} {_valeur_texte(retenue.valeur).replace('.', ',')}")
    print(f"  Décision : classer « {intitule} » du {seance.debut:%d/%m/%Y} → {retenue.ecole} — "
          f"{retenue.module} / {retenue.promotion} (clé tarif {retenue.cle_tarif}, {heures})")
    ligne, raison = _regle_possible(seance, retenue, existantes, _maintenant(profil).date())
    if ligne is None:
        print(f"  Aucune règle possible : {raison}. La décision vaut pour ce mois seulement.")
        _enregistrer(profil, preparation, D.CLASSER, cle, valeurs, bilan)
        return
    print(f"  Règle possible dans Correspondances : {_apercu_regle(ligne)}.")
    garder = _demander(QUESTION_GARDER, (OUI, NON))
    _enregistrer(profil, preparation, D.CLASSER, cle, valeurs, bilan)
    if garder == OUI:
        try:
            sauvegarde = D.garder_regle(profil, seance, ecole=retenue.ecole, module=retenue.module,
                                        promotion=retenue.promotion, cle_tarif=retenue.cle_tarif,
                                        mode_heures=retenue.mode_heures, valeur=retenue.valeur,
                                        type_cle=ligne["Type de clé"], confirme=True)
        except D.RegleNonJournalisee as exc:
            raise RuntimeError(f"la décision pour {preparation.mois} est enregistrée ; {exc}") from exc
        except (ValueError, OSError, RuntimeError) as exc:
            raise RuntimeError(
                f"règle non gardée (la décision pour {preparation.mois} est enregistrée) : {exc}"
            ) from exc
        existantes.append((ligne["Clé"], ligne["Type de clé"]))
        bilan.regles += 1
        print(f"  Règle gardée dans Correspondances (sauvegarde du MASTER : {sauvegarde.name}) ; elle "
              "s'applique au lancement suivant.")


def _bilan(bilan: _Bilan, mois: str) -> None:
    print()
    if not bilan.decisions:
        print("Aucune décision enregistrée.")
        return
    regles = f", {bilan.regles} règle(s) gardée(s)" if bilan.regles else ""
    print(f"{bilan.decisions} décision(s) enregistrée(s){regles}. {_relancer(mois)}")


def _classer(args: argparse.Namespace) -> int:
    from facturation import decisions as D
    from facturation import preparation as prp

    profil = charger_profil(args.profil)
    if profil is None:
        return 1
    mois = args.mois or mois_par_defaut(profil, date.today())
    if args.json:
        return _questions_json(profil, mois)
    print(entete(profil, mois))
    preparation = _preparation(profil, mois)
    if preparation is None:
        return 1
    try:
        actives = D.decisions_actives(profil, mois)
    except (ValueError, OSError) as exc:
        _erreur(f"Journal du mois — {exc}")
        return 1
    decidees = {d.cible: d for d in actives if d.nature in (D.CLASSER, D.EXCLURE)}
    courts = {cle: court for court, cle in prp.numeros_courts(preparation).items()}
    file = []
    for a_classer in preparation.a_classer:   # décidé depuis la préparation : ne pas le reproposer en silence
        cle = chemins.cle_seance(a_classer.seance)
        d = decidees.get(cle)
        if d is None:
            file.append(a_classer)
            continue
        print(f"{courts.get(cle, cle)} — « {masquer_secrets(a_classer.seance.intitule)} » : déjà décidé (décision "
              f"{d.id}, {d.nature}) ; pour la changer : facturation corriger --mois {mois} --annuler {d.id}")
    if not file:
        print("Aucun créneau à classer pour ce mois.")
        return 0
    try:
        lu = master.lire_master(profil.master)
    except (FileNotFoundError, master.MasterInvalide, master.MasterVerrouille) as exc:
        _erreur(f"MASTER — {exc}")
        return 1
    if "Tarifs" in lu.suivi_invalide:
        print(f"  Tarifs illisible : {lu.suivi_invalide['Tarifs']}")
    tarifs = propositions_tarifs(lu)
    existantes = [(r.get("Clé"), r.get("Type de clé")) for r in lu.correspondances]
    print(f"{len(file)} créneau(x) à classer. Choisissez une ligne existante du MASTER : aucun taux ni aucune "
          "école ne se saisit librement.")
    bilan = _Bilan()
    code = 0
    try:
        for numero, a_classer in enumerate(file, start=1):
            proches = propositions_correspondances(a_classer.seance, lu)
            propositions = {p.mot: p for p in (*proches, *tarifs)}
            cle = chemins.cle_seance(a_classer.seance)
            _afficher_creneau(numero, len(file), courts.get(cle, cle), a_classer, proches, tarifs)
            choix = _demander(QUESTION_CHOIX, (*propositions, EXCLURE, PASSER, QUITTER))
            if choix == QUITTER:
                break
            if choix == PASSER:
                continue
            try:
                _traiter_creneau(profil, preparation, a_classer, choix, propositions, existantes, bilan)
            except (ValueError, OSError, RuntimeError) as exc:   # MasterVerrouille et ClasseurVerrouille compris
                _erreur(f"Classement arrêté — {exc}")
                code = 1
                break
    except _Interruption:
        print()
        print("Entrée interrompue : rien n'est enregistré pour ce créneau.")
        code = 1
    _bilan(bilan, mois)
    return code


def _questions_json(profil, mois: str) -> int:
    """`classer --json` : la file à classer et les lignes candidates du MASTER, en JSON (F-61)."""
    from facturation import decisions as D
    from facturation import fichier_decisions as FD
    from facturation import preparation as prp
    from facturation import sorties_json

    def echec(message: str) -> int:
        _erreur(message)
        return sorties_json.erreur("classer", profil.entite, message)

    try:
        preparation = prp.lire_preparation(profil, mois)
    except ValueError as exc:
        return echec(f"Préparation — {exc}")
    if preparation is None:
        return echec(f"Préparation — aucune préparation pour ce mois : lancez `facturation preparer --mois {mois}`")
    try:
        actives = D.decisions_actives(profil, mois)
        lu = master.lire_master(profil.master)
    except (ValueError, OSError, master.MasterVerrouille) as exc:
        return echec(f"MASTER ou journal du mois — {exc}")
    return sorties_json.sortir("classer", profil.entite, 0, **FD.questions(preparation, lu, actives))


# ──────────────────────────────────────────────────────────────────────
# `facturation corriger`
# ──────────────────────────────────────────────────────────────────────


def _seances_lisibles(preparation) -> dict[str, str]:
    """cle_seance → description lisible, pour afficher la décision."""
    lisibles: dict[str, str] = {}
    for a in preparation.a_classer:
        s = a.seance
        lisibles[chemins.cle_seance(s)] = f"{_horaire(s.debut, s.fin)} « {masquer_secrets(s.intitule)} » (à classer)"
    for d in preparation.deja_facturees:
        lisibles[d.cle_seance] = f"{_JOURS[d.date.weekday()]} {d.date:%d/%m/%Y} (déjà facturée sur {d.n_facture}, " \
                                 f"{d.certitude})"
    for b in preparation.brouillons:
        for ligne in b.lignes:
            lisibles[ligne.cle_seance] = (f"{_horaire(ligne.debut, ligne.fin)} « {masquer_secrets(ligne.intitule)} » "
                                          f"({b.identifiant})")
    return lisibles


def _resoudre(texte: str, sortes: str, preparation, numeros: dict[str, str], option: str) -> tuple[str, str]:
    """(numéro court ou clé tapée, clé complète) ; `_Refus` qui cite la valeur sinon."""
    from facturation import decisions as D

    tape = texte.strip()
    attendu = " ou ".join(f"une {_SORTES[s]} ({s}…)" for s in sortes)
    numero = _NUMERO_COURT_RE.fullmatch(tape.upper())
    if numero:
        court = tape.upper()
        if numero.group(1) not in sortes:
            raise _Refus(f"{option} {tape} : numéro de {_SORTES[numero.group(1)]}, alors que {option} vise {attendu}")
        if court not in numeros:
            connus = sorted((k for k in numeros if k[0] == numero.group(1)), key=lambda k: int(k[1:]))
            plage = f"{connus[0]} à {connus[-1]}" if connus else "aucun"
            raise _Refus(f"{option} {tape} : numéro court inconnu dans la préparation de {preparation.mois} "
                         f"({_SORTES[numero.group(1)]}s : {plage}) ; "
                         f"voyez `facturation apercu --mois {preparation.mois}`")
        return court, numeros[court]
    if "S" in sortes and tape in D.cles_seances(preparation):
        return tape, tape
    if "F" in sortes and tape.upper() in {b.identifiant for b in preparation.brouillons}:
        return tape.upper(), tape.upper()
    raise _Refus(f"{option} « {tape} » : ni un numéro court, ni une clé de la préparation de {preparation.mois} ; "
                 f"{option} vise {attendu} (ex. S12, F2)")


def _demande(args: argparse.Namespace, profil, preparation) -> tuple[str, str, dict[str, str], str]:
    """(nature, cible complète, valeurs, description affichée) de la décision demandée."""
    from facturation import decisions as D
    from facturation import preparation as prp

    if args.raison is not None and args.exclure is None:
        raise _Refus("--raison ne s'emploie qu'avec --exclure")
    numeros = prp.numeros_courts(preparation)
    lisibles = _seances_lisibles(preparation)
    if args.exclure is not None:
        if args.raison is None or not args.raison.strip():
            raise _Refus("--exclure exige une raison non vide : --raison « … » (pourquoi la séance n'est pas facturée)")
        court, cle = _resoudre(args.exclure, "S", preparation, numeros, "--exclure")
        raison = args.raison.strip()
        return D.EXCLURE, cle, {"raison": raison}, (
            f"exclure la séance {court} — {lisibles.get(cle, cle)} [{cle}] ; raison : {raison}")
    if args.inclure is not None:
        court, cible = _resoudre(args.inclure, "SF", preparation, numeros, "--inclure")
        if cible in {b.identifiant for b in preparation.brouillons}:
            quoi = f"la facture {court} [{cible}] : lever le blocage « période déjà facturée hors outil »"
        else:
            quoi = f"la séance {court} — {lisibles.get(cible, cible)} [{cible}]"
        return D.INCLURE, cible, {}, f"inclure {quoi}"
    if args.bon_commande is not None:
        numero, signe, reference = args.bon_commande.partition("=")
        if not signe:
            raise _Refus(f"--bon-commande {args.bon_commande} : forme attendue F<n>=RÉFÉRENCE (ex. F2=BC-0042), "
                         "le numéro de la facture, le signe =, puis la référence du bon de commande")
        court, identifiant = _resoudre(numero, "F", preparation, numeros, "--bon-commande")
        if not reference.strip():
            raise _Refus(f"--bon-commande {numero.strip()}= : référence du bon de commande vide")
        return D.BON_COMMANDE, identifiant, {"bon_commande": reference.strip()}, (
            f"bon de commande « {reference.strip()} » pour la facture {court} [{identifiant}]")
    identifiant = args.annuler.strip().lower()
    try:
        actives = {d.id: d for d in D.decisions_actives(profil, preparation.mois)}
    except (ValueError, OSError):   # journal illisible : `enregistrer_decision` le dira
        actives = {}
    visee = actives.get(identifiant)
    detail = f" ({visee.nature} {visee.cible})" if visee is not None else ""
    return D.ANNULER, identifiant, {}, f"annuler la décision {identifiant}{detail}"


def _corriger(args: argparse.Namespace) -> int:
    from facturation import decisions as D

    profil = charger_profil(args.profil)
    if profil is None:
        return 1
    mois = args.mois or mois_par_defaut(profil, date.today())
    print(entete(profil, mois))
    preparation = _preparation(profil, mois)
    if preparation is None:
        return 1
    try:
        nature, cible, valeurs, description = _demande(args, profil, preparation)
    except _Refus as exc:
        _erreur(f"Décision refusée — {exc} ; rien n'est enregistré")
        return 1
    decision = D.nouvelle_decision(nature, cible, valeurs, mois=mois, maintenant=_maintenant(profil),
                                   poste=master.poste_courant())
    print(f"Décision : {description}")
    try:
        D.enregistrer_decision(profil, decision, preparation=preparation)
    except (ValueError, OSError, master.MasterVerrouille) as exc:
        _erreur(f"Décision non enregistrée — {exc}")
        return 1
    print(f"Décision enregistrée (id {decision.id}). Pour l'annuler : "
          f"facturation corriger --mois {mois} --annuler {decision.id}")
    print(_relancer(mois))
    return 0
