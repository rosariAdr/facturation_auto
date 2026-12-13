"""Séance modifiée après émission : `detecter` (F-23, `facturation/apres_emission.py`, fonction pure ;
banque de tests : T-SIG-01 à T-SIG-04, T-SIG-07, T-SIG-08, T-SIG-10 à T-SIG-14, et, pour les constats
de revue, T-SIG-26, T-SIG-30, T-SIG-31, T-SIG-35 et T-SIG-36, et T-SIG-38 (F-26) ; la persistance, la fenêtre et les
commandes — T-SIG-01, T-SIG-04, T-SIG-07, T-SIG-26 et T-SIG-38 vus par `lancer_recontrole`, T-SIG-05, T-SIG-06,
T-SIG-09, T-SIG-15 à T-SIG-25, T-SIG-27 à T-SIG-29, T-SIG-32 à T-SIG-34 et T-SIG-37 — sont dans
tests/integration/test_signalements.py).

Tests d'acceptation écrits avant l'implémentation : chaque test importe `facturation.apres_emission`
lui-même (`aide_signalements.ae`), pour que l'absence du module fasse échouer les tests sans bloquer la
collecte des autres. Données fictives créées à la volée (`tests.aide_signalements`) : MASTER, pièces
d'émission au format de F-17 et lignes `Sessions` écrits dans `tmp_path`, puis relus ; `detecter`
reçoit tout ce qu'il lit et n'écrit rien.

Contrat (contrats des vagues 3 à 5, § 10, avec les § 15 et 16, qui priment ; § 16 : avoir pour toute
séance modifiée après émission, la facture d'origine reste intacte) :
- `NATURES` et `SUITES` ; `Signalement` (frozen) porte `id` = sha256(N°|cle_seance|nature|empreinte de
  l'état après)[:12], `n_facture`, `ecole`, `cle_seance`, `nature`, `avant` (date, début, fin, heures,
  taux, intitulé tels que facturés), `apres` (ou None), `delta_heures` et `delta_ht` (`Decimal`),
  `statut_facture` (`registre.statut_affiche`), `source` (« pièce d'émission » ou « Sessions
  (rapprochement approché) ») et `premier_constat` ;
- factures examinées : émises, envoyées ou payées ; pour chaque ligne de la pièce, séance introuvable
  par `cle_seance` → « déplacée » (dans ou hors de la période) si exactement une séance non facturée
  porte le même `uid`, sinon « supprimée » ; séance trouvée, reclassée et heures recalculées → « durée
  modifiée » sur un écart, « reclassée » sur une autre école ou une autre clé tarif ;
- séance nouvelle classée pour la même école, dans la période d'une facture émise, absente de la pièce
  et de `Sessions` → « ajoutée dans une période facturée », rattachée au N° de cette période ;
- factures sans pièce (historiques) : rapprochement par `audit.apparier`, source annoncée ; lignes de
  N° abandonnés ignorées ; aucune écriture.

Lectures retenues (`💡 [proposé — à valider]`), là où le contrat se tait :
- les écarts valent « après − avant » : négatifs pour une séance supprimée ou raccourcie, positifs
  pour une séance ajoutée ou allongée ; ils sont exacts (`Decimal`), au taux facturé (au taux de
  `Tarifs` pour une séance ajoutée) ;
- `delta_*` d'une séance déplacée hors période, ou reclassée, ne sont pas fixés (seule la nature
  l'est) ; une séance n'y donne qu'un signalement (la séance déplacée n'est pas aussi « ajoutée ») ;
- les champs de `avant` / `apres` se lisent sans tenir compte des accents de leur nom ; la date y est
  en ISO ou en JJ/MM/AAAA, les heures en HH:MM (ou 9h), les nombres en texte ;
- `premier_constat` vaut `maintenant` dans le résultat de `detecter` ;
- une facture échue (émise ou envoyée, non payée, échéance passée) est examinée, statut « échue » ;
  une facture « en émission » ou abandonnée ne l'est pas ;
- une pièce d'une autre entité est refusée (`ValueError` qui nomme l'entité, § 1.1) ;
- une facture historique : le rapprochement donne aussi « durée modifiée » (même début, autre fin),
  au taux de la ligne `Sessions` ; son `cle_seance` n'est pas fixé (aucune séance pour une ligne seule).
"""

from __future__ import annotations

import copy
import dataclasses
import re
from datetime import date, datetime
from decimal import Decimal

import pytest

from tests import aide_preparation as aide
from tests.aide_emission import N_ABC, N_ECO, SEANCES_EMISSION
from tests.aide_preparation import SeanceFictive, standard
from tests.aide_signalements import (
    AJOUTEE,
    DEPLACEE_DANS,
    DEPLACEE_HORS,
    DUREE_MODIFIEE,
    HIST_1,
    HIST_2,
    HIST_2_SANS_REGLE,
    MAINTENANT_RECONTROLE,
    N_HIST,
    NATURES,
    NON_RECONNUE,
    RECLASSEE,
    SEANCE_ECONO,
    SOURCE_PIECE,
    SOURCE_SESSIONS,
    SUITES,
    SUPPRIMEE,
    ae,
    avec_cours_econometrie,
    champ,
    contrats_abc,
    de_la_facture,
    deplacee,
    detecter,
    ecrire_piece_copiee,
    emettre_fictif,
    entrees_detecter,
    heure,
    historique,
    ligne_historique,
    mentionne_jour,
    nombre,
    remplacee,
    sans,
    un_seul,
)

pytestmark = pytest.mark.unit

PARIS = aide.PARIS
CHAMPS_SIGNALEMENT = {
    "id", "n_facture", "ecole", "cle_seance", "nature", "avant", "apres", "delta_heures", "delta_ht",
    "statut_facture", "source", "premier_constat",
}


@pytest.fixture(scope="module")
def etat(tmp_path_factory):
    """État « émis » standard (R_ABC001, R_ECO001), partagé : `detecter` ne l'écrit pas."""
    p = emettre_fictif(tmp_path_factory.mktemp("signalements"))
    return p, entrees_detecter(p)


# ──────────────────────────────────────────────────────────────────────
# T-SIG-01 — séance supprimée
# ──────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("uid", "n_facture", "ecole", "debut", "fin", "taux", "intitule", "delta_ht"),
    [
        ("abc-2", N_ABC, "ABC", "09:00", "12:00", Decimal("12.34"), "Statistiques M1", Decimal("-37.02")),
        ("eco-1", N_ECO, "ECO", "14:00", "17:00", 45, "Économie L3", Decimal("-135")),
    ],
    ids=["ABC", "ECO-taux-en-texte"],
)
def test_t_sig_01_seance_supprimee_signalee_avec_numero_seance_et_montant(
        etat, uid, n_facture, ecole, debut, fin, taux, intitule, delta_ht):
    """T-SIG-01 — une séance facturée disparue de l'agenda : un signalement « supprimée », avec le N°,
    l'école, la clé de la séance, l'état facturé (date, heures, taux, intitulé), aucun état après, et
    les écarts exacts (−3 h, −37,02 € ou −135 €) ; statut « émise », source « pièce d'émission »,
    premier constat = maintenant."""
    p, entrees = etat
    s = un_seul(detecter(p, sans(uid), entrees=entrees), n_facture)

    seance = standard(uid)
    assert (s.nature, s.ecole, s.cle_seance) == (SUPPRIMEE, ecole, aide.cle(seance))
    assert s.apres is None
    assert isinstance(s.delta_heures, Decimal) and isinstance(s.delta_ht, Decimal)
    assert (s.delta_heures, s.delta_ht) == (Decimal("-3"), delta_ht)
    assert mentionne_jour(champ(s.avant, "date"), seance.jour), s.avant
    assert (heure(champ(s.avant, "début")), heure(champ(s.avant, "fin"))) == (debut, fin)
    assert (nombre(champ(s.avant, "heures")), nombre(champ(s.avant, "taux"))) == (3, taux)
    assert champ(s.avant, "intitulé") == intitule
    assert (s.statut_facture, s.source, s.premier_constat) == ("émise", SOURCE_PIECE, MAINTENANT_RECONTROLE)


def test_t_sig_01_detecter_n_ecrit_rien(tmp_path):
    """T-SIG-01 (pureté) — `detecter` ne crée, ne modifie ni ne supprime aucun fichier de la racine,
    même quand il signale."""
    p = emettre_fictif(tmp_path)
    avant = aide.arborescence(p.racine)
    assert len(detecter(p, sans("abc-2", "eco-2"))) == 2  # garde : il y a bien quelque chose à signaler
    assert aide.arborescence(p.racine) == avant


# ──────────────────────────────────────────────────────────────────────
# T-SIG-02 — séance déplacée
# ──────────────────────────────────────────────────────────────────────


def test_t_sig_02_deplacee_dans_la_periode_meme_duree_ecart_nul(etat):
    """T-SIG-02 — abc-1 passe du 03/12 au 17/12, mêmes heures, même UID : un seul signalement
    (la séance du 17/12 n'est pas aussi « ajoutée »), « déplacée dans la période », écarts nuls, état
    après au 17/12."""
    p, entrees = etat
    s = un_seul(detecter(p, remplacee("abc-1", deplacee("abc-1", "2026-12-17")), entrees=entrees), N_ABC)
    assert (s.nature, s.cle_seance) == (DEPLACEE_DANS, aide.cle(standard("abc-1")))
    assert (s.delta_heures, s.delta_ht) == (0, 0)
    assert mentionne_jour(champ(s.apres, "date"), "2026-12-17"), s.apres
    assert mentionne_jour(champ(s.avant, "date"), "2026-12-03"), s.avant


def test_t_sig_02_deplacee_hors_periode(etat):
    """T-SIG-02 — abc-1 passe du 03/12 au 07/01/2027 (hors de la période facturée) : un seul
    signalement, « déplacée hors période », rattaché à R_ABC001, état après au 07/01/2027."""
    p, entrees = etat
    s = un_seul(detecter(p, remplacee("abc-1", deplacee("abc-1", "2027-01-07")), entrees=entrees), N_ABC)
    assert (s.nature, s.cle_seance, s.ecole) == (DEPLACEE_HORS, aide.cle(standard("abc-1")), "ABC")
    assert mentionne_jour(champ(s.apres, "date"), "2027-01-07"), s.apres


# ──────────────────────────────────────────────────────────────────────
# T-SIG-03 — durée modifiée
# ──────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("uid", "debut", "fin", "n_facture", "heures_apres", "delta_heures", "delta_ht"),
    [
        ("abc-1", "09:00", "11:30", N_ABC, Decimal("2.5"), Decimal("-0.5"), Decimal("-6.17")),
        ("eco-1", "14:00", "17:45", N_ECO, Decimal("3.75"), Decimal("0.75"), Decimal("33.75")),
    ],
    ids=["ABC-raccourcie", "ECO-allongee"],
)
def test_t_sig_03_duree_modifiee_ecarts_exacts(etat, uid, debut, fin, n_facture, heures_apres, delta_heures,
                                               delta_ht):
    """T-SIG-03 — même séance (même clé), autre fin : « durée modifiée », heures avant 3 et après
    recalculées, écarts d'heures et HT exacts en `Decimal` (12,34 €/h ; « 45 €/h » saisi en texte)."""
    p, entrees = etat
    s = un_seul(detecter(p, remplacee(uid, deplacee(uid, standard(uid).jour, debut=debut, fin=fin)),
                          entrees=entrees), n_facture)
    assert (s.nature, s.cle_seance) == (DUREE_MODIFIEE, aide.cle(standard(uid)))
    assert nombre(champ(s.avant, "heures")) == 3
    assert nombre(champ(s.apres, "heures")) == heures_apres
    assert heure(champ(s.apres, "fin")) == fin
    assert isinstance(s.delta_heures, Decimal) and isinstance(s.delta_ht, Decimal)
    assert (s.delta_heures, s.delta_ht) == (delta_heures, delta_ht)


# ──────────────────────────────────────────────────────────────────────
# T-SIG-04 — aucun changement
# ──────────────────────────────────────────────────────────────────────

# Séances sans facture émise : FUT (« Plus tard »), SRG (sans règle), créneau non reconnu, et ABC en
# janvier 2027 (aucune facture émise pour janvier).
SEANCES_SANS_FACTURE = (
    standard("fut-1"), standard("srg-1"), standard("inconnu-1"),
    SeanceFictive("abc-jan", "2027-01-07", "09:00", "12:00", "Statistiques M1", "#ABC-M1-STATS"),
)


def test_t_sig_04_aucun_changement_aucun_signalement(etat):
    """T-SIG-04 — agenda identique à l'état facturé (dans un autre ordre), plus des séances d'écoles ou
    de mois sans facture émise : aucun signalement. Garde cassée : le même agenda sans abc-2 donne
    exactement un signalement."""
    p, entrees = etat
    agenda = [*reversed(SEANCES_EMISSION), *SEANCES_SANS_FACTURE]
    assert detecter(p, agenda, entrees=entrees) == []
    # garde : l'assertion négative ne passe pas à vide
    s = un_seul(detecter(p, sans("abc-2", base=agenda), entrees=entrees), N_ABC)
    assert s.nature == SUPPRIMEE


# ──────────────────────────────────────────────────────────────────────
# T-SIG-07 — facture historique (sans pièce)
# ──────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("agenda_hist", "nature", "deltas"),
    [
        ([HIST_1], SUPPRIMEE, (Decimal("-3"), Decimal("-37.02"))),
        ([HIST_1, HIST_2._replace(fin="11:00")], DUREE_MODIFIEE, (Decimal("-1"), Decimal("-12.34"))),
    ],
    ids=["supprimee", "duree-modifiee"],
)
def test_t_sig_07_facture_historique_rapprochee_par_sessions(tmp_path, agenda_hist, nature, deltas):
    """T-SIG-07 — R_ABC007, facture payée sans pièce, journalisée dans `Sessions` (heures vides,
    « 9h »–« 12h ») : hist-2 supprimée, ou raccourcie à 11 h, donne un seul signalement, de source
    « Sessions (rapprochement approché) », statut « payée », avec les écarts au taux de `Sessions`.
    Les factures à pièce, inchangées, ne signalent rien."""
    p = emettre_fictif(tmp_path, **historique("payée"))
    s = un_seul(detecter(p, [*SEANCES_EMISSION, *agenda_hist]), N_HIST)
    assert (s.nature, s.source, s.statut_facture, s.ecole) == (nature, SOURCE_SESSIONS, "payée", "ABC")
    assert (s.delta_heures, s.delta_ht) == deltas
    assert mentionne_jour(champ(s.avant, "date"), HIST_2.jour), s.avant


def test_t_sig_07_facture_historique_inchangee_aucun_signalement(tmp_path):
    """T-SIG-07 — l'agenda porte hist-1 et hist-2 : la ligne sans heure et la ligne « 9h »–« 12h »
    sont rapprochées, aucun signalement (garde : le test précédent, sur le même jeu, en donne un)."""
    p = emettre_fictif(tmp_path, **historique("payée"))
    assert detecter(p, [*SEANCES_EMISSION, HIST_1, HIST_2]) == []


def test_t_sig_07_lignes_d_un_numero_abandonne_ignorees(tmp_path):
    """T-SIG-07 — R_ABC007 « abandonnée » dans `Factures`, hist-2 absente de l'agenda : aucun
    signalement. Garde cassée : le même jeu, R_ABC007 « payée », en donne un."""
    agenda = [*SEANCES_EMISSION, HIST_1]
    p = emettre_fictif(tmp_path / "abandonnee", **historique("abandonnée"))
    assert detecter(p, agenda) == []
    garde = emettre_fictif(tmp_path / "payee", **historique("payée"))
    un_seul(detecter(garde, agenda), N_HIST)


def test_t_sig_07_numero_a_piece_jamais_rapproche_une_seconde_fois(etat):
    """T-SIG-07 — R_ABC001 a une pièce et des lignes `Sessions` : abc-2 supprimée donne un seul
    signalement, de source « pièce d'émission » (pas un second par le rapprochement de `Sessions`)."""
    p, entrees = etat
    s = un_seul(detecter(p, sans("abc-2"), entrees=entrees), N_ABC)
    assert s.source == SOURCE_PIECE


# ──────────────────────────────────────────────────────────────────────
# T-SIG-08 — séance ajoutée dans une période facturée
# ──────────────────────────────────────────────────────────────────────

ABC_4 = SeanceFictive("abc-4", "2026-12-17", "09:00", "12:00", "Statistiques M1", "#ABC-M1-STATS")
ECO_3 = SeanceFictive("eco-3", "2026-12-15", "14:00", "17:00", "Économie L3")


@pytest.mark.parametrize(
    ("nouvelle", "n_facture", "ecole", "delta_ht"),
    [(ABC_4, N_ABC, "ABC", Decimal("37.02")), (ECO_3, N_ECO, "ECO", Decimal("135"))],
    ids=["ABC", "ECO"],
)
def test_t_sig_08_seance_ajoutee_dans_un_mois_facture(etat, nouvelle, n_facture, ecole, delta_ht):
    """T-SIG-08 — une séance nouvelle, classée pour l'école, en décembre (période émise), absente de la
    pièce et de `Sessions` : « ajoutée dans une période facturée », rattachée au N° de décembre, état
    après au jour de la séance, +3 h et le montant au taux de l'école."""
    p, entrees = etat
    s = un_seul(detecter(p, [*SEANCES_EMISSION, nouvelle], entrees=entrees), n_facture)
    assert (s.nature, s.ecole, s.cle_seance) == (AJOUTEE, ecole, aide.cle(nouvelle))
    assert mentionne_jour(champ(s.apres, "date"), nouvelle.jour), s.apres
    assert (s.delta_heures, s.delta_ht) == (Decimal("3"), delta_ht)


def test_t_sig_08_seance_ajoutee_deja_dans_sessions_non_signalee(tmp_path):
    """T-SIG-08 — la séance du 17/12 est déjà journalisée dans `Sessions` (facturée hors outil, N°
    R_ABC000) : elle n'est pas « ajoutée », aucun signalement. Garde cassée : sans cette ligne, elle
    l'est."""
    agenda = [*SEANCES_EMISSION, ABC_4]
    ligne = ligne_historique(ABC_4, debut="09:00", fin="12:00", n_facture="R_ABC000")
    p = emettre_fictif(tmp_path / "journalisee", sessions_en_plus=[ligne])
    assert detecter(p, agenda) == []
    garde = emettre_fictif(tmp_path / "garde")
    assert un_seul(detecter(garde, agenda), N_ABC).nature == AJOUTEE


# ──────────────────────────────────────────────────────────────────────
# T-SIG-10 — séance reclassée
# ──────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "nouvelle",
    [
        SeanceFictive("abc-1", "2026-12-03", "09:00", "12:00", "Atelier SRG"),
        SeanceFictive("abc-1", "2026-12-03", "09:00", "12:00", "Économétrie M2", SEANCE_ECONO),
    ],
    ids=["autre-ecole", "autre-cle-tarif"],
)
def test_t_sig_10_seance_reclassee(tmp_path, nouvelle):
    """T-SIG-10 — abc-1 garde sa clé (même UID, même début) mais se classe pour une autre école (SRG,
    sans facture émise) ou pour une autre clé tarif d'ABC (« Économétrie M2 ») : un seul signalement,
    « reclassée », rattaché à R_ABC001."""
    p = emettre_fictif(tmp_path, **avec_cours_econometrie())
    s = un_seul(detecter(p, remplacee("abc-1", nouvelle)), N_ABC)
    assert (s.nature, s.cle_seance, s.ecole) == (RECLASSEE, aide.cle(standard("abc-1")), "ABC")


# ──────────────────────────────────────────────────────────────────────
# T-SIG-11 — même UID : une seule séance non facturée, ou plusieurs
# ──────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("jours", "nature"),
    [(["2027-01-07"], DEPLACEE_HORS), (["2027-01-07", "2027-01-14"], SUPPRIMEE)],
    ids=["une-seule-deplacee", "deux-supprimee"],
)
def test_t_sig_11_meme_uid_deplacee_seulement_si_une_seule_seance(etat, jours, nature):
    """T-SIG-11 — abc-1 a quitté le 03/12 ; l'agenda porte une séance non facturée de même UID
    (« déplacée hors période »), ou deux (série) : faute d'une seule candidate, « supprimée »."""
    p, entrees = etat
    copies = [deplacee("abc-1", jour) for jour in jours]
    s = un_seul(detecter(p, [*sans("abc-1"), *copies], entrees=entrees), N_ABC)
    assert (s.nature, s.cle_seance) == (nature, aide.cle(standard("abc-1")))


@pytest.mark.parametrize("deja", ["piece-finale", "sessions"])
def test_t_sig_11_seance_de_meme_uid_deja_facturee_n_est_pas_candidate(tmp_path, deja):
    """T-SIG-11 (revue) — abc-1 a quitté le 03/12 ; la seule autre séance de même UID, le 07/01/2027,
    est déjà facturée : dans la pièce finale R_ABC002 (janvier), ou dans `Sessions` sous un autre N°.
    Elle n'est pas « non facturée » : la ligne de R_ABC001 est « supprimée », pas « déplacée ».
    Gardes cassées le 29/11/2026 (séances engagées, puis `Sessions`, retirées du filtre des
    candidates) : « déplacée hors période »."""
    janvier = deplacee("abc-1", "2027-01-07")
    if deja == "piece-finale":
        p = emettre_fictif(tmp_path)
        ecrire_piece_copiee(p, "R_ABC002", [janvier], periode=(date(2027, 1, 1), date(2027, 1, 31)))
    else:
        p = emettre_fictif(tmp_path, sessions_en_plus=[
            ligne_historique(janvier, debut="09:00", fin="12:00", n_facture="R_ABC009")])
    s = un_seul(de_la_facture(detecter(p, [*sans("abc-1"), janvier]), N_ABC))
    assert (s.nature, s.cle_seance) == (SUPPRIMEE, aide.cle(standard("abc-1")))


# ──────────────────────────────────────────────────────────────────────
# T-SIG-12 — statut de la facture
# ──────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("factures", "maintenant", "statut"),
    [
        ({}, MAINTENANT_RECONTROLE, "émise"),
        ({"Date d'envoi": date(2027, 1, 5), "Statut": "envoyée"}, MAINTENANT_RECONTROLE, "envoyée"),
        ({"Date d'envoi": date(2027, 1, 5), "Date de paiement": date(2027, 1, 10),
          "Statut": "payée"}, MAINTENANT_RECONTROLE, "payée"),
        ({}, datetime(2027, 3, 15, 10, 0, tzinfo=PARIS), "échue"),
    ],
    ids=["emise", "envoyee", "payee", "echue"],
)
def test_t_sig_12_statut_de_la_facture(tmp_path, factures, maintenant, statut):
    """T-SIG-12 — une facture émise, envoyée, payée ou échue (échéance du 28/02/2027 passée) est
    examinée ; le signalement porte son statut affiché (`registre.statut_affiche` à la date de
    `maintenant`)."""
    p = emettre_fictif(tmp_path, factures={N_ABC: factures})
    s = un_seul(detecter(p, sans("abc-2"), maintenant=maintenant), N_ABC)
    assert s.statut_facture == statut


@pytest.mark.parametrize(
    ("pieces", "statut"),
    [({"abandonnee": True, "finale": False}, "abandonnée"), ({"finale": False}, "en émission")],
    ids=["abandonnee", "en-emission"],
)
def test_t_sig_12_facture_abandonnee_ou_en_emission_non_examinee(tmp_path, pieces, statut):
    """T-SIG-12 — R_ABC001 abandonnée (pièce dans `abandonnees/`) ou encore « en émission » (pas de
    pièce finale) : abc-2 supprimée n'est pas signalée. Garde cassée : eco-1, supprimée aussi, l'est
    pour R_ECO001, émise."""
    p = emettre_fictif(tmp_path, pieces={N_ABC: pieces}, factures={N_ABC: {"Statut": statut}})
    resultat = detecter(p, sans("abc-2", "eco-1"))
    assert de_la_facture(resultat, N_ABC) == []
    un_seul(resultat, N_ECO)


# ──────────────────────────────────────────────────────────────────────
# T-SIG-13 — constantes, dataclass et identifiant
# ──────────────────────────────────────────────────────────────────────


def test_t_sig_13_natures_suites_et_dataclass():
    """T-SIG-13 — `NATURES` et `SUITES` sont celles du contrat, dans l'ordre ; `Signalement` est une
    dataclass figée qui porte tous les champs du contrat."""
    module = ae()
    assert module.NATURES == NATURES
    assert module.SUITES == SUITES
    assert dataclasses.is_dataclass(module.Signalement)
    assert module.Signalement.__dataclass_params__.frozen
    assert CHAMPS_SIGNALEMENT <= {f.name for f in dataclasses.fields(module.Signalement)}


def test_t_sig_13_identifiant_stable_et_propre_a_l_etat_apres(etat):
    """T-SIG-13 — l'id a 12 caractères hexadécimaux ; il est le même d'un appel à l'autre sur le même
    agenda (même à une autre heure), et change quand l'état après change (abc-1 déplacée au 17/12 ou
    au 18/12) ; deux signalements d'un même résultat ont deux ids."""
    p, entrees = etat
    agenda_17 = remplacee("abc-1", deplacee("abc-1", "2026-12-17"))
    agenda_18 = remplacee("abc-1", deplacee("abc-1", "2026-12-18"))
    s17 = un_seul(detecter(p, agenda_17, entrees=entrees))
    assert re.fullmatch(r"[0-9a-f]{12}", s17.id), s17.id
    plus_tard = MAINTENANT_RECONTROLE.replace(day=20)
    assert un_seul(detecter(p, agenda_17, entrees=entrees, maintenant=plus_tard)).id == s17.id
    s18 = un_seul(detecter(p, agenda_18, entrees=entrees))
    assert s18.nature == s17.nature and s18.id != s17.id
    deux = detecter(p, sans("abc-2", "eco-2"), entrees=entrees)
    assert len({s.id for s in deux}) == len(deux) == 2


# ──────────────────────────────────────────────────────────────────────
# T-SIG-14 — entités jamais mélangées
# ──────────────────────────────────────────────────────────────────────


def test_t_sig_14_piece_d_une_autre_entite_refusee(etat):
    """T-SIG-14 (§ 1.1, ADR001) — une pièce d'émission de l'entité KAUR passée à `detecter` pour ROSARI
    est refusée : `ValueError` dont le message nomme l'entité trouvée."""
    p, entrees = etat
    melangees = dict(entrees, pieces=[dataclasses.replace(pc, entite="KAUR") for pc in entrees["pieces"]])
    with pytest.raises(ValueError, match="KAUR"):
        detecter(p, sans("abc-2"), entrees=melangees)


# ──────────────────────────────────────────────────────────────────────
# Constats de revue de F-23 (29/11/2026)
# ──────────────────────────────────────────────────────────────────────


def test_t_sig_26_candidate_d_une_autre_piece_ne_rend_pas_la_ligne_supprimee(tmp_path):
    """T-SIG-26 — série hebdomadaire : toutes ses séances partagent l'UID. R_ABC000 (septembre, N° plus
    petit) a facturé abc-2 le 10/09 ; abc-2 du 10/12 passe au 17/12, dans la période de R_ABC001. La
    séance du 17/12 est la candidate de la ligne de R_ABC001, dont elle est dans la période : un seul
    signalement pour R_ABC001, « déplacée dans la période », écarts nuls (pas « supprimée » à −37,02 €
    parce que la ligne de septembre l'a prise la première)."""
    p = emettre_fictif(tmp_path)
    ecrire_piece_copiee(p, "R_ABC000", [deplacee("abc-2", "2026-09-10")], periode=(date(2026, 9, 1), date(2026, 9, 30)))
    resultat = detecter(p, remplacee("abc-2", deplacee("abc-2", "2026-12-17")))
    s = un_seul(de_la_facture(resultat, N_ABC))
    assert (s.nature, s.cle_seance) == (DEPLACEE_DANS, aide.cle(standard("abc-2")))
    assert (s.delta_heures, s.delta_ht) == (0, 0)


HIST_1_APRES_MIDI = HIST_1._replace(uid="hist-1b", debut="14:00", fin="17:00")


def test_t_sig_30_deux_lignes_sans_heure_une_seance_supprimee_un_seul_signalement(tmp_path):
    """T-SIG-30 — R_ABC007 (payée, sans pièce) : le 06/10, deux lignes `Sessions` sans heure (forme
    historique du § 15) pour deux séances, 9 h–12 h et 14 h–17 h. Celle de l'après-midi disparaît de
    l'agenda : un seul signalement « supprimée », −3 h et −37,02 € (pas deux, à −74,04 € au total, pour
    une seule séance supprimée)."""
    lignes = [ligne_historique(HIST_1, debut=None, fin=None), ligne_historique(HIST_1_APRES_MIDI, debut=None, fin=None)]
    p = emettre_fictif(tmp_path, sessions_en_plus=lignes, factures_en_plus=historique("payée")["factures_en_plus"])
    s = un_seul(de_la_facture(detecter(p, [*SEANCES_EMISSION, HIST_1]), N_HIST))
    assert (s.nature, s.source, s.delta_heures, s.delta_ht) == (SUPPRIMEE, SOURCE_SESSIONS, Decimal("-3"), Decimal("-37.02"))


SEANCE_M2 = SeanceFictive("abc-m2", "2026-12-14", "09:00", "11:00", "Économétrie M2", SEANCE_ECONO)


def test_t_sig_31_seance_ajoutee_rattachee_a_la_facture_de_son_contrat(tmp_path):
    """T-SIG-31 — ABC a deux contrats, une facture par contrat (T-PRP-02, § 16) : R_ABC001 (CT-0001,
    Statistiques M1) et R_ABC002 (CT-0002, Économétrie M2), même période. Une séance d'Économétrie M2
    ajoutée le 21/12 est rattachée au N° de son contrat, R_ABC002, pas au premier N° de l'école."""
    base = [standard("abc-1"), standard("abc-2"), SEANCE_M2, standard("eco-1")]
    emises = (("ABC-2026-12-CT0001", N_ABC), ("ABC-2026-12-CT0002", "R_ABC002"), ("ECO-2026-12", N_ECO))
    p = emettre_fictif(tmp_path, seances=base, emises=emises, **contrats_abc())
    nouvelle = SEANCE_M2._replace(uid="abc-m2-bis", jour="2026-12-21")
    s = un_seul(detecter(p, [*base, nouvelle]))
    assert (s.nature, s.n_facture, s.cle_seance) == (AJOUTEE, "R_ABC002", aide.cle(nouvelle))
    assert (s.delta_heures, s.delta_ht) == (Decimal("2"), Decimal("46.90"))


HIST_3 = SeanceFictive("hist-3", "2026-10-20", "09:00", "11:20", "Statistiques M1", "#ABC-M1-STATS")


@pytest.mark.parametrize(("fin", "signale"), [("11:20", False), ("11:00", True)], ids=["inchangee", "raccourcie"])
def test_t_sig_35_facture_historique_duree_tolerance_de_l_audit(tmp_path, fin, signale):
    """T-SIG-35 — R_ABC007 (payée, sans pièce) : une ligne `Sessions` sans heures pour la séance du
    20/10, 9 h–11 h 20, `Durée_h` = 140/60 (calcul d'Excel). L'agenda inchangé ne donne aucun
    signalement : les heures recalculées (2,33) se comparent à `Durée_h` avec la tolérance de l'audit
    (`audit.TOLERANCE_HEURES`), pas au bit près. Garde : la même séance finie à 11 h est « durée
    modifiée »."""
    ligne = {**ligne_historique(HIST_3, debut=None, fin=None), "Durée_h": 140 / 60, "Total HT": 140}
    p = emettre_fictif(tmp_path, sessions_en_plus=[ligne], factures_en_plus=historique("payée")["factures_en_plus"])
    resultat = detecter(p, [*SEANCES_EMISSION, HIST_3._replace(fin=fin)])
    if signale:
        assert un_seul(resultat, N_HIST).nature == DUREE_MODIFIEE
    else:
        assert resultat == []


@pytest.mark.parametrize("champ_abime", ["date", "heures"], ids=["date-vide", "heures-absentes"])
def test_t_sig_36_ligne_de_piece_mal_formee_refusee_en_nommant_la_piece(etat, champ_abime):
    """T-SIG-36 — une ligne de la pièce de R_ABC001 retouchée à la main (`date` vide, ou `heures`
    absentes) : `ValueError` qui nomme la pièce et le champ, plutôt qu'une `TypeError` brute ou un
    écart inventé (« durée modifiée » à +3 h sur une séance inchangée)."""
    p, entrees = etat
    pieces = []
    for piece in entrees["pieces"]:
        if piece.n_facture == N_ABC:
            brouillon = copy.deepcopy(piece.brouillon)
            if champ_abime == "date":
                brouillon["lignes"][0]["date"] = None
            else:
                del brouillon["lignes"][0]["heures"]
            piece = dataclasses.replace(piece, brouillon=brouillon)
        pieces.append(piece)
    with pytest.raises(ValueError) as refus:
        detecter(p, SEANCES_EMISSION, entrees=dict(entrees, pieces=pieces))
    assert N_ABC in str(refus.value) and champ_abime in str(refus.value), refus.value


# ──────────────────────────────────────────────────────────────────────
# T-SIG-38 — F-26 : séance facturée non reconnue, jamais « supprimée »
# ──────────────────────────────────────────────────────────────────────


def _hist_aux_heures(statut: str = "payée") -> dict:
    """R_ABC007 (sans pièce) dont les deux lignes `Sessions` portent leurs heures (« 9h »–« 12h »)."""
    return {"sessions_en_plus": [ligne_historique(HIST_1, debut="9h", fin="12h"),
                                 ligne_historique(HIST_2, debut="9h", fin="12h")],
            "factures_en_plus": historique(statut)["factures_en_plus"]}


def test_t_sig_38_ligne_historique_dont_la_seance_n_est_pas_reconnue(tmp_path):
    """T-SIG-38 (F-26) — R_ABC007 (payée, sans pièce) : la ligne « 9h »–« 12h » du 13/10 a sa séance
    dans l'agenda, même jour, mêmes heures, sous un intitulé qu'aucune ligne de `Correspondances` ne
    reconnaît. Un seul signalement, « non reconnue », jamais « supprimée » : écarts nuls (rien ne dit
    que la ligne est fausse), état après « à classer » avec l'intitulé de l'agenda. Garde : la séance
    vraiment retirée de l'agenda reste « supprimée »."""
    p = emettre_fictif(tmp_path, **historique("payée"))
    entrees = entrees_detecter(p)
    s = un_seul(detecter(p, [*SEANCES_EMISSION, HIST_1, HIST_2_SANS_REGLE], entrees=entrees), N_HIST)
    assert (s.nature, s.source, s.statut_facture) == (NON_RECONNUE, SOURCE_SESSIONS, "payée")
    assert (s.delta_heures, s.delta_ht) == (0, 0)
    assert champ(s.apres, "école") == "à classer"
    assert champ(s.apres, "intitulé") == HIST_2_SANS_REGLE.intitule
    assert mentionne_jour(champ(s.avant, "date"), HIST_2.jour), s.avant
    assert "non reconnue" in ae().decrire(s) and "supprimée" not in ae().decrire(s)

    retiree = un_seul(detecter(p, [*SEANCES_EMISSION, HIST_1], entrees=entrees), N_HIST)
    assert retiree.nature == SUPPRIMEE


def test_t_sig_38_aucune_correspondance_au_master(tmp_path):
    """T-SIG-38 (F-26, constat de la recette) — `Correspondances` vide : aucune séance n'est reconnue.
    Les deux lignes de R_ABC007, chacune avec sa séance au même créneau, sont « non reconnues », et
    aucune n'est « supprimée ». Garde : hist-2 retirée de l'agenda est « supprimée », hist-1 reste
    « non reconnue »."""
    p = emettre_fictif(tmp_path, emises=(), correspondances=[], **_hist_aux_heures())
    entrees = entrees_detecter(p)
    resultat = detecter(p, [HIST_1, HIST_2], entrees=entrees)
    assert sorted((s.nature, s.avant["date"]) for s in resultat) == [
        (NON_RECONNUE, HIST_1.jour), (NON_RECONNUE, HIST_2.jour)], resultat

    resultat = detecter(p, [HIST_1], entrees=entrees)
    assert sorted((s.nature, s.avant["date"]) for s in resultat) == [
        (NON_RECONNUE, HIST_1.jour), (SUPPRIMEE, HIST_2.jour)], resultat


def test_t_sig_38_une_seance_non_reconnue_ne_couvre_qu_une_ligne(tmp_path):
    """T-SIG-38 (F-26) — deux factures historiques journalisent le même créneau du 13/10 (R_ABC007 et
    R_ABC008), et l'agenda n'y porte qu'une séance, non reconnue : une ligne est « non reconnue »,
    l'autre reste « supprimée » (une séance ne couvre qu'une ligne)."""
    lignes = [ligne_historique(HIST_2, debut="9h", fin="12h"),
              ligne_historique(HIST_2, debut="9h", fin="12h", n_facture="R_ABC008")]
    factures = [*historique("payée")["factures_en_plus"],
                {**historique("payée")["factures_en_plus"][0], "N° facture": "R_ABC008"}]
    p = emettre_fictif(tmp_path, emises=(), sessions_en_plus=lignes, factures_en_plus=factures)
    resultat = detecter(p, [HIST_2_SANS_REGLE])
    assert sorted(s.nature for s in resultat) == sorted([NON_RECONNUE, SUPPRIMEE]), resultat


def test_t_sig_38_seance_rattachee_a_une_piece_ne_couvre_pas_une_ligne_historique(tmp_path):
    """T-SIG-38 (F-26, constat de revue) — abc-1, facturée par la pièce d'ABC, est déplacée au créneau
    de hist-2 (13/10, 9 h–12 h) sous un intitulé non reconnu, et hist-2 a quitté l'agenda. abc-1 ne
    donne qu'un signalement, sur la pièce (« déplacée hors période ») : la ligne de hist-2 ne la
    retrouve pas au même créneau et reste « supprimée » (une séance ne donne qu'un signalement)."""
    p = emettre_fictif(tmp_path, **_hist_aux_heures())
    bougee = deplacee("abc-1", HIST_2.jour, debut=HIST_2.debut, fin=HIST_2.fin)._replace(
        intitule=HIST_2_SANS_REGLE.intitule, description="")
    resultat = detecter(p, [*remplacee("abc-1", bougee), HIST_1])
    assert [s.nature for s in de_la_facture(resultat, N_ABC)] == [DEPLACEE_HORS], resultat
    assert [s.nature for s in de_la_facture(resultat, N_HIST)] == [SUPPRIMEE], resultat
