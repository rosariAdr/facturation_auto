"""Préparation planifiée et notifications Windows : fonctions pures (F-20 ; banque de tests : T-PLA-01,
T-PLA-02, T-PLA-05, T-PLA-08, la part « texte » de T-PLA-09 et T-PLA-11).

Tests d'acceptation écrits avant l'implémentation : chaque test importe `facturation.planification` ou
`facturation.notification` lui-même, pour que l'absence du module fasse échouer les tests sans bloquer
la collecte des autres. Aucun effet sur le système : `notifier` reçoit un `lancer` factice (aucun
PowerShell lancé), `xml_tache` ne fait que rendre un texte.

Contrat (contrats des vagues 3 à 5, § 11, avec les § 15 et 16, qui priment) :
- `actions_du_jour` est pure et idempotente, le journal de la tâche lui sert d'état. M est le mois
  d'aujourd'hui. Préparer M dès le jour de préparation (motif « jour de préparation », puis
  « rattrapage » les jours suivants) tant qu'aucune préparation de M n'a réussi ; école à cycle dont la
  `Date limite d'envoi` se lit comme un jour J (« 18 » ou « 18 12:00 ») : préparée seule à partir du jour
  max(1, J − 5) de M, motif « date limite de <ECOLE> le JJ/MM » (Q-A1) ; rappel s'il reste des factures
  en attente et qu'aucune notification n'est partie aujourd'hui : « rappel du 25 » du 25 au 27 si aucun
  rappel n'est parti depuis le 25, « rappel quotidien » du 28 au dernier jour du mois ; au plus une
  notification par jour (une préparation notifiée vaut rappel) ; jamais de validation ni d'émission ;
- `xml_tache` : XML de tâche 1.2, déterministe ; déclencheur quotidien à l'heure, plus un déclencheur à
  l'ouverture de session (délai PT2M) ; `StartWhenAvailable`, `InteractiveToken`, `LeastPrivilege`,
  aucun mot de passe ; chemin du profil entre guillemets ;
- `notifier` : Windows seulement, sinon `False` ; `powershell.exe -NoProfile -NonInteractive
  -ExecutionPolicy Bypass -WindowStyle Hidden -Command <script fixe>` ; le titre et le message passent
  par `FACTURATION_TITRE` et `FACTURATION_MESSAGE`, jamais dans le texte du script (T-PLA-08) ; `True`
  si le code de retour vaut 0 ; ne lève jamais ;
- `texte_notification` : des nombres, le mois et la commande à lancer, sans montant ni code d'école
  (écran de verrouillage, Q-H4) ; `texte_echec` : « Facturation — échec : voir le journal ».

Lectures retenues (`💡 [proposé — à valider]`) :
- `regles` est le dictionnaire que rend `regles.regles_par_ecole`, indexé par (école, n° de contrat) :
  la fonction lit le code dans `RegleEcole.ecole`, pas dans la clé ;
- le journal passé à `actions_du_jour` suit le schéma de `facturation.journal` : une préparation
  réussie est un événement `action` (nature « préparer », `mois`, `ecoles` nul pour tout le mois ou la
  liste des écoles préparées seules) de `statut` « ok », comme l'événement `preparation` du journal du
  mois (« ok » / « échec ») ; le jour d'un événement se lit dans son `horodatage` ; une notification
  partie est un événement `notification` dont `envoyee` est vrai ;
- un rappel et une préparation de tout le mois portent `ecoles=None` ;
- seule une école du lot 1 est préparée seule : une école à cycle « Plus tard » ne l'est pas (sa
  préparation échouerait chaque jour) ;
- la plateforme se lit dans `sys.platform`, comme dans `config.py` et `verification.py` ;
- les échues et les signalements apparaissent dans le texte quand il y en a (« échue »,
  « signalement »), et seulement alors.
"""

from __future__ import annotations

import importlib
import itertools
import os
import platform
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from facturation.regles import RegleEcole

pytestmark = pytest.mark.unit

PARIS = ZoneInfo("Europe/Paris")
M = "2026-12"

PREP_JOUR = ("préparer", M, "jour de préparation", None)
PREP_RATTRAPAGE = ("préparer", M, "rattrapage", None)
RAPPEL_25 = ("rappel", M, "rappel du 25", None)
QUOTIDIEN = ("rappel", M, "rappel quotidien", None)


def pla():
    return importlib.import_module("facturation.planification")


def notif():
    return importlib.import_module("facturation.notification")


# ──────────────────────────────────────────────────────────────────────
# Journal de la tâche simulé (schéma de facturation.journal)
# ──────────────────────────────────────────────────────────────────────


class _Journal:
    """Journal de la tâche tenu comme `executer_tache` le tiendrait : chaque déclenchement exécute
    les actions rendues et ajoute `demarrage`, `action`, `notification` et `fin`."""

    def __init__(self) -> None:
        self.evenements: list[dict] = []
        self._numeros = itertools.count(1)

    def _ev(self, type_: str, jour: date, **champs) -> dict:
        instant = datetime(jour.year, jour.month, jour.day, 16, 0, tzinfo=PARIS)
        evenement = {"v": 1, "horodatage": instant.isoformat(timespec="seconds"), "poste": "POSTE-TEST",
                     "pid": 1, "entite": "ROSARI", "type": type_, **champs}
        self.evenements.append(evenement)
        return evenement

    def executer(self, jour: date, actions, *, statut: str = "ok") -> None:
        execution = f"exec-{next(self._numeros)}"
        self._ev("demarrage", jour, execution=execution)
        for action in actions:
            self._ev("action", jour, execution=execution, nature=action.nature, mois=action.mois,
                     motif=action.motif, ecoles=None if action.ecoles is None else list(action.ecoles),
                     statut=statut, erreur=None if statut == "ok" else "erreur fictive")
        if actions:
            nature = actions[0].nature if statut == "ok" else "échec"
            self._ev("notification", jour, execution=execution, nature=nature, envoyee=True)
        self._ev("fin", jour, execution=execution, code=0 if statut == "ok" else 1)


def _declencher(journal: _Journal, jour: date, *, jour_preparation: int = 20, regles=None,
                en_attente: int = 2, statut: str = "ok") -> list[tuple]:
    """Un déclenchement de la tâche ce jour-là : les actions rendues, puis leur exécution au journal."""
    demandes: list[str] = []

    def attente(mois: str) -> int:
        demandes.append(mois)
        return en_attente

    actions = pla().actions_du_jour(aujourd_hui=jour, jour_preparation=jour_preparation,
                                    journal=list(journal.evenements), regles=regles or {}, en_attente=attente)
    assert all(mois == f"{jour.year}-{jour.month:02d}" for mois in demandes), demandes
    journal.executer(jour, actions, statut=statut)
    return [(a.nature, a.mois, a.motif, None if a.ecoles is None else tuple(a.ecoles)) for a in actions]


def _jours(debut: date, fin: date):
    jour = debut
    while jour <= fin:
        yield jour
        jour += timedelta(days=1)


def _derouler(debut: date, fin: date, **options) -> dict[date, list[tuple]]:
    journal = _Journal()
    return {jour: _declencher(journal, jour, **options) for jour in _jours(debut, fin)}


def _cycle(date_limite: str, *, ecole: str = "ABC", statut: str = "Lot 1", rythme: str = "cycle") -> dict:
    regle = RegleEcole(ecole, statut_lot=statut, rythme=rythme, debut_cycle=15 if rythme == "cycle" else None,
                       date_limite=date_limite)
    return {(ecole, ""): regle, ("ECO", ""): RegleEcole("ECO", statut_lot="Lot 1")}


# ──────────────────────────────────────────────────────────────────────
# Constantes
# ──────────────────────────────────────────────────────────────────────


def test_t_pla_constantes_du_contrat():
    """Constantes du § 11 : préparation le 20 (ADR027, la même valeur que le profil par défaut), rappel le
    25, rappels quotidiens dès le 28, marge de 5 jours (Q-A1), nom de tâche par entité à la racine du
    Planificateur, 3 nouvelles tentatives espacées de 60 s sur un verrou."""
    from facturation import config

    p = pla()
    assert p.JOUR_PREPARATION_PAR_DEFAUT == 20
    assert config.DEFAUTS["lancement"]["jour"] == p.JOUR_PREPARATION_PAR_DEFAUT
    assert p.JOUR_RAPPEL == 25
    assert p.DEBUT_RAPPELS_QUOTIDIENS == 28
    assert p.MARGE_DATE_LIMITE_JOURS == 5
    assert p.NOM_TACHE.format(entite="ROSARI") == "facturation_auto ROSARI"
    assert "\\" not in p.NOM_TACHE  # pas de sous-dossier du Planificateur (droits)
    assert p.MAX_TENTATIVES_VERROU == 3
    assert p.DELAI_TENTATIVE_S == 60
    assert issubclass(p.PlanificationImpossible, RuntimeError)


# ──────────────────────────────────────────────────────────────────────
# T-PLA-01, T-PLA-02 : table de actions_du_jour
# ──────────────────────────────────────────────────────────────────────


def test_t_pla_01_un_mois_un_declenchement_par_jour():
    """T-PLA-01 — Décembre, un déclenchement par jour, 2 factures en attente : préparer le 20 ; rien le
    21 (préparation faite) ; rappel du 25 ; rien les 26 et 27 ; un rappel quotidien du 28 au 31."""
    obtenu = _derouler(date(2026, 12, 1), date(2026, 12, 31))
    attendu = {jour: [] for jour in _jours(date(2026, 12, 1), date(2026, 12, 31))}
    attendu[date(2026, 12, 20)] = [PREP_JOUR]
    attendu[date(2026, 12, 25)] = [RAPPEL_25]
    for jour in range(28, 32):
        attendu[date(2026, 12, jour)] = [QUOTIDIEN]
    assert obtenu == attendu


def test_t_pla_01_deux_declenchements_le_meme_jour_une_seule_action():
    """T-PLA-01 — Deux déclenchements le même jour (ouverture de session et 16 h) : la seconde ne refait
    rien, ni préparation ni rappel (au plus une notification par jour)."""
    journal = _Journal()
    for jour in _jours(date(2026, 12, 19), date(2026, 12, 31)):
        premier = _declencher(journal, jour)
        second = _declencher(journal, jour)
        assert second == [], (jour, premier, second)
        if jour.day in (20, 25, 28, 29, 30, 31):
            assert len(premier) == 1, (jour, premier)


def test_t_pla_01_pc_eteint_du_20_au_22_rattrapage_le_23_une_seule_fois():
    """T-PLA-01 — PC éteint du 20 au 22, démarrage le 23 : préparer (« rattrapage »), une seule fois
    malgré deux déclenchements ; rien le 24."""
    journal = _Journal()
    assert _declencher(journal, date(2026, 12, 19)) == []
    assert _declencher(journal, date(2026, 12, 23)) == [PREP_RATTRAPAGE]
    assert _declencher(journal, date(2026, 12, 23)) == []
    assert _declencher(journal, date(2026, 12, 24)) == []


def test_t_pla_01_rien_en_attente_aucun_rappel():
    """T-PLA-01 — Le 25 et du 28 au 31 sans facture en attente : aucun rappel (garde cassée une fois)."""
    obtenu = _derouler(date(2026, 12, 20), date(2026, 12, 31), en_attente=0)
    assert obtenu[date(2026, 12, 20)] == [PREP_JOUR]
    assert {jour: actions for jour, actions in obtenu.items() if jour.day != 20 and actions} == {}


def test_t_pla_01_preparation_echouee_retentee():
    """T-PLA-01, T-PLA-03 — Une préparation qui échoue le 20 est retentée au déclenchement suivant (le 20
    encore, puis « rattrapage » le 21) ; une préparation réussie d'un autre mois ne compte pas."""
    journal = _Journal()
    novembre = pla().Action(nature="préparer", mois="2026-11", motif="jour de préparation", ecoles=None)
    journal.executer(date(2026, 11, 20), [novembre])
    assert _declencher(journal, date(2026, 12, 20), statut="échec") == [PREP_JOUR]
    assert _declencher(journal, date(2026, 12, 20), statut="échec") == [PREP_JOUR]
    assert _declencher(journal, date(2026, 12, 21)) == [PREP_RATTRAPAGE]
    assert _declencher(journal, date(2026, 12, 22)) == []


def test_t_pla_01_rappel_du_25_rattrape_le_26():
    """T-PLA-01 — PC éteint le 25 : le « rappel du 25 » part le 26, une seule fois ; rien le 27 ; le
    rappel quotidien reprend le 28."""
    journal = _Journal()
    assert _declencher(journal, date(2026, 12, 20)) == [PREP_JOUR]
    assert _declencher(journal, date(2026, 12, 26)) == [RAPPEL_25]
    assert _declencher(journal, date(2026, 12, 27)) == []
    assert _declencher(journal, date(2026, 12, 28)) == [QUOTIDIEN]


@pytest.mark.parametrize("jour", [25, 28])
def test_t_pla_01_une_preparation_notifiee_vaut_rappel(jour):
    """T-PLA-01 — Au plus une notification par jour : une préparation du jour (rattrapage le 25 ou le 28,
    PC éteint depuis le 20) vaut rappel, même avec des factures en attente."""
    journal = _Journal()
    assert _declencher(journal, date(2026, 12, jour)) == [PREP_RATTRAPAGE]


def test_t_pla_01_jour_de_preparation_25_vaut_rappel():
    """T-PLA-01 — Profil qui garde `jour = 25` (toujours valide) : le 25, une seule action, la préparation
    (« jour de préparation ») ; le rappel quotidien part ensuite du 28 au 31."""
    obtenu = _derouler(date(2026, 12, 19), date(2026, 12, 31), jour_preparation=25)
    assert obtenu[date(2026, 12, 20)] == []
    assert obtenu[date(2026, 12, 25)] == [PREP_JOUR]
    for jour in range(28, 32):
        assert obtenu[date(2026, 12, jour)] == [QUOTIDIEN]


def test_t_pla_02_fevrier_rappel_quotidien_le_28_seulement():
    """T-PLA-02 — Février 2027 (28 jours) : préparer le 20, rappel du 25, rappel quotidien le 28 seulement
    (dernier jour et premier rappel quotidien) ; aucun rappel de février en mars (Q-H1 hors périmètre)."""
    obtenu = _derouler(date(2027, 2, 1), date(2027, 3, 10))
    fevrier = "2027-02"
    actives = {jour: actions for jour, actions in obtenu.items() if actions}
    assert actives == {
        date(2027, 2, 20): [("préparer", fevrier, "jour de préparation", None)],
        date(2027, 2, 25): [("rappel", fevrier, "rappel du 25", None)],
        date(2027, 2, 28): [("rappel", fevrier, "rappel quotidien", None)],
    }


def test_t_pla_02_fevrier_bissextile_rappels_le_28_et_le_29():
    """T-PLA-02 — Février 2028 (29 jours) : rappel quotidien le 28 et le 29."""
    obtenu = _derouler(date(2028, 2, 19), date(2028, 3, 1))
    fevrier = "2028-02"
    assert obtenu[date(2028, 2, 28)] == [("rappel", fevrier, "rappel quotidien", None)]
    assert obtenu[date(2028, 2, 29)] == [("rappel", fevrier, "rappel quotidien", None)]
    assert obtenu[date(2028, 3, 1)] == []


# ──────────────────────────────────────────────────────────────────────
# T-PLA-11 : école à cycle (Q-A1)
# ──────────────────────────────────────────────────────────────────────

PREP_ABC_18 = ("préparer", M, "date limite de ABC le 18/12", ("ABC",))


@pytest.mark.parametrize("date_limite", ["18", "18 12:00"])
def test_t_pla_11_ecole_a_cycle_preparee_seule_le_13(date_limite):
    """T-PLA-11 — École à cycle, date limite au 18 (« 18 » ou « 18 12:00 ») : rien le 12, préparée seule le
    13 = max(1, 18 − 5), une seule fois ; le 20, la préparation de tout le mois a lieu quand même."""
    obtenu = _derouler(date(2026, 12, 1), date(2026, 12, 20), regles=_cycle(date_limite))
    actives = {jour: actions for jour, actions in obtenu.items() if actions}
    assert actives == {date(2026, 12, 13): [PREP_ABC_18], date(2026, 12, 20): [PREP_JOUR]}


def test_t_pla_11_pc_eteint_le_13_preparee_le_14():
    """T-PLA-11 — PC éteint le 13 : l'école à cycle est préparée le 14 (« à partir du » 13), puis plus ;
    une préparation seule qui échoue est retentée."""
    journal = _Journal()
    regles = _cycle("18")
    assert _declencher(journal, date(2026, 12, 14), regles=regles, statut="échec") == [PREP_ABC_18]
    assert _declencher(journal, date(2026, 12, 14), regles=regles) == [PREP_ABC_18]
    assert _declencher(journal, date(2026, 12, 15), regles=regles) == []


def test_t_pla_11_date_limite_en_debut_de_mois():
    """T-PLA-11 — Date limite au 3 : préparée seule dès le 1er (max(1, 3 − 5)), motif au format JJ/MM."""
    journal = _Journal()
    assert _declencher(journal, date(2027, 1, 1), regles=_cycle("3")) == [
        ("préparer", "2027-01", "date limite de ABC le 03/01", ("ABC",))]


def test_t_pla_11_anticipation_apres_le_20_sans_double_preparation():
    """T-PLA-11 — Date limite au 25 (préparation seule à partir du 20) : le 20, une seule action, la
    préparation de tout le mois ; date limite au 27 : rien le 22, l'école est déjà préparée."""
    journal = _Journal()
    assert _declencher(journal, date(2026, 12, 20), regles=_cycle("25")) == [PREP_JOUR]
    journal = _Journal()
    assert _declencher(journal, date(2026, 12, 20), regles=_cycle("27")) == [PREP_JOUR]
    assert _declencher(journal, date(2026, 12, 22), regles=_cycle("27")) == []


@pytest.mark.parametrize(
    "regles",
    [
        _cycle("milieu du mois"),
        _cycle("18", rythme="mensuel"),
        _cycle("18", statut="Plus tard"),
    ],
    ids=["date limite illisible", "école mensuelle", "école Plus tard"],
)
def test_t_pla_11_pas_de_preparation_anticipee(regles):
    """T-PLA-11 — Pas de préparation seule : date limite illisible (préparée au 20 avec les autres), école
    mensuelle (la date limite ne compte que pour une école à cycle), école à cycle hors du lot 1. Garde
    cassée une fois (date limite « 18 » d'une école à cycle du lot 1 : action le 13)."""
    obtenu = _derouler(date(2026, 12, 1), date(2026, 12, 20), regles=regles)
    actives = {jour: actions for jour, actions in obtenu.items() if actions}
    assert actives == {date(2026, 12, 20): [PREP_JOUR]}


# ──────────────────────────────────────────────────────────────────────
# T-PLA-05 : xml_tache
# ──────────────────────────────────────────────────────────────────────

PROFIL = r"C:\Users\Personne Fictive\AppData\Roaming\facturation\profil.toml"
EXECUTABLE = Path(r"C:\Outils\Python\pythonw.exe")
DOSSIER = Path(r"C:\Users\Personne Fictive\AppData\Roaming\facturation")
UTILISATEUR = r"POSTE-FICTIF\Personne"


def _xml(profil: str = PROFIL, **surcharges) -> str:
    options = dict(executable=EXECUTABLE, arguments=["-m", "facturation", "tache", "executer", "--profil", profil],
                   dossier=DOSSIER, heure="16:00", utilisateur=UTILISATEUR)
    options.update(surcharges)
    return pla().xml_tache(**options)


def _nom(element) -> str:
    return element.tag.rsplit("}", 1)[-1]


def _noeuds(racine, nom: str) -> list:
    return [e for e in racine.iter() if _nom(e) == nom]


def _texte(racine, nom: str, dans=None) -> str:
    trouves = _noeuds(dans if dans is not None else racine, nom)
    assert len(trouves) == 1, f"{nom} : {len(trouves)} élément(s)"
    return (trouves[0].text or "").strip()


def test_t_pla_05_xml_valide_deux_declencheurs_et_reglages():
    """T-PLA-05 — XML de tâche 1.2 lisible par ElementTree : déclencheur quotidien à 16 h, déclencheur à
    l'ouverture de session de l'utilisateur (délai PT2M), réglages du contrat."""
    racine = ET.fromstring(_xml())
    assert _nom(racine) == "Task"
    assert racine.get("version") == "1.2"

    calendrier = _noeuds(racine, "CalendarTrigger")
    assert len(calendrier) == 1
    assert "T16:00:00" in _texte(racine, "StartBoundary", calendrier[0])
    assert _texte(racine, "DaysInterval", calendrier[0]) == "1"

    session = _noeuds(racine, "LogonTrigger")
    assert len(session) == 1
    assert _texte(racine, "UserId", session[0]) == UTILISATEUR
    assert _texte(racine, "Delay", session[0]) == "PT2M"

    reglages = {
        "StartWhenAvailable": "true", "DisallowStartIfOnBatteries": "false", "StopIfGoingOnBatteries": "false",
        "MultipleInstancesPolicy": "IgnoreNew", "ExecutionTimeLimit": "PT30M", "WakeToRun": "false",
    }
    (settings,) = _noeuds(racine, "Settings")
    assert {nom: _texte(racine, nom, settings) for nom in reglages} == reglages


def test_t_pla_05_principal_sans_mot_de_passe():
    """T-PLA-05 — Principal `InteractiveToken` (aucun mot de passe stocké) et `LeastPrivilege`. Garde cassée
    une fois (un élément `Password` ajouté au texte est vu)."""
    texte = _xml()
    racine = ET.fromstring(texte)
    assert _texte(racine, "LogonType") == "InteractiveToken"
    assert _texte(racine, "RunLevel") == "LeastPrivilege"
    assert _noeuds(racine, "Password") == []
    assert "password" not in texte.casefold()


def test_t_pla_05_action_et_chemin_du_profil_entre_guillemets():
    """T-PLA-05 — Action : l'interpréteur, `-m facturation tache executer --profil "<chemin>"` (chemin entre
    guillemets), le dossier du profil comme dossier de travail."""
    racine = ET.fromstring(_xml())
    assert _texte(racine, "Command") == str(EXECUTABLE)
    arguments = _texte(racine, "Arguments")
    assert f'"{PROFIL}"' in arguments
    assert re.search(r"-m\W+facturation\W+tache\W+executer\W+--profil", arguments), arguments
    assert _texte(racine, "WorkingDirectory") == str(DOSSIER)


def test_t_pla_05_caracteres_speciaux_du_chemin():
    """T-PLA-05 — Un chemin avec « & » et une apostrophe reste un XML valide et se relit à l'identique."""
    chemin = r"C:\Données & Co\Documents d'auto-entrepreneur\profil.toml"
    racine = ET.fromstring(_xml(chemin))
    assert f'"{chemin}"' in _texte(racine, "Arguments")


def test_t_pla_05_sans_ouverture_de_session_et_deterministe():
    """T-PLA-05 — `ouverture_session=False` : le seul déclencheur quotidien ; même entrée, même XML."""
    racine = ET.fromstring(_xml(ouverture_session=False))
    assert _noeuds(racine, "LogonTrigger") == []
    assert len(_noeuds(racine, "CalendarTrigger")) == 1
    assert _xml() == _xml()
    neuf_heures = ET.fromstring(_xml(heure="09:30"))
    assert "T09:30:00" in _texte(neuf_heures, "StartBoundary", _noeuds(neuf_heures, "CalendarTrigger")[0])


# ──────────────────────────────────────────────────────────────────────
# T-PLA-08 et notifier
# ──────────────────────────────────────────────────────────────────────


class _Lancer:
    """`subprocess.run` factice : garde chaque appel, rend le code demandé ou lève l'exception donnée."""

    def __init__(self, code: int = 0, exception: BaseException | None = None) -> None:
        self.code = code
        self.exception = exception
        self.appels: list[tuple[list[str], dict]] = []

    def __call__(self, *args, **kwargs):
        commande = list(args[0] if args else kwargs["args"])
        self.appels.append((commande, kwargs))
        if self.exception is not None:
            raise self.exception
        texte = any(kwargs.get(cle) for cle in ("text", "universal_newlines", "encoding"))
        vide = "" if texte else b""
        return subprocess.CompletedProcess(commande, self.code, vide, vide)


@pytest.fixture
def windows(monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(platform, "system", lambda: "Windows")


DRAPEAUX = ["-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-WindowStyle", "Hidden", "-Command"]


def test_notifier_lance_powershell_et_passe_les_textes_par_l_environnement(windows):
    """`notifier` lance PowerShell avec les drapeaux du contrat ; le titre et le message passent par
    `FACTURATION_TITRE` et `FACTURATION_MESSAGE` ; l'environnement du poste est gardé ; code 0 → True."""
    lancer = _Lancer()
    assert notif().notifier("Facturation", "Factures de décembre : 2 à valider.", lancer=lancer) is True
    assert len(lancer.appels) == 1
    commande, options = lancer.appels[0]
    assert Path(commande[0]).name.casefold() == "powershell.exe"
    assert commande[1:-1] == DRAPEAUX
    script = commande[-1]
    assert "FACTURATION_TITRE" in script and "FACTURATION_MESSAGE" in script
    env = options["env"]
    assert env["FACTURATION_TITRE"] == "Facturation"
    assert env["FACTURATION_MESSAGE"] == "Factures de décembre : 2 à valider."
    if "PATH" in os.environ:
        assert "PATH" in {cle.upper() for cle in env}


def test_t_pla_08_message_hostile_absent_du_script(windows):
    """T-PLA-08 — Un message contenant `"; Remove-Item …` n'apparaît pas dans le texte du script : il passe
    par l'environnement ; le script est le même quel que soit le texte. Garde cassée une fois (un message
    recopié dans le script est vu)."""
    hostile = 'Factures"; Remove-Item -Recurse -Force C:\\Donnees; "'
    titre_hostile = "Facturation $(Stop-Computer)"
    lancer = _Lancer()
    notif().notifier(titre_hostile, hostile, lancer=lancer)
    notif().notifier("Facturation", "Factures de décembre : 2 à valider.", lancer=lancer)
    (commande_1, options_1), (commande_2, _) = lancer.appels
    tout = "\n".join(commande_1)
    assert "Remove-Item" not in tout and hostile not in tout
    assert "Stop-Computer" not in tout
    assert commande_1 == commande_2
    assert options_1["env"]["FACTURATION_MESSAGE"] == hostile
    assert options_1["env"]["FACTURATION_TITRE"] == titre_hostile


@pytest.mark.parametrize(
    "lancer",
    [
        _Lancer(code=1),
        _Lancer(exception=FileNotFoundError("powershell.exe introuvable")),
        _Lancer(exception=subprocess.TimeoutExpired("powershell.exe", 30)),
        _Lancer(exception=OSError("erreur système fictive")),
    ],
    ids=["code 1", "introuvable", "délai dépassé", "OSError"],
)
def test_notifier_echec_rend_false_sans_lever(windows, lancer):
    """`notifier` rend False sur un code de retour non nul ou une erreur du lancement, et ne lève jamais."""
    assert notif().notifier("Facturation", "Factures de décembre : 2 à valider.", lancer=lancer) is False


def test_notifier_hors_windows_rend_false_sans_rien_lancer(monkeypatch):
    """Hors Windows : False, aucun processus lancé."""
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(platform, "system", lambda: "Linux")
    lancer = _Lancer()
    assert notif().notifier("Facturation", "Factures de décembre : 2 à valider.", lancer=lancer) is False
    assert lancer.appels == []


# ──────────────────────────────────────────────────────────────────────
# T-PLA-09 : textes des notifications
# ──────────────────────────────────────────────────────────────────────

_MONTANT = re.compile(r"€|\d+[,.]\d{2}\b|\bEUR\b")


def _sans_montant_ni_code(texte: str, codes=("ABC", "ECO", "FUT", "SRG")) -> None:
    """Aucun montant ni code d'école dans le texte (écran de verrouillage, Q-H4)."""
    assert not _MONTANT.search(texte), texte
    presents = [code for code in codes if code in texte]
    assert presents == [], texte


def _reste(a_valider=(), a_revalider=(), a_corriger=(), bloquees=(), refusees=(), a_classer=0):
    from facturation.validation import Reste

    return Reste(a_valider=tuple(a_valider), a_revalider=tuple(a_revalider), a_corriger=tuple(a_corriger),
                 bloquees=tuple(bloquees), refusees=tuple(refusees), a_classer=a_classer)


def _action(nature="préparer", mois=M, motif="jour de préparation", ecoles=None):
    return pla().Action(nature=nature, mois=mois, motif=motif, ecoles=ecoles)


def test_t_pla_09_texte_nombres_mois_et_commande():
    """T-PLA-09 — Texte : des nombres, le mois et la commande à lancer (« Factures de décembre : 2 à valider,
    1 bloquée, 2 créneaux à classer. Lancez : facturation valider --mois 2026-12 »), sans montant ni code
    d'école, même si les identifiants des brouillons en portent."""
    reste = _reste(a_valider=("ABC-2026-12", "ECO-2026-12"), bloquees=("ECO-2026-12-CT0001",), a_classer=2)
    titre, message = notif().texte_notification(_action(), reste=reste)
    assert "Facturation" in titre
    assert "décembre" in message
    assert "2 à valider" in message
    assert "1 bloquée" in message
    assert "2 créneaux à classer" in message
    assert "facturation valider --mois 2026-12" in message
    _sans_montant_ni_code(f"{titre}\n{message}")


def test_t_pla_09_texte_revalider_corriger_et_janvier():
    """T-PLA-09 — Les factures à revalider et à corriger sont comptées (Q-H1) ; mois de janvier."""
    reste = _reste(a_revalider=("ABC-2027-01",), a_corriger=("ECO-2027-01",))
    titre, message = notif().texte_notification(_action("rappel", "2027-01", "rappel quotidien"), reste=reste)
    assert "janvier" in message
    assert "1 à revalider" in message
    assert "1 à corriger" in message
    assert "facturation valider --mois 2027-01" in message
    _sans_montant_ni_code(f"{titre}\n{message}")


def test_t_pla_09_echues_et_signalements_seulement_s_il_y_en_a():
    """T-PLA-09 — Les factures échues et les signalements ouverts apparaissent par leur nombre quand il y en
    a, et seulement alors (garde cassée une fois)."""
    reste = _reste(a_valider=("ABC-2026-12",))
    _, sans = notif().texte_notification(_action(), reste=reste)
    _, avec = notif().texte_notification(_action(), reste=reste, echues=1, signalements=2)
    assert "échue" not in sans and "signalement" not in sans.casefold()
    assert re.search(r"\b1\b[^.,;]*échue", avec), avec
    assert re.search(r"\b2\b[^.,;]*signalement", avec, re.IGNORECASE), avec
    _sans_montant_ni_code(avec)


def test_t_pla_09_motif_d_ecole_a_cycle_sans_code():
    """T-PLA-09 — La préparation d'une école à cycle (motif « date limite de ABC le 18/12 ») ne met pas le
    code de l'école dans la notification."""
    action = _action(motif="date limite de ABC le 18/12", ecoles=("ABC",))
    titre, message = notif().texte_notification(action, reste=_reste(a_valider=("ABC-2026-12",)))
    _sans_montant_ni_code(f"{titre}\n{message}")
    assert "1 à valider" in message


def test_t_pla_09_texte_echec():
    """T-PLA-09 — « Facturation — échec : voir le journal », sans adresse ni détail."""
    titre, message = notif().texte_echec()
    tout = f"{titre}\n{message}"
    assert "Facturation" in titre
    assert "échec" in tout and "journal" in tout
    assert "://" not in tout
    _sans_montant_ni_code(tout)
