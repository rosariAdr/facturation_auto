"""Suivi `Cours` : logique sur une feuille `Cours` fictive (F-17b ; banque de tests : T-CRS-01 à T-CRS-04 du
contrat, T-CRS-05 à T-CRS-14 pour les autres points du contrat, T-CRS-17, T-CRS-18 et T-CRS-23 à
T-CRS-26 pour les constats de revue ; l'étape `cours` dans une émission complète est dans
`tests/integration/test_cours.py`).

Tests d'acceptation écrits avant l'implémentation : chaque test importe `facturation.cours` lui-même, pour
que l'absence du module fasse échouer les tests sans bloquer la collecte des autres. Données fictives : la
feuille `Cours` est construite en mémoire, les brouillons viennent du jeu de F-17 (`tests.aide_emission`) :
ABC (Statistiques / M1, trois séances de 3 h, Σ = 9 h) et ECO (Économie / L3, deux séances de 3 h).

Contrat (contrats des vagues 3 à 5, § 9, avec les § 15 et 16, qui priment ; Q-F1 tranchée « oui, avec les
règles proposées ») :
- `lignes_cours(ws, brouillon, *, ecoles) -> dict[(module, promotion), list[ligne Excel]]` ;
  `cours_a_jour(ws, brouillon, n_facture, *, ecoles) -> bool` ;
  `mettre_a_jour_cours(ws, brouillon, n_facture, *, ecoles) -> list[str]` (avertissements) ;
- ligne retenue : `code_ecole(École)` (code ou libellé de l'onglet `Écoles`, § 15), `Module / Matière` et
  `Classe / Groupe` égaux à (école, module, promotion), sans tenir compte de la casse ni des espaces ;
- sonde : le N° figure dans « N° Facture liée » de chaque ligne retenue → étape faite ;
- mise à jour : `Heures facturées` += Σ heures ; `Heures à facturer` = max(0, `Heures à facturer` − Σ) ;
  `N° Facture liée` += N°, avec le séparateur « , » (§ 15, qui prime sur le « ; » du § 9), sans jamais
  réécrire une valeur historique ; `Heures dispensées` et `Statut` inchangés ;
- aucune ligne, plusieurs lignes, cellule à formule : rien n'est écrit, avertissement « à mettre à jour à
  la main », jamais de blocage (aucune exception).

Lectures retenues (`💡 [proposé — à valider]`), là où le contrat se tait :
- les avertissements nomment la cause : le couple (module, promotion) introuvable, les lignes Excel en
  double, la colonne à formule, la valeur illisible ;
- `lignes_cours` rend toutes les lignes retenues, dans l'ordre de la feuille ; un couple sans ligne y vaut
  [] ou en est absent (les tests acceptent les deux) ;
- un libellé d'école inconnu de `Écoles` (§ 15) : `lignes_cours` lève `ValueError` (onglet, ligne,
  valeur) ; `mettre_a_jour_cours` le rend en avertissement, sans rien écrire ni lever ;
- une cellule d'heures illisible (texte « — ») n'est jamais devinée : avertissement, rien n'est écrit ;
- un refus porte sur toute la ligne retenue : aucune des trois cellules n'est écrite (sinon la sonde,
  par le N°, compterait deux fois ou jamais) ;
- les heures se calculent en `Decimal` (comme `heures.montant`) : 12,3 − 9 donne 3,3, jamais
  3,3000000000000007 ;
- le N° se reconnaît dans « N° Facture liée » sans tenir compte de la casse ni des espaces, élément par
  élément de la liste séparée par des virgules ;
- `mettre_a_jour_cours` rejoué sur une feuille déjà à jour ne compte rien deux fois.
"""

from __future__ import annotations

import importlib
import inspect
import re
from dataclasses import replace
from typing import Any

import pytest
from openpyxl import Workbook

from facturation import pcf_format as fmt
from tests import aide_preparation as aide
from tests.aide_emission import ABC, ECO, contenu_emission, installer
from tests.aide_preparation import ecoles_standard
from tests.conftest import ENTETES

pytestmark = pytest.mark.unit

COLONNES = ENTETES["Cours"]
# Lettres des colonnes de la feuille fictive (ordre de `tests.conftest.ENTETES["Cours"]`).
FACTUREES, A_FACTURER, LIEE = "F", "G", "H"
CIBLES = (FACTUREES, A_FACTURER, LIEE)
ECOLES = ecoles_standard()
N_ABC = "R_ABC001"
CLE_ABC = ("Statistiques", "M1")
CLE_PROBA = ("Probabilités", "M2")
A_LA_MAIN = "à mettre à jour à la main"


def crs():
    """Module testé, importé dans le test : son absence fait échouer le test, pas la collecte."""
    return importlib.import_module("facturation.cours")


# ──────────────────────────────────────────────────────────────────────
# Données fictives
# ──────────────────────────────────────────────────────────────────────


@pytest.fixture(scope="module")
def brouillons(tmp_path_factory) -> dict[str, Any]:
    """Brouillons ABC et ECO du jeu de F-17, préparés une fois (préparation pure, sans écriture)."""
    ancienne = fmt._DATA_ROOT
    try:
        prep = aide.preparer(installer(tmp_path_factory.mktemp("cours_brouillons")), contenu_emission())
    finally:
        fmt._DATA_ROOT = ancienne
        fmt._MASTER_DATA_CACHE.clear()
    return {b.identifiant: b for b in prep.brouillons}


@pytest.fixture
def abc(brouillons):
    b = brouillons[ABC]
    assert {(l.module, l.promotion) for l in b.lignes} == {CLE_ABC}  # garde du jeu
    assert sum(l.heures for l in b.lignes) == 9
    return b


@pytest.fixture
def deux_cours(abc):
    """ABC dont la dernière séance relève d'un autre cours : Statistiques / M1 (6 h), Probabilités / M2 (3 h)."""
    lignes = list(abc.lignes)
    lignes[-1] = replace(lignes[-1], module=CLE_PROBA[0], promotion=CLE_PROBA[1])
    return replace(abc, lignes=tuple(lignes))


def ligne(ecole: Any = "ABC", module: Any = "Statistiques", classe: Any = "M1", *, volume: Any = 30,
          dispensees: Any = 6, facturees: Any = 6, a_facturer: Any = 20, liee: Any = None,
          devis: Any = "DEV-FICTIF-01", statut: Any = "En cours") -> list[Any]:
    """Ligne fictive de `Cours`, dans l'ordre des colonnes."""
    return [ecole, module, classe, volume, dispensees, facturees, a_facturer, liee, devis, statut]


def feuille(*lignes: list[Any]):
    """Feuille `Cours` fictive (en-têtes en ligne 1), en mémoire ; « =… » donne une formule."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Cours"
    ws.append(COLONNES)
    for valeurs in lignes:
        ws.append(valeurs)
    return ws


def instantane(ws) -> dict[str, Any]:
    """Toutes les cellules de la feuille, vides comprises : de quoi comparer cellule à cellule."""
    return {c.coordinate: c.value for rangee in ws.iter_rows() for c in rangee}


def sauf(cellules: dict[str, Any], *coordonnees: str) -> dict[str, Any]:
    return {k: v for k, v in cellules.items() if k not in coordonnees}


def cibles(rang: int) -> tuple[str, ...]:
    return tuple(f"{lettre}{rang}" for lettre in CIBLES)


def texte_des(avertissements) -> str:
    assert isinstance(avertissements, list) and all(isinstance(a, str) for a in avertissements), avertissements
    return "\n".join(avertissements)


def mettre_a_jour(ws, brouillon, n_facture: str = N_ABC) -> list[str]:
    return crs().mettre_a_jour_cours(ws, brouillon, n_facture, ecoles=ECOLES)


def a_jour(ws, brouillon, n_facture: str = N_ABC) -> bool:
    return crs().cours_a_jour(ws, brouillon, n_facture, ecoles=ECOLES)


def lignes_de(ws, brouillon) -> dict:
    return crs().lignes_cours(ws, brouillon, ecoles=ECOLES)


# ──────────────────────────────────────────────────────────────────────
# T-CRS-05 — signatures
# ──────────────────────────────────────────────────────────────────────

_SIGNATURES = {
    "lignes_cours": ["ws", "brouillon"],
    "cours_a_jour": ["ws", "brouillon", "n_facture"],
    "mettre_a_jour_cours": ["ws", "brouillon", "n_facture"],
}


@pytest.mark.parametrize("nom", sorted(_SIGNATURES))
def test_t_crs_05_signatures(nom):
    """T-CRS-05 — signatures du § 9 : arguments positionnels, puis `ecoles` nommé seulement."""
    parametres = inspect.signature(getattr(crs(), nom)).parameters
    assert list(parametres) == [*_SIGNATURES[nom], "ecoles"]
    assert parametres["ecoles"].kind == inspect.Parameter.KEYWORD_ONLY
    assert all(parametres[n].kind == inspect.Parameter.POSITIONAL_OR_KEYWORD for n in _SIGNATURES[nom])


# ──────────────────────────────────────────────────────────────────────
# T-CRS-06 et T-CRS-07 — lignes retenues
# ──────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("ecole", "module", "classe"),
    [
        ("ABC", "Statistiques", "M1"),
        ("abc", "STATISTIQUES", "m1"),
        ("  ABC ", "  Statistiques ", " M1 "),
        ("ÉCOLE FICTIVE A", "statistiques", "M1"),
        ("école  fictive a", "Statistiques", "m1"),
    ],
    ids=["code", "casse", "espaces", "libellé", "libellé-casse-espaces"],
)
def test_t_crs_06_ligne_retenue_par_ecole_module_et_classe(abc, ecole, module, classe):
    """T-CRS-06 — la ligne retenue est celle de (école, module, promotion), l'école par son code ou son
    libellé (`Écoles`, § 15), sans tenir compte de la casse ni des espaces ; les lignes d'une autre école
    (par son code ou son libellé), d'une autre classe ou d'un autre module ne sont pas retenues."""
    ws = feuille(
        ligne("ECO", "Statistiques", "M1"),                   # 2 : autre école (code)
        ligne(ecole, module, classe),                         # 3 : la ligne
        ligne("ABC", "Statistiques", "M2"),                   # 4 : autre classe
        ligne("ABC", "Probabilités", "M1"),                   # 5 : autre module
        ligne("ÉCOLE FICTIVE B", "Statistiques", "M1"),       # 6 : autre école (libellé)
        ligne(None, "Statistiques", "M1"),                    # 7 : sans école
    )
    assert lignes_de(ws, abc) == {CLE_ABC: [3]}


def test_t_crs_07_lignes_cours_plusieurs_couples_et_plusieurs_lignes(deux_cours):
    """T-CRS-07 — un brouillon à deux cours : chaque (module, promotion) a ses lignes, toutes, dans
    l'ordre de la feuille (une ligne en double est rendue, pour que la mise à jour la refuse) ; aucune
    clé hors des cours du brouillon."""
    ws = feuille(
        ligne("ABC", "Statistiques", "M1"),                   # 2
        ligne("ABC", "Probabilités", "M2"),                   # 3
        ligne("abc", "statistiques", "m1"),                   # 4 : en double de la ligne 2
    )
    resultat = lignes_de(ws, deux_cours)
    assert resultat == {CLE_ABC: [2, 4], CLE_PROBA: [3]}


def test_t_crs_07_lignes_cours_couple_sans_ligne(deux_cours):
    """T-CRS-07 — un cours du brouillon sans ligne dans `Cours` n'a aucune ligne retenue ; une feuille
    sans ligne n'en retient aucune."""
    resultat = lignes_de(feuille(ligne("ABC", "Statistiques", "M1")), deux_cours)
    assert resultat.get(CLE_ABC) == [2]
    assert resultat.get(CLE_PROBA, []) == []
    assert set(resultat) <= {CLE_ABC, CLE_PROBA}

    vide = lignes_de(feuille(), deux_cours)
    assert all(v == [] for v in vide.values()) and set(vide) <= {CLE_ABC, CLE_PROBA}, vide


# ──────────────────────────────────────────────────────────────────────
# T-CRS-08 — mise à jour
# ──────────────────────────────────────────────────────────────────────


def test_t_crs_08_mise_a_jour_heures_et_numero(abc):
    """T-CRS-08 — la ligne retenue : Heures facturées 6 → 15 (+ 9 h), Heures à facturer 20 → 11, N° Facture
    liée vide → R_ABC001 ; Heures dispensées, Statut, volume et devis inchangés ; aucun avertissement. La
    sonde dit « à faire » avant, « faite » après."""
    ws = feuille(
        ligne("ECO", "Statistiques", "M1", liee="R_ECO000"),  # 2 : autre école
        ligne("ABC", "Statistiques", "M1", volume=30, dispensees=6, facturees=6, a_facturer=20, liee=None,
              devis="DEV-FICTIF-01", statut="En cours"),     # 3
    )
    assert a_jour(ws, abc) is False

    avertissements = mettre_a_jour(ws, abc)

    assert avertissements == []
    assert (ws["F3"].value, ws["G3"].value, ws["H3"].value) == (15, 11, N_ABC)
    assert (ws["D3"].value, ws["E3"].value, ws["I3"].value, ws["J3"].value) == (30, 6, "DEV-FICTIF-01", "En cours")
    assert a_jour(ws, abc) is True


@pytest.mark.parametrize("a_facturer", [5, 9, 0], ids=["sous-le-total", "egal-au-total", "zero"])
def test_t_crs_08_heures_a_facturer_jamais_negatives(abc, a_facturer):
    """T-CRS-08 — Heures à facturer = max(0, Heures à facturer − Σ) : 5 − 9 donne 0, jamais −4."""
    ws = feuille(ligne(a_facturer=a_facturer, facturees=0))
    assert mettre_a_jour(ws, abc) == []
    assert ws["G2"].value == 0 and ws["F2"].value == 9


def test_t_crs_08_heures_facturees_vides_comptees_zero(abc):
    """T-CRS-08 — Heures facturées vide : la somme part de 0 (9 h écrites)."""
    ws = feuille(ligne(facturees=None, a_facturer=30))
    assert mettre_a_jour(ws, abc) == []
    assert (ws["F2"].value, ws["G2"].value) == (9, 21)


def test_t_crs_08_heures_calculees_sans_erreur_d_arrondi(abc):
    """T-CRS-08 — les heures se calculent exactement (en `Decimal`, comme `heures.montant`) : 12,3 − 9 donne
    3,3 (le calcul en float donnerait 3,3000000000000007) ; 0,25 + 9 donne 9,25."""
    assert 12.3 - 9 != 3.3  # garde : le piège existe
    ws = feuille(ligne(facturees=0.25, a_facturer=12.3))
    assert mettre_a_jour(ws, abc) == []
    assert ws["G2"].value == 3.3 and ws["F2"].value == 9.25


def test_t_crs_08_deux_cours_chacun_sa_somme(deux_cours):
    """T-CRS-08 — un brouillon à deux cours : chaque ligne reçoit la somme de ses séances (6 h et 3 h), et le
    N° figure sur les deux."""
    ws = feuille(
        ligne("ABC", "Statistiques", "M1", facturees=0, a_facturer=20),   # 2
        ligne("ABC", "Probabilités", "M2", facturees=1, a_facturer=10),   # 3
    )
    assert mettre_a_jour(ws, deux_cours) == []
    assert (ws["F2"].value, ws["G2"].value, ws["H2"].value) == (6, 14, N_ABC)
    assert (ws["F3"].value, ws["G3"].value, ws["H3"].value) == (4, 7, N_ABC)
    assert a_jour(ws, deux_cours) is True


# ──────────────────────────────────────────────────────────────────────
# T-CRS-09 — N° Facture liée
# ──────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("historique", "attendus"),
    [
        ("R_ABC000", ["R_ABC000", N_ABC]),
        ("R_ABC000, R_ABC005", ["R_ABC000", "R_ABC005", N_ABC]),
        ("R_ABC000,R_ABC005", ["R_ABC000", "R_ABC005", N_ABC]),
    ],
    ids=["un-numero", "liste-avec-espaces", "liste-sans-espaces"],
)
def test_t_crs_09_numero_ajoute_avec_une_virgule(abc, historique, attendus):
    """T-CRS-09 — le N° s'ajoute à la valeur existante avec le séparateur « , » (§ 15) : la valeur
    historique reste en tête, telle quelle, jamais réécrite."""
    ws = feuille(ligne(liee=historique))
    assert mettre_a_jour(ws, abc) == []
    valeur = ws["H2"].value
    assert isinstance(valeur, str) and valeur.startswith(historique), valeur
    assert [morceau.strip() for morceau in valeur.split(",")] == attendus, valeur


# ──────────────────────────────────────────────────────────────────────
# T-CRS-10 — sonde
# ──────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("liee", "attendu"),
    [
        (N_ABC, True),
        ("R_ABC000, R_ABC001", True),
        ("R_ABC000,R_ABC001", True),
        ("r_abc001", True),
        ("  R_ABC001 ", True),
        ("R_ABC000", False),
        ("R_ECO001", False),
        (None, False),
    ],
    ids=["seul", "dans-une-liste", "liste-sans-espaces", "casse", "espaces", "autre-numero", "autre-ecole", "vide"],
)
def test_t_crs_10_sonde_par_le_numero(abc, liee, attendu):
    """T-CRS-10 — `cours_a_jour` : le N° figure dans « N° Facture liée » de la ligne retenue (élément d'une
    liste séparée par des virgules, sans tenir compte de la casse ni des espaces)."""
    ws = feuille(ligne("ECO", "Statistiques", "M1", liee=N_ABC), ligne(liee=liee))
    assert a_jour(ws, abc) is attendu


def test_t_crs_10_sonde_exige_chaque_ligne_retenue(deux_cours):
    """T-CRS-10 — un brouillon à deux cours n'est à jour que si le N° figure sur chacune de ses lignes."""
    ws = feuille(ligne("ABC", "Statistiques", "M1", liee=N_ABC), ligne("ABC", "Probabilités", "M2", liee="R_ABC000"))
    assert a_jour(ws, deux_cours) is False
    ws["H3"] = f"R_ABC000, {N_ABC}"
    assert a_jour(ws, deux_cours) is True


# ──────────────────────────────────────────────────────────────────────
# T-CRS-01 — rejouer ne compte rien deux fois
# ──────────────────────────────────────────────────────────────────────


def test_t_crs_01_rejouer_ne_compte_rien_deux_fois(abc):
    """T-CRS-01 — une fois le N° inscrit, la sonde dit « faite » ; `mettre_a_jour_cours` rejoué sur la même
    feuille ne change plus aucune cellule (les 9 h ne sont comptées qu'une fois)."""
    ws = feuille(ligne(facturees=6, a_facturer=20, liee="R_ABC000"))
    assert mettre_a_jour(ws, abc) == []
    apres_une_fois = instantane(ws)
    assert apres_une_fois["F2"] == 15  # garde

    mettre_a_jour(ws, abc)

    assert instantane(ws) == apres_une_fois
    assert a_jour(ws, abc) is True


# ──────────────────────────────────────────────────────────────────────
# T-CRS-03 — les autres lignes sont inchangées
# ──────────────────────────────────────────────────────────────────────


def test_t_crs_03_autres_lignes_et_colonnes_inchangees(abc):
    """T-CRS-03 — comparaison cellule à cellule : seules les trois cellules cibles de la ligne retenue
    changent ; les autres lignes (autre école, autre classe, autre module, valeurs historiques « — »,
    lignes vides) et les autres colonnes de la ligne retenue restent telles quelles."""
    ws = feuille(
        ligne("ECO", "Statistiques", "M1", liee="R_ECO003", statut="Payé"),          # 2
        ligne("ABC", "Statistiques", "M2", liee="—", statut="Facturé (octobre)"),     # 3
        [None] * len(COLONNES),                                                       # 4 : ligne vide
        ligne("ÉCOLE FICTIVE A", "statistiques", "m1", liee="R_ABC000"),              # 5 : la ligne
        ligne("ABC", "Probabilités", "M1", facturees=None, a_facturer=None),          # 6
    )
    avant = instantane(ws)

    assert mettre_a_jour(ws, abc) == []

    apres = instantane(ws)
    assert sauf(apres, *cibles(5)) == sauf(avant, *cibles(5))
    assert [apres[c] != avant[c] for c in cibles(5)] == [True, True, True]


# ──────────────────────────────────────────────────────────────────────
# T-CRS-02, T-CRS-11, T-CRS-04, T-CRS-13, T-CRS-14 — cas non traités : rien écrit, avertissement
# ──────────────────────────────────────────────────────────────────────


def test_t_crs_02_ligne_introuvable_listee_sans_blocage(abc):
    """T-CRS-02 — aucune ligne pour (ABC, Statistiques, M1) : pas d'exception, rien n'est écrit, et
    l'avertissement « à mettre à jour à la main » nomme le cours cherché."""
    ws = feuille(ligne("ECO", "Statistiques", "M1"), ligne("ABC", "Statistiques", "M2"))
    avant = instantane(ws)

    texte = texte_des(mettre_a_jour(ws, abc))

    assert instantane(ws) == avant
    assert A_LA_MAIN in texte and "Statistiques" in texte and "M1" in texte, texte


def test_t_crs_02_feuille_sans_ligne(abc):
    """T-CRS-02 — une feuille `Cours` sans ligne : avertissement, rien n'est écrit."""
    ws = feuille()
    avant = instantane(ws)
    texte = texte_des(mettre_a_jour(ws, abc))
    assert instantane(ws) == avant
    assert A_LA_MAIN in texte and "Statistiques" in texte, texte


def test_t_crs_02_un_cours_introuvable_parmi_deux(deux_cours):
    """T-CRS-02 — un brouillon à deux cours dont un seul a sa ligne : l'avertissement nomme le cours
    introuvable (Probabilités / M2), jamais une exception."""
    ws = feuille(ligne("ABC", "Statistiques", "M1"))
    texte = texte_des(mettre_a_jour(ws, deux_cours))
    assert A_LA_MAIN in texte and "Probabilités" in texte and "M2" in texte, texte


def test_t_crs_11_plusieurs_lignes_rien_n_est_ecrit(abc):
    """T-CRS-11 — deux lignes pour (ABC, Statistiques, M1) (lignes 3 et 5) : rien n'est écrit (aucune n'est
    choisie au hasard), et l'avertissement « à mettre à jour à la main » nomme les deux lignes."""
    ws = feuille(
        ligne("ECO", "Statistiques", "M1"),                   # 2
        ligne("ABC", "Statistiques", "M1"),                   # 3
        ligne("ABC", "Statistiques", "M2"),                   # 4
        ligne("ÉCOLE FICTIVE A", "STATISTIQUES", "m1"),       # 5
    )
    avant = instantane(ws)

    texte = texte_des(mettre_a_jour(ws, abc))

    assert instantane(ws) == avant
    assert A_LA_MAIN in texte, texte
    assert re.search(r"\b3\b", texte) and re.search(r"\b5\b", texte), texte


@pytest.mark.parametrize(
    ("lettre", "colonne"),
    [(FACTUREES, "Heures facturées"), (A_FACTURER, "Heures à facturer"), (LIEE, "N° Facture liée")],
    ids=["heures-facturees", "heures-a-facturer", "numero-lie"],
)
def test_t_crs_04_cellule_a_formule_non_ecrasee(abc, lettre, colonne):
    """T-CRS-04 — une cellule cible à formule n'est jamais écrasée : rien n'est écrit sur la ligne (ni la
    formule, ni les deux autres cellules), pas d'exception, et l'avertissement « à mettre à jour à la
    main » nomme la formule et la colonne."""
    ws = feuille(ligne(facturees=6, a_facturer=20, liee="R_ABC000"))
    ws[f"{lettre}2"] = "=D2-E2"
    assert ws[f"{lettre}2"].data_type == "f"  # garde : c'est bien une formule
    avant = instantane(ws)

    texte = texte_des(mettre_a_jour(ws, abc))

    assert instantane(ws) == avant
    assert ws[f"{lettre}2"].value == "=D2-E2" and ws[f"{lettre}2"].data_type == "f"
    assert A_LA_MAIN in texte and re.search(r"formule", texte, re.IGNORECASE) and colonne in texte, texte


def test_t_crs_13_libelle_d_ecole_inconnu(abc):
    """T-CRS-13 — § 15 : un libellé d'école inconnu de `Écoles` n'est jamais deviné. `lignes_cours` lève
    `ValueError`, avec l'onglet, la ligne et la valeur ; `mettre_a_jour_cours` le rend en avertissement
    « à mettre à jour à la main » qui cite la valeur, sans rien écrire ni lever."""
    inconnu = "École Inconnue Fictive"
    ws = feuille(ligne("ABC", "Statistiques", "M1"), ligne("ECO", "Économie", "L3"), ligne(inconnu, "Statistiques", "M1"))
    avant = instantane(ws)

    with pytest.raises(ValueError) as refus:
        lignes_de(ws, abc)
    message = str(refus.value)
    assert "Cours" in message and inconnu in message and re.search(r"\b4\b", message), message

    texte = texte_des(mettre_a_jour(ws, abc))

    assert instantane(ws) == avant
    assert A_LA_MAIN in texte and inconnu in texte, texte


@pytest.mark.parametrize(
    ("lettre", "colonne"),
    [(FACTUREES, "Heures facturées"), (A_FACTURER, "Heures à facturer")],
    ids=["heures-facturees", "heures-a-facturer"],
)
def test_t_crs_14_heures_illisibles_jamais_devinees(abc, lettre, colonne):
    """T-CRS-14 — une cellule d'heures qui n'est pas un nombre (texte « — ») n'est jamais devinée : rien
    n'est écrit sur la ligne, pas d'exception, et l'avertissement « à mettre à jour à la main » nomme la
    colonne."""
    ws = feuille(ligne(facturees=6, a_facturer=20))
    ws[f"{lettre}2"] = "—"
    avant = instantane(ws)

    texte = texte_des(mettre_a_jour(ws, abc))

    assert instantane(ws) == avant
    assert A_LA_MAIN in texte and colonne in texte, texte


def test_t_crs_02_autre_brouillon_autre_ligne(brouillons):
    """T-CRS-02 / T-CRS-08 — le brouillon ECO (Économie / L3) met à jour sa ligne, pas celle de ABC ; ECO
    sans ligne dans une feuille qui n'a que ABC reçoit un avertissement."""
    eco = brouillons[ECO]
    ws = feuille(ligne("ABC", "Statistiques", "M1"), ligne("ÉCOLE FICTIVE B", "économie", " L3 ", facturees=3, a_facturer=17))
    avant = instantane(ws)
    assert crs().mettre_a_jour_cours(ws, eco, "R_ECO001", ecoles=ECOLES) == []
    assert (ws["F3"].value, ws["G3"].value, ws["H3"].value) == (9, 11, "R_ECO001")
    assert sauf(instantane(ws), *cibles(3)) == sauf(avant, *cibles(3))

    seule_abc = feuille(ligne("ABC", "Statistiques", "M1"))
    avant = instantane(seule_abc)
    texte = texte_des(crs().mettre_a_jour_cours(seule_abc, eco, "R_ECO001", ecoles=ECOLES))
    assert instantane(seule_abc) == avant
    assert A_LA_MAIN in texte and "Économie" in texte and "L3" in texte, texte


# ──────────────────────────────────────────────────────────────────────
# Constats de revue de F-17b (T-CRS-17, T-CRS-18, T-CRS-23 à T-CRS-26)
# ──────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("module", "promotion"),
    [("statistiques", "M1"), ("Statistiques", " m1 ")],
    ids=["module-casse", "promotion-casse-espaces"],
)
def test_t_crs_17_meme_cours_ecrit_de_deux_facons_compte_toutes_ses_heures(abc, module, promotion):
    """T-CRS-17 — un même cours écrit avec une autre casse ou d'autres espaces dans le brouillon (la
    dernière séance de ABC en « statistiques », par une correspondance ou un classement ponctuel) reste un
    seul cours, comme pour la ligne retenue : ses 9 h sont toutes inscrites (6 h + 3 h), jamais seulement
    celles d'une graphie, et la sonde dit « faite » ensuite."""
    lignes = list(abc.lignes)
    lignes[-1] = replace(lignes[-1], module=module, promotion=promotion)
    melange = replace(abc, lignes=tuple(lignes))
    assert {(l.module, l.promotion) for l in melange.lignes} == {CLE_ABC, (module, promotion)}  # garde du jeu
    ws = feuille(ligne(facturees=0, a_facturer=20))

    assert mettre_a_jour(ws, melange) == []

    assert (ws["F2"].value, ws["G2"].value, ws["H2"].value) == (9, 11, N_ABC)
    assert a_jour(ws, melange) is True


def test_t_crs_18_un_cours_en_defaut_nomme_aussi_le_cours_non_ecrit(deux_cours):
    """T-CRS-18 — un brouillon à deux cours dont un seul a sa ligne (Statistiques / M1, 6 h ; Probabilités /
    M2 introuvable) : l'avertissement nomme le cours introuvable et, si rien n'est écrit (tout ou rien), le
    cours sans problème laissé lui aussi « à mettre à jour à la main » ; sinon, la ligne de Statistiques
    reçoit exactement ses 6 h et le N°, et rien d'autre ne change. Jamais un cours non écrit passé sous
    silence."""
    ws = feuille(ligne("ABC", "Statistiques", "M1", facturees=0, a_facturer=20))
    avant = instantane(ws)

    texte = texte_des(mettre_a_jour(ws, deux_cours))

    assert A_LA_MAIN in texte and "Probabilités" in texte and "M2" in texte, texte
    if instantane(ws) == avant:  # tout ou rien : le cours sans problème n'est pas écrit non plus
        assert re.search(r"Statistiques\s*/\s*M1", texte), texte
    else:
        assert (ws["F2"].value, ws["G2"].value, ws["H2"].value) == (6, 14, N_ABC)
        assert sauf(instantane(ws), *cibles(2)) == sauf(avant, *cibles(2))


def test_t_crs_23_valeur_historique_non_textuelle_jamais_reecrite(abc):
    """T-CRS-23 — § 15 : une valeur historique de « N° Facture liée » qui n'est pas du texte (une date
    saisie dans Excel, affichée 01/10/2026) n'est jamais réécrite sous une autre forme
    (« 2026-10-01 00:00:00, R_ABC001 ») : soit rien n'est écrit, avec l'avertissement « à mettre à jour
    à la main », soit la valeur écrite commence par la forme affichée."""
    from datetime import datetime

    ws = feuille(ligne(facturees=6, a_facturer=20))
    ws["H2"] = datetime(2026, 10, 1)
    ws["H2"].number_format = "DD/MM/YYYY"
    avant = instantane(ws)

    avertissements = mettre_a_jour(ws, abc)

    if avertissements:
        assert instantane(ws) == avant
        assert A_LA_MAIN in texte_des(avertissements)
    else:
        valeur = ws["H2"].value
        assert isinstance(valeur, str) and valeur.startswith("01/10/2026") and valeur.endswith(N_ABC), valeur


@pytest.mark.parametrize(
    ("liee", "attendu"),
    [
        ("R_ABC000\nR_ABC001", True),
        ("R_ABC000 / R_ABC001", True),
        ("R_ABC000 R_ABC001", True),
        ("R_ABC0010", False),
        ("XR_ABC001", False),
    ],
    ids=["retour-a-la-ligne", "barre-oblique", "espace", "numero-plus-long", "prefixe-colle"],
)
def test_t_crs_24_numero_saisi_a_la_main_reconnu_comme_mot_entier(abc, liee, attendu):
    """T-CRS-24 — un N° saisi à la main dans « N° Facture liée » après un avertissement, sur une nouvelle
    ligne (Alt+Entrée), après « / » ou après un espace, est reconnu : la sonde dit « faite » et la mise à
    jour ne change aucune cellule (sinon une reprise compterait les heures deux fois). Un autre N° qui le
    contient (R_ABC0010, XR_ABC001) n'est pas le N°."""
    ws = feuille(ligne(facturees=15, a_facturer=11, liee=liee))
    avant = instantane(ws)

    assert a_jour(ws, abc) is attendu
    mettre_a_jour(ws, abc)
    assert (instantane(ws) == avant) is attendu


def test_t_crs_25_valeur_historique_en_egal_reste_du_texte(abc, tmp_path):
    """T-CRS-25 — une valeur historique de « N° Facture liée » qui commence par « = », stockée en texte,
    reste du texte une fois le N° ajouté (une valeur, jamais une formule, § 1.4), y compris relue après
    enregistrement."""
    from openpyxl import load_workbook

    ws = feuille(ligne(facturees=6, a_facturer=20))
    ws["H2"].value = "=R_ABC000"
    ws["H2"].data_type = "s"

    assert mettre_a_jour(ws, abc) == []

    attendu = f"=R_ABC000, {N_ABC}"
    assert (ws["H2"].value, ws["H2"].data_type) == (attendu, "s")
    chemin = tmp_path / "cours_fictif.xlsx"
    ws.parent.save(chemin)
    relu = load_workbook(chemin)["Cours"]["H2"]
    assert (relu.value, relu.data_type) == (attendu, "s")


def test_t_crs_26_ligne_saisie_en_nfd_reconnue(brouillons):
    """T-CRS-26 — un module saisi en forme décomposée (NFD, « É » = « E » + accent, fréquent après un
    copier-coller) est le même que celui du brouillon : le brouillon ECO (Économie / L3, 6 h) met à jour
    cette ligne."""
    import unicodedata

    module = unicodedata.normalize("NFD", "Économie")
    assert module != unicodedata.normalize("NFC", module)  # garde : la chaîne est bien décomposée
    ws = feuille(ligne("ECO", module, "L3", facturees=3, a_facturer=17))

    assert crs().mettre_a_jour_cours(ws, brouillons[ECO], "R_ECO001", ecoles=ECOLES) == []
    assert (ws["F2"].value, ws["G2"].value, ws["H2"].value) == (9, 11, "R_ECO001")
