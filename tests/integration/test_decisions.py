"""Classement ponctuel et règles gardées, de bout en bout : effet des décisions au lancement suivant
et commandes `facturation classer` / `facturation corriger` (F-16b ; banque de tests : T-DEC-01, 02,
05, 06, T-DEC-08 à T-DEC-18 et, pour les constats de revue, T-DEC-47 à T-DEC-55 ; les autres dans
`tests/unit/test_decisions.py`).

Tests d'acceptation écrits avant l'implémentation : chaque test importe `facturation.decisions` (ou
`facturation.cli`) lui-même, pour que l'absence du module fasse échouer les tests sans bloquer la
collecte des autres. Racine de données, MASTER et profils fictifs créés dans `tmp_path`, hors de tout
dépôt ; l'agenda est un contenu .ics fictif injecté (`contenu_ics`) : tout accès réseau fait échouer
le test. Les commandes sont lancées dans le processus (`cli.main`), avec `--profil` ; l'entrée du mode
interactif est simulée (`sys.stdin`, une réponse par ligne, fin d'entrée = EOF).

Contrat (contrats des vagues 3 à 5, § 1.6 et 5, avec les § 15 et 16, qui priment) :
- une décision ponctuelle vaut pour le mois, sans écrire dans `Correspondances` ; une règle gardée
  écrit `Correspondances` (seule écriture dans le MASTER), avec sauvegarde et événement, et s'applique
  au lancement suivant sans décision ; `annuler` rend la séance à la file ;
- `facturation classer [--mois] [--profil]` : mode interactif, créneau par créneau de la file ;
  propositions des lignes de `Correspondances` dont l'intitulé est proche, ou d'une ligne de `Tarifs`
  (école, module, classe), ou bien `exclure`, `passer`, `quitter` ; réponse tapée en mot entier, sans
  défaut ; puis « Garder comme règle ? (oui / non) » : la décision ponctuelle est toujours
  enregistrée, et avec « oui » `garder_regle` s'exécute en plus ; fin : « Relancez `facturation
  preparer` pour mettre les aperçus à jour » ; EOF n'enregistre rien ;
- `facturation corriger [--mois] (--exclure S12 --raison "…" | --inclure S12|F2 | --bon-commande
  F2=REF | --annuler DEC_ID) [--profil]` : numéros courts résolus dans la préparation courante
  (`preparation.json`), la décision enregistre la clé complète ; la décision est affichée avant d'être
  enregistrée ;
- codes : 0, ou 1 en cas d'erreur ; 2 pour une erreur d'usage (argparse, § 1.6) ; première ligne :
  « Mois : décembre 2026 — entité ROSARI » ; mois par défaut selon le jour de lancement du profil.

Lectures retenues (validées par Adrian le 28/11/2026), là où le contrat se tait :
- chaque proposition s'affiche sur une ligne qui porte le mot à taper, et ce mot figure parmi les
  réponses de la question (forme de `commandes.demander` : « … (a / b / c) : ») ; le test lit ce mot
  dans l'affichage, sans imposer de numérotation ; une ligne de `Tarifs` s'affiche avec son module et
  sa classe ;
- une seule question par créneau pour le choix, puis « Garder comme règle ? (oui / non) », rien
  d'autre (mode « agenda » pour une ligne de `Tarifs`, mode et valeur de la ligne pour une ligne de
  `Correspondances`) ; la file se parcourt dans l'ordre de `a_classer` (chronologique) ;
- les décisions s'enregistrent créneau par créneau : « quitter » garde celles déjà prises ; EOF
  n'enregistre rien pour le créneau en cours (ni rien du tout s'il survient d'emblée), code 0 ou 1 ;
  « quitter » rend 0 ; une file vide rend 0 sans rien demander ; sans préparation : 1, avec un renvoi
  à `facturation preparer` ;
- `exclure` en mode interactif suit la lecture retenue de `commandes/classer.py` : la raison est
  demandée, redemandée si elle est vide, et EOF à cette question n'enregistre rien (T-DEC-49) ;
- `corriger` : `--exclure` vise une séance (S), `--bon-commande` une facture (F), `--inclure` l'une ou
  l'autre ; un numéro court inconnu rend 1 ; un numéro d'une autre sorte, une raison absente, une
  référence vide ou une option mal formée rendent 1 (ou 2 si argparse le refuse), avec un message qui
  nomme la cause ; deux actions, ou aucune, sont une erreur d'usage (2) ;
- l'affichage de la décision précède l'enregistrement : quand l'enregistrement échoue (verrou d'un
  autre poste), la décision a déjà été affichée.

Constats de revue de F-16b (T-DEC-47 à 55), lectures retenues (validées par Adrian le 28/11/2026) :
- `classer` juge une règle « déjà présente » comme `garder_regle` et le classement (NFC, sans casse,
  accents et espaces internes gardés) : une règle voisine sans accents ne masque pas la question ;
- `corriger --inclure` sur une cible où la décision serait sans effet rend 1 (renvoi à `facturation
  classer` pour un créneau à classer, à `--annuler <id>` pour une séance exclue) ;
- un `facturation classer` relancé sans nouvelle préparation ne repropose pas en silence un créneau
  déjà décidé : il ne le montre plus, ou il cite la décision (son id) ;
- un échec de la règle après le remplacement du MASTER n'est jamais annoncé « règle non gardée » si
  la règle est écrite : le MASTER est restauré, ou le message dit qu'elle est écrite sans être
  journalisée ; aucune exception ne sort en trace Python ;
- l'intitulé d'une séance s'affiche masqué (`masquer_secrets`, § 1.6), comme sa description.
"""

from __future__ import annotations

import io
import re
import sys
import urllib.request
from datetime import date, datetime
from pathlib import Path

import pytest

from facturation import chemins, journal, master
from facturation import pcf_format as fmt
from tests.aide_preparation import (
    CLE_TARIF_ABC,
    MAINTENANT,
    MOIS,
    POSTE_TEST,
    SEANCE_JURY,
    SEANCES_STANDARD,
    SeanceFictive,
    brouillon,
    cellules,
    cle,
    cles_a_classer,
    cles_facturees,
    correspondance,
    correspondances_ecrites,
    correspondances_standard,
    dec,
    decisions_ecrites,
    ics,
    installer,
    ligne_sessions,
    ouvrir_master,
    poser_verrou_autre_poste,
    prp,
    seances_sauf,
    standard,
    valeurs_classer,
)

pytestmark = pytest.mark.integration

ENTETE = "Mois : décembre 2026 — entité ROSARI"
CLE_REUNION = cle(standard("inconnu-1"))   # « Réunion pédagogique » du 11/12, premier créneau de la file
CLE_JURY = cle(SEANCE_JURY)                # « Jury de soutenance » du 18/12, second créneau
CLE_ABC_1 = cle(standard("abc-1"))
AGENDA_DEUX_CRENEAUX = (*SEANCES_STANDARD, SEANCE_JURY)


@pytest.fixture(autouse=True)
def _isolement(monkeypatch):
    """Aucun accès réseau (l'agenda est injecté) ; racine de `pcf_format` restaurée après le test."""

    def refuser(*args, **kwargs):
        raise AssertionError("accès réseau interdit dans les tests : l'agenda est injecté (contenu_ics)")

    monkeypatch.setattr(urllib.request, "urlopen", refuser)
    ancienne = fmt._DATA_ROOT
    yield
    fmt._DATA_ROOT = ancienne
    fmt._MASTER_DATA_CACHE.clear()


# ──────────────────────────────────────────────────────────────────────
# Outils
# ──────────────────────────────────────────────────────────────────────


def _lancer(p, seances=SEANCES_STANDARD):
    return prp().lancer_preparation(p, MOIS, contenu_ics=ics(seances), maintenant=MAINTENANT)


def _decision(nature: str, cible: str, valeurs=None):
    return dec().nouvelle_decision(nature, cible, dict(valeurs or {}), mois=MOIS, maintenant=MAINTENANT,
                                   poste=POSTE_TEST)


def _ligne(preparation, identifiant: str, cle_seance: str):
    lignes = [ligne for ligne in brouillon(preparation, identifiant).lignes if ligne.cle_seance == cle_seance]
    assert len(lignes) == 1, f"séance {cle_seance} absente de {identifiant}"
    return lignes[0]


def _cli(*arguments: str) -> int:
    """`facturation …` dans le processus ; une erreur d'usage d'argparse (`SystemExit`) rend son code."""
    from facturation import cli

    try:
        return cli.main(list(arguments))
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else 1


class EntreeSimulee(io.StringIO):
    """Entrée standard simulée : une réponse par ligne, puis la fin d'entrée (EOF) ; compte les lignes
    lues, pour vérifier qu'une réponse invalide fait bien reposer la question."""

    def __init__(self, reponses):
        super().__init__("".join(f"{reponse}\n" for reponse in reponses))
        self.lues = 0

    def readline(self, *args):
        ligne = super().readline(*args)
        if ligne:
            self.lues += 1
        return ligne


def _classer(p, reponses, capsys, monkeypatch):
    """`facturation classer --mois 2026-12` sur l'entrée simulée ; rend (code, sorties, entrée)."""
    entree = EntreeSimulee(reponses)
    monkeypatch.setattr(sys, "stdin", entree)
    code = _cli("classer", "--mois", MOIS, "--profil", str(p.chemin))
    capture = capsys.readouterr()
    return code, capture.out + capture.err, entree


def _corriger(p, capsys, *options: str, mois: str | None = MOIS):
    """`facturation corriger …` ; rend (code, sorties)."""
    arguments = ["corriger", *options, "--profil", str(p.chemin)]
    if mois is not None:
        arguments += ["--mois", mois]
    code = _cli(*arguments)
    capture = capsys.readouterr()
    return code, capture.out + capture.err


_PONCTUATION = "[](){}<>.,:;!?-—–*#»«\"'"


def _mots_proposes(sortie: str) -> set[str]:
    """Réponses proposées par la question du choix (forme de `commandes.demander` : « … (a / b / c) : »,
    parenthèse qui porte `passer` et `quitter`, dans n'importe quel ordre)."""
    mots: set[str] = set()
    for trouve in re.finditer(r"\(([^()]*/[^()]*)\)", sortie):
        reponses = {mot.strip() for mot in trouve.group(1).split("/") if mot.strip()}
        if {"passer", "quitter"} <= reponses:
            mots |= reponses
    return mots


def _mot_proposition(sortie: str, *fragments: str) -> str:
    """Mot à taper pour la proposition affichée sur la ligne qui porte tous les fragments : le premier
    jeton de cette ligne qui figure parmi les réponses de la question."""
    proposes = _mots_proposes(sortie)
    for ligne in sortie.splitlines():
        if all(f in ligne for f in fragments) and not ("passer" in ligne and "quitter" in ligne):
            for jeton in ligne.split():
                mot = jeton.strip(_PONCTUATION)
                if mot in proposes:
                    return mot
    raise AssertionError(f"aucune proposition affichée avec {fragments} parmi les réponses {sorted(proposes)} :\n"
                         f"{sortie}")


def _mot_affiche(p, capsys, monkeypatch, *fragments: str) -> str:
    """Mot de la proposition voulue (par défaut la ligne de Tarifs « Statistiques / M1 »), lu dans
    l'affichage d'une séance quittée d'emblée (« quitter » n'enregistre rien)."""
    code, sortie, _ = _classer(p, ["quitter"], capsys, monkeypatch)
    assert code == 0, sortie
    return _mot_proposition(sortie, *(fragments or ("Statistiques", "M1")))


def _deux_creneaux(tmp_path, **surcharges):
    """MASTER du jeu standard, préparé sur un agenda à deux créneaux à classer (11/12 puis 18/12)."""
    p = installer(tmp_path, **surcharges)
    prep = _lancer(p, AGENDA_DEUX_CRENEAUX)
    assert [chemins.cle_seance(a.seance) for a in prep.a_classer] == [CLE_REUNION, CLE_JURY]
    return p, prep


def _verifier_classer(evenement: dict, cible: str, *, ecole: str = "ABC", module: str = "Statistiques",
                      promotion: str = "M1", cle_tarif: str = CLE_TARIF_ABC) -> None:
    assert (evenement["nature"], evenement["cible"]) == ("classer", cible)
    valeurs = evenement["valeurs"]
    assert (valeurs["ecole"], valeurs["module"], valeurs["promotion"], valeurs["cle_tarif"]) == (
        ecole, module, promotion, cle_tarif)
    assert valeurs.get("mode_heures", "agenda") in ("agenda", "")
    assert valeurs.get("valeur", "") in ("", None)


def _court(preparation, cible: str) -> str:
    """Numéro court (`S<n>` ou `F<n>`) de la cible dans la préparation."""
    courts = {v: k for k, v in prp().numeros_courts(preparation).items()}
    return courts[cible]


def _sauvegardes(p) -> Path:
    return p.dossier_entite / "sauvegardes"


def _facture(n: str, ecole: str, periode: str, contrat: str | None = None) -> dict:
    """Ligne fictive de l'onglet `Factures` (facture faite hors de l'outil, sans pièce d'émission)."""
    return {"N° facture": n, "École": ecole, "Contrat": contrat, "Période": periode,
            "Date d'émission": datetime(2026, 12, 1), "Total HT": 100, "Statut": "émise"}


# ──────────────────────────────────────────────────────────────────────
# T-DEC-01, 02, 05 : effet au lancement suivant
# ──────────────────────────────────────────────────────────────────────


def test_t_dec_01_decision_classer_fait_facturer_sans_ecrire_correspondances(tmp_path):
    """T-DEC-01 — Une décision ponctuelle `classer` fait facturer le créneau au lancement suivant
    (ligne « classée par décision », clé tarif, 1 h à 12,34 €), sans écrire dans `Correspondances` : MASTER
    identique octet pour octet, ni sauvegarde, ni événement `correspondance`. Garde cassée : sans la
    décision, le créneau reste à classer d'un lancement à l'autre et n'est jamais facturé."""
    D = dec()
    p = installer(tmp_path)
    premier = _lancer(p)
    relance = _lancer(p)
    for prep in (premier, relance):
        assert CLE_REUNION in cles_a_classer(prep)
        assert CLE_REUNION not in cles_facturees(prep)
    octets = p.master.read_bytes()

    D.enregistrer_decision(p, _decision("classer", CLE_REUNION, valeurs_classer()), preparation=relance)
    apres = _lancer(p)

    assert CLE_REUNION not in cles_a_classer(apres)
    ligne = _ligne(apres, "ABC-2026-12", CLE_REUNION)
    assert (ligne.classee_par, ligne.cle_tarif, ligne.heures, ligne.taux) == ("décision", CLE_TARIF_ABC, 1.0, 12.34)
    assert p.master.read_bytes() == octets
    assert not _sauvegardes(p).exists()
    assert correspondances_ecrites(p) == []


def test_t_dec_02_regle_gardee_reconnue_au_lancement_suivant(tmp_path):
    """T-DEC-02 — Une règle gardée écrit `Correspondances` : une ligne ajoutée en fin d'onglet, les autres
    onglets identiques cellule à cellule (même ordre d'onglets), une sauvegarde intacte du MASTER
    d'avant, un événement `correspondance`. Au lancement suivant, sans aucune décision, la séance est
    reconnue par la règle (« exact ») et facturée ; elle n'est plus à classer (garde : elle l'était)."""
    D = dec()
    p = installer(tmp_path)
    avant_regle = _lancer(p)
    assert CLE_REUNION in cles_a_classer(avant_regle)
    seance = next(a.seance for a in avant_regle.a_classer if chemins.cle_seance(a.seance) == CLE_REUNION)
    octets = p.master.read_bytes()
    avant = cellules(p.master)

    sauvegarde = D.garder_regle(p, seance, ecole="ABC", module="Statistiques", promotion="M1",
                                cle_tarif=CLE_TARIF_ABC, confirme=True)

    assert sauvegarde.read_bytes() == octets
    apres = cellules(p.master)
    assert list(apres) == list(avant)
    for onglet in avant:
        if onglet != "Correspondances":
            assert apres[onglet] == avant[onglet], f"onglet {onglet} modifié"
    assert len(apres["Correspondances"]) == len(avant["Correspondances"]) + 1
    assert apres["Correspondances"][:-1] == avant["Correspondances"]
    nouvelle = dict(zip(apres["Correspondances"][0], apres["Correspondances"][-1]))
    assert (nouvelle["Clé"], nouvelle["Type de clé"], nouvelle["École"], nouvelle["Clé tarif"]) == (
        "Réunion pédagogique", "exact", "ABC", CLE_TARIF_ABC)
    assert len(correspondances_ecrites(p)) == 1

    relance = _lancer(p)
    assert D.decisions_actives(p, MOIS) == []
    assert CLE_REUNION not in cles_a_classer(relance)
    assert _ligne(relance, "ABC-2026-12", CLE_REUNION).classee_par == "exact"


def test_t_dec_05_annuler_rend_la_seance_a_la_file(tmp_path):
    """T-DEC-05 — `annuler` une décision `classer` rend la séance à la file au lancement suivant : à
    classer, plus facturée, aucune décision active (garde : avant l'annulation, elle était facturée)."""
    D = dec()
    p = installer(tmp_path)
    prep = _lancer(p)
    classer = _decision("classer", CLE_REUNION, valeurs_classer())
    D.enregistrer_decision(p, classer, preparation=prep)
    classee = _lancer(p)
    assert CLE_REUNION in cles_facturees(classee)

    D.enregistrer_decision(p, _decision("annuler", classer.id), preparation=classee)
    rendue = _lancer(p)

    assert CLE_REUNION in cles_a_classer(rendue)
    assert CLE_REUNION not in cles_facturees(rendue)
    assert D.decisions_actives(p, MOIS) == []


# ──────────────────────────────────────────────────────────────────────
# T-DEC-06, 08, 09 : `facturation classer` (mode interactif)
# ──────────────────────────────────────────────────────────────────────


def test_t_dec_06_quitter_d_emblee(tmp_path, capsys, monkeypatch):
    """T-DEC-06 — « quitter » au premier créneau : code 0, rien d'enregistré, MASTER intact. L'affichage
    commence par l'en-tête du mois, montre le créneau et propose `exclure`, `passer` et `quitter`, ainsi
    qu'une ligne de `Tarifs` (module et classe) ; une seule réponse lue."""
    p, _ = _deux_creneaux(tmp_path)
    octets = p.master.read_bytes()

    code, sortie, entree = _classer(p, ["quitter"], capsys, monkeypatch)

    assert code == 0
    assert sortie.splitlines()[0] == ENTETE
    assert "Réunion pédagogique" in sortie
    assert {"exclure", "passer", "quitter"} <= _mots_proposes(sortie)
    assert _mot_proposition(sortie, "Statistiques", "M1")
    assert entree.lues == 1
    assert decisions_ecrites(p) == []
    assert p.master.read_bytes() == octets


def test_t_dec_06_non_enregistre_la_decision_seule(tmp_path, capsys, monkeypatch):
    """T-DEC-06 — Ligne de `Tarifs` choisie, « non » à « Garder comme règle ? », puis « passer » : une
    décision `classer` enregistrée, avec la clé complète du créneau et les valeurs de la ligne ;
    `Correspondances` n'est pas écrit (MASTER identique, ni sauvegarde ni événement) ; message de fin
    « Relancez `facturation preparer` » ; code 0 ; trois réponses lues."""
    p, _ = _deux_creneaux(tmp_path)
    mot = _mot_affiche(p, capsys, monkeypatch)
    octets = p.master.read_bytes()

    code, sortie, entree = _classer(p, [mot, "non", "passer"], capsys, monkeypatch)

    assert code == 0
    assert entree.lues == 3
    assert "Garder comme règle" in sortie
    assert "Relancez" in sortie and "facturation preparer" in sortie
    evenements = decisions_ecrites(p)
    assert len(evenements) == 1
    _verifier_classer(evenements[0], CLE_REUNION)
    assert p.master.read_bytes() == octets
    assert not _sauvegardes(p).exists()
    assert correspondances_ecrites(p) == []


def test_t_dec_06_oui_garde_aussi_la_regle(tmp_path, capsys, monkeypatch):
    """T-DEC-06 — Ligne de `Tarifs` choisie et « oui » : la décision est enregistrée et la règle gardée
    en plus (ligne « Réunion pédagogique » / « exact » en fin de `Correspondances`, sauvegarde,
    événement) ; les autres onglets sont identiques cellule à cellule. Au lancement suivant, le créneau
    est facturé."""
    p, _ = _deux_creneaux(tmp_path)
    mot = _mot_affiche(p, capsys, monkeypatch)
    avant = cellules(p.master)

    code, sortie, entree = _classer(p, [mot, "oui", "passer"], capsys, monkeypatch)

    assert code == 0, sortie
    assert entree.lues == 3
    evenements = decisions_ecrites(p)
    assert len(evenements) == 1
    _verifier_classer(evenements[0], CLE_REUNION)
    apres = cellules(p.master)
    assert list(apres) == list(avant)
    assert {k: v for k, v in apres.items() if k != "Correspondances"} == {
        k: v for k, v in avant.items() if k != "Correspondances"}
    assert apres["Correspondances"][:-1] == avant["Correspondances"]
    nouvelle = dict(zip(apres["Correspondances"][0], apres["Correspondances"][-1]))
    assert (nouvelle["Clé"], nouvelle["Type de clé"], nouvelle["École"], nouvelle["Module"], nouvelle["Promotion"],
            nouvelle["Clé tarif"]) == ("Réunion pédagogique", "exact", "ABC", "Statistiques", "M1", CLE_TARIF_ABC)
    assert len(list(_sauvegardes(p).iterdir())) == 1
    assert len(correspondances_ecrites(p)) == 1

    assert CLE_REUNION in cles_facturees(_lancer(p, AGENDA_DEUX_CRENEAUX))


def test_t_dec_06_passer_puis_quitter(tmp_path, capsys, monkeypatch):
    """T-DEC-06 — « passer » laisse le premier créneau et propose le suivant ; « quitter » arrête : rien
    d'enregistré, MASTER intact, code 0, deux réponses lues."""
    p, _ = _deux_creneaux(tmp_path)
    octets = p.master.read_bytes()

    code, sortie, entree = _classer(p, ["passer", "quitter"], capsys, monkeypatch)

    assert code == 0
    assert entree.lues == 2
    assert "Jury de soutenance" in sortie
    assert decisions_ecrites(p) == []
    assert p.master.read_bytes() == octets


def test_t_dec_06_quitter_garde_les_decisions_deja_prises(tmp_path, capsys, monkeypatch):
    """T-DEC-06 — Premier créneau classé (« non »), « quitter » au second : la décision du premier est
    enregistrée, aucune pour le second ; code 0."""
    p, _ = _deux_creneaux(tmp_path)
    mot = _mot_affiche(p, capsys, monkeypatch)

    code, sortie, entree = _classer(p, [mot, "non", "quitter"], capsys, monkeypatch)

    assert code == 0, sortie
    assert entree.lues == 3
    assert [e["cible"] for e in decisions_ecrites(p)] == [CLE_REUNION]


def test_t_dec_06_reponse_invalide_redemandee(tmp_path, capsys, monkeypatch):
    """T-DEC-06 — Une réponse invalide est redemandée, sans défaut : début de mot (« pas », « o »), réponse
    vide, clé tarif tapée librement (jamais acceptée) ou autre mot ; chaque réponse est lue, la décision
    retenue est celle des réponses valides (ligne de Tarifs, « non »), rien d'autre n'est enregistré."""
    p, _ = _deux_creneaux(tmp_path)
    mot = _mot_affiche(p, capsys, monkeypatch)
    octets = p.master.read_bytes()
    reponses = ["pas", "", "ABC|Inconnu|M9", mot, "peut-être", "o", "non", "passer"]

    code, sortie, entree = _classer(p, reponses, capsys, monkeypatch)

    assert code == 0, sortie
    assert entree.lues == len(reponses)
    assert sortie.count("Garder comme règle") >= 3
    evenements = decisions_ecrites(p)
    assert len(evenements) == 1
    _verifier_classer(evenements[0], CLE_REUNION)
    assert p.master.read_bytes() == octets


def test_t_dec_06_eof_n_enregistre_rien(tmp_path, capsys, monkeypatch):
    """T-DEC-06 — Fin d'entrée (EOF) d'emblée, puis EOF à « Garder comme règle ? » après avoir choisi une
    ligne : rien n'est enregistré (ni décision, ni règle, ni sauvegarde), code 0 ou 1."""
    p, _ = _deux_creneaux(tmp_path)
    octets = p.master.read_bytes()

    code, sortie, _ = _classer(p, [], capsys, monkeypatch)
    assert code in (0, 1), sortie
    assert decisions_ecrites(p) == []

    mot = _mot_affiche(p, capsys, monkeypatch)
    code, sortie, entree = _classer(p, [mot], capsys, monkeypatch)
    assert code in (0, 1), sortie
    assert entree.lues == 1
    assert "Garder comme règle" in sortie
    assert decisions_ecrites(p) == []
    assert p.master.read_bytes() == octets
    assert not _sauvegardes(p).exists()


def test_t_dec_08_proposition_d_une_correspondance_proche(tmp_path, capsys, monkeypatch):
    """T-DEC-08 — Une ligne de `Correspondances` dont l'intitulé est proche (« Réunions pédagogiques »,
    qui ne reconnaît pas « Réunion pédagogique ») est proposée ; la choisir classe le créneau avec
    l'école, le module, la promotion et la clé tarif de cette ligne."""
    proche = correspondance("Réunions pédagogiques", "exact", "ECO", "Économie", "L3")
    p, _ = _deux_creneaux(tmp_path, correspondances=[*correspondances_standard(), proche])
    mot = _mot_affiche(p, capsys, monkeypatch, "Réunions pédagogiques")

    code, sortie, entree = _classer(p, [mot, "non", "passer"], capsys, monkeypatch)

    assert code == 0, sortie
    assert entree.lues == 3
    evenements = decisions_ecrites(p)
    assert len(evenements) == 1
    _verifier_classer(evenements[0], CLE_REUNION, ecole="ECO", module="Économie", promotion="L3",
                      cle_tarif="ECO|Économie|L3")


def test_t_dec_09_classer_sans_preparation_ou_file_vide(tmp_path, capsys, monkeypatch):
    """T-DEC-09 — Sans préparation du mois : code 1, en-tête, renvoi à `facturation preparer`, rien lu.
    File vide (aucun créneau à classer) : code 0, aucune question posée, rien d'enregistré."""
    p = installer(tmp_path / "sans_preparation")
    code, sortie, entree = _classer(p, ["quitter"], capsys, monkeypatch)
    assert code == 1
    assert sortie.splitlines()[0] == ENTETE
    assert "facturation preparer" in sortie
    assert entree.lues == 0

    p_vide = installer(tmp_path / "file_vide")
    assert _lancer(p_vide, seances_sauf("inconnu-1")).a_classer == ()
    code, sortie, entree = _classer(p_vide, ["quitter"], capsys, monkeypatch)
    assert code == 0, sortie
    assert entree.lues == 0
    assert decisions_ecrites(p_vide) == []


# ──────────────────────────────────────────────────────────────────────
# T-DEC-10 à 18 : `facturation corriger`
# ──────────────────────────────────────────────────────────────────────


def test_t_dec_10_corriger_exclure(tmp_path, capsys):
    """T-DEC-10 — `corriger --exclure S<n> --raison …` : en-tête, décision affichée (exclusion et
    raison), décision `exclure` enregistrée sur la clé complète de la séance, avec sa raison ; MASTER
    intact ; code 0. Au lancement suivant, la séance n'est plus facturée (garde : elle l'était)."""
    p = installer(tmp_path)
    prep = _lancer(p)
    assert CLE_ABC_1 in cles_facturees(prep)
    octets = p.master.read_bytes()
    raison = "séance reportée par l'école (fictif)"

    code, sortie = _corriger(p, capsys, "--exclure", _court(prep, CLE_ABC_1), "--raison", raison)

    assert code == 0, sortie
    assert sortie.splitlines()[0] == ENTETE
    assert raison in sortie and "exclu" in sortie.casefold()
    evenements = decisions_ecrites(p)
    assert [(e["nature"], e["cible"]) for e in evenements] == [("exclure", CLE_ABC_1)]
    assert evenements[0]["valeurs"]["raison"] == raison
    assert p.master.read_bytes() == octets
    assert CLE_ABC_1 not in cles_facturees(_lancer(p))


@pytest.mark.parametrize("raison", [None, "   "])
def test_t_dec_11_corriger_exclure_sans_raison(tmp_path, capsys, raison):
    """T-DEC-11 — `--exclure` sans `--raison`, ou avec une raison blanche : refus (code 1, ou 2 si
    argparse le refuse), message qui parle de la raison, rien d'enregistré."""
    p = installer(tmp_path)
    prep = _lancer(p)
    options = ["--exclure", _court(prep, CLE_ABC_1)] + ([] if raison is None else ["--raison", raison])

    code, sortie = _corriger(p, capsys, *options)

    assert code in (1, 2)
    assert "raison" in sortie.casefold()
    assert decisions_ecrites(p) == []


def test_t_dec_12_corriger_inclure(tmp_path, capsys):
    """T-DEC-12 — `--inclure F<n>` enregistre `inclure` sur l'identifiant complet du brouillon ;
    `--inclure S<n>` sur une séance « même jour sans heure » de `Sessions` l'enregistre sur la clé
    complète de la séance, qui est facturée au lancement suivant (garde : elle ne l'était pas).

    Revue de F-16b : `--inclure F<n>` vise ici un brouillon bloqué par « période déjà facturée hors
    outil » (ligne fictive R_ABC004 de `Factures`) ; sur un brouillon sans ce blocage, la décision
    serait sans effet et désactiverait l'anti-doublon : elle est refusée (T-DEC-34 et 53)."""
    p = installer(tmp_path, sessions=[ligne_sessions(standard("abc-1"), ecole="ABC", n_facture="R_ABC001")],
                  factures=[_facture("R_ABC004", "ABC", "Déc 2026")])
    prep = _lancer(p)
    assert "déjà facturée" in "\n".join(brouillon(prep, "ABC-2026-12").blocages)
    assert CLE_ABC_1 in {d.cle_seance for d in prep.deja_facturees}
    assert CLE_ABC_1 not in cles_facturees(prep)

    code, sortie = _corriger(p, capsys, "--inclure", _court(prep, "ABC-2026-12"))
    assert code == 0, sortie
    code, sortie = _corriger(p, capsys, "--inclure", _court(prep, CLE_ABC_1))
    assert code == 0, sortie

    assert [(e["nature"], e["cible"]) for e in decisions_ecrites(p)] == [
        ("inclure", "ABC-2026-12"), ("inclure", CLE_ABC_1)]
    assert CLE_ABC_1 in cles_facturees(_lancer(p))


def test_t_dec_13_corriger_bon_de_commande(tmp_path, capsys):
    """T-DEC-13 — `--bon-commande F<n>=REF` enregistre `bon_commande` sur l'identifiant complet, avec la
    référence ; une référence vide, ou une option sans « = », est refusée (code 1, ou 2 si argparse la
    refuse) avec un message qui nomme la cause, sans rien enregistrer."""
    p = installer(tmp_path)
    prep = _lancer(p)
    f_eco = _court(prep, "ECO-2026-12")

    code, sortie = _corriger(p, capsys, "--bon-commande", f"{f_eco}=")
    assert code in (1, 2) and "bon" in sortie.casefold()
    code, sortie = _corriger(p, capsys, "--bon-commande", f_eco)
    assert code in (1, 2) and f_eco in sortie
    assert decisions_ecrites(p) == []

    code, sortie = _corriger(p, capsys, "--bon-commande", f"{f_eco}=BC-FICTIF-0042")
    assert code == 0, sortie
    evenements = decisions_ecrites(p)
    assert [(e["nature"], e["cible"]) for e in evenements] == [("bon_commande", "ECO-2026-12")]
    assert evenements[0]["valeurs"]["bon_commande"] == "BC-FICTIF-0042"


def test_t_dec_14_corriger_annuler(tmp_path, capsys):
    """T-DEC-14 — `--annuler <id>` enregistre `annuler` sur l'id : plus aucune décision active, et la séance
    exclue est de nouveau facturée au lancement suivant ; un id inconnu est refusé (code 1, message qui le
    cite), sans rien enregistrer."""
    p = installer(tmp_path)
    prep = _lancer(p)
    assert _corriger(p, capsys, "--exclure", _court(prep, CLE_ABC_1), "--raison", "fictive")[0] == 0
    id_exclusion = decisions_ecrites(p)[0]["id"]
    assert CLE_ABC_1 not in cles_facturees(_lancer(p))

    code, sortie = _corriger(p, capsys, "--annuler", "000000000000")
    assert code == 1 and "000000000000" in sortie
    assert len(decisions_ecrites(p)) == 1

    code, sortie = _corriger(p, capsys, "--annuler", id_exclusion)
    assert code == 0, sortie
    assert [(e["nature"], e["cible"]) for e in decisions_ecrites(p)][-1] == ("annuler", id_exclusion)
    assert dec().decisions_actives(p, MOIS) == []
    assert CLE_ABC_1 in cles_facturees(_lancer(p))


@pytest.mark.parametrize(("options", "cause", "codes"), [
    pytest.param(("--exclure", "S999", "--raison", "fictive"), "S999", (1,), id="séance inconnue"),
    pytest.param(("--inclure", "F9"), "F9", (1,), id="facture inconnue"),
    pytest.param(("--bon-commande", "F9=BC-1"), "F9", (1,), id="bon de commande d'une facture inconnue"),
    pytest.param(("--exclure", "F1", "--raison", "fictive"), "F1", (1, 2), id="exclure une facture"),
    pytest.param(("--bon-commande", "S1=BC-1"), "S1", (1, 2), id="bon de commande d'une séance"),
    pytest.param(("--inclure", "X7"), "X7", (1, 2), id="numéro mal formé"),
])
def test_t_dec_15_corriger_numero_court_inconnu_ou_d_une_autre_sorte(tmp_path, capsys, options, cause, codes):
    """T-DEC-15 — Un numéro court absent de la préparation courante, d'une autre sorte que l'option (F
    pour `--exclure`, S pour `--bon-commande`) ou mal formé est refusé : code 1 (2 toléré si argparse
    refuse la forme), message qui le cite, rien d'enregistré."""
    p = installer(tmp_path)
    _lancer(p)

    code, sortie = _corriger(p, capsys, *options)

    assert code in codes
    assert cause in sortie
    assert decisions_ecrites(p) == []


@pytest.mark.parametrize("options", [
    pytest.param(("--exclure", "S1", "--raison", "fictive", "--inclure", "F1"), id="deux actions"),
    pytest.param((), id="aucune action"),
])
def test_t_dec_16_corriger_une_seule_action(tmp_path, capsys, options):
    """T-DEC-16 — `corriger` prend exactement une action parmi `--exclure`, `--inclure`, `--bon-commande` et
    `--annuler` : deux actions, ou aucune, sont une erreur d'usage (code 2, § 1.6), qui nomme les options ;
    rien n'est enregistré."""
    p = installer(tmp_path)
    _lancer(p)

    code, sortie = _corriger(p, capsys, *options)

    assert code == 2
    assert "--exclure" in sortie or "--inclure" in sortie
    assert decisions_ecrites(p) == []


def test_t_dec_17_decision_affichee_avant_d_etre_enregistree(tmp_path, capsys):
    """T-DEC-17 — La décision est affichée avant d'être enregistrée : verrou d'entité tenu par un autre
    poste, l'enregistrement échoue (code 1, rien d'enregistré, verrou intact), mais la décision (exclusion
    et raison) a déjà été affichée."""
    p = installer(tmp_path)
    prep = _lancer(p)
    verrou, contenu = poser_verrou_autre_poste(p)
    raison = "séance reportée par l'école (fictif)"

    code, sortie = _corriger(p, capsys, "--exclure", _court(prep, CLE_ABC_1), "--raison", raison)

    assert code == 1
    assert raison in sortie and "exclu" in sortie.casefold()
    assert decisions_ecrites(p) == []
    assert verrou.read_text(encoding="utf-8") == contenu


def test_t_dec_18_corriger_sans_preparation_et_mois_par_defaut(tmp_path, capsys):
    """T-DEC-18 — Sans `--mois`, le mois par défaut suit le jour de lancement du profil (en-tête) ; sans
    préparation de ce mois : code 1, renvoi à `facturation preparer`, rien d'enregistré."""
    from facturation.commandes import entete, mois_par_defaut

    p = installer(tmp_path)
    mois = mois_par_defaut(p, date.today())

    code, sortie = _corriger(p, capsys, "--exclure", "S1", "--raison", "fictive", mois=None)

    assert code == 1
    assert sortie.splitlines()[0] == entete(p, mois)
    assert "facturation preparer" in sortie
    assert decisions_ecrites(p, mois) == []


# ──────────────────────────────────────────────────────────────────────
# Constats de revue de F-16b (T-DEC-47 à 55)
# ──────────────────────────────────────────────────────────────────────

SEANCE_REUNION_BIS = SeanceFictive("inconnu-3", "2026-12-18", "15:00", "16:00", "Réunion pédagogique")


@pytest.mark.parametrize("cle_voisine", ["Reunion pedagogique", "Réunion  pédagogique"],
                         ids=["sans accents", "double espace"])
def test_t_dec_47_regle_voisine_ne_masque_pas_garder(tmp_path, capsys, monkeypatch, cle_voisine):
    """T-DEC-47 (constats moyens) — Une règle exacte « Reunion pedagogique » (ou « Réunion  pédagogique »,
    double espace) ne reconnaît pas le créneau « Réunion pédagogique » : le classement et `garder_regle`
    gardent accents et espaces internes. `facturation classer` doit donc poser « Garder comme règle ? »
    au lieu d'annoncer que la règle « existe déjà » ; avec « oui », la ligne « Réunion pédagogique » /
    « exact » s'écrit, et au lancement suivant, sans décision (annulée), le créneau est reconnu « exact »."""
    voisine = correspondance(cle_voisine, "exact", "ABC", "Statistiques", "M1")
    p = installer(tmp_path, correspondances=[*correspondances_standard(), voisine])
    assert CLE_REUNION in cles_a_classer(_lancer(p))
    mot = _mot_affiche(p, capsys, monkeypatch)

    code, sortie, entree = _classer(p, [mot, "oui"], capsys, monkeypatch)

    assert code == 0, sortie
    assert "Garder comme règle" in sortie, sortie
    assert entree.lues == 2
    assert len(correspondances_ecrites(p)) == 1
    derniere = master.lire_master(p.master).correspondances[-1]
    assert (derniere["Clé"], derniere["Type de clé"]) == ("Réunion pédagogique", "exact")
    evenements = decisions_ecrites(p)
    assert len(evenements) == 1
    assert _corriger(p, capsys, "--annuler", evenements[0]["id"])[0] == 0
    assert _ligne(_lancer(p), "ABC-2026-12", CLE_REUNION).classee_par == "exact"


def test_t_dec_48_vrai_doublon_aucune_question_garder(tmp_path, capsys, monkeypatch):
    """T-DEC-48 (constats moyen et faible, chemin jamais testé) — Deux créneaux « Réunion pédagogique » :
    le premier est classé avec « oui » (règle gardée) ; pour le second, la règle existe déjà, la
    question « Garder comme règle ? » n'est pas reposée et seule la décision est enregistrée : deux
    décisions, une règle, trois réponses lues. Garde cassée une fois (contrôle « existe déjà » de
    `classer` neutralisé : la question revient)."""
    p = installer(tmp_path)
    prep = _lancer(p, (*SEANCES_STANDARD, SEANCE_REUNION_BIS))
    assert cles_a_classer(prep) == {CLE_REUNION, cle(SEANCE_REUNION_BIS)}
    mot = _mot_affiche(p, capsys, monkeypatch)

    code, sortie, entree = _classer(p, [mot, "oui", mot], capsys, monkeypatch)

    assert code == 0, sortie
    assert entree.lues == 3
    assert sortie.count("Garder comme règle") == 1
    assert re.search(r"existe déjà|déjà présente|déjà gardée", sortie), sortie
    assert [e["cible"] for e in decisions_ecrites(p)] == [CLE_REUNION, cle(SEANCE_REUNION_BIS)]
    assert len(correspondances_ecrites(p)) == 1


def test_t_dec_49_exclure_en_mode_interactif(tmp_path, capsys, monkeypatch):
    """T-DEC-49 (constat faible, chemin jamais testé) — « exclure » en mode interactif : la raison est
    demandée, redemandée si elle est vide, puis la décision `exclure` est enregistrée avec cette raison,
    sans question « Garder comme règle ? » (quatre réponses lues). EOF à la question de la raison :
    rien n'est enregistré. Garde cassée une fois (raison vide acceptée : l'enregistrement échoue)."""
    p, _ = _deux_creneaux(tmp_path)

    code, sortie, entree = _classer(p, ["exclure", "", "raison fictive (test)", "passer"], capsys, monkeypatch)

    assert code == 0, sortie
    assert entree.lues == 4
    assert "Garder comme règle" not in sortie
    assert [(e["nature"], e["cible"], e["valeurs"]["raison"]) for e in decisions_ecrites(p)] == [
        ("exclure", CLE_REUNION, "raison fictive (test)")]

    p_eof, _ = _deux_creneaux(tmp_path / "eof")
    code, sortie, entree = _classer(p_eof, ["exclure"], capsys, monkeypatch)
    assert code in (0, 1), sortie
    assert entree.lues == 1
    assert decisions_ecrites(p_eof) == []


def test_t_dec_50_oui_avec_le_master_ouvert(tmp_path, capsys, monkeypatch):
    """T-DEC-50 (constats faibles, cas jamais testé) — MASTER ouvert dans Excel et « oui » : la décision du
    créneau est enregistrée, la règle ne l'est pas (MASTER identique octet pour octet, ni sauvegarde, ni
    événement `correspondance`), et la sortie le dit (« non gardée » ou MASTER « ouvert »), sans trace.
    Garde cassée une fois (refus d'un MASTER ouvert contourné : la règle s'écrit)."""
    p, _ = _deux_creneaux(tmp_path)
    mot = _mot_affiche(p, capsys, monkeypatch)
    ouvrir_master(p, "Excel")
    octets = p.master.read_bytes()

    code, sortie, _ = _classer(p, [mot, "oui", "passer"], capsys, monkeypatch)

    assert code in (0, 1), sortie
    assert [e["cible"] for e in decisions_ecrites(p)] == [CLE_REUNION]
    assert correspondances_ecrites(p) == []
    assert p.master.read_bytes() == octets
    assert not _sauvegardes(p).exists()
    assert re.search(r"non gardée|ouvert", sortie, re.IGNORECASE), sortie


def test_t_dec_51_journal_des_ecritures_en_echec_message_fidele(tmp_path, capsys, monkeypatch):
    """T-DEC-51 (constat moyen) — Le journal des écritures ne s'écrit pas (disque plein, simulé) après le
    remplacement du MASTER : la commande ne doit pas annoncer « règle non gardée » si la règle est bien
    écrite dans `Correspondances`. Deux réponses conformes : le MASTER est restauré (identique octet pour
    octet), ou la sortie dit que la règle est écrite mais pas journalisée (sans « non gardée »)."""
    p = installer(tmp_path)
    _lancer(p)
    mot = _mot_affiche(p, capsys, monkeypatch)
    octets = p.master.read_bytes()
    ajouter = journal.ajouter_evenement

    def ajouter_sauf_correspondance(chemin, type_, **champs):
        if type_ == "correspondance":
            raise OSError(28, "Espace insuffisant sur le disque (simulé)")
        return ajouter(chemin, type_, **champs)

    monkeypatch.setattr(journal, "ajouter_evenement", ajouter_sauf_correspondance)

    code, sortie, _ = _classer(p, [mot, "oui"], capsys, monkeypatch)

    assert [e["nature"] for e in decisions_ecrites(p)] == ["classer"]
    assert correspondances_ecrites(p) == []
    if p.master.read_bytes() != octets:
        assert len(master.lire_master(p.master).correspondances) == len(correspondances_standard()) + 1
        assert "non gardée" not in sortie, sortie
        assert "journal" in sortie.casefold(), sortie


def test_t_dec_52_classer_relance_sans_preparation_ne_repropose_pas_en_silence(tmp_path, capsys, monkeypatch):
    """T-DEC-52 (constat moyen) — Un second `facturation classer`, sans relancer la préparation, ne
    repropose pas en silence le créneau déjà décidé (deux décisions actives sur une même séance, dont
    l'annulation de la dernière réveillerait l'ancienne) : il ne le montre plus, ou il cite la décision
    déjà prise (son id). Aucune décision de plus."""
    p, _ = _deux_creneaux(tmp_path)
    mot = _mot_affiche(p, capsys, monkeypatch)
    code, sortie, _ = _classer(p, [mot, "non", "quitter"], capsys, monkeypatch)
    assert code == 0, sortie
    id_ = decisions_ecrites(p)[0]["id"]

    code, sortie, _ = _classer(p, ["quitter"], capsys, monkeypatch)

    assert code == 0, sortie
    assert id_ in sortie or "Réunion pédagogique" not in sortie, sortie
    assert len(decisions_ecrites(p)) == 1


@pytest.mark.parametrize("cas", ["à classer", "exclue", "facture sans blocage", "exacte"])
def test_t_dec_53_corriger_inclure_sans_effet_refuse(tmp_path, capsys, cas):
    """T-DEC-53 (constats moyens) — `corriger --inclure` sur une cible où la décision n'aurait aucun effet
    rend 1 sans rien enregistrer, au lieu de « Décision enregistrée » : un créneau à classer (renvoi à
    `facturation classer`), une séance exclue par décision (renvoi à `--annuler <id de l'exclusion>`),
    une facture sans blocage « période déjà facturée hors outil », une séance facturée exactement sur
    R_ABC001. (La réintégration d'une séance « même jour sans heure » reste acceptée : T-DEC-12.)"""
    sessions = [ligne_sessions(standard("abc-1"), ecole="ABC", n_facture="R_ABC001", debut_="09:00", fin_="12:00")]
    p = installer(tmp_path, sessions=sessions if cas == "exacte" else [])
    prep = _lancer(p)
    attendus: tuple[str, ...] = ()
    if cas == "à classer":
        cible, attendus = _court(prep, CLE_REUNION), ("facturation classer",)
    elif cas == "exclue":
        assert _corriger(p, capsys, "--exclure", _court(prep, CLE_ABC_1), "--raison", "fictive")[0] == 0
        id_exclusion = decisions_ecrites(p)[0]["id"]
        assert CLE_ABC_1 in {e.cle_seance for e in _lancer(p).exclues}
        cible, attendus = CLE_ABC_1, ("--annuler", id_exclusion)
    elif cas == "facture sans blocage":
        assert brouillon(prep, "ABC-2026-12").statut == "prêt"
        cible = _court(prep, "ABC-2026-12")
    else:
        assert [(d.cle_seance, d.certitude) for d in prep.deja_facturees] == [(CLE_ABC_1, "exacte")]
        cible = _court(prep, CLE_ABC_1)
    avant = decisions_ecrites(p)

    code, sortie = _corriger(p, capsys, "--inclure", cible)

    assert code == 1, sortie
    for attendu in attendus:
        assert attendu in sortie, sortie
    assert decisions_ecrites(p) == avant


def test_t_dec_54_caractere_de_controle_sans_trace(tmp_path, capsys, monkeypatch):
    """T-DEC-54 (constat faible) — Intitulé qui porte un caractère de contrôle (« Réunion\\x0bpédagogique »)
    et « oui » : openpyxl refuse d'écrire la cellule (`IllegalCharacterError`, qui n'est pas une
    `ValueError`). La commande se termine sans trace Python (code 0 ou 1, jamais une exception qui
    sort de `cli.main`), le MASTER reste identique octet pour octet, sans événement `correspondance`."""
    seance = SeanceFictive("controle-1", "2026-12-11", "13:00", "14:00", "Réunion\x0bpédagogique")
    p = installer(tmp_path)
    prep = _lancer(p, (*seances_sauf("inconnu-1"), seance))
    assert cles_a_classer(prep) == {cle(seance)}
    mot = _mot_affiche(p, capsys, monkeypatch)
    octets = p.master.read_bytes()

    code, sortie, _ = _classer(p, [mot, "oui"], capsys, monkeypatch)

    assert code in (0, 1), sortie
    assert "Traceback" not in sortie
    assert p.master.read_bytes() == octets
    assert correspondances_ecrites(p) == []


VISIO_A_CLASSER = SeanceFictive("visio-1", "2026-12-11", "13:00", "14:00", "Visio https://exemple.test/salle")
VISIO_FACTUREE = SeanceFictive("visio-2", "2026-12-14", "09:00", "12:00", "Statistiques M1 https://exemple.test/salle",
                               "#ABC-M1-STATS")


def test_t_dec_55_intitule_masque_dans_classer(tmp_path, capsys, monkeypatch):
    """T-DEC-55 (constat faible) — L'intitulé d'un créneau s'affiche masqué dans `facturation classer`
    (§ 1.6), comme sa description : aucune adresse en clair dans la sortie, du créneau à la décision
    d'exclusion."""
    p = installer(tmp_path)
    assert cles_a_classer(_lancer(p, (*seances_sauf("inconnu-1"), VISIO_A_CLASSER))) == {cle(VISIO_A_CLASSER)}

    code, sortie, _ = _classer(p, ["exclure", "raison fictive (test)"], capsys, monkeypatch)

    assert code == 0, sortie
    assert [e["nature"] for e in decisions_ecrites(p)] == ["exclure"]
    assert "https://" not in sortie and "exemple.test" not in sortie, sortie


@pytest.mark.parametrize("seance", [VISIO_A_CLASSER, VISIO_FACTUREE], ids=["à classer", "facturée"])
def test_t_dec_55_intitule_masque_dans_corriger(tmp_path, capsys, seance):
    """T-DEC-55 (constat faible) — L'intitulé d'une séance s'affiche masqué dans la décision que montre
    `facturation corriger --exclure` (créneau à classer, ou séance d'un brouillon)."""
    p = installer(tmp_path)
    prep = _lancer(p, (*SEANCES_STANDARD, VISIO_A_CLASSER, VISIO_FACTUREE))

    code, sortie = _corriger(p, capsys, "--exclure", _court(prep, cle(seance)), "--raison", "fictive")

    assert code == 0, sortie
    assert "https://" not in sortie and "exemple.test" not in sortie, sortie
