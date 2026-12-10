"""Émission après validation : types, fonctions pures et lectures (F-17 ; banque de tests : T-EMI-24
(types, signatures, codes), T-EMI-25 (`etat_du_mois` avant émission), T-EMI-26 (`plan_emission`), T-EMI-27
(`emettre` sans préparation), T-EMI-07 pour `numeros_connus`, T-EMI-12 pour `lignes_sessions`,
`fraicheur_master` de T-EMI-02 ; les parcours d'émission sont dans `tests/integration/test_emission.py`).

Tests d'acceptation écrits avant l'implémentation : chaque test importe `facturation.emission` lui-même
(`aide_emission.emi()`), pour que l'absence du module fasse échouer les tests sans bloquer la collecte
des autres. Données fictives (`tests.aide_preparation`, `tests.aide_emission`) ; aucun accès réseau.

Contrat (contrats des vagues 3 à 5, § 1 et 8.4 à 8.7, avec les § 15 à 17, qui priment) :
- `ETAPES = ("numero", "classeur", "master", "cours", "pdf", "controle", "finalisation")` ;
  `EmissionBloquee(RuntimeError)` (`.etape`, `.raisons`) ; `ControleNonConforme(RuntimeError)` (`.ecarts`) ;
- `EtatFacture(identifiant, ecole, n_facture, validation, etapes, statut, message, pdf)` ;
- `RapportEmission(execution, emises, deja_emises, sautees, bloquees, en_echec, non_conformes)` et son
  `code_retour` : 2 si une facture est non conforme ; sinon 3 si sautée, bloquée ou en échec ; sinon 0 ;
- `numeros_connus(profil, ecole)` réunit les N° du MASTER (`Sessions`, `Factures`), des événements
  `emission` du journal des écritures, des pièces de `emissions/` et `emissions/abandonnees/`, des
  titres d'onglets de tous les `*.xlsx` de `<ECOLE>/` (sans `sauvegardes/` ; « PAID … » accepté) et de
  la cellule N° des onglets du classeur cible ;
- `lignes_sessions(brouillon, n_facture, *, date_log)` (pure) : une ligne par séance, même en
  regroupement « jour » ; `Total HT = float(arrondi_centime(montant))` ;
- `fraicheur_master(brouillon, entrees)` (pure) relit, sans agenda, destinataire, émetteur et « EI »,
  SIRET, IBAN, BIC, NDA, taux de chaque clé tarif, libellé d'école, contrat, échéance, colonne Jour :
  un motif par différence ;
- `etat_du_mois` est en lecture seule ; `plan_emission` n'écrit rien ; `emettre` sans préparation
  lève `PreparationIllisible`.

Lectures retenues (validées par Adrian le 28/11/2026) :
- § 15 prime sur le tableau du § 8.4 : `Date_log` en texte « AAAA-MM-JJ », `Début` et `Fin` en texte
  « HH:MM », `Période_facture` = le mois en entier suivi de l'année (« Décembre 2026 ») ;
  `Date_séance` est une date (format JJ/MM/AAAA à l'écriture) ; `Durée_h` = heures facturées (Q-B4) ;
- les lignes de `lignes_sessions` sont dans l'ordre chronologique des séances ;
- l'état d'une facture validée et non commencée est « prête à émettre », ses étapes « à faire » (sauf
  `cours`, « sans objet ») et son N° vide.
"""

from __future__ import annotations

import inspect
import re
from dataclasses import fields
from datetime import date
from decimal import Decimal

import pytest

from facturation import chemins, journal
from facturation.numerotation import prochain_numero
from tests import aide_preparation as aide
from tests.aide_emission import (
    ABC,
    COLONNES_SESSIONS,
    ECO,
    ETAPES,
    MOIS,
    SEANCES_EMISSION,
    arborescence,
    contenu_emission,
    emi,
    installer,
    pcf_restaure,  # noqa: F401  (fixture)
    preparer_mois,
    prp,
    valider_dans_le_journal,
)
from tests.aide_preparation import (
    SeanceFictive,
    brouillon,
    correspondance,
    ecoles_standard,
    ecrire_piece,
    ics,
    regle,
    tarif,
    tarifs_standard,
)

pytestmark = [pytest.mark.unit, pytest.mark.usefixtures("pcf_restaure")]


# ──────────────────────────────────────────────────────────────────────
# Constantes, types et signatures
# ──────────────────────────────────────────────────────────────────────


def test_t_emi_24_constantes_et_types():
    """T-EMI-24 — `ETAPES` dans l'ordre du contrat, deux exceptions `RuntimeError`, et les champs
    de `EtatFacture` et de `RapportEmission`."""
    e = emi()
    assert e.ETAPES == ETAPES
    assert issubclass(e.EmissionBloquee, RuntimeError)
    assert issubclass(e.ControleNonConforme, RuntimeError)
    assert [f.name for f in fields(e.EtatFacture)] == [
        "identifiant", "ecole", "n_facture", "validation", "etapes", "statut", "message", "pdf",
    ]
    assert [f.name for f in fields(e.RapportEmission)] == [
        "execution", "emises", "deja_emises", "sautees", "bloquees", "en_echec", "non_conformes",
        "avertissements",  # F-17b : suivi Cours à mettre à jour à la main (code 3)
    ]


_SIGNATURES = {
    "numeros_connus": (["profil", "ecole"], []),
    "lignes_sessions": (["brouillon", "n_facture"], ["date_log"]),
    "fraicheur_master": (["brouillon", "entrees"], []),
    "etat_du_mois": (["profil", "mois"], []),
    "plan_emission": (["profil", "mois"], ["identifiants"]),
    "emettre": (["profil", "mois"], ["identifiants", "contenu_ics", "recontrole", "maintenant"]),
    "abandonner": (["profil", "n_facture"], ["raison", "confirme"]),
    "refaire_onglet": (["profil", "n_facture"], ["confirme"]),
    "ecrire_a_envoyer": (["profil", "mois"], []),
}


@pytest.mark.parametrize("nom", sorted(_SIGNATURES))
def test_t_emi_24_signatures(nom):
    """T-EMI-24 — signatures du § 8.4 : arguments positionnels, puis arguments nommés seulement ;
    `emettre` relance le recontrôle par défaut."""
    positionnels, nommes = _SIGNATURES[nom]
    parametres = inspect.signature(getattr(emi(), nom)).parameters
    assert list(parametres) == positionnels + nommes
    assert all(parametres[n].kind == inspect.Parameter.KEYWORD_ONLY for n in nommes)
    assert all(parametres[n].kind in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
               for n in positionnels)
    if nom == "emettre":
        assert parametres["recontrole"].default is True
        assert parametres["identifiants"].default is None and parametres["maintenant"].default is None


def _rapport(**listes):
    vide = dict(execution="execution-fictive", emises=(), deja_emises=(), sautees=(), bloquees=(), en_echec=(),
                non_conformes=())
    return emi().RapportEmission(**{**vide, **listes})


@pytest.mark.parametrize(
    ("listes", "code"),
    [
        ({}, 0),
        ({"emises": (ABC,)}, 0),
        ({"deja_emises": (ABC,)}, 0),
        ({"emises": (ABC,), "sautees": ((ECO, "à valider"),)}, 3),
        ({"bloquees": ((ABC, "destinataire incomplet"),)}, 3),
        ({"en_echec": ((ABC, "pdf", "LibreOffice introuvable"),)}, 3),
        ({"non_conformes": (ABC,)}, 2),
        ({"non_conformes": (ABC,), "sautees": ((ECO, "à valider"),), "bloquees": ((ECO, "x"),)}, 2),
    ],
    ids=["rien", "emise", "deja-emise", "sautee", "bloquee", "en-echec", "non-conforme", "non-conforme-prime"],
)
def test_t_emi_24_code_retour(listes, code):
    """T-EMI-24 (§ 1.6, 8.4) — `code_retour` : 2 si une facture est non conforme ; sinon 3 si une facture
    est sautée, bloquée ou en échec ; sinon 0 (émises et déjà émises ne demandent rien)."""
    assert _rapport(**listes).code_retour == code


# ──────────────────────────────────────────────────────────────────────
# lignes_sessions (T-EMI-12)
# ──────────────────────────────────────────────────────────────────────


def test_t_emi_12_lignes_sessions_une_par_seance(tmp_path):
    """T-EMI-12 — `lignes_sessions` : une ligne par séance du brouillon ABC, aux colonnes de `Sessions`,
    avec les formes du § 15 (Date_log et heures en texte, période en mois entier) ; Total HT arrondi
    au centime, en nombre."""
    abc = brouillon(aide.preparer(installer(tmp_path), contenu_emission()), ABC)
    lignes = emi().lignes_sessions(abc, "R_ABC001", date_log=date(2026, 12, 31))

    assert len(lignes) == 3
    assert all(set(l) == set(COLONNES_SESSIONS) for l in lignes), [sorted(l) for l in lignes]
    assert [l["Date_séance"] for l in lignes] == [date(2026, 12, 3), date(2026, 12, 10), date(2026, 12, 22)]
    assert lignes[0] == {
        "Date_log": "2026-12-31", "École": "ABC", "Période_facture": "Décembre 2026", "N°_Facture": "R_ABC001",
        "Date_séance": date(2026, 12, 3), "Début": "09:00", "Fin": "12:00", "Durée_h": 3.0, "Promotion": "M1",
        "Module / UE": "Statistiques", "Taux": 12.34, "Total HT": 37.02,
        "Summary calendrier verbatim": "Statistiques M1",
    }
    assert all(isinstance(l["Total HT"], float) for l in lignes)


def test_t_emi_12_lignes_sessions_regroupement_jour_et_arrondis(tmp_path):
    """T-EMI-12 — regroupement « jour » : deux séances du même jour ne font qu'une ligne de facture, mais
    deux lignes `Sessions` ; chaque ligne porte l'arrondi de son montant (1,5 h × 33,33 € = 49,995 →
    50,00) : Σ Total HT = Σ des arrondis (150,00), alors que le total de la facture n'arrondit qu'une
    fois (149,99, § 1.2)."""
    seances = [
        SeanceFictive("abc-a", "2026-12-03", "09:00", "10:30", "Statistiques M1", "#ABC-M1-STATS"),
        SeanceFictive("abc-b", "2026-12-03", "13:00", "14:30", "Statistiques M1", "#ABC-M1-STATS"),
        SeanceFictive("abc-c", "2026-12-10", "09:00", "10:30", "Statistiques M1", "#ABC-M1-STATS"),
    ]
    regles = [regle("ABC", Regroupement="jour"), regle("ECO")]
    tarifs = [tarif("ABC", "Statistiques", "M1", 33.33), *tarifs_standard()[1:]]
    p = installer(tmp_path, regles=regles, tarifs=tarifs)
    abc = brouillon(aide.preparer(p, ics(seances)), ABC)
    assert len(abc.groupes()[0][2]) == 2 and abc.total_ht == Decimal("149.99")  # garde

    lignes = emi().lignes_sessions(abc, "R_ABC001", date_log=date(2026, 12, 31))

    assert [(l["Date_séance"], l["Début"], l["Fin"], l["Durée_h"], l["Total HT"]) for l in lignes] == [
        (date(2026, 12, 3), "09:00", "10:30", 1.5, 50.0),
        (date(2026, 12, 3), "13:00", "14:30", 1.5, 50.0),
        (date(2026, 12, 10), "09:00", "10:30", 1.5, 50.0),
    ]
    assert sum(Decimal(repr(l["Total HT"])) for l in lignes) == Decimal("150.00")


def test_t_emi_12_lignes_sessions_heures_facturees(tmp_path):
    """T-EMI-12 / Q-B4 — `Durée_h` porte les heures facturées : 9 h–17 h au coefficient 7/8 donne 7 h
    (et non les 8 h de l'agenda) ; Total HT = 7 × 12,34."""
    seance = SeanceFictive("abc-j", "2026-12-03", "09:00", "17:00", "Statistiques M1", "#ABC-M1-STATS")
    corr = [correspondance("#ABC-M1-STATS", "code", "ABC", "Statistiques", "M1", mode="coefficient", valeur=0.875),
            correspondance("Économie L3", "exact", "ECO", "Économie", "L3")]
    p = installer(tmp_path, correspondances=corr)
    abc = brouillon(aide.preparer(p, ics([seance, aide.standard("eco-1")])), ABC)

    (ligne,) = emi().lignes_sessions(abc, "R_ABC001", date_log=date(2026, 12, 31))

    assert (ligne["Durée_h"], ligne["Total HT"], ligne["Début"], ligne["Fin"]) == (7.0, 86.38, "09:00", "17:00")


# ──────────────────────────────────────────────────────────────────────
# fraicheur_master (T-EMI-02)
# ──────────────────────────────────────────────────────────────────────


def _regles(**abc):
    return [regle("ABC", **{"Délai de paiement": "45 jours fin de mois", **abc}), regle("ECO"), regle("FUT", "Plus tard")]


_MODIFICATIONS = {
    "destinataire-email": (lambda p: aide.changer_coordonnee(p.master, "Destinataire", "ABC", "Email",
                                                             "autre@ecole-a.example"), r"(?i)destinataire"),
    "destinataire-adresse": (lambda p: aide.changer_coordonnee(p.master, "Destinataire", "ABC", "Adresse L1",
                                                               "99 avenue Autre"), r"(?i)destinataire|adresse"),
    "emetteur-sans-ei": (lambda p: aide.changer_coordonnee(p.master, "Émetteur", "ROSARI", "Nom / Raison sociale",
                                                           "FORMATEUR FICTIF ROSARI"), r"(?i)\bEI\b|émetteur"),
    "siret": (lambda p: aide.changer_info(p.master, "ROSARI", "SIRET", "11111111111111"), r"SIRET"),
    "iban": (lambda p: aide.changer_info(p.master, "ROSARI", "IBAN", "FR76 1111 1111 1111 1111 1111 111"), r"IBAN"),
    "bic": (lambda p: aide.changer_info(p.master, "ROSARI", "BIC", "AUTRFRPP"), r"BIC"),
    "nda": (lambda p: aide.changer_info(p.master, "ROSARI", "NDA", "Déclaration d'activité fictive modifiée"),
            r"(?i)NDA|déclaration"),
    "taux": (lambda p: aide.master_standard(p.racine, tarifs=[tarif("ABC", "Statistiques", "M1", 65),
                                                               *tarifs_standard()[1:]]),
             r"(?i)taux|ABC\|Statistiques\|M1"),
    "libelle-ecole": (lambda p: aide.master_standard(
        p.racine, ecoles=[{"École": "ÉCOLE FICTIVE A RENOMMÉE", "Code facturation": "ABC"}, *ecoles_standard()[1:]]),
        r"(?i)libellé|école"),
    "contrat": (lambda p: aide.master_standard(p.racine, regles=_regles(**{"N° de contrat": "CT-FICTIF-0009"})),
                r"(?i)contrat"),
    "echeance": (lambda p: aide.master_standard(p.racine, regles=_regles(**{"Délai de paiement": "30 jours"})),
                 r"(?i)échéance"),
    "colonne-jour": (lambda p: aide.master_standard(p.racine, regles=_regles(**{"Colonne Jour": "masquée"})),
                     r"(?i)jour"),
}


def test_t_emi_02_fraicheur_master_sans_changement(tmp_path):
    """T-EMI-02 (garde) — MASTER inchangé : aucun motif, pour chaque brouillon ; un agenda différent
    (séance ajoutée) n'en donne pas non plus : `fraicheur_master` relit le MASTER, sans l'agenda."""
    p = installer(tmp_path)
    prep = aide.preparer(p, contenu_emission())
    entrees = aide.entrees(p, contenu_emission())
    assert emi().fraicheur_master(brouillon(prep, ABC), entrees) == []
    assert emi().fraicheur_master(brouillon(prep, ECO), entrees) == []
    ajout = SeanceFictive("abc-4", "2026-12-17", "09:00", "12:00", "Statistiques M1", "#ABC-M1-STATS")
    assert emi().fraicheur_master(brouillon(prep, ABC), aide.entrees(p, ics([*SEANCES_EMISSION, ajout]))) == []


@pytest.mark.parametrize("cas", sorted(_MODIFICATIONS))
def test_t_emi_02_fraicheur_master_un_motif_par_difference(tmp_path, cas):
    """T-EMI-02 — une donnée du MASTER changée depuis la préparation (destinataire, émetteur sans « EI »,
    SIRET, IBAN, BIC, NDA, taux, libellé d'école, contrat, échéance, colonne Jour) : un motif pour le
    brouillon ABC, qui la nomme."""
    p = installer(tmp_path)
    abc = brouillon(aide.preparer(p, contenu_emission()), ABC)
    modifier, motif = _MODIFICATIONS[cas]
    modifier(p)

    motifs = emi().fraicheur_master(abc, aide.entrees(p, contenu_emission()))

    # Un nom d'émetteur changé qui perd « EI » peut donner deux motifs (émetteur, mention « EI »).
    assert 1 <= len(motifs) <= (2 if cas == "emetteur-sans-ei" else 1), motifs
    assert all(re.search(motif, m) for m in motifs), motifs


def test_t_emi_02_fraicheur_master_ne_vise_que_le_brouillon_concerne(tmp_path):
    """T-EMI-02 — le destinataire de ABC changé : un motif pour ABC, aucun pour ECO."""
    p = installer(tmp_path)
    prep = aide.preparer(p, contenu_emission())
    _MODIFICATIONS["destinataire-email"][0](p)
    entrees = aide.entrees(p, contenu_emission())
    assert len(emi().fraicheur_master(brouillon(prep, ABC), entrees)) == 1
    assert emi().fraicheur_master(brouillon(prep, ECO), entrees) == []


# ──────────────────────────────────────────────────────────────────────
# numeros_connus (T-EMI-07)
# ──────────────────────────────────────────────────────────────────────


def _session(n_facture: str, jour: date) -> dict:
    return {"Date_log": "2026-06-30", "École": "ABC", "Période_facture": "Juin 2026", "N°_Facture": n_facture,
            "Date_séance": jour, "Début": "09:00", "Fin": "12:00", "Durée_h": 3, "Promotion": "M1",
            "Module / UE": "Statistiques", "Taux": 12.34, "Total HT": 37.02, "Summary calendrier verbatim": "Statistiques M1"}


def _facture(n_facture: str) -> dict:
    return {"N° facture": n_facture, "École": "ABC", "Période": "Juin 2026", "Date d'émission": date(2026, 7, 1),
            "Échéance": date(2026, 8, 31), "Total HT": 37.02, "Statut": "émise"}


def _classeur(chemin, onglets: dict[str, dict[str, str]]):
    from openpyxl import Workbook

    chemin.parent.mkdir(parents=True, exist_ok=True)
    wb = Workbook()
    wb.remove(wb.active)
    for titre, cellules in onglets.items():
        ws = wb.create_sheet(titre)
        for coordonnee, valeur in cellules.items():
            ws[coordonnee] = valeur
    wb.save(chemin)


def test_t_emi_07_numeros_connus_reunit_toutes_les_sources(tmp_path):
    """T-EMI-07 — `numeros_connus` réunit les N° du MASTER (`Sessions`, `Factures`), des événements
    `emission`, des pièces (`emissions/`, `abandonnees/`), des titres d'onglets de tous les classeurs du
    dossier de l'école (« PAID … » compris) et de la cellule N° d'un onglet du classeur cible ; le
    suivant est R_ABC011. Un classeur de `sauvegardes/` n'est pas lu (garde cassée : R_ABC020 absent)."""
    p = installer(tmp_path, sessions=[_session("R_ABC003", date(2026, 6, 2))], factures=[_facture("R_ABC004")])
    journal.ajouter_evenement(
        chemins.journal_ecritures(p), "emission", poste="POSTE-TEST", entite=p.entite, execution="execution-fictive",
        mois=MOIS, identifiant=ABC, empreinte="0" * 64, n_facture="R_ABC005", etape="numero", statut="faite",
        detail="",
    )
    ecrire_piece(p, "R_ABC006", identifiant=ABC)
    ecrire_piece(p, "R_ABC007", identifiant=ABC, abandonnee=True)
    dossier = chemins.classeur_ecole(p, "ABC").parent
    _classeur(chemins.classeur_ecole(p, "ABC"), {"R_ABC008 Nov 2026": {"D17": "R_ABC008"},
                                                 "Facture spéciale": {"D17": "R_ABC010"}})
    _classeur(dossier / "ancien classeur.xlsx", {"PAID R_ABC009 Oct 2026": {}})
    _classeur(dossier / "sauvegardes" / "ROSARI_ABC-20261101-100000.xlsx", {"R_ABC020 Sept 2026": {}})

    connus = emi().numeros_connus(p, "ABC")

    assert {f"R_ABC{i:03d}" for i in range(3, 11)} <= set(connus), sorted(connus)
    assert "R_ABC020" not in connus, "un classeur de sauvegardes/ ne compte pas"
    assert prochain_numero(connus, prefixe="R_", code_ecole="ABC") == "R_ABC011"


def test_t_emi_07_numeros_connus_lecture_seule(tmp_path):
    """T-EMI-07 (cas limite) — `numeros_connus` sur une racine sans classeur ni pièce : les N° du MASTER
    seuls ; rien n'est créé ni modifié."""
    p = installer(tmp_path, sessions=[_session("R_ABC002", date(2026, 6, 2))])
    avant = arborescence(p.racine)
    assert prochain_numero(emi().numeros_connus(p, "ABC"), prefixe="R_", code_ecole="ABC") == "R_ABC003"
    assert arborescence(p.racine) == avant


# ──────────────────────────────────────────────────────────────────────
# Lectures sans écriture : etat_du_mois, plan_emission ; emettre sans préparation
# ──────────────────────────────────────────────────────────────────────


def test_t_emi_25_etat_du_mois_avant_emission(tmp_path):
    """T-EMI-25 (§ 8.7) — `etat_du_mois` avant toute émission, en lecture seule : ABC validée « prête à
    émettre » (étapes à faire, `cours` sans objet, aucun N°, aucun PDF), ECO « à valider »."""
    p = installer(tmp_path)
    prep = preparer_mois(p)
    valider_dans_le_journal(p, prep, ABC)
    avant = arborescence(p.racine)

    etats = {e.identifiant: e for e in emi().etat_du_mois(p, MOIS)}

    assert set(etats) == {ABC, ECO}
    abc, eco = etats[ABC], etats[ECO]
    assert (abc.statut, abc.ecole, abc.n_facture, abc.pdf) == ("prête à émettre", "ABC", None, None)
    assert abc.etapes == {**{etape: "à faire" for etape in ETAPES}, "cours": "sans objet"}
    assert eco.statut == "à valider"
    assert arborescence(p.racine) == avant


@pytest.mark.parametrize(
    ("decision", "statut"),
    [("non", "refusée"), ("corriger", "à corriger")],
)
def test_t_emi_25_etat_du_mois_refusee_ou_a_corriger(tmp_path, decision, statut):
    """T-EMI-25 (§ 8.4) — une validation `non` ou `corriger` donne l'état « refusée » ou « à corriger »."""
    p = installer(tmp_path)
    prep = preparer_mois(p)
    valider_dans_le_journal(p, prep, ABC, decision=decision)
    assert {e.identifiant: e.statut for e in emi().etat_du_mois(p, MOIS)}[ABC] == statut


def test_t_emi_25_etat_du_mois_bloquee_et_a_revalider(tmp_path):
    """T-EMI-25 (§ 8.4) — un brouillon bloqué est « bloquée » ; une validation dont l'empreinte n'est plus
    celle du brouillon est « à revalider »."""
    p = installer(tmp_path, tarifs=[tarif("ECO", "Économie", "L3", "45 €/h")])
    prep = preparer_mois(p)
    aide.ecrire_validation(p, ECO, "f" * 64)
    etats = {e.identifiant: e.statut for e in emi().etat_du_mois(p, MOIS)}
    assert etats == {ABC: "bloquée", ECO: "à revalider"}


def test_t_emi_26_plan_emission_sans_ecriture(tmp_path):
    """T-EMI-26 (§ 8.9) — `plan_emission` liste la facture validée et son numéro probable, sans rien écrire."""
    p = installer(tmp_path)
    prep = preparer_mois(p)
    valider_dans_le_journal(p, prep, ABC)
    avant = arborescence(p.racine)

    plan = emi().plan_emission(p, MOIS)

    assert ABC in plan and "R_ABC001" in plan, plan
    assert arborescence(p.racine) == avant


def test_t_emi_27_emettre_sans_preparation(tmp_path):
    """T-EMI-27 (§ 8.5) — sans préparation du mois : `PreparationIllisible`, rien n'est écrit."""
    p = installer(tmp_path)
    avant = arborescence(p.racine)
    with pytest.raises(prp().PreparationIllisible):
        emi().emettre(p, MOIS, contenu_ics=contenu_emission())
    assert arborescence(p.racine) == avant
    assert not p.master.with_suffix(".verrou").exists()
