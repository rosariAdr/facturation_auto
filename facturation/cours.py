"""cours.py — Suivi de l'onglet `Cours` du MASTER à l'émission (F-17b ; contrats des vagues 3 à 5, § 9, 15 et 16).

Ligne retenue pour un cours (module, promotion) d'un brouillon : `code_ecole(École)` (le code ou le libellé
de l'onglet `Écoles`, § 15), `Module / Matière` et `Classe / Groupe` égaux à (école, module, promotion),
sans tenir compte de la casse ni des espaces.

Mise à jour de la ligne retenue : `Heures facturées` += Σ heures du cours ; `Heures à facturer` =
max(0, `Heures à facturer` − Σ) ; le N° s'ajoute à `N° Facture liée` après une virgule, la valeur
historique restant en tête, telle quelle (§ 15). `Heures dispensées` et `Statut` ne changent pas.
Sonde : le N° figure dans `N° Facture liée` de chaque ligne retenue ; rien n'est donc compté deux fois.

Aucune ligne, plusieurs lignes, cellule à formule, onglet absent ou invalide (`suivi_invalide`) : rien
n'est écrit, et l'avertissement « à mettre à jour à la main » nomme la cause. Une ligne inscrite qui porte
plus d'heures facturées que dispensées donne, sans rien bloquer, le même avertissement sur « Heures
dispensées », que l'outil ne tient pas (F-26b, D6b). Le suivi ne bloque jamais
la facture. À l'abandon d'une facture dont le N° figure dans `Cours`, `rappel_abandon` demande de l'en
retirer à la main : l'outil ne le fait jamais lui-même.

Lectures retenues (Décidé : choix mineurs, `AGENTS.md` §0, règle du 10/12/2026), là où le contrat se tait :
- tout ou rien : au moindre avertissement, aucune ligne du brouillon n'est écrite (un refus porte sur
  toute la ligne retenue, et un brouillon à deux cours n'est jamais à moitié inscrit) ; l'avertissement
  nomme aussi chaque cours sans problème laissé non écrit ;
- deux séances dont le module ou la promotion ne diffèrent que par la casse ou les espaces relèvent d'un
  même cours : leurs heures s'additionnent, sous la graphie de la première séance ;
- une cellule d'heures vide compte pour 0 ; un texte (« — ») n'est jamais deviné : avertissement ;
- une valeur historique de `N° Facture liée` qui n'est pas du texte (date, nombre) n'est jamais réécrite :
  avertissement ;
- les heures se calculent en `Decimal`, comme `heures.montant` (12,3 − 9 donne 3,3) ;
- le N° se cherche comme mot entier dans `N° Facture liée` (après « , », « ; », « / », un espace ou un
  retour à la ligne), sans tenir compte de la casse ni des espaces : R_ABC0010 n'est pas R_ABC001 ;
- l'école n'est résolue que sur les lignes au module et à la classe d'un cours du brouillon : un libellé
  inconnu sur une ligne sans rapport ne gêne pas ;
- à l'émission, l'étape est « sans objet » au moindre avertissement, et le MASTER n'est pas enregistré ;
  elle l'est aussi quand un enregistrement par openpyxl perdrait une partie du MASTER (§ 15), quand une
  ligne retenue porte encore le N° d'une facture abandonnée (ses heures y sont peut-être encore
  comptées), et sur toute erreur imprévue (l'enregistrement atomique laisse alors le MASTER intact) ;
- le rappel d'abandon se fonde sur les lignes de `Cours` qui portent le N° (la vérité du disque) ; un
  onglet `Cours` illisible (`suivi_invalide`) donne un rappel de vérifier à la main.
"""

from __future__ import annotations

import math
import re
import unicodedata
from collections.abc import Mapping, Sequence
from decimal import Decimal
from typing import TYPE_CHECKING, Any

from openpyxl import load_workbook

from facturation import fichiers, journal, master
from facturation.sessions import code_ecole

if TYPE_CHECKING:
    from openpyxl.worksheet.worksheet import Worksheet

    from facturation.config import Profil
    from facturation.preparation import Brouillon

ONGLET = "Cours"
COLONNES = master.ONGLETS_SUIVI[ONGLET]
COL_ECOLE, COL_MODULE, COL_CLASSE = "École", "Module / Matière", "Classe / Groupe"
COL_FACTUREES, COL_A_FACTURER, COL_LIEE = "Heures facturées (h)", "Heures à facturer (h)", "N° Facture liée"
COL_DISPENSEES = "Heures dispensées (h)"
CIBLES = (COL_FACTUREES, COL_A_FACTURER, COL_LIEE)
A_LA_MAIN = "à mettre à jour à la main"
# Statuts de l'événement `emission` (schéma de P-0b), comme `emission.EV_FAITE` et `EV_SANS_OBJET`.
FAITE, SANS_OBJET = "faite", "sans objet"


def _forme(valeur: Any) -> str:
    """Forme de comparaison : NFC, sans casse, espaces réduits et retirés autour ; '' si vide."""
    return "" if valeur is None else " ".join(unicodedata.normalize("NFC", str(valeur)).casefold().split())


def _sommes(brouillon: Brouillon) -> dict[tuple[str, str], Decimal]:
    """Σ exacte des heures de chaque cours (module, promotion) du brouillon, dans l'ordre des séances ; un
    cours écrit de deux façons (casse, espaces) est un seul cours, sous la graphie de sa première séance."""
    graphies: dict[tuple[str, str], tuple[str, str]] = {}
    sommes: dict[tuple[str, str], Decimal] = {}
    for ligne in brouillon.lignes:
        cle = graphies.setdefault((_forme(ligne.module), _forme(ligne.promotion)), (ligne.module, ligne.promotion))
        sommes[cle] = sommes.get(cle, Decimal(0)) + Decimal(repr(ligne.heures))
    return sommes


def _porte(valeur: Any, n_facture: str) -> bool:
    """Le N° figure-t-il, comme mot entier, dans « N° Facture liée » ?"""
    return re.search(rf"(?<!\w){re.escape(_forme(n_facture))}(?!\w)", _forme(valeur)) is not None


def _heures(valeur: Any, colonne: str, rang: int) -> Decimal:
    """Heures d'une cellule, exactes ; vide → 0 ; un texte n'est jamais deviné (ValueError)."""
    if valeur is None or (isinstance(valeur, str) and not valeur.strip()):
        return Decimal(0)
    if isinstance(valeur, bool) or not isinstance(valeur, (int, float)) or not math.isfinite(valeur):
        raise ValueError(f"ligne {rang}, colonne « {colonne} » : {valeur!r} n'est pas un nombre d'heures")
    return Decimal(repr(valeur))


def _nombre(valeur: Decimal) -> int | float:
    return int(valeur) if valeur == valeur.to_integral_value() else float(valeur)


def lignes_cours(ws: Worksheet, brouillon: Brouillon, *, ecoles: Sequence[Mapping[str, Any]]
                 ) -> dict[tuple[str, str], list[int]]:
    """Lignes Excel de `Cours` retenues pour chaque cours (module, promotion) du brouillon : toutes, dans
    l'ordre de la feuille (une ligne en double est rendue) ; [] pour un cours sans ligne.

    Raises:
        master.MasterInvalide: colonne de `Cours` manquante ou en double.
        ValueError: ligne au module et à la classe d'un cours dont l'école est un libellé inconnu de
            `Écoles` ; le message nomme l'onglet, la ligne et la valeur.
    """
    index = master.index_colonnes(ws, COLONNES, onglet=ONGLET)
    cherches = {(_forme(module), _forme(promotion)): (module, promotion) for module, promotion in _sommes(brouillon)}
    retenues: dict[tuple[str, str], list[int]] = {cle: [] for cle in cherches.values()}
    for rang, valeurs in enumerate(ws.iter_rows(min_row=2, values_only=True), start=2):
        cle = cherches.get((_forme(valeurs[index[COL_MODULE] - 1]), _forme(valeurs[index[COL_CLASSE] - 1])))
        if cle is None:
            continue
        try:
            code = code_ecole(valeurs[index[COL_ECOLE] - 1], ecoles)
        except ValueError as exc:
            raise ValueError(f"Onglet « {ONGLET} », ligne {rang}, colonne « {COL_ECOLE} » : {exc}") from exc
        if code is not None and _forme(code) == _forme(brouillon.ecole):
            retenues[cle].append(rang)
    return retenues


def _depassements(ws: Worksheet, brouillon: Brouillon, *, ecoles: Sequence[Mapping[str, Any]]) -> list[str]:
    """Lignes retenues qui portent plus d'heures facturées que dispensées, une phrase par ligne (F-26b, D6b :
    l'outil ne tient pas « Heures dispensées », il avertit seulement). Une cellule d'heures vide ou qui n'est
    pas un nombre n'est pas comparée (Décidé : prudence, rien n'est deviné)."""
    index = master.index_colonnes(ws, COLONNES, onglet=ONGLET)
    trouves: list[str] = []
    for (module, promotion), rangs in lignes_cours(ws, brouillon, ecoles=ecoles).items():
        for rang in rangs:
            valeurs = [ws.cell(row=rang, column=index[nom]).value for nom in (COL_DISPENSEES, COL_FACTUREES)]
            if any(v is None or (isinstance(v, str) and not v.strip()) for v in valeurs):
                continue
            try:
                dispensees, facturees = (_heures(v, nom, rang) for v, nom in zip(valeurs, (COL_DISPENSEES, COL_FACTUREES)))
            except ValueError:
                continue
            if facturees > dispensees:
                trouves.append(f"cours « {module} / {promotion} » de {brouillon.ecole}, onglet « {ONGLET} » ligne {rang} : "
                               f"{_nombre(facturees)} h facturées pour {_nombre(dispensees)} h dispensées — "
                               f"« {COL_DISPENSEES} » {A_LA_MAIN} (l'outil ne la tient pas)")
    return trouves


def _avertir(phrases: Sequence[str]) -> str:
    return "".join(f" ; avertissement : {phrase}" for phrase in phrases)


def cours_a_jour(ws: Worksheet, brouillon: Brouillon, n_facture: str, *, ecoles: Sequence[Mapping[str, Any]]) -> bool:
    """Sonde : chaque cours du brouillon a sa ligne, et chaque ligne retenue porte le N° dans « N° Facture
    liée ». Une feuille qui ne se lit pas (colonne manquante, libellé inconnu) dit « à faire »."""
    try:
        retenues = lignes_cours(ws, brouillon, ecoles=ecoles)
    except ValueError:
        return False
    colonne = master.index_colonnes(ws, COLONNES, onglet=ONGLET)[COL_LIEE]
    return all(bool(rangs) and all(_porte(ws.cell(row=r, column=colonne).value, n_facture) for r in rangs)
               for rangs in retenues.values())


def mettre_a_jour_cours(ws: Worksheet, brouillon: Brouillon, n_facture: str, *,
                        ecoles: Sequence[Mapping[str, Any]]) -> list[str]:
    """Inscrit la facture dans la ligne `Cours` de chacun de ses cours ; rend les avertissements.

    Tout ou rien : au moindre avertissement, rien n'est écrit. Une ligne qui porte déjà le N° est laissée
    telle quelle. Ne lève jamais pour un cas non traité.
    """
    try:
        retenues = lignes_cours(ws, brouillon, ecoles=ecoles)
    except ValueError as exc:
        return [f"suivi Cours {A_LA_MAIN} : {exc}"]
    index = master.index_colonnes(ws, COLONNES, onglet=ONGLET)
    sommes = _sommes(brouillon)
    avertissements: list[str] = []
    ecritures: list[tuple[str, list[tuple[Any, Any]]]] = []  # (cours, [(cellule, valeur)])
    for (module, promotion), rangs in retenues.items():
        cours = f"cours « {module} / {promotion} » de {brouillon.ecole}"
        if not rangs:
            avertissements.append(f"{cours} introuvable dans l'onglet « {ONGLET} » : {A_LA_MAIN}")
            continue
        if len(rangs) > 1:
            avertissements.append(f"{cours} : plusieurs lignes dans l'onglet « {ONGLET} » (lignes "
                                  f"{', '.join(map(str, rangs))}), aucune n'est choisie : {A_LA_MAIN}")
            continue
        rang = rangs[0]
        cellules = {nom: ws.cell(row=rang, column=index[nom]) for nom in CIBLES}
        if _porte(cellules[COL_LIEE].value, n_facture):
            continue  # déjà inscrit : les heures ne sont jamais comptées deux fois
        formules = [nom for nom, cellule in cellules.items() if cellule.data_type == "f"]
        if formules:
            avertissements.append(f"{cours}, onglet « {ONGLET} » ligne {rang} : formule dans "
                                  f"{', '.join(f'« {nom} »' for nom in formules)}, jamais écrasée : {A_LA_MAIN}")
            continue
        liee = cellules[COL_LIEE].value
        if liee is not None and not isinstance(liee, str):
            avertissements.append(f"{cours}, onglet « {ONGLET} » ligne {rang} : « {COL_LIEE} » n'est pas du texte "
                                  f"({liee}), jamais réécrit : {A_LA_MAIN}")
            continue
        try:
            facturees = _heures(cellules[COL_FACTUREES].value, COL_FACTUREES, rang)
            a_facturer = _heures(cellules[COL_A_FACTURER].value, COL_A_FACTURER, rang)
        except ValueError as exc:
            avertissements.append(f"{cours}, onglet « {ONGLET} » {exc} : {A_LA_MAIN}")
            continue
        somme = sommes[(module, promotion)]
        ecritures.append((cours, [
            (cellules[COL_FACTUREES], _nombre(facturees + somme)),
            (cellules[COL_A_FACTURER], _nombre(max(Decimal(0), a_facturer - somme))),
            (cellules[COL_LIEE], n_facture if _forme(liee) == "" else f"{liee}, {n_facture}"),
        ]))
    if avertissements:
        return avertissements + [f"{cours} : non écrit non plus (une facture n'est jamais inscrite à moitié) : "
                                 f"{A_LA_MAIN}" for cours, _ in ecritures]
    for _, a_ecrire in ecritures:
        for cellule, valeur in a_ecrire:
            cellule.value = valeur
            if isinstance(valeur, str) and valeur.startswith("="):  # une valeur, jamais une formule (§ 1.4)
                cellule.data_type = "s"
    return []


def etape_cours(profil: Profil, brouillon: Brouillon, n_facture: str, *, pertes: Sequence[str]) -> tuple[str, str]:
    """Étape `cours` de l'émission (bloc A, après `master`) : rend (statut, détail) de son événement.

    L'appelant tient `master.ecriture_master` ; le MASTER n'est enregistré (atomique) que si des lignes
    sont écrites. `pertes` : ce qu'un enregistrement du MASTER par openpyxl perdrait
    (`master.fidelite_aller_retour`). Tout cas non traité, et toute erreur, rend « sans objet » avec
    l'avertissement : l'étape ne bloque jamais la facture (§ 9).
    """
    wb = None
    try:
        wb = load_workbook(profil.master)
        if ONGLET not in wb.sheetnames:
            return SANS_OBJET, f"onglet « {ONGLET} » absent du MASTER : suivi Cours {A_LA_MAIN}"
        ws = wb[ONGLET]
        ecoles = master.lire_master(profil.master).ecoles
        if cours_a_jour(ws, brouillon, n_facture, ecoles=ecoles):  # reprise : l'avertissement revient s'il tient
            return FAITE, f"{n_facture} déjà inscrit dans l'onglet « {ONGLET} »" + _avertir(_depassements(
                ws, brouillon, ecoles=ecoles))
        if pertes:
            return SANS_OBJET, (f"onglet « {ONGLET} » non écrit : un enregistrement du MASTER par l'outil perdrait : "
                                f"{' ; '.join(pertes)} — suivi Cours {A_LA_MAIN}")
        avertissements = mettre_a_jour_cours(ws, brouillon, n_facture, ecoles=ecoles)
        if avertissements:
            return SANS_OBJET, " ; ".join(avertissements)
        # Les lignes retenues (écrites en mémoire seulement) gardent leur N° historique : un N° abandonné
        # resté là porte peut-être encore ses heures, qu'on compterait deux fois.
        colonne = master.index_colonnes(ws, COLONNES, onglet=ONGLET)[COL_LIEE]
        liees = [ws.cell(row=r, column=colonne).value for rangs in lignes_cours(ws, brouillon, ecoles=ecoles).values()
                 for r in rangs]
        abandonnees = sorted({p.n_facture for p in journal.pieces_emission(profil)
                              if p.statut == journal.ABANDONNEE and any(_porte(v, p.n_facture) for v in liees)})
        if abandonnees:
            return SANS_OBJET, (f"onglet « {ONGLET} » non écrit : {', '.join(abandonnees)}, abandonnée(s), figure encore "
                                f"dans « {COL_LIEE} », peut-être avec ses heures : retirez-l'en et corrigez "
                                f"« {COL_FACTUREES} » et « {COL_A_FACTURER} » — suivi Cours {A_LA_MAIN}")
        trop = _depassements(ws, brouillon, ecoles=ecoles)
        fichiers.enregistrer_classeur_atomique(wb, profil.master)
    except Exception as exc:  # l'enregistrement atomique laisse le MASTER intact
        return SANS_OBJET, f"onglet « {ONGLET} » non écrit : {exc} — suivi Cours {A_LA_MAIN}"
    finally:
        if wb is not None:
            wb.close()
    return FAITE, (f"{n_facture} inscrit dans l'onglet « {ONGLET} » (heures facturées, heures à facturer, N° Facture "
                   f"liée)" + _avertir(trop))


def rappel_abandon(profil: Profil, n_facture: str) -> str | None:
    """Rappel à afficher à l'abandon d'une facture dont le N° figure dans `Cours` ; None sinon.

    L'outil ne retire jamais lui-même le N° ni les heures qu'il a inscrits. Un onglet `Cours` illisible
    (`suivi_invalide`) ne dit pas si le N° y figure : le rappel demande de le vérifier à la main.
    """
    lu = master.lire_master(profil.master)
    if ONGLET in lu.suivi_invalide:
        return (f"Suivi Cours : l'onglet « {ONGLET} » ne se lit pas ({lu.suivi_invalide[ONGLET]}) : vérifiez à la main "
                f"si {n_facture} y figure ; s'il y est, retirez-l'en et corrigez « {COL_FACTUREES} » et "
                f"« {COL_A_FACTURER} ».")
    rangs = [rang for ligne, rang in zip(lu.cours, lu.rangs["cours"]) if _porte(ligne.get(COL_LIEE), n_facture)]
    if not rangs:
        return None
    return (f"Suivi Cours : retirez {n_facture} de l'onglet « {ONGLET} » à la main (ligne(s) "
            f"{', '.join(map(str, rangs))}), et corrigez-y « {COL_FACTUREES} » et « {COL_A_FACTURER} ».")


def action_requise(statut: str, detail: str) -> bool:
    """Vrai si l'étape `cours` laisse une mise à jour de l'onglet `Cours` à faire à la main : étape
    « sans objet » alors que l'onglet existe, ou étape faite avec un avertissement (plus d'heures facturées
    que dispensées, F-26b). Un MASTER sans onglet `Cours` ne demande rien."""
    if statut == FAITE:
        return A_LA_MAIN in detail
    return statut == SANS_OBJET and not detail.startswith(f"onglet « {ONGLET} » absent")
