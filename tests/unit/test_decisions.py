"""Décisions ponctuelles et règles gardées : `nouvelle_decision`, `enregistrer_decision` et
`garder_regle` (F-16b ; banque de tests : T-DEC-03, 04, 07 et T-DEC-19 à T-DEC-31 ; T-DEC-01, 02, 05,
06 et les commandes `facturation classer` / `facturation corriger` dans
`tests/integration/test_decisions.py`).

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

Lectures retenues (`💡 [proposé — à valider]`), là où le contrat se tait :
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
- `garder_regle` ne contrôle pas elle-même la clé tarif (le contrat ne le demande qu'à
  `enregistrer_decision`, et `facturation classer` enregistre la décision avant de garder la règle) :
  ce n'est pas testé ici.
"""

from __future__ import annotations

import re
import types
import urllib.request
from datetime import date, datetime
from pathlib import Path

import pytest
from openpyxl import load_workbook

from facturation import chemins, master
from facturation import pcf_format as fmt
from tests.aide_preparation import (
    CLE_TARIF_ABC,
    MAINTENANT,
    MOIS,
    POSTE_TEST,
    SEANCE_PROJET,
    SeanceFictive,
    arborescence,
    cellules,
    cle,
    correspondances_ecrites,
    correspondances_standard,
    dec,
    decisions_ecrites,
    installer,
    master_standard,
    ouvrir_master,
    poser_verrou_autre_poste,
    preparer,
    profil,
    seance_agenda,
    standard,
    tarif,
    tarifs_standard,
    valeurs_classer,
)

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
    n'est écrit dans le MASTER (ni sauvegarde), et le verrou est retiré."""
    D = dec()
    p = installer(tmp_path)
    prep = preparer(p)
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
