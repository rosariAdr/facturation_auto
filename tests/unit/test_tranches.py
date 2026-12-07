"""Mode d'heures « tranches » (F-13b, ADR037 D3, ADR039 ; banque de tests : T-TRA-01 à T-TRA-21).

Tests d'acceptation écrits avant l'implémentation. Chaque test importe lui-même les modules
testés, pour que leur absence fasse échouer les tests sans bloquer la collecte des autres.
Données fictives uniquement : écoles ABC et DEF, contrats `CTR-FICTIF-…`, grilles inventées.

Contrat (critère de F-13b, ROADMAP ; D3, ADR037) :
- une ligne de `Correspondances` au mode d'heures « tranches » fait compter, pour chaque tranche
  couverte par la séance, la valeur de cette tranche, quelle que soit la durée d'agenda ;
- les tranches de l'école (bornes et valeur) se lisent dans la colonne facultative « Tranches »
  de `Règles_facturation`, forme `09:00-11:00=2 ; 11:15-13:15=2` ;
- une séance qui ne couvre aucune tranche (plus courte qu'une tranche, ou hors tranche) va dans
  la file à classer, jamais à zéro heure ;
- les modes agenda, coefficient et forfait donnent les mêmes heures qu'avant.

Décision d'Adrian du 03/12/2026 (ADR039) : une séance couvre une tranche si elle commence au plus
tard au début de la tranche et finit au plus tôt à sa fin (heures de l'agenda, le jour où la séance
commence) ; le temps d'agenda hors des tranches ne compte pas ; une séance qui entame une tranche
sans la couvrir va dans la file à classer : l'outil ne découpe jamais une séance de lui-même.
Les tests de bout en bout (préparation, recontrôle, deux MASTER) sont dans
`tests/integration/test_tranches.py`.
"""

from __future__ import annotations

import copy
import importlib
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

import pytest

from facturation.agenda import Seance

pytestmark = pytest.mark.unit

PARIS = ZoneInfo("Europe/Paris")
JOUR = date(2026, 12, 9)  # un mercredi fictif
GRILLE = "09:00-11:00=2 ; 11:15-13:15=2"
INTITULE = "Cours fictif en tranches"


def _regles():
    return importlib.import_module("facturation.regles")


def _classement():
    return importlib.import_module("facturation.classement")


def _hrs():
    return importlib.import_module("facturation.heures")


def _seance(debut: str, fin: str, *, intitule: str = INTITULE) -> Seance:
    """Séance fictive à Paris ; durée calculée sur les instants, comme `agenda.lire_ics`."""
    t1 = datetime.combine(JOUR, time.fromisoformat(debut), tzinfo=PARIS)
    t2 = datetime.combine(JOUR, time.fromisoformat(fin), tzinfo=PARIS)
    return Seance(uid=f"fictif-{t1:%H%M}-{t2:%H%M}@example.org", date=JOUR, debut=t1, fin=t2,
                  duree_h=(t2.timestamp() - t1.timestamp()) / 3600, intitule=intitule, description="")


def _correspondance(mode="tranches", *, ecole="ABC", valeur=None) -> dict:
    """Ligne fictive de `Correspondances` (colonnes de MASTER_SCHEMA)."""
    return {"Clé": INTITULE, "Type de clé": "exact", "École": ecole, "Module": "Statistiques fictives",
            "Promotion": "M1", "Clé tarif": f"{ecole}|Statistiques fictives|M1", "Mode heures": mode,
            "Valeur": valeur, "Gardée le": date(2026, 12, 1), "Notes": ""}


def _regle(ecole="ABC", tranches=GRILLE, *, contrat=None, statut="Lot 1") -> dict:
    """Ligne fictive de `Règles_facturation` : colonnes de MASTER_SCHEMA, plus « Tranches »."""
    from facturation.master import ONGLETS_PREVUS

    ligne = dict.fromkeys(ONGLETS_PREVUS["Règles_facturation"])
    ligne.update({"École": ecole, "Statut lot": statut, "N° de contrat": contrat, "Tranches": tranches})
    return ligne


def _classer(seances, *, correspondances=None, regles=None, ecoles=()):
    return _classement().classer(
        seances,
        correspondances if correspondances is not None else [_correspondance()],
        regles_facturation=regles if regles is not None else [_regle()],
        ecoles=ecoles,
    )


def _heures(seance: Seance, **kwargs) -> float:
    """Heures d'une séance classée par la règle fictive, calculées comme le fait la préparation."""
    classees, a_classer = _classer([seance], **kwargs)
    assert not a_classer, f"séance mise à classer : {[a.raison for a in a_classer]}"
    (classee,) = classees
    return _hrs().heures_facturables(classee.seance, classee.correspondance)


def _grille(texte) -> str:
    return " ; ".join(str(t) for t in _regles().lire_tranches(texte))


# ──────────────────────────────────────────────────────────────────────
# Critère de F-13b
# ──────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("fin, duree_agenda, attendu", [
    ("11:00", 2.0, 2.0),
    ("11:15", 2.25, 2.0),
    ("13:15", 4.25, 4.0),
    ("13:30", 4.5, 4.0),
], ids=["2h", "2h15", "4h15", "4h30"])
def test_t_tra_01_preuve_des_quatre_durees(fin, duree_agenda, attendu):
    """T-TRA-01 — preuve de PLAN_ATTAQUE §4 : grille fictive « 09:00-11:00=2 ; 11:15-13:15=2 », séances
    de 9 h : 2 h et 2 h 15 couvrent la première tranche (2 h) ; 4 h 15 et 4 h 30 couvrent les deux (4 h)."""
    seance = _seance("09:00", fin)
    assert seance.duree_h == duree_agenda
    assert _heures(seance) == attendu


@pytest.mark.parametrize("grille, debut, fin, attendu", [
    ("08:30-10:45=2 ; 11:00-13:15=2", "08:30", "10:45", 2.0),   # 2 h 15 d'agenda, une tranche de 2
    ("08:30-10:45=2 ; 11:00-13:15=2", "08:30", "13:15", 4.0),   # 4 h 45 d'agenda, deux tranches de 2
    ("09:00-11:00=2 ; 11:15-13:15=1,5", "09:00", "13:15", 3.5),  # valeurs différentes, additionnées
], ids=["une-tranche-de-2h15", "deux-tranches-de-2h15", "valeurs-differentes"])
def test_t_tra_02_valeur_de_la_tranche_pas_la_duree_d_agenda(grille, debut, fin, attendu):
    """T-TRA-02 — chaque tranche couverte compte pour sa valeur, quelle que soit la durée d'agenda."""
    assert _heures(_seance(debut, fin), regles=[_regle(tranches=grille)]) == attendu


def test_t_tra_03_deux_tranches_couvertes_comptent_deux():
    """T-TRA-03 — une séance qui couvre deux tranches en compte deux, même séparées par une pause ; la
    tranche qui commence avant la séance ne compte pas."""
    grille = "08:00-10:00=2 ; 10:15-12:15=2 ; 13:30-15:30=2"
    assert _heures(_seance("10:00", "15:30"), regles=[_regle(tranches=grille)]) == 4.0


@pytest.mark.parametrize("debut, fin", [
    ("09:00", "10:30"),  # plus courte qu'une tranche
    ("14:00", "16:00"),  # hors tranche
    ("09:05", "11:00"),  # commence après le début de la tranche
    ("10:00", "12:15"),  # à cheval sur deux tranches, sans en couvrir aucune
], ids=["plus-courte", "hors-tranche", "commence-apres", "a-cheval"])
def test_t_tra_04_aucune_tranche_couverte_va_dans_la_file(debut, fin):
    """T-TRA-04 — une séance qui ne couvre aucune tranche va dans la file à classer, jamais classée
    (donc jamais facturée, ni à zéro heure) ; la raison dit « hors tranche » et nomme l'école."""
    seance = _seance(debut, fin)
    classees, a_classer = _classer([seance])
    assert classees == []
    assert [a.seance for a in a_classer] == [seance]
    raison = a_classer[0].raison
    assert raison.startswith(_classement().HORS_TRANCHE)
    assert "ABC" in raison and f"{debut} à {fin}" in raison


def test_t_tra_05_heures_jamais_a_zero():
    """T-TRA-05 — calculées hors du classement, les heures d'une séance qui ne couvre aucune tranche, ou
    d'une ligne sans tranches, sont refusées : jamais 0 h."""
    hrs = _hrs()
    ligne = {**_correspondance(), "Tranches": GRILLE}
    with pytest.raises(ValueError, match="aucune tranche"):
        hrs.heures_facturables(_seance("14:00", "16:00"), ligne)
    with pytest.raises(ValueError, match="Tranches"):
        hrs.heures_facturables(_seance("09:00", "11:00"), _correspondance())
    with pytest.raises(ValueError, match="entame la tranche 11:15-13:15=2"):
        hrs.heures_facturables(_seance("09:00", "12:00"), ligne)


@pytest.mark.parametrize("mode, valeur, attendu", [
    (None, None, 3.0),
    ("agenda", None, 3.0),
    ("coefficient", 0.875, 2.63),
    ("forfait", 7.5, 7.5),
])
def test_t_tra_06_autres_modes_inchanges(mode, valeur, attendu):
    """T-TRA-06 — les modes agenda, coefficient et forfait donnent les mêmes heures, et le même
    classement, que les tranches de l'école soient transmises au classement ou non."""
    seance = _seance("09:00", "12:00")
    ligne = _correspondance(mode, valeur=valeur)
    avec = _classement().classer([seance], [ligne], regles_facturation=[_regle()], ecoles=())
    sans = _classement().classer([seance], [ligne])
    assert avec == sans
    (classee,) = avec[0]
    assert _hrs().heures_facturables(classee.seance, classee.correspondance) == attendu


# ──────────────────────────────────────────────────────────────────────
# Colonne « Tranches » de Règles_facturation
# ──────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("texte, attendu", [
    ("09:00-11:00=2 ; 11:15-13:15=2", "09:00-11:00=2 ; 11:15-13:15=2"),
    ("9h-11h=2", "09:00-11:00=2"),
    ("9h00 - 11h00 = 2 h", "09:00-11:00=2"),
    ("9 H 30-11:30=2", "09:30-11:30=2"),
    ("09:00–11:00=2,5", "09:00-11:00=2,5"),
    ("11:15-13:15=2;09:00-11:00=1.5;", "09:00-11:00=1,5 ; 11:15-13:15=2"),
    (None, ""),
    ("   ", ""),
], ids=["canonique", "9h", "espaces-et-h", "majuscule", "tiret-long-et-virgule", "desordre-et-point", "vide",
        "espaces"])
def test_t_tra_07_formes_reconnues(texte, attendu):
    """T-TRA-07 — formes reconnues de la colonne : heures en 09:00, 9h ou 9h30, tiret court ou long,
    valeur décimale à virgule ou à point, « h » final toléré, tranches séparées par « ; » et rangées
    dans l'ordre ; une cellule vide ne donne aucune tranche."""
    assert _grille(texte) == attendu


@pytest.mark.parametrize("valeur, indice", [
    ("9-11=2", "9-11=2"),
    ("09:00-11:00", "09:00-11:00"),
    ("11:00-09:00=2", "11:00-09:00=2"),
    ("09:00-11:00=0", "09:00-11:00=0"),
    ("09:00-11:00=2 ; 10:00-12:00=2", "chevauchent"),
    ("25:00-26:00=2", "25:00-26:00=2"),
    ("09:60-11:00=2", "09:60-11:00=2"),
    (time(9, 0), "09:00"),
    (2, "2"),
    (datetime(2026, 12, 9, 9, 0), "09/12/2026"),
], ids=["sans-minutes-ni-h", "sans-valeur", "fin-avant-debut", "valeur-nulle", "chevauchement", "heure-25",
        "minute-60", "heure-excel", "nombre", "date-excel"])
def test_t_tra_08_cellule_illisible_refusee(valeur, indice):
    """T-TRA-08 — une cellule « Tranches » illisible est refusée à la lecture des règles, avec un message
    en français qui nomme l'école, le contrat, la colonne et la valeur : aucune tranche n'est devinée."""
    with pytest.raises(ValueError) as erreur:
        _regles().regles_par_ecole([_regle(tranches=valeur, contrat="CTR-FICTIF-01")])
    message = str(erreur.value)
    for attendu in ("ABC", "CTR-FICTIF-01", "« Tranches »", indice):
        assert attendu in message, message


# ──────────────────────────────────────────────────────────────────────
# Lectures retenues là où le critère se tait
# ──────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("regles, cause", [
    ([_regle(tranches=None)], "vide"),
    ([_regle("DEF")], "vide"),
    ([_regle(tranches=GRILLE, contrat="CTR-FICTIF-01"), _regle(tranches="09:00-12:00=3", contrat="CTR-FICTIF-02")],
     "contrat"),
], ids=["colonne-vide", "ecole-sans-regle", "grilles-differentes-selon-le-contrat"])
def test_t_tra_09_sans_grille_unique_la_seance_va_dans_la_file(regles, cause):
    """T-TRA-09 — en mode tranches, une école sans grille, ou dont les contrats portent des grilles
    différentes, met la séance dans la file à classer, avec une raison qui nomme l'école et la colonne."""
    classees, a_classer = _classer([_seance("09:00", "11:00")], regles=regles)
    assert classees == []
    (a,) = a_classer
    assert "ABC" in a.raison and "« Tranches »" in a.raison and cause in a.raison


def test_t_tra_10_meme_grille_sur_plusieurs_contrats():
    """T-TRA-10 — deux contrats de l'école à la même grille (écrite différemment) : une seule grille."""
    regles = [_regle(tranches=GRILLE, contrat="CTR-FICTIF-01"),
              _regle(tranches="11h15-13h15=2;9h-11h=2", contrat="CTR-FICTIF-02")]
    assert _heures(_seance("09:00", "13:15"), regles=regles) == 4.0


def test_t_tra_11_ecole_designee_par_son_libelle():
    """T-TRA-11 — la colonne « École » de Correspondances peut porter le libellé de l'onglet Écoles :
    les tranches sont celles de son code ; sans l'onglet Écoles, le libellé reste inconnu et la séance
    va dans la file à classer."""
    ecoles = [{"École": "ÉCOLE FICTIVE A", "Code facturation": "ABC"}]
    ligne = _correspondance(ecole="ÉCOLE FICTIVE A")
    assert _heures(_seance("09:00", "11:00"), correspondances=[ligne], ecoles=ecoles) == 2.0
    classees, a_classer = _classer([_seance("09:00", "11:00")], correspondances=[ligne])
    assert classees == [] and "ÉCOLE FICTIVE A" in a_classer[0].raison


def test_t_tra_12_ligne_intacte_et_tranches_portees_par_la_seance_classee():
    """T-TRA-12 — la ligne de Correspondances reçue n'est pas modifiée ; la séance classée porte, en plus
    de cette ligne, la grille de l'école (colonne « Tranches »), que le calcul des heures relit."""
    ligne = _correspondance()
    avant = copy.deepcopy(ligne)
    (classee,), _ = _classer([_seance("09:00", "11:00")], correspondances=[ligne])
    assert ligne == avant
    assert classee.correspondance == {**avant, "Tranches": GRILLE}


def test_t_tra_13_mode_sans_casse_ni_espaces():
    """T-TRA-13 — le mode se reconnaît sans tenir compte de la casse ni des espaces autour."""
    ligne = _correspondance(" Tranches ")
    assert _heures(_seance("09:00", "11:00"), correspondances=[ligne]) == 2.0


def test_t_tra_14_valeur_de_la_ligne_ignoree():
    """T-TRA-14 — comme en mode agenda, une « Valeur » restée sur la ligne est ignorée : seule la grille
    de l'école compte."""
    ligne = _correspondance(valeur=7.5)
    assert _heures(_seance("09:00", "11:00"), correspondances=[ligne]) == 2.0


def test_t_tra_16_audit_compte_en_tranches():
    """T-TRA-16 — l'audit classe et compte les séances en tranches comme la préparation : une séance de
    2 h 15 journalisée pour 2 h ne fait aucun écart ; une séance hors tranche est une « tenue non
    reconnue », jamais un écart d'heures à zéro."""
    from facturation.master import Master

    aud = importlib.import_module("facturation.audit")
    tenue, hors = _seance("09:00", "11:15"), _seance("14:00", "16:00")
    session = {
        "Date_log": "2026-12-10", "École": "ABC", "Période_facture": "Décembre 2026", "N°_Facture": "R_ABC001",
        "Date_séance": JOUR, "Début": "09:00", "Fin": "11:15", "Durée_h": 2, "Promotion": "M1",
        "Module / UE": "Statistiques fictives", "Taux": 45, "Total HT": 90, "Summary calendrier verbatim": INTITULE,
    }
    master = Master(sessions=[session], correspondances=[_correspondance()], regles_facturation=[_regle()],
                    ecoles=[{"École": "École fictive A", "Code facturation": "ABC"}])
    rapport = aud.auditer(entite="ROSARI", du=JOUR, au=JOUR, seances=[tenue, hors], master=master,
                          maintenant=datetime(2026, 12, 10, 12, 0, tzinfo=PARIS))
    assert [(e.nature, e.seance) for e in rapport.ecarts] == [("tenue non reconnue", hors)]


def test_t_tra_15_sans_les_regles_la_seance_va_dans_la_file():
    """T-TRA-15 — un classement qui ne reçoit pas les règles de facturation ne classe jamais une séance
    en mode tranches : elle va dans la file à classer."""
    seance = _seance("09:00", "11:00")
    classees, a_classer = _classement().classer([seance], [_correspondance()])
    assert classees == []
    assert [a.seance for a in a_classer] == [seance]


@pytest.mark.parametrize("debut, fin, entamee", [
    ("09:00", "12:00", "11:15-13:15=2"),   # couvre la première, entame la seconde
    ("08:00", "11:30", "11:15-13:15=2"),   # déborde avant (hors tranche) et entame la seconde
    ("10:30", "13:15", "09:00-11:00=2"),   # entame la première, couvre la seconde
], ids=["entame-apres", "deborde-et-entame", "entame-avant"])
def test_t_tra_19_tranche_entamee_va_dans_la_file(debut, fin, entamee):
    """T-TRA-19 — ADR039 : une séance qui couvre une tranche et en entame une autre sans la couvrir va
    dans la file à classer, raison « tranche entamée », qui nomme la tranche ; l'outil ne la découpe
    jamais."""
    classees, a_classer = _classer([_seance(debut, fin)])
    assert classees == []
    (a,) = a_classer
    assert a.raison.startswith(_classement().TRANCHE_ENTAMEE) and entamee in a.raison and "ABC" in a.raison


@pytest.mark.parametrize("debut, fin, attendu", [
    ("08:30", "11:00", 2.0),   # couvre la première, déborde avant, hors de toute tranche
    ("11:00", "13:15", 2.0),   # commence à la fin de la première : ne l'entame pas
    ("09:00", "11:15", 2.0),   # finit au début de la seconde : ne l'entame pas
    ("08:00", "14:00", 4.0),   # couvre les deux, déborde des deux côtés
], ids=["deborde-avant", "touche-la-fin", "touche-le-debut", "deborde-des-deux-cotes"])
def test_t_tra_19_seance_qui_couvre_sans_entamer_compte(debut, fin, attendu):
    """T-TRA-19 — l'autre branche de la règle : une séance qui couvre des tranches sans en entamer
    d'autre compte leurs valeurs, même si elle déborde hors des tranches ; toucher une borne n'est pas
    entamer."""
    assert _heures(_seance(debut, fin)) == attendu


def _seance_sur(debut: datetime, fin: datetime) -> Seance:
    """Séance fictive à Paris entre deux instants, sur un ou plusieurs jours."""
    return Seance(uid=f"fictif-{debut:%d%H%M}-{fin:%d%H%M}@example.org", date=debut.date(), debut=debut,
                  fin=fin, duree_h=(fin.timestamp() - debut.timestamp()) / 3600, intitule=INTITULE,
                  description="")


AU_DELA_DE_MINUIT = [
    # de 22 h à 1 h : la tranche de 0 h à 1 h du lendemain n'était ni comptée ni signalée (1 h au lieu de 2)
    (datetime(2026, 12, 9, 22, tzinfo=PARIS), datetime(2026, 12, 10, 1, tzinfo=PARIS),
     "22:00-23:00=1 ; 00:00-01:00=1"),
    # un seul événement du lundi 9 h au mardi 17 h : le mardi était ignoré (7 h)
    (datetime(2026, 12, 7, 9, tzinfo=PARIS), datetime(2026, 12, 8, 17, tzinfo=PARIS),
     "09:00-12:00=3 ; 13:00-17:00=4"),
]


@pytest.mark.parametrize("debut, fin, grille", AU_DELA_DE_MINUIT, ids=["22h-1h", "lundi-mardi"])
def test_t_tra_21_seance_au_dela_de_minuit_va_dans_la_file(debut, fin, grille):
    """T-TRA-21 — régression (revue de la PR #38) : une séance qui ne finit pas le jour où elle commence
    va dans la file à classer, raison « au-delà de minuit » ; jamais découpée ni facturée en partie
    (ADR039). Ses heures, calculées hors du classement, sont refusées."""
    seance = _seance_sur(debut, fin)
    classees, a_classer = _classer([seance], regles=[_regle(tranches=grille)])
    assert classees == []
    (a,) = a_classer
    assert a.seance is seance
    assert a.raison.startswith(_classement().AU_DELA_DE_MINUIT) and "ABC" in a.raison
    with pytest.raises(ValueError, match="minuit"):
        _hrs().heures_facturables(seance, {**_correspondance(), "Tranches": grille})


def test_t_tra_21_seance_qui_finit_a_minuit_compte():
    """T-TRA-21 — l'autre branche : une séance qui finit à minuit pile ne déborde pas sur le lendemain
    (aucune tranche ne finit après minuit) et compte ses tranches."""
    seance = _seance_sur(datetime(2026, 12, 9, 22, tzinfo=PARIS), datetime(2026, 12, 10, 0, tzinfo=PARIS))
    assert _heures(seance, regles=[_regle(tranches="22:00-23:00=1")]) == 1.0
