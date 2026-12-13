"""Décisions ponctuelles et règles gardées : `nouvelle_decision`, `enregistrer_decision` et
`garder_regle` (F-16b ; banque de tests : T-DEC-03, 04, 07, T-DEC-19 à T-DEC-31 et, pour les constats
de revue, T-DEC-32 à T-DEC-46 ; T-DEC-01, 02, 05, 06 et les commandes `facturation classer` /
`facturation corriger` dans `tests/integration/test_decisions.py`).

Tests d'acceptation écrits avant l'implémentation : chaque test importe `facturation.decisions`
lui-même (`dec()`), pour que l'absence des fonctions fasse échouer les tests sans bloquer la collecte
des autres. Racine de données, MASTER et profils fictifs créés dans `tmp_path`, hors de tout dépôt ;
l'agenda est un contenu .ics fictif injecté : tout accès réseau fait échouer le test.

Contrat (contrats des vagues 3 à 5, § 1.4, 1.5 et 5, avec les § 15 et 16, qui priment) :
- `nouvelle_decision(nature, cible, valeurs, *, mois, maintenant, poste) -> Decision`,
  id = sha256(contenu)[:12] ;
- `enregistrer_decision(profil, decision, *, preparation)` contrôle la décision, puis ajoute
  l'événement `decision` au journal du mois, sous `verrou_ecriture` (pas de contrôle « classeur
  ouvert », pas de sauvegarde : aucune écriture dans le MASTER). `ValueError` pour une nature
  inconnue, une cible absente de la préparation courante, un `classer` dont la clé tarif est
  introuvable (aucun taux saisi librement) ou dont le mode ou la valeur sont invalides
  (`classement.ligne_correspondance`), un `exclure` sans raison, un `annuler` d'un id inconnu, un
  `bon_commande` vide ;
- `garder_regle(profil, seance, *, ecole, module, promotion, cle_tarif, mode_heures="agenda",
  valeur=None, type_cle="exact", confirme) -> Path` : `ValueError("validation explicite requise")`
  sans confirmation ; sous `ecriture_master` (refus d'un MASTER ouvert, verrou, sauvegarde),
  `ValueError` si une ligne (Clé, Type de clé) existe déjà, casse ignorée ; crée `Correspondances`
  s'il manque (en-têtes de `ONGLETS_PREVUS`) ; ajoute la ligne de `ligne_correspondance(…,
  garde_le=aujourd'hui)` par nom de colonne ; enregistre de façon atomique, relit, puis ajoute
  l'événement `correspondance` (`ligne`, `sauvegarde`) au journal des écritures ; rend la sauvegarde.

Lectures retenues (validées par Adrian le 28/11/2026), là où le contrat se tait :
- les valeurs d'une décision sont celles que décrit `decisions.py` (F-16a) : `classer` porte
  `ecole`, `module`, `promotion`, `cle_tarif`, `mode_heures` et `valeur` ; `exclure`, `raison` ;
  `bon_commande`, `bon_commande` ;
- la cible se contrôle selon la nature : une séance (`cle_seance`) pour `classer` et `exclure`, un
  identifiant de brouillon pour `bon_commande`, l'un ou l'autre pour `inclure` ; un identifiant donné
  à `exclure`, ou une séance donnée à `bon_commande`, est une cible absente ; une raison ou une
  référence faite d'espaces est vide ;
- le refus d'une décision n'écrit rien ; le message nomme la cause (la nature, la cible, la clé
  tarif, le mode, l'id ou le mot « raison » / « bon ») ;
- une décision s'enregistre même si le MASTER est ouvert dans Excel : `verrou_ecriture` ne le
  contrôle pas (§ 1.5) ;
- une préparation d'une autre entité que le profil est refusée (`ValueError`, § 1.1) ;
- sans confirmation, `garder_regle` ne touche à rien : ni sauvegarde, ni verrou, ni journal ;
- « Gardée le » vaut la date du jour (tolérance d'un jour, pour le fuseau du profil), écrite en date ;
- l'événement `correspondance` porte une `ligne` non vide et une `sauvegarde` qui nomme le fichier
  de sauvegarde rendu ;
- `garder_regle` contrôle elle aussi la clé tarif (ligne existante de `Tarifs`, de la même école que
  la règle) et la fidélité de l'aller-retour openpyxl, avant de prendre le verrou (lecture retenue
  de `decisions.py`, T-DEC-42 à 44 ; ce paragraphe disait le contraire avant la revue de F-16b).

Constats de revue de F-16b (T-DEC-32 à 46), lectures retenues (validées par Adrian le 28/11/2026) :
- une décision qui serait sans effet, ou qui ferait perdre ou facturer deux fois une séance, est
  refusée par `enregistrer_decision` (`ValueError`, rien d'écrit) : `classer` vers une école dont la
  période du mois ne contient pas la séance (le message cite la période et le mois où la classer),
  `classer` d'une séance déjà facturée exactement ou exclue par une décision active, `inclure` sur
  une facture sans « période déjà facturée hors outil » (blocage ou avertissement), `inclure` sur une
  séance qui n'est pas « même jour sans heure » ;
- deux décisions `classer` actives sur une même séance : annuler la dernière ne réveille jamais
  l'ancienne (la seconde est refusée, ou remplace explicitement la première) ;
- une cible que le masquage du journal altérerait est refusée, ou la décision s'applique quand même ;
- un échec de `garder_regle` après le remplacement du MASTER ne laisse pas un MASTER modifié en
  silence : refus avant l'écriture, ou restauration depuis la sauvegarde ; une clé qui commence par
  « = » ne devient jamais une formule (§ 1.4).
"""

from __future__ import annotations

import dataclasses
import re
import types
import urllib.request
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest
from openpyxl import load_workbook

from facturation import chemins, fichiers, master
from facturation import pcf_format as fmt
from tests.aide_preparation import (
    CLE_TARIF_ABC,
    MAINTENANT,
    MOIS,
    POSTE_TEST,
    SEANCE_PROJET,
    SEANCES_STANDARD,
    SeanceFictive,
    arborescence,
    brouillon,
    cellules,
    cle,
    cles_a_classer,
    cles_facturees,
    correspondances_ecrites,
    correspondances_standard,
    dec,
    decisions_ecrites,
    ics,
    installer,
    ligne_sessions,
    master_standard,
    ouvrir_master,
    poser_verrou_autre_poste,
    preparer,
    profil,
    prp,
    regle,
    seance_agenda,
    seances_sauf,
    standard,
    tarif,
    tarifs_standard,
    valeurs_classer,
)
from tests.conftest import ENTETES_PREVUS

pytestmark = pytest.mark.unit

CLE_REUNION = cle(standard("inconnu-1"))     # créneau « Réunion pédagogique », dans la file à classer
CLE_ABC_1 = cle(standard("abc-1"))           # séance facturée sur ABC-2026-12
CLE_FANTOME = "fantome@2026-12-05T09:00+0100"  # séance absente de la préparation
ONGLETS_CORRESPONDANCES = tuple(master.ONGLETS_PREVUS["Correspondances"])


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


def _decision(nature: str, cible: str, valeurs=None, *, mois: str = MOIS):
    return dec().nouvelle_decision(nature, cible, dict(valeurs or {}), mois=mois, maintenant=MAINTENANT,
                                   poste=POSTE_TEST)


def _garder(p, s: SeanceFictive = standard("inconnu-1"), **options):
    """`garder_regle` sur la séance fictive ; par défaut : ABC, Statistiques, M1, confirmée."""
    options = {"ecole": "ABC", "module": "Statistiques", "promotion": "M1", "cle_tarif": CLE_TARIF_ABC,
               "confirme": True, **options}
    return dec().garder_regle(p, seance_agenda(s), **options)


def _sauvegardes(p) -> Path:
    return p.dossier_entite / "sauvegardes"


def _rien_ecrit_par_garder_regle(p, octets: bytes) -> None:
    """MASTER identique octet pour octet, aucun événement `correspondance`, aucun verrou laissé."""
    assert p.master.read_bytes() == octets
    assert correspondances_ecrites(p) == []
    assert not p.master.with_suffix(".verrou").exists()


def _derniere_correspondance(chemin: Path) -> dict:
    """Dernière ligne de `Correspondances`, lue par nom de colonne (`lire_master`)."""
    return master.lire_master(chemin).correspondances[-1]


def _facture(n: str, ecole: str, periode: str, contrat: str | None = None) -> dict:
    """Ligne fictive de l'onglet `Factures` (facture faite hors de l'outil, sans pièce d'émission)."""
    return {"N° facture": n, "École": ecole, "Contrat": contrat, "Période": periode,
            "Date d'émission": datetime(2026, 12, 1), "Total HT": 100, "Statut": "émise"}


# ──────────────────────────────────────────────────────────────────────
# nouvelle_decision
# ──────────────────────────────────────────────────────────────────────


def test_t_dec_19_nouvelle_decision():
    """T-DEC-19 — `nouvelle_decision` rend une `Decision` qui porte la nature, la cible, les valeurs (en
    dictionnaire, même reçues en `Mapping`), le mois, l'horodatage et le poste donnés ; son id fait 12
    caractères hexadécimaux (sha256 du contenu) : le même contenu donne le même id, un autre contenu un
    autre id."""
    D = dec()
    valeurs = {"raison": "séance reportée par l'école (fictif)"}
    d = D.nouvelle_decision("exclure", CLE_ABC_1, types.MappingProxyType(dict(valeurs)), mois=MOIS,
                            maintenant=MAINTENANT, poste=POSTE_TEST)

    assert isinstance(d, D.Decision)
    assert (d.nature, d.cible, d.mois, d.horodatage, d.poste) == ("exclure", CLE_ABC_1, MOIS, MAINTENANT, POSTE_TEST)
    assert isinstance(d.valeurs, dict) and d.valeurs == valeurs
    assert re.fullmatch(r"[0-9a-f]{12}", d.id)

    meme = D.nouvelle_decision("exclure", CLE_ABC_1, dict(valeurs), mois=MOIS, maintenant=MAINTENANT, poste=POSTE_TEST)
    assert meme.id == d.id
    autres = [
        D.nouvelle_decision("exclure", cle(standard("abc-2")), valeurs, mois=MOIS, maintenant=MAINTENANT,
                            poste=POSTE_TEST),
        D.nouvelle_decision("exclure", CLE_ABC_1, {"raison": "autre raison (fictif)"}, mois=MOIS,
                            maintenant=MAINTENANT, poste=POSTE_TEST),
        D.nouvelle_decision("inclure", CLE_ABC_1, valeurs, mois=MOIS, maintenant=MAINTENANT, poste=POSTE_TEST),
    ]
    assert len({d.id, *(a.id for a in autres)}) == 4


# ──────────────────────────────────────────────────────────────────────
# enregistrer_decision
# ──────────────────────────────────────────────────────────────────────


def test_t_dec_20_enregistrer_decision_ajoute_l_evenement_au_journal_du_mois(tmp_path):
    """T-DEC-20 — Chaque nature acceptée (classer un créneau de la file, exclure une séance facturée,
    inclure sur un identifiant, bon de commande, annuler) ajoute un événement `decision` au journal du
    mois, aux champs du schéma (P-0b) ; `decisions_actives` les rend, moins la décision annulée. Rien
    n'est écrit dans le MASTER (ni sauvegarde), et le verrou est retiré.

    Revue de F-16b : `inclure` vise ici un brouillon bloqué par « période déjà facturée hors outil »
    (ligne fictive R_ABC004 de `Factures`) ; sur un brouillon sans ce blocage, la décision serait sans
    effet et désactiverait l'anti-doublon : elle est refusée (T-DEC-34)."""
    D = dec()
    p = installer(tmp_path, factures=[_facture("R_ABC004", "ABC", "Déc 2026")])
    prep = preparer(p)
    assert "déjà facturée" in "\n".join(brouillon(prep, "ABC-2026-12").blocages)
    assert CLE_REUNION in {chemins.cle_seance(a.seance) for a in prep.a_classer}
    octets = p.master.read_bytes()

    classer = _decision("classer", CLE_REUNION, valeurs_classer())
    exclure = _decision("exclure", CLE_ABC_1, {"raison": "séance reportée (fictif)"})
    inclure = _decision("inclure", "ABC-2026-12")
    bon = _decision("bon_commande", "ECO-2026-12", {"bon_commande": "BC-FICTIF-0042"})
    for d in (classer, exclure, inclure, bon):
        assert D.enregistrer_decision(p, d, preparation=prep) is None
    annuler = _decision("annuler", classer.id)
    D.enregistrer_decision(p, annuler, preparation=prep)

    evenements = decisions_ecrites(p)
    assert [(e["id"], e["nature"], e["cible"], e["valeurs"]) for e in evenements] == [
        (d.id, d.nature, d.cible, d.valeurs) for d in (classer, exclure, inclure, bon, annuler)]
    for e in evenements:
        assert (e["entite"], e["mois"], e["type"]) == ("ROSARI", MOIS, "decision")
        assert "commentaire" in e
    actives = D.decisions_actives(p, MOIS)
    assert [(a.id, a.nature, a.cible) for a in actives] == [
        (exclure.id, "exclure", CLE_ABC_1), (inclure.id, "inclure", "ABC-2026-12"),
        (bon.id, "bon_commande", "ECO-2026-12")]

    assert p.master.read_bytes() == octets
    assert not _sauvegardes(p).exists()
    assert not p.master.with_suffix(".verrou").exists()


_REFUS = [
    pytest.param("reclasser", CLE_REUNION, valeurs_classer(), "reclasser", id="nature inconnue"),
    pytest.param("classer", CLE_FANTOME, valeurs_classer(), "fantome", id="classer : séance absente"),
    pytest.param("exclure", CLE_FANTOME, {"raison": "fictive"}, "fantome", id="exclure : séance absente"),
    pytest.param("exclure", "ABC-2026-12", {"raison": "fictive"}, "ABC-2026-12", id="exclure : un identifiant"),
    pytest.param("inclure", CLE_FANTOME, {}, "fantome", id="inclure : séance absente"),
    pytest.param("inclure", "ZZZ-2026-12", {}, "ZZZ-2026-12", id="inclure : identifiant absent"),
    pytest.param("bon_commande", "ZZZ-2026-12", {"bon_commande": "BC-1"}, "ZZZ-2026-12",
                 id="bon de commande : identifiant absent"),
    pytest.param("bon_commande", CLE_ABC_1, {"bon_commande": "BC-1"}, "abc-1", id="bon de commande : une séance"),
    pytest.param("exclure", CLE_ABC_1, {}, "raison", id="exclure sans raison"),
    pytest.param("exclure", CLE_ABC_1, {"raison": "   "}, "raison", id="exclure : raison blanche"),
    pytest.param("annuler", "000000000000", {}, "000000000000", id="annuler un id inconnu"),
    pytest.param("bon_commande", "ABC-2026-12", {"bon_commande": ""}, "bon", id="bon de commande vide"),
    pytest.param("bon_commande", "ABC-2026-12", {"bon_commande": "  "}, "bon", id="bon de commande blanc"),
    pytest.param("classer", CLE_REUNION, valeurs_classer(mode_heures="horaire"), "horaire", id="mode inconnu"),
    pytest.param("classer", CLE_REUNION, valeurs_classer(mode_heures="coefficient", valeur=""), "coefficient",
                 id="coefficient sans valeur"),
    pytest.param("classer", CLE_REUNION, valeurs_classer(mode_heures="forfait", valeur="-2"), "forfait",
                 id="forfait négatif"),
    pytest.param("classer", CLE_REUNION, valeurs_classer(mode_heures="forfait", valeur="beaucoup"), "beaucoup",
                 id="valeur qui n'est pas un nombre"),
    pytest.param("classer", CLE_REUNION, valeurs_classer(mode_heures="agenda", valeur="2"), "agenda",
                 id="valeur en mode agenda"),
]


@pytest.mark.parametrize(("nature", "cible", "valeurs", "cause"), _REFUS)
def test_t_dec_21_enregistrer_decision_refuse_une_decision_invalide(tmp_path, nature, cible, valeurs, cause):
    """T-DEC-21 — `enregistrer_decision` lève `ValueError` pour une nature inconnue, une cible absente de
    la préparation courante (ou d'une autre sorte que la nature : identifiant pour `exclure`, séance
    pour `bon_commande`), un `exclure` sans raison, un `annuler` d'un id inconnu, un `bon_commande`
    vide, un `classer` au mode ou à la valeur invalides. Le message nomme la cause ; rien n'est écrit
    (garde cassée une fois : avec la décision valide, l'événement est bien écrit)."""
    D = dec()
    p = installer(tmp_path)
    prep = preparer(p)

    with pytest.raises(ValueError) as exc:
        D.enregistrer_decision(p, _decision(nature, cible, valeurs), preparation=prep)
    assert cause.casefold() in str(exc.value).casefold()
    assert decisions_ecrites(p) == []
    assert not p.master.with_suffix(".verrou").exists()


@pytest.mark.parametrize("cle_tarif", ["ABC|Inconnu|M9", "ZZZ|Statistiques|M1", "Statistiques"])
def test_t_dec_03_cle_tarif_inconnue_refusee(tmp_path, cle_tarif):
    """T-DEC-03 — Une décision `classer` dont la clé tarif est introuvable dans `Tarifs` (module ou
    école inconnus, clé mal formée) est refusée (`ValueError` qui cite la clé) : aucun taux n'est saisi
    librement ; rien n'est écrit au journal ni dans le MASTER. Garde cassée : la même décision avec la
    clé « ABC|Statistiques|M1 » est acceptée."""
    D = dec()
    p = installer(tmp_path)
    prep = preparer(p)
    octets = p.master.read_bytes()

    with pytest.raises(ValueError) as exc:
        D.enregistrer_decision(p, _decision("classer", CLE_REUNION, valeurs_classer(cle_tarif=cle_tarif)),
                               preparation=prep)
    assert cle_tarif.casefold() in str(exc.value).casefold()
    assert decisions_ecrites(p) == []
    assert p.master.read_bytes() == octets

    D.enregistrer_decision(p, _decision("classer", CLE_REUNION, valeurs_classer()), preparation=prep)
    assert [e["valeurs"]["cle_tarif"] for e in decisions_ecrites(p)] == [CLE_TARIF_ABC]


def test_t_dec_22_enregistrer_decision_sous_le_verrou_d_entite(tmp_path):
    """T-DEC-22 — `enregistrer_decision` écrit sous `verrou_ecriture` : le verrou d'un autre poste lève
    `MasterVerrouille`, sans rien écrire, et le verrou reste celui de l'autre poste. Un MASTER ouvert
    dans Excel n'empêche pas d'enregistrer une décision (aucune écriture dans le MASTER, § 1.5)."""
    D = dec()
    p = installer(tmp_path)
    prep = preparer(p)
    d = _decision("exclure", CLE_ABC_1, {"raison": "séance reportée (fictif)"})

    verrou, contenu = poser_verrou_autre_poste(p)
    with pytest.raises(master.MasterVerrouille):
        D.enregistrer_decision(p, d, preparation=prep)
    assert decisions_ecrites(p) == []
    assert verrou.read_text(encoding="utf-8") == contenu

    verrou.unlink()
    ouvrir_master(p, "Excel")
    octets = p.master.read_bytes()
    D.enregistrer_decision(p, d, preparation=prep)
    assert [e["id"] for e in decisions_ecrites(p)] == [d.id]
    assert p.master.read_bytes() == octets
    assert not verrou.exists()


def test_t_dec_23_preparation_d_une_autre_entite_refusee(tmp_path):
    """T-DEC-23 — Une préparation d'une autre entité que le profil est refusée (`ValueError` qui nomme
    l'entité, § 1.1) : rien n'est écrit, ni sous `KAUR/` ni sous `ROSARI/`."""
    racine = tmp_path / "donnees"
    master_standard(racine, "ROSARI")
    master_standard(racine, "KAUR")
    rosari, kaur = profil(tmp_path, racine, "ROSARI"), profil(tmp_path, racine, "KAUR")
    prep_rosari = preparer(rosari)
    avant = arborescence(racine)

    with pytest.raises(ValueError, match="ROSARI|KAUR"):
        dec().enregistrer_decision(kaur, _decision("exclure", CLE_ABC_1, {"raison": "fictive"}),
                                   preparation=prep_rosari)
    assert arborescence(racine) == avant


# ──────────────────────────────────────────────────────────────────────
# garder_regle
# ──────────────────────────────────────────────────────────────────────


def test_t_dec_24_garder_regle_sans_confirmation(tmp_path):
    """T-DEC-24 — Sans confirmation, `garder_regle` lève `ValueError("validation explicite requise")` et
    ne touche à rien : MASTER identique, ni sauvegarde, ni verrou, ni journal des écritures (garde cassée
    une fois : avec `confirme=True`, la sauvegarde et le journal apparaissent)."""
    p = installer(tmp_path)
    octets = p.master.read_bytes()

    with pytest.raises(ValueError, match="validation explicite requise"):
        _garder(p, confirme=False)
    _rien_ecrit_par_garder_regle(p, octets)
    assert not _sauvegardes(p).exists()
    assert not chemins.journal_ecritures(p).exists()

    _garder(p, confirme=True)
    assert _sauvegardes(p).is_dir() and chemins.journal_ecritures(p).is_file()


def test_t_dec_25_garder_regle_ajoute_la_ligne(tmp_path):
    """T-DEC-25 — `garder_regle` ajoute en fin de `Correspondances` la ligne de `ligne_correspondance` :
    clé = intitulé de la séance, type « exact », école, module, promotion, clé tarif, mode « agenda »,
    sans valeur, « Gardée le » = aujourd'hui (une date), sans note ; les lignes existantes ne bougent pas.
    Elle rend la sauvegarde (`<ENTITE>/sauvegardes/`, copie intacte du MASTER d'avant) et ajoute
    l'événement `correspondance` au journal des écritures ; ni verrou ni fichier temporaire laissés."""
    p = installer(tmp_path)
    octets = p.master.read_bytes()
    avant = master.lire_master(p.master).correspondances

    sauvegarde = _garder(p)

    assert isinstance(sauvegarde, Path)
    assert sauvegarde.is_file() and sauvegarde.parent == _sauvegardes(p)
    assert sauvegarde.read_bytes() == octets
    lues = master.lire_master(p.master).correspondances
    assert len(lues) == len(avant) + 1 and lues[:-1] == avant
    nouvelle = dict(lues[-1])
    gardee_le = nouvelle.pop("Gardée le")
    assert nouvelle == {
        "Clé": "Réunion pédagogique", "Type de clé": "exact", "École": "ABC", "Module": "Statistiques",
        "Promotion": "M1", "Clé tarif": CLE_TARIF_ABC, "Mode heures": "agenda", "Valeur": None, "Notes": None,
    }
    assert isinstance(gardee_le, datetime), "« Gardée le » s'écrit en date, jamais en texte"
    assert abs((gardee_le.date() - date.today()).days) <= 1

    evenements = correspondances_ecrites(p)
    assert len(evenements) == 1
    assert evenements[0]["entite"] == "ROSARI"
    assert evenements[0]["ligne"] not in (None, "", [], {})
    assert Path(str(evenements[0]["sauvegarde"])).name == sauvegarde.name
    assert not p.master.with_suffix(".verrou").exists()
    assert not [f for f in p.dossier_entite.rglob("*") if ".tmp" in f.name]


def _reordonner_correspondances(chemin: Path, ordre: tuple[str, ...]) -> None:
    """Réécrit l'onglet `Correspondances` avec ses colonnes dans un autre ordre (mêmes lignes)."""
    wb = load_workbook(chemin)
    ws = wb["Correspondances"]
    entetes = [c.value for c in ws[1]]
    lignes = [dict(zip(entetes, (c.value for c in rangee))) for rangee in ws.iter_rows(min_row=2)]
    position = wb.sheetnames.index("Correspondances")
    wb.remove(ws)
    nouvelle = wb.create_sheet("Correspondances", position)
    nouvelle.append(list(ordre))
    for ligne in lignes:
        nouvelle.append([ligne.get(entete) for entete in ordre])
    wb.save(chemin)


def test_t_dec_26_garder_regle_ecrit_par_nom_de_colonne(tmp_path):
    """T-DEC-26 — Colonnes de `Correspondances` dans un autre ordre que le schéma : la ligne s'écrit par
    nom de colonne (chaque valeur sous son en-tête), l'en-tête et les lignes existantes ne bougent pas."""
    p = installer(tmp_path)
    ordre = tuple(reversed(ONGLETS_CORRESPONDANCES))
    _reordonner_correspondances(p.master, ordre)
    avant = cellules(p.master)["Correspondances"]

    _garder(p, mode_heures="coefficient", valeur=0.875)

    apres = cellules(p.master)["Correspondances"]
    assert apres[0] == ordre
    assert apres[:-1] == avant
    nouvelle = dict(zip(apres[0], apres[-1]))
    assert (nouvelle["Clé"], nouvelle["Type de clé"], nouvelle["École"], nouvelle["Module"], nouvelle["Promotion"],
            nouvelle["Clé tarif"], nouvelle["Mode heures"], nouvelle["Valeur"], nouvelle["Notes"]) == (
        "Réunion pédagogique", "exact", "ABC", "Statistiques", "M1", CLE_TARIF_ABC, "coefficient", 0.875, None)
    assert isinstance(nouvelle["Gardée le"], datetime)


def test_t_dec_27_garder_regle_cree_l_onglet_correspondances(tmp_path):
    """T-DEC-27 — MASTER sans onglet `Correspondances` : `garder_regle` le crée, avec les en-têtes de
    `ONGLETS_PREVUS` dans l'ordre du schéma, puis la ligne ; les autres onglets ne bougent pas."""
    p = installer(tmp_path, correspondances=None)
    avant = cellules(p.master)
    assert "Correspondances" not in avant

    _garder(p)

    apres = cellules(p.master)
    assert {k: v for k, v in apres.items() if k != "Correspondances"} == avant
    rangees = apres["Correspondances"]
    assert len(rangees) == 2 and rangees[0] == ONGLETS_CORRESPONDANCES
    nouvelle = dict(zip(rangees[0], rangees[1]))
    assert (nouvelle["Clé"], nouvelle["Type de clé"], nouvelle["Clé tarif"]) == (
        "Réunion pédagogique", "exact", CLE_TARIF_ABC)


def test_t_dec_28_garder_regle_de_type_code_et_au_forfait(tmp_path):
    """T-DEC-28 — Règle de type « code » au forfait : clé = code d'événement de la description,
    type « code », mode « forfait » et sa valeur."""
    p = installer(tmp_path, tarifs=[*tarifs_standard(), tarif("ABC", "Projet", "M2", 55)])

    _garder(p, SEANCE_PROJET, module="Projet", promotion="M2", cle_tarif="ABC|Projet|M2", type_cle="code",
            mode_heures="forfait", valeur=2.5)

    nouvelle = _derniere_correspondance(p.master)
    assert (nouvelle["Clé"], nouvelle["Type de clé"], nouvelle["École"], nouvelle["Module"], nouvelle["Promotion"],
            nouvelle["Clé tarif"], nouvelle["Mode heures"], nouvelle["Valeur"]) == (
        "#ABC-M2-PROJ", "code", "ABC", "Projet", "M2", "ABC|Projet|M2", "forfait", 2.5)


@pytest.mark.parametrize(("seance", "options", "cause"), [
    pytest.param(standard("inconnu-1"), {"mode_heures": "coefficient"}, "coefficient", id="coefficient sans valeur"),
    pytest.param(standard("inconnu-1"), {"mode_heures": "agenda", "valeur": 2.0}, "agenda", id="valeur en mode agenda"),
    pytest.param(standard("inconnu-1"), {"type_cle": "regex"}, "regex", id="type de clé inconnu"),
    pytest.param(standard("inconnu-1"), {"ecole": ""}, "école", id="école vide"),
    pytest.param(SEANCE_PROJET, {"type_cle": "exact"}, "#ABC-M2-PROJ", id="règle exacte d'une séance à code"),
])
def test_t_dec_29_garder_regle_refuse_une_ligne_invalide(tmp_path, seance, options, cause):
    """T-DEC-29 — Une ligne que `ligne_correspondance` refuse (mode, valeur, type de clé, école, règle
    « exact » d'une séance qui porte un code) lève `ValueError` qui nomme la cause ; le MASTER reste
    identique octet pour octet, sans événement ni verrou laissé."""
    p = installer(tmp_path)
    octets = p.master.read_bytes()

    with pytest.raises(ValueError) as exc:
        _garder(p, seance, **options)
    assert cause.casefold() in str(exc.value).casefold()
    _rien_ecrit_par_garder_regle(p, octets)


@pytest.mark.parametrize(("seance", "options", "cle_existante"), [
    pytest.param(standard("eco-1"), {"ecole": "ECO", "module": "Économie", "promotion": "L3",
                                     "cle_tarif": "ECO|Économie|L3"}, "Économie L3", id="même clé exacte"),
    pytest.param(SeanceFictive("eco-x", "2026-12-15", "14:00", "17:00", "ÉCONOMIE l3"),
                 {"ecole": "ECO", "module": "Économie", "promotion": "L3", "cle_tarif": "ECO|Économie|L3",
                  "type_cle": "EXACT"}, "Économie L3", id="même clé, autre casse"),
    pytest.param(standard("abc-1"), {"type_cle": "code"}, "#ABC-M1-STATS", id="même code"),
])
def test_t_dec_04_regle_en_double_refusee(tmp_path, seance, options, cle_existante):
    """T-DEC-04 — Une règle dont le couple (Clé, Type de clé) existe déjà dans `Correspondances`, sans
    tenir compte de la casse, est refusée (`ValueError` qui cite la clé) : le MASTER reste identique
    octet pour octet, sans événement `correspondance` ni verrou laissé."""
    p = installer(tmp_path)
    octets = p.master.read_bytes()

    with pytest.raises(ValueError) as exc:
        _garder(p, seance, **options)
    assert cle_existante.casefold() in str(exc.value).casefold()
    _rien_ecrit_par_garder_regle(p, octets)


def test_t_dec_30_meme_cle_d_un_autre_type_acceptee(tmp_path):
    """T-DEC-30 — Le doublon se juge sur le couple (Clé, Type de clé) : la clé « Économie L3 », déjà
    gardée en « exact », s'ajoute en « préfixe »."""
    p = installer(tmp_path)

    _garder(p, standard("eco-1"), ecole="ECO", module="Économie", promotion="L3", cle_tarif="ECO|Économie|L3",
            type_cle="préfixe")

    lues = master.lire_master(p.master).correspondances
    assert len(lues) == len(correspondances_standard()) + 1
    assert (lues[-1]["Clé"], lues[-1]["Type de clé"]) == ("Économie L3", "préfixe")


@pytest.mark.parametrize("logiciel", ["Excel", "LibreOffice"])
def test_t_dec_07_master_ouvert_rien_n_est_ecrit(tmp_path, logiciel):
    """T-DEC-07 — MASTER ouvert (`~$<nom>` d'Excel ou `.~lock.<nom>#` de LibreOffice) : `garder_regle`
    lève `MasterVerrouille` et rien n'est écrit : MASTER identique, ni sauvegarde, ni journal des
    écritures, ni verrou (garde cassée une fois : fichier propriétaire retiré, la règle s'écrit)."""
    p = installer(tmp_path)
    octets = p.master.read_bytes()
    proprietaire = ouvrir_master(p, logiciel)

    with pytest.raises(master.MasterVerrouille):
        _garder(p)
    _rien_ecrit_par_garder_regle(p, octets)
    assert not _sauvegardes(p).exists()
    assert not chemins.journal_ecritures(p).exists()

    proprietaire.unlink()
    _garder(p)
    assert p.master.read_bytes() != octets


def test_t_dec_31_garder_regle_n_ecrit_que_sous_l_entite_du_profil(tmp_path):
    """T-DEC-31 — Un profil KAUR garde sa règle dans `KAUR/KAUR_MASTER.xlsx` : sauvegarde sous
    `KAUR/sauvegardes/`, événement sous `KAUR/_sorties/` ; rien ne change sous `ROSARI/`."""
    racine = tmp_path / "donnees"
    master_standard(racine, "ROSARI")
    master_standard(racine, "KAUR")
    kaur = profil(tmp_path, racine, "KAUR")
    avant = arborescence(racine)

    sauvegarde = _garder(kaur)

    apres = arborescence(racine)
    assert {k: v for k, v in apres.items() if k.startswith("ROSARI/")} == {
        k: v for k, v in avant.items() if k.startswith("ROSARI/")}
    assert sauvegarde.parent == racine / "KAUR" / "sauvegardes"
    assert apres["KAUR/KAUR_MASTER.xlsx"] != avant["KAUR/KAUR_MASTER.xlsx"]
    assert "KAUR/_sorties/journal.jsonl" in apres
    assert _derniere_correspondance(kaur.master)["Clé"] == "Réunion pédagogique"


# ──────────────────────────────────────────────────────────────────────
# Constats de revue de F-16b (T-DEC-32 à 46)
# ──────────────────────────────────────────────────────────────────────

VALEURS_ECO = valeurs_classer(ecole="ECO", module="Économie", promotion="L3", cle_tarif="ECO|Économie|L3")
# ABC mensuelle, ECO à cycle (« Début de cycle » 16) : la file de décembre couvre l'union des périodes,
# du 16/11 au 31/12 (F-16a).
REGLES_CYCLE = [regle("ABC", **{"Délai de paiement": "45 jours fin de mois"}),
                regle("ECO", Rythme="cycle", **{"Début de cycle": 16}), regle("FUT", "Plus tard")]
SEANCE_NOVEMBRE = SeanceFictive("inconnu-nov", "2026-11-20", "13:00", "14:00", "Comité pédagogique")
SEANCE_FIN_DECEMBRE = SeanceFictive("inconnu-fin", "2026-12-28", "10:00", "11:00", "Comité de fin d'année")
SESSION_ABC_1_EXACTE = ligne_sessions(standard("abc-1"), ecole="ABC", n_facture="R_ABC001",
                                      debut_="09:00", fin_="12:00")
SESSION_ABC_1_SANS_HEURE = ligne_sessions(standard("abc-1"), ecole="ABC", n_facture="R_ABC001")


def _lignes(preparation, identifiant: str) -> set[str]:
    return {ligne.cle_seance for ligne in brouillon(preparation, identifiant).lignes}


@pytest.mark.parametrize(("seance", "refusee", "acceptee", "periode", "mois_cible"), [
    pytest.param(SEANCE_NOVEMBRE, ("ABC", valeurs_classer()), ("ECO", VALEURS_ECO), ("01/12/2026", "31/12/2026"),
                 ("2026-11", "novembre 2026"), id="20/11 vers ABC mensuelle"),
    pytest.param(SEANCE_FIN_DECEMBRE, ("ECO", VALEURS_ECO), ("ABC", valeurs_classer()), ("16/11/2026", "15/12/2026"),
                 ("2027-01", "janvier 2027"), id="28/12 vers ECO à cycle"),
])
def test_t_dec_32_classer_hors_de_la_periode_de_l_ecole_refuse(tmp_path, seance, refusee, acceptee, periode,
                                                              mois_cible):
    """T-DEC-32 (constat haut) — Une école à cycle met dans la file de décembre des créneaux du 16 au 30
    novembre. Une décision `classer` vers une école dont la période du mois ne contient pas la date du
    créneau (ABC mensuelle pour le 20/11 ; ECO, cycle du 16/11 au 15/12, pour le 28/12) ferait perdre la
    séance : elle quitte la file, `preparer` l'écarte hors période, et la décision vit dans un journal
    que le mois de la séance ne lit pas. `enregistrer_decision` la refuse (`ValueError` qui cite la
    période de l'école et le mois où classer la séance), sans rien écrire. Garde cassée une fois : la
    même séance classée vers l'école dont la période la contient est facturée au lancement suivant."""
    D = dec()
    p = installer(tmp_path, regles=REGLES_CYCLE)
    agenda = ics([*SEANCES_STANDARD, seance])
    prep = preparer(p, agenda)
    assert cle(seance) in cles_a_classer(prep)

    with pytest.raises(ValueError) as exc:
        D.enregistrer_decision(p, _decision("classer", cle(seance), refusee[1]), preparation=prep)
    message = str(exc.value)
    assert all(jour in message for jour in periode), message
    assert any(m in message.casefold() for m in mois_cible), message
    assert decisions_ecrites(p) == []

    D.enregistrer_decision(p, _decision("classer", cle(seance), acceptee[1]), preparation=prep)
    assert cle(seance) in _lignes(preparer(p, agenda), f"{acceptee[0]}-2026-12")


def test_t_dec_33_classer_une_seance_deja_facturee_exactement_refuse(tmp_path):
    """T-DEC-33 (constat moyen) — abc-1 est déjà facturée exactement sur R_ABC001 (`Sessions`, mêmes
    heures). L'anti-doublon de la préparation cherche par école : la reclasser vers ECO la ferait
    facturer une seconde fois chez ECO (ADR005). `enregistrer_decision` refuse ce `classer`
    (`ValueError` qui cite R_ABC001), sans rien écrire ; abc-1 n'apparaît pas dans ECO-2026-12."""
    D = dec()
    p = installer(tmp_path, sessions=[SESSION_ABC_1_EXACTE])
    prep = preparer(p)
    assert [(d.cle_seance, d.certitude) for d in prep.deja_facturees] == [(CLE_ABC_1, "exacte")]

    with pytest.raises(ValueError) as exc:
        D.enregistrer_decision(p, _decision("classer", CLE_ABC_1, VALEURS_ECO), preparation=prep)
    assert "R_ABC001" in str(exc.value)
    assert decisions_ecrites(p) == []
    assert CLE_ABC_1 not in _lignes(preparer(p), "ECO-2026-12")


def _ajouter_facture(chemin: Path, ligne: dict) -> None:
    """Ajoute une ligne fictive à l'onglet `Factures` (créé, avec ses en-têtes, s'il manque)."""
    entetes = ENTETES_PREVUS["Factures"]
    wb = load_workbook(chemin)
    if "Factures" in wb.sheetnames:
        ws = wb["Factures"]
    else:
        ws = wb.create_sheet("Factures")
        ws.append(entetes)
    ws.append([ligne.get(entete) for entete in entetes])
    wb.save(chemin)


def test_t_dec_34_inclure_sur_une_facture_sans_blocage_refuse(tmp_path):
    """T-DEC-34 (constat moyen) — `inclure` sur un identifiant ne vaut que pour lever « période déjà
    facturée hors outil ». Sur ABC-2026-12, qui ne porte ni ce blocage ni l'avertissement « période
    peut-être déjà facturée », la décision désactiverait pour tout le mois l'anti-doublon : une facture
    faite à la main entrée ensuite dans `Factures` laisserait le brouillon « prêt ». Elle est refusée
    (`ValueError` qui cite l'identifiant et le blocage), sans rien écrire ; la facture manuelle ajoutée
    ensuite bloque bien le brouillon. Gardes : sur le brouillon bloqué, ou porteur de l'avertissement
    (contrat renseigné d'un seul côté), `inclure` est accepté."""
    D = dec()
    p = installer(tmp_path / "sans_blocage")
    prep = preparer(p)
    assert brouillon(prep, "ABC-2026-12").statut == "prêt"

    with pytest.raises(ValueError) as exc:
        D.enregistrer_decision(p, _decision("inclure", "ABC-2026-12"), preparation=prep)
    assert "ABC-2026-12" in str(exc.value)
    assert "déjà facturée" in str(exc.value).casefold()
    assert decisions_ecrites(p) == []

    _ajouter_facture(p.master, _facture("R_ABC004", "ABC", "Déc 2026"))
    bloquee = preparer(p)
    assert brouillon(bloquee, "ABC-2026-12").statut == "bloqué"
    D.enregistrer_decision(p, _decision("inclure", "ABC-2026-12"), preparation=bloquee)
    assert brouillon(preparer(p), "ABC-2026-12").statut == "prêt"

    p_avert = installer(tmp_path / "avertissement", factures=[_facture("R_ABC005", "ABC", "Déc 2026", "CT-FICTIF")])
    prep_avert = preparer(p_avert)
    assert prp().PERIODE_PEUT_ETRE_FACTUREE in "\n".join(brouillon(prep_avert, "ABC-2026-12").avertissements)
    D.enregistrer_decision(p_avert, _decision("inclure", "ABC-2026-12"), preparation=prep_avert)
    assert [e["nature"] for e in decisions_ecrites(p_avert)] == ["inclure"]


@pytest.mark.parametrize("cas", ["exacte", "facturée", "à classer", "hors lot", "exclue"])
def test_t_dec_35_inclure_sur_une_seance_sans_effet_refuse(tmp_path, cas):
    """T-DEC-35 (constats moyens) — `inclure` sur une séance ne réintègre que le cas « même jour sans
    heure ». Sur une séance facturée exactement (jamais réintégrable, ADR005), une séance déjà sur un
    brouillon, un créneau à classer, une séance hors lot ou une séance exclue par décision (le remède est
    `annuler`), la décision serait sans effet alors que la commande dit « Décision enregistrée » : elle
    est refusée (`ValueError`), sans rien écrire. Garde cassée une fois : sur une séance « même jour sans
    heure », elle est acceptée et la séance est facturée au lancement suivant."""
    D = dec()
    sessions = [SESSION_ABC_1_EXACTE] if cas == "exacte" else []
    p = installer(tmp_path, sessions=sessions)
    prep = preparer(p)
    cible = {"exacte": CLE_ABC_1, "facturée": CLE_ABC_1, "à classer": CLE_REUNION,
             "hors lot": cle(standard("fut-1")), "exclue": CLE_ABC_1}[cas]
    if cas == "exclue":
        D.enregistrer_decision(p, _decision("exclure", CLE_ABC_1, {"raison": "fictive"}), preparation=prep)
        prep = preparer(p)
        assert CLE_ABC_1 in {e.cle_seance for e in prep.exclues}
    avant = decisions_ecrites(p)

    with pytest.raises(ValueError):
        D.enregistrer_decision(p, _decision("inclure", cible), preparation=prep)
    assert decisions_ecrites(p) == avant

    p_sans_heure = installer(tmp_path / "sans_heure", sessions=[SESSION_ABC_1_SANS_HEURE])
    prep_sans_heure = preparer(p_sans_heure)
    assert [(d.cle_seance, d.certitude) for d in prep_sans_heure.deja_facturees] == [
        (CLE_ABC_1, "même jour sans heure")]
    D.enregistrer_decision(p_sans_heure, _decision("inclure", CLE_ABC_1), preparation=prep_sans_heure)
    assert CLE_ABC_1 in cles_facturees(preparer(p_sans_heure))


def test_t_dec_36_classer_une_seance_exclue_refuse(tmp_path):
    """T-DEC-36 (constat faible) — Dans la préparation, `exclure` l'emporte toujours sur `classer` : une
    décision `classer` sur une séance exclue par une décision active serait enregistrée sans effet. Elle
    est refusée (`ValueError` qui cite l'id de l'exclusion, à annuler d'abord) ; le journal ne garde que
    l'exclusion."""
    D = dec()
    p = installer(tmp_path)
    exclusion = _decision("exclure", CLE_ABC_1, {"raison": "séance reportée (fictif)"})
    D.enregistrer_decision(p, exclusion, preparation=preparer(p))
    prep = preparer(p)
    assert CLE_ABC_1 in {e.cle_seance for e in prep.exclues}

    with pytest.raises(ValueError) as exc:
        D.enregistrer_decision(p, _decision("classer", CLE_ABC_1, valeurs_classer()), preparation=prep)
    assert exclusion.id in str(exc.value)
    assert [e["id"] for e in decisions_ecrites(p)] == [exclusion.id]


def test_t_dec_37_annuler_la_derniere_decision_ne_reveille_pas_l_ancienne(tmp_path):
    """T-DEC-37 (constat moyen) — Le créneau « Réunion pédagogique » est classé vers ABC, puis vers ECO.
    Annuler la décision vers ECO (celle qui s'affiche) ne doit pas réveiller la décision vers ABC : le
    créneau revient à la file, jamais facturé par erreur (F-12, T-DEC-05). Deux réponses conformes :
    la seconde décision est refusée tant que la première est active (rien de plus au journal), ou elle
    remplace explicitement la première, et après son annulation le créneau est de nouveau à classer."""
    D = dec()
    p = installer(tmp_path)
    vers_abc = _decision("classer", CLE_REUNION, valeurs_classer())
    D.enregistrer_decision(p, vers_abc, preparation=preparer(p))
    classee = preparer(p)
    assert CLE_REUNION in _lignes(classee, "ABC-2026-12")
    vers_eco = D.nouvelle_decision("classer", CLE_REUNION, VALEURS_ECO, mois=MOIS,
                                   maintenant=MAINTENANT + timedelta(minutes=5), poste=POSTE_TEST)

    try:
        D.enregistrer_decision(p, vers_eco, preparation=classee)
    except ValueError:
        assert [e["id"] for e in decisions_ecrites(p)] == [vers_abc.id]
        return
    reclassee = preparer(p)
    assert CLE_REUNION in _lignes(reclassee, "ECO-2026-12")
    D.enregistrer_decision(p, _decision("annuler", vers_eco.id), preparation=reclassee)
    rendue = preparer(p)
    assert CLE_REUNION in cles_a_classer(rendue)
    assert CLE_REUNION not in cles_facturees(rendue)


def test_t_dec_38_cible_alteree_par_le_masquage_du_journal(tmp_path):
    """T-DEC-38 (constat moyen) — Le journal masque toute adresse : une séance dont l'UID a la forme d'une
    adresse (« https://ent.example.test/cours/42 », possible avec un serveur CalDAV ou un ENT) donnerait
    une cible « <adresse masquée> » qui ne désigne plus rien, et l'exclusion resterait sans effet alors
    que la commande dit « Décision enregistrée ». Deux réponses conformes : la décision est refusée
    (`ValueError`, rien d'écrit), ou elle s'applique (la séance est exclue au lancement suivant)."""
    D = dec()
    seance = SeanceFictive("https://ent.example.test/cours/42", "2026-12-14", "09:00", "12:00", "Statistiques M1",
                           "#ABC-M1-STATS")
    agenda = ics([*SEANCES_STANDARD, seance])
    p = installer(tmp_path)
    prep = preparer(p, agenda)
    assert cle(seance) in cles_facturees(prep)

    try:
        D.enregistrer_decision(p, _decision("exclure", cle(seance), {"raison": "fictive"}), preparation=prep)
    except ValueError:
        assert decisions_ecrites(p) == []
        return
    apres = preparer(p, agenda)
    assert cle(seance) not in cles_facturees(apres)
    assert cle(seance) in {e.cle_seance for e in apres.exclues}


def test_t_dec_39_cle_qui_commence_par_egal_jamais_ecrite_en_formule(tmp_path):
    """T-DEC-39 (constat haut) — Un intitulé d'agenda qui commence par « = » (« => Réunion pédagogique »)
    ne devient jamais une formule dans `Correspondances.Clé` (§ 1.4 : l'outil écrit des valeurs). Deux
    réponses conformes : `ValueError` avant toute écriture (MASTER identique octet pour octet, ni
    sauvegarde, ni événement) ; ou la clé écrite en texte (type « s », valeur exacte), et la séance est
    alors reconnue « exact » au lancement suivant. Aujourd'hui : formule écrite, relecture en échec après
    le remplacement, MASTER modifié sans événement, puis toute préparation échoue."""
    seance = SeanceFictive("egal-1", "2026-12-11", "13:00", "14:00", "=> Réunion pédagogique")
    p = installer(tmp_path)
    octets = p.master.read_bytes()

    try:
        _garder(p, seance)
    except ValueError:
        _rien_ecrit_par_garder_regle(p, octets)
        assert not _sauvegardes(p).exists()
        return
    wb = load_workbook(p.master)
    try:
        ws = wb["Correspondances"]
        colonne = [c.value for c in ws[1]].index("Clé") + 1
        cellule = ws.cell(row=ws.max_row, column=colonne)
        assert (cellule.data_type, cellule.value) == ("s", "=> Réunion pédagogique")
    finally:
        wb.close()
    assert len(correspondances_ecrites(p)) == 1
    prep = preparer(p, ics([*seances_sauf("inconnu-1"), seance]))
    lignes = [ligne for ligne in brouillon(prep, "ABC-2026-12").lignes if ligne.uid == "egal-1"]
    assert [ligne.classee_par for ligne in lignes] == ["exact"]


def test_t_dec_40_relecture_en_echec_master_restaure(tmp_path, monkeypatch):
    """T-DEC-40 (constats haut et moyen) — La relecture du MASTER échoue juste après son remplacement
    (fichier pris par Google Drive ou un antivirus : `MasterVerrouille`, simulé). `garder_regle` échoue,
    mais ne laisse pas un MASTER modifié en silence, sans événement : il est restauré depuis la
    sauvegarde (octets identiques à l'original), et aucun événement `correspondance` n'est écrit ; le
    verrou est retiré."""
    p = installer(tmp_path)
    octets = p.master.read_bytes()
    enregistrer, lire = fichiers.enregistrer_classeur_atomique, master.lire_master
    etat = {"remplace": False}

    def enregistrer_puis_marquer(*args, **kwargs):
        resultat = enregistrer(*args, **kwargs)
        etat["remplace"] = True
        return resultat

    def lire_sauf_apres_remplacement(*args, **kwargs):
        if etat["remplace"]:
            raise master.MasterVerrouille("MASTER pris par un autre logiciel (simulé)")
        return lire(*args, **kwargs)

    monkeypatch.setattr(fichiers, "enregistrer_classeur_atomique", enregistrer_puis_marquer)
    monkeypatch.setattr(master, "lire_master", lire_sauf_apres_remplacement)

    with pytest.raises(Exception):
        _garder(p)
    assert etat["remplace"], "le scénario suppose que le MASTER a bien été remplacé"
    _rien_ecrit_par_garder_regle(p, octets)


def test_t_dec_41_onglet_correspondances_en_minuscules(tmp_path):
    """T-DEC-41 (constat moyen) — Un onglet nommé « correspondances » (minuscules) existe déjà : openpyxl
    créerait « Correspondances1 », que `lire_master` ne lit pas ; la relecture échoue après le
    remplacement et le MASTER garde un onglet en trop, sans événement. Deux réponses conformes : un
    échec qui laisse le MASTER identique octet pour octet, sans événement (refus avant l'écriture, ou
    restauration) ; ou la règle écrite dans l'onglet existant, relue, sans onglet en double."""
    p = installer(tmp_path)
    wb = load_workbook(p.master)
    ws = wb["Correspondances"]
    ws.title = "Onglet temporaire"   # openpyxl renommerait sinon « correspondances1 » (même nom, autre casse)
    ws.title = "correspondances"
    wb.save(p.master)
    assert "correspondances" in cellules(p.master)   # classeur refermé : aucun descripteur laissé ouvert
    octets = p.master.read_bytes()

    try:
        _garder(p)
    except Exception:
        _rien_ecrit_par_garder_regle(p, octets)
        return
    noms = cellules(p.master).keys()
    assert [n for n in noms if n.casefold().startswith("correspondances")] == ["correspondances"]
    assert _derniere_correspondance(p.master)["Clé"] == "Réunion pédagogique"
    assert len(correspondances_ecrites(p)) == 1


def test_t_dec_42_taux_d_une_autre_ecole_refuse(tmp_path):
    """T-DEC-42 (constats moyens, garde jamais cassée par un test) — Jamais le taux d'une autre école :
    une décision `classer` vers ECO avec la clé tarif d'ABC est refusée (`ValueError` « autre école »),
    journal vide ; une règle ECO avec la clé tarif d'ABC aussi, MASTER identique octet pour octet, ni
    sauvegarde, ni événement. Garde cassée une fois (mutation de `_controler_tarif`, `if not code`)."""
    D = dec()
    p = installer(tmp_path)
    prep = preparer(p)
    octets = p.master.read_bytes()

    with pytest.raises(ValueError, match="autre école"):
        D.enregistrer_decision(p, _decision("classer", CLE_REUNION, valeurs_classer(ecole="ECO")), preparation=prep)
    assert decisions_ecrites(p) == []

    with pytest.raises(ValueError, match="autre école"):
        _garder(p, ecole="ECO")
    _rien_ecrit_par_garder_regle(p, octets)
    assert not _sauvegardes(p).exists()


def test_t_dec_43_garder_regle_refuse_une_cle_tarif_inconnue(tmp_path):
    """T-DEC-43 (constats moyens) — `garder_regle` contrôle elle-même la clé tarif : « ABC|Inconnu|M9 »
    lève `ValueError` qui cite la clé ; MASTER identique octet pour octet, ni sauvegarde, ni événement.
    Garde cassée une fois (contrôle de la clé tarif retiré de `garder_regle` : la règle s'écrit)."""
    p = installer(tmp_path)
    octets = p.master.read_bytes()

    with pytest.raises(ValueError, match=re.escape("ABC|Inconnu|M9")):
        _garder(p, cle_tarif="ABC|Inconnu|M9")
    _rien_ecrit_par_garder_regle(p, octets)
    assert not _sauvegardes(p).exists()


def test_t_dec_44_garder_regle_refusee_si_l_enregistrement_perdait_du_contenu(tmp_path):
    """T-DEC-44 (constats moyens) — Une cellule à formule dans un onglet lu par l'outil (`Tarifs`) : un
    enregistrement par openpyxl en perdrait la valeur calculée (`fidelite_aller_retour`). `garder_regle`
    refuse (`ValueError` qui contient « perdrait »), sans rien écrire : MASTER identique octet pour
    octet, ni sauvegarde, ni verrou, ni événement. Garde cassée une fois (`pertes = []` : la règle
    s'écrit)."""
    p = installer(tmp_path)
    wb = load_workbook(p.master)
    ws = wb["Tarifs"]
    ws.cell(row=2, column=[c.value for c in ws[1]].index("Notes") + 1).value = '="note fictive"'
    wb.save(p.master)
    octets = p.master.read_bytes()

    with pytest.raises(ValueError, match="perdrait"):
        _garder(p)
    _rien_ecrit_par_garder_regle(p, octets)
    assert not _sauvegardes(p).exists()


def test_t_dec_45_decision_d_un_autre_mois_que_la_preparation_refusee(tmp_path):
    """T-DEC-45 (constats faibles) — Une décision du mois 2026-11 contrôlée contre la préparation de
    2026-12 est refusée (`ValueError` qui cite les deux mois) ; rien n'est écrit, ni au journal de
    novembre ni à celui de décembre. Garde cassée une fois (contrôle du mois neutralisé : la décision
    s'écrit au journal de novembre)."""
    D = dec()
    p = installer(tmp_path)
    prep = preparer(p)

    with pytest.raises(ValueError) as exc:
        D.enregistrer_decision(p, _decision("exclure", CLE_ABC_1, {"raison": "fictive"}, mois="2026-11"),
                               preparation=prep)
    assert "2026-11" in str(exc.value) and "2026-12" in str(exc.value)
    assert decisions_ecrites(p, "2026-11") == decisions_ecrites(p) == []


def test_t_dec_46_doublon_apparu_avant_le_verrou_refuse_sous_le_verrou(tmp_path, monkeypatch):
    """T-DEC-46 (constat faible) — Le contrôle du doublon fait sous le verrou est prouvé seul : la
    lecture d'avant le verrou ne voit pas la ligne « Économie L3 » (comme si elle avait été ajoutée
    entre-temps, simulé), mais le classeur relu sous le verrou la porte. `garder_regle` refuse
    (`ValueError` qui cite la clé) : MASTER identique octet pour octet, aucun événement, verrou retiré.
    Garde cassée une fois (contrôle sous le verrou neutralisé : la règle en double s'écrit)."""
    p = installer(tmp_path)
    octets = p.master.read_bytes()
    lire = master.lire_master
    appels = {"n": 0}

    def lire_sans_la_ligne_la_premiere_fois(*args, **kwargs):
        lu = lire(*args, **kwargs)
        appels["n"] += 1
        if appels["n"] == 1:
            return dataclasses.replace(lu, correspondances=[r for r in lu.correspondances
                                                            if r.get("Clé") != "Économie L3"])
        return lu

    monkeypatch.setattr(master, "lire_master", lire_sans_la_ligne_la_premiere_fois)

    with pytest.raises(ValueError, match="Économie L3"):
        _garder(p, standard("eco-1"), ecole="ECO", module="Économie", promotion="L3", cle_tarif="ECO|Économie|L3")
    assert appels["n"] >= 1
    _rien_ecrit_par_garder_regle(p, octets)
