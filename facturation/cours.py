"""cours.py — Suivi de l'onglet `Cours` du MASTER à l'émission (F-17b ; contrats des vagues 3 à 5, § 9, 15 et 16).

Ligne retenue pour un cours (module, promotion) d'un brouillon : `code_ecole(École)` (le code ou le libellé
de l'onglet `Écoles`, § 15), `Module / Matière` et `Classe / Groupe` égaux à (école, module, promotion),
sans tenir compte de la casse ni des espaces.

Mise à jour de la ligne retenue : `Heures facturées` += Σ heures du cours ; `Heures à facturer` =
max(0, `Heures à facturer` − Σ) ; le N° s'ajoute à `N° Facture liée` après une virgule, la valeur
historique restant en tête, telle quelle (§ 15). `Heures dispensées` et `Statut` ne changent pas.
Sonde : le N° figure dans `N° Facture liée` de chaque ligne retenue ; rien n'est donc compté deux fois.

Aucune ligne, plusieurs lignes, cellule à formule, onglet absent ou invalide (`suivi_invalide`) : rien
n'est écrit, et l'avertissement « à mettre à jour à la main » nomme la cause. Le suivi ne bloque jamais
la facture. À l'abandon d'une facture dont le N° figure dans `Cours`, `rappel_abandon` demande de l'en
retirer à la main : l'outil ne le fait jamais lui-même.

Lectures retenues (`💡 [proposé — à valider]`), là où le contrat se tait :
- tout ou rien : au moindre avertissement, aucune ligne du brouillon n'est écrite (un refus porte sur
  toute la ligne retenue, et un brouillon à deux cours n'est jamais à moitié inscrit) ;
- une cellule d'heures vide compte pour 0 ; un texte (« — ») n'est jamais deviné : avertissement ;
- les heures se calculent en `Decimal`, comme `heures.montant` (12,3 − 9 donne 3,3) ;
- le N° se cherche élément par élément de `N° Facture liée` (séparé par « , » ou « ; »), sans tenir
  compte de la casse ni des espaces ;
- l'école n'est résolue que sur les lignes au module et à la classe d'un cours du brouillon : un libellé
  inconnu sur une ligne sans rapport ne gêne pas ;
- à l'émission, l'étape est « sans objet » au moindre avertissement, et le MASTER n'est pas enregistré ;
  elle l'est aussi quand un enregistrement par openpyxl perdrait une partie du MASTER (§ 15) ;
- le rappel d'abandon se fonde sur les lignes de `Cours` qui portent le N° (la vérité du disque).
"""

from __future__ import annotations

import math
import re
import unicodedata
from collections.abc import Mapping, Sequence
from decimal import Decimal
from typing import TYPE_CHECKING, Any

from openpyxl import load_workbook

from facturation import fichiers, master
from facturation.sessions import code_ecole

if TYPE_CHECKING:
    from openpyxl.worksheet.worksheet import Worksheet

    from facturation.config import Profil
    from facturation.preparation import Brouillon

ONGLET = "Cours"
COLONNES = master.ONGLETS_SUIVI[ONGLET]
COL_ECOLE, COL_MODULE, COL_CLASSE = "École", "Module / Matière", "Classe / Groupe"
COL_FACTUREES, COL_A_FACTURER, COL_LIEE = "Heures facturées (h)", "Heures à facturer (h)", "N° Facture liée"
CIBLES = (COL_FACTUREES, COL_A_FACTURER, COL_LIEE)
A_LA_MAIN = "à mettre à jour à la main"
# Statuts de l'événement `emission` (schéma de P-0b), comme `emission.EV_FAITE` et `EV_SANS_OBJET`.
FAITE, SANS_OBJET = "faite", "sans objet"


def _forme(valeur: Any) -> str:
    """Forme de comparaison : NFC, sans casse, espaces réduits et retirés autour ; '' si vide."""
    return "" if valeur is None else " ".join(unicodedata.normalize("NFC", str(valeur)).casefold().split())


def _sommes(brouillon: Brouillon) -> dict[tuple[str, str], Decimal]:
    """Σ exacte des heures de chaque cours (module, promotion) du brouillon, dans l'ordre des séances."""
    sommes: dict[tuple[str, str], Decimal] = {}
    for ligne in brouillon.lignes:
        cle = (ligne.module, ligne.promotion)
        sommes[cle] = sommes.get(cle, Decimal(0)) + Decimal(repr(ligne.heures))
    return sommes


def _porte(valeur: Any, n_facture: str) -> bool:
    """Le N° est-il un élément de la liste « N° Facture liée » ?"""
    return valeur is not None and _forme(n_facture) in {_forme(m) for m in re.split(r"[,;]", str(valeur))}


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
    ecritures: list[tuple[Any, Any]] = []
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
        try:
            facturees = _heures(cellules[COL_FACTUREES].value, COL_FACTUREES, rang)
            a_facturer = _heures(cellules[COL_A_FACTURER].value, COL_A_FACTURER, rang)
        except ValueError as exc:
            avertissements.append(f"{cours}, onglet « {ONGLET} » {exc} : {A_LA_MAIN}")
            continue
        somme = sommes[(module, promotion)]
        liee = cellules[COL_LIEE].value
        ecritures += [
            (cellules[COL_FACTUREES], _nombre(facturees + somme)),
            (cellules[COL_A_FACTURER], _nombre(max(Decimal(0), a_facturer - somme))),
            (cellules[COL_LIEE], n_facture if _forme(liee) == "" else f"{liee}, {n_facture}"),
        ]
    if avertissements:
        return avertissements
    for cellule, valeur in ecritures:
        cellule.value = valeur
        if isinstance(valeur, str) and valeur.startswith("="):  # une valeur, jamais une formule (§ 1.4)
            cellule.data_type = "s"
    return []


def etape_cours(profil: Profil, brouillon: Brouillon, n_facture: str, *, pertes: Sequence[str]) -> tuple[str, str]:
    """Étape `cours` de l'émission (bloc A, après `master`) : rend (statut, détail) de son événement.

    L'appelant tient `master.ecriture_master` ; le MASTER n'est enregistré (atomique) que si des lignes
    sont écrites. `pertes` : ce qu'un enregistrement du MASTER par openpyxl perdrait
    (`master.fidelite_aller_retour`). Tout cas non traité rend « sans objet » avec l'avertissement.
    """
    wb = load_workbook(profil.master)
    try:
        if ONGLET not in wb.sheetnames:
            return SANS_OBJET, f"onglet « {ONGLET} » absent du MASTER : suivi Cours {A_LA_MAIN}"
        ws = wb[ONGLET]
        ecoles = master.lire_master(profil.master).ecoles
        if cours_a_jour(ws, brouillon, n_facture, ecoles=ecoles):
            return FAITE, f"{n_facture} déjà inscrit dans l'onglet « {ONGLET} »"
        if pertes:
            return SANS_OBJET, (f"onglet « {ONGLET} » non écrit : un enregistrement du MASTER par l'outil perdrait : "
                                f"{' ; '.join(pertes)} — suivi Cours {A_LA_MAIN}")
        avertissements = mettre_a_jour_cours(ws, brouillon, n_facture, ecoles=ecoles)
        if avertissements:
            return SANS_OBJET, " ; ".join(avertissements)
        fichiers.enregistrer_classeur_atomique(wb, profil.master)
    finally:
        wb.close()
    return FAITE, f"{n_facture} inscrit dans l'onglet « {ONGLET} » (heures facturées, heures à facturer, N° Facture liée)"


def rappel_abandon(profil: Profil, n_facture: str) -> str | None:
    """Rappel à afficher à l'abandon d'une facture dont le N° figure dans `Cours` ; None sinon.

    L'outil ne retire jamais lui-même le N° ni les heures qu'il a inscrits.
    """
    lu = master.lire_master(profil.master)
    rangs = [rang for ligne, rang in zip(lu.cours, lu.rangs["cours"]) if _porte(ligne.get(COL_LIEE), n_facture)]
    if not rangs:
        return None
    return (f"Suivi Cours : retirez {n_facture} de l'onglet « {ONGLET} » à la main (ligne(s) "
            f"{', '.join(map(str, rangs))}), et corrigez-y « {COL_FACTUREES} » et « {COL_A_FACTURER} ».")
