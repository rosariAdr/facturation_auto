"""planification.py — Préparation planifiée et notifications Windows (F-20, ADR027).

Une tâche du Planificateur de tâches Windows lance chaque jour (à l'heure du profil, et à
l'ouverture de session) `facturation tache executer`, qui décide seule :

- **le 20** (jour du profil), préparer tout le mois ; si le PC était éteint, au déclenchement
  suivant (« rattrapage ») ;
- **école à cycle** du lot 1 dont la `Date limite d'envoi` se lit comme un jour J (« 18 » ou
  « 18 12:00 ») : la préparer seule à partir du jour max(1, J − 5) ;
- **rappel** s'il reste des factures en attente : le 25 (ou le premier déclenchement jusqu'au 27),
  puis chaque jour du 28 au dernier jour du mois ;
- au plus une notification par jour (une préparation notifiée vaut rappel), jamais de
  validation ni d'émission.

Le journal de la tâche, à côté du profil (`chemins.journal_tache`), sert d'état : la décision
(`actions_du_jour`) est pure et rejouable. `executer_tache` ne lève jamais.

Contrat : contrats des vagues 3 à 5, § 11, avec les § 15 et 16, qui priment.

Lectures retenues (Décidé : choix mineurs, `AGENTS.md` §0, règle du 10/12/2026), là où le contrat se tait :
- `regles` est le dictionnaire de `regles.regles_par_ecole` (clé (école, n° de contrat)) : le code
  se lit dans `RegleEcole.ecole` ; une école à cycle « Plus tard » ou mensuelle n'est jamais
  préparée seule ;
- une préparation réussie est un événement `action` de statut « ok » (« échec » sinon), `ecoles`
  nul pour tout le mois ; le jour d'un événement se lit dans son `horodatage` ;
- une notification « partie » est un événement `notification` dont `envoyee` est vrai et dont la
  nature n'est pas « échec » : un échec notifié n'empêche pas le rappel du déclenchement suivant ;
  une préparation notifiée le 25 ou après vaut « rappel du 25 » ;
- une date limite illisible (« 15 à 12 h ») n'est jamais préparée seule : l'école est préparée le
  jour de préparation avec les autres. Avant ce jour (et avant le 25), une notification « date
  limite illisible » part une fois par mois, un jour sans autre notification, **sans code d'école**
  (Décidé : Q-H4 l'emporte sur le « pour <code> » du § 11 ; la notification ne va qu'à Adrian) ; elle
  renvoie à `profil verifier`, qui nomme l'école (onglet et colonne) ; code 3 ;
- le journal de la tâche porte un nom fixe à côté du profil : deux profils d'un même dossier le
  partagent, et chaque entité n'y lit que ses propres événements (ADR001) ;
- les règles du MASTER ne sont lues que si la décision en a besoin (avant le jour de préparation,
  mois non préparé) : un jour sans action ne lit pas la racine pour décider, qui peut être absente ;
- chaque déclenchement rafraîchit d'abord l'export des taux (`refresh_rates_export`, F-67) : il lit le
  MASTER, écrit `_sorties/taux/taux.json` et journalise un événement `export_taux` ; un échec (racine
  absente comprise) est journalisé sans notification et n'empêche jamais le reste de la tâche ;
- les compteurs facultatifs (factures échues de F-25, signalements de F-23) valent 0 s'ils sont
  illisibles : la notification de préparation ou de rappel part quand même ;
- un jour sans action ne télécharge pas l'agenda et ne notifie rien (code 0) ; un jour avec une
  notification rend 3 s'il reste une action à Adrian, 0 sinon (§ 1.6) ;
- `installer` et `desinstaller` sans confirmation lèvent `ValueError` (« validation explicite
  requise ») sans rien lancer ; `etat_tache` hors Windows lève `PlanificationImpossible`.
"""

from __future__ import annotations

import codecs
import getpass
import importlib
import os
import re
import subprocess
import sys
import tempfile
import time
import traceback
import uuid
import xml.etree.ElementTree as ET
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape
from zoneinfo import ZoneInfo

from facturation import chemins, config, journal, master
from facturation.config import Profil
from facturation.fichiers import masquer_secrets
from facturation.regles import RegleEcole, ecoles_du_lot

JOUR_PREPARATION_PAR_DEFAUT = 20      # config.DEFAUTS["lancement"]["jour"] (ADR027)
JOUR_RAPPEL = 25
DEBUT_RAPPELS_QUOTIDIENS = 28
MARGE_DATE_LIMITE_JOURS = 5           # Q-A1
NOM_TACHE = "facturation_auto {entite}"   # à la racine du Planificateur (pas de sous-dossier : droits)
MAX_TENTATIVES_VERROU = 3
DELAI_TENTATIVE_S = 60

PREPARER, RAPPEL = "préparer", "rappel"
OK, ECHEC = "ok", "échec"
ALERTE = "date limite illisible"      # nature de la notification d'une date limite illisible
_DATE_LIMITE_RE = re.compile(r"\s*(\d{1,2})(?:\s+\d{1,2}:\d{2})?\s*")
_MODULE_F23 = "facturation.apres_emission"
try:  # page de code de la console (cp850 en français) ; « oem » n'existe que sous Windows
    codecs.lookup("oem")
    _CODEC_CONSOLE = "oem"
except LookupError:
    _CODEC_CONSOLE = "cp850"


class PlanificationImpossible(RuntimeError):
    """La tâche planifiée ne peut pas être installée, supprimée ou lue (hors Windows, refus de Windows)."""


@dataclass(frozen=True)
class Action:
    nature: str                 # "préparer" | "rappel"
    mois: str
    motif: str                  # "jour de préparation" | "rattrapage" | "date limite de <ECOLE> le JJ/MM" | "rappel du 25" | "rappel quotidien"
    ecoles: tuple[str, ...] | None


@dataclass(frozen=True)
class ResultatTache:
    execution: str
    debut: datetime
    fin: datetime
    actions: tuple[Action, ...]
    notifications: tuple[str, ...]
    code: int
    erreur: str | None


# ──────────────────────────────────────────────────────────────────────
# Décision du jour (pure)
# ──────────────────────────────────────────────────────────────────────


def _jour(evenement: Mapping[str, Any]) -> date | None:
    try:
        return datetime.fromisoformat(str(evenement["horodatage"])).date()
    except (KeyError, ValueError):
        return None


def _cycle_du_lot(regle: RegleEcole) -> bool:
    return regle.rythme.strip().casefold() == "cycle" and bool(ecoles_du_lot([regle]))


def _jour_limite(regle: RegleEcole) -> int | None:
    """Jour J d'une école à cycle du lot 1 dont la date limite se lit « 18 » ou « 18 12:00 »."""
    if not _cycle_du_lot(regle):
        return None
    trouve = _DATE_LIMITE_RE.fullmatch(regle.date_limite or "")
    return int(trouve.group(1)) if trouve and 1 <= int(trouve.group(1)) <= 31 else None


def dates_illisibles(regles: Mapping[Any, RegleEcole]) -> list[str]:
    """Codes (triés) des écoles à cycle du lot 1 dont la `Date limite d'envoi`, renseignée, ne se lit
    pas comme un jour (« 18 » ou « 18 12:00 ») : elles ne sont pas préparées en avance."""
    return sorted({r.ecole for r in regles.values()
                   if (r.date_limite or "").strip() and _cycle_du_lot(r) and _jour_limite(r) is None})


def dates_absentes(regles: Mapping[Any, RegleEcole]) -> list[str]:
    """Codes (triés) des écoles à cycle du lot 1 dont aucune ligne à cycle du lot ne porte de `Date limite
    d'envoi` (la seule que lit la tâche, `_jour_limite`) : elles ne sont pas préparées en avance, mais le jour
    de préparation, avec les autres (F-26b)."""
    cycles = [r for r in regles.values() if _cycle_du_lot(r)]
    return sorted({r.ecole for r in cycles} - {r.ecole for r in cycles if (r.date_limite or "").strip()})


def actions_du_jour(*, aujourd_hui: date, jour_preparation: int, journal: Sequence[Mapping[str, Any]],
                    regles: Mapping[Any, RegleEcole], en_attente: Callable[[str], int]) -> list[Action]:
    """Actions de la tâche ce jour-là ; le journal de la tâche sert d'état (fonction idempotente).

    `en_attente(mois)` n'est appelé que les jours où un rappel est possible.
    """
    mois = f"{aujourd_hui.year}-{aujourd_hui.month:02d}"
    tout_prepare, ecoles_preparees, notifie, rappel_parti = False, set(), False, False
    for e in journal:
        jour = _jour(e)
        if e.get("type") == "action" and e.get("nature") == PREPARER and e.get("mois") == mois and e.get("statut") == OK:
            if e.get("ecoles") is None:
                tout_prepare = True
            else:
                ecoles_preparees.update(e["ecoles"])
        elif e.get("type") == "notification" and e.get("envoyee") is True and e.get("nature") != ECHEC and jour:
            notifie = notifie or jour == aujourd_hui
            rappel_parti = rappel_parti or (jour.strftime("%Y-%m") == mois and jour.day >= JOUR_RAPPEL)

    if aujourd_hui.day >= jour_preparation and not tout_prepare:
        motif = "jour de préparation" if aujourd_hui.day == jour_preparation else "rattrapage"
        return [Action(PREPARER, mois, motif, None)]

    actions = []
    if not tout_prepare:
        limites: dict[str, int] = {}
        for regle in regles.values():
            j = _jour_limite(regle)
            if j is not None:
                limites[regle.ecole] = min(j, limites.get(regle.ecole, j))
        for ecole, j in sorted(limites.items()):
            if ecole not in ecoles_preparees and aujourd_hui.day >= max(1, j - MARGE_DATE_LIMITE_JOURS):
                actions.append(Action(PREPARER, mois, f"date limite de {ecole} le {j:02d}/{aujourd_hui.month:02d}",
                                      (ecole,)))
    if actions or notifie or aujourd_hui.day < JOUR_RAPPEL:
        return actions
    if aujourd_hui.day < DEBUT_RAPPELS_QUOTIDIENS:
        motif = None if rappel_parti else "rappel du 25"
    else:
        motif = "rappel quotidien"
    if motif and en_attente(mois) > 0:
        return [Action(RAPPEL, mois, motif, None)]
    return []


def _illisibles_a_signaler(*, aujourd_hui: date, jour_preparation: int, journal: Sequence[Mapping[str, Any]],
                           regles: Mapping[Any, RegleEcole]) -> list[str]:
    """Écoles à date limite illisible à signaler ce jour-là : avant la préparation et le 25, une fois
    par mois, un jour où aucune autre notification n'est partie."""
    if aujourd_hui.day >= min(jour_preparation, JOUR_RAPPEL):
        return []
    mois = f"{aujourd_hui:%Y-%m}"
    for e in journal:
        jour = _jour(e)
        if e.get("type") == "notification" and e.get("envoyee") is True and jour and (
                (jour == aujourd_hui and e.get("nature") != ECHEC)
                or (e.get("nature") == ALERTE and f"{jour:%Y-%m}" == mois)):
            return []
    return dates_illisibles(regles)


class _ReglesDuMaster(Mapping):
    """Règles du MASTER lues au premier accès : un jour où la décision s'en passe, la racine (peut-être
    absente : lecteur Drive pas encore monté) n'est pas lue."""

    def __init__(self, profil: Profil) -> None:
        self._profil, self._regles = profil, None

    def _lire(self) -> dict:
        if self._regles is None:
            from facturation import regles as regles_facturation

            self._regles = regles_facturation.regles_par_ecole(master.lire_master(self._profil.master).regles_facturation)
        return self._regles

    def __getitem__(self, cle):
        return self._lire()[cle]

    def __iter__(self):
        return iter(self._lire())

    def __len__(self) -> int:
        return len(self._lire())


def _prevu(profil: Profil, aujourd_hui: date) -> tuple[list[Action], list[str]]:
    """(actions du jour, écoles à date limite illisible à signaler) de l'entité du profil."""
    from facturation import validation

    # Deux profils d'un même dossier partagent le journal de la tâche : chacun n'y lit que son entité.
    evenements = [e for e in journal.lire_evenements(chemins.journal_tache(profil.chemin))
                  if e.get("entite") == profil.entite]
    regles = _ReglesDuMaster(profil)
    actions = actions_du_jour(
        aujourd_hui=aujourd_hui, jour_preparation=profil.lancement_jour, journal=evenements, regles=regles,
        en_attente=lambda mois: validation.reste_a_valider(profil, mois).en_attente,
    )
    if actions:
        return actions, []
    return actions, _illisibles_a_signaler(aujourd_hui=aujourd_hui, jour_preparation=profil.lancement_jour,
                                           journal=evenements, regles=regles)


def actions_prevues(profil: Profil, *, aujourd_hui: date) -> list[Action]:
    """`actions_du_jour` sur le journal de la tâche (événements de l'entité seulement), les règles du
    MASTER et la préparation du mois, lus seulement si la décision en a besoin.

    Lecture seule. Raises: les erreurs de lecture du MASTER (introuvable, illisible, règles).
    """
    return _prevu(profil, aujourd_hui)[0]


# ──────────────────────────────────────────────────────────────────────
# Exécution de la tâche (ne lève jamais)
# ──────────────────────────────────────────────────────────────────────


def _module_facultatif(nom: str):
    """Le module, ou None s'il n'est pas installé (F-23 et F-25 se branchent sans dépendance)."""
    try:
        return importlib.import_module(nom)
    except ModuleNotFoundError as exc:
        if exc.name == nom:
            return None
        raise


def _compte(lire: Callable[[], Sequence[Any]]) -> int:
    """Compteur facultatif (F-23, F-25) : 0 s'il est illisible ; la notification part quand même."""
    try:
        return len(lire())
    except Exception:  # noqa: BLE001 — un compteur d'appoint ne fait jamais échouer la tâche
        return 0


def _preparer(profil: Profil, mois: str, *, contenu: bytes, ecoles: Sequence[str] | None, maintenant: datetime,
              attendre: Callable[[float], None]) -> None:
    """`lancer_preparation`, avec jusqu'à 3 nouvelles tentatives si le MASTER est verrouillé (émission en cours)."""
    from facturation import preparation

    for tentative in range(MAX_TENTATIVES_VERROU + 1):
        try:
            preparation.lancer_preparation(profil, mois, contenu_ics=contenu, ecoles=ecoles, maintenant=maintenant)
            return
        except preparation.PreparationImpossible as exc:
            if tentative == MAX_TENTATIVES_VERROU or not isinstance(exc.__cause__, master.MasterVerrouille):
                raise
            attendre(DELAI_TENTATIVE_S)


def _derouler(profil: Profil, *, maintenant: datetime, contenu_ics: bytes | None, attendre: Callable[[float], None],
              actions: list[Action], noter: Callable[..., None], avertir: Callable[[str, str, str], None]) -> int:
    from facturation import agenda, notification, validation

    prevues, illisibles = _prevu(profil, maintenant.date())
    actions += prevues
    if illisibles:  # seulement un jour sans action
        avertir(ALERTE, *notification.texte_date_limite_illisible(len(illisibles), jour=profil.lancement_jour))
        return 3
    if not actions:
        return 0
    contenu = contenu_ics
    for action in actions:
        try:
            if contenu is None:  # téléchargé une seule fois, et seulement un jour avec une action
                contenu = agenda.telecharger_ics(profil)
            # Un rappel rafraîchit d'abord la préparation du mois (Q-H1) ; les brouillons engagés restent intacts.
            _preparer(profil, action.mois, contenu=contenu, ecoles=action.ecoles, maintenant=maintenant,
                      attendre=attendre)
        except BaseException as exc:
            noter("action", nature=action.nature, mois=action.mois, motif=action.motif,
                  ecoles=None if action.ecoles is None else list(action.ecoles), statut=ECHEC,
                  erreur=masquer_secrets(str(exc)) or type(exc).__name__)
            raise
        noter("action", nature=action.nature, mois=action.mois, motif=action.motif,
              ecoles=None if action.ecoles is None else list(action.ecoles), statut=OK, erreur=None)

    f23 = _module_facultatif(_MODULE_F23)
    if f23 is not None and any(a.nature == PREPARER for a in actions):
        f23.lancer_recontrole(profil, contenu_ics=contenu, maintenant=maintenant)
    mois = actions[0].mois
    reste = validation.reste_a_valider(profil, mois)
    registre = _module_facultatif("facturation.registre")
    echues = signalements = 0
    if registre is not None:
        echues = _compte(lambda: registre.echues(registre.lire_registre(master.lire_master(profil.master)),
                                                 aujourd_hui=maintenant.date()))
    if f23 is not None:
        signalements = _compte(lambda: f23.signalements_ouverts(profil))
    titre, message = notification.texte_notification(actions[0], reste=reste, echues=echues, signalements=signalements)
    avertir(actions[0].nature, titre, message)
    return 3 if reste.en_attente or reste.a_classer or echues or signalements else 0


def refresh_rates_export(profil: Profil, *, now: datetime, noter: Callable[..., None]) -> bool:
    """Rafraîchit `_sorties/taux/taux.json` (F-67) et journalise un événement `export_taux`.

    Étape de chaque déclenchement, avant la décision du jour : elle ne lève jamais et ne notifie
    rien ; un échec (racine absente, MASTER ouvert ou illisible, `Tarifs` ignoré) est journalisé
    avec son message et laisse le reste de la tâche se dérouler. Rend vrai si le fichier est écrit.
    """
    from facturation import rates

    try:
        fichier, export = rates.refresh_export(profil, now=now)
    except Exception as exc:  # noqa: BLE001 — l'export des taux n'empêche jamais la tâche
        noter("export_taux", statut=ECHEC, fichier=None, nb_taux=None,
              erreur=masquer_secrets(str(exc)) or type(exc).__name__)
        return False
    noter("export_taux", statut=OK, fichier=str(fichier), nb_taux=len(export.rates),
          erreur=f"{export.unreadable} taux illisible(s)" if export.unreadable else None)
    return True


def executer_tache(profil_chemin: Path | None = None, *, maintenant: datetime | None = None,
                   notifier: Callable[[str, str], bool] | None = None,
                   attendre: Callable[[float], None] = time.sleep,
                   contenu_ics: bytes | None = None) -> ResultatTache:
    """Une exécution de la tâche planifiée : décide, prépare ou rappelle, notifie, journalise.

    Ne lève jamais : toute erreur (même hors de la famille `Exception`) devient l'événement `echec`
    (type, message et trace masqués), la notification d'échec et le code 1. Le journal est toujours
    celui d'à côté du profil, même si le profil est invalide ou la racine absente.
    """
    from facturation import notification

    envoyer = notifier or notification.notifier
    execution = uuid.uuid4().hex[:12]
    debut = maintenant or datetime.now().astimezone()
    chemin_journal = chemins.journal_tache(profil_chemin)
    poste = master.poste_courant()
    contexte: dict[str, Any] = {"entite": None}
    actions: list[Action] = []
    notifications: list[str] = []
    code, erreur = 1, None

    def noter(type_: str, **donnees: Any) -> None:
        try:
            journal.ajouter_evenement(chemin_journal, type_, poste=poste, entite=contexte["entite"],
                                      execution=execution, **donnees)
        except Exception:  # noqa: BLE001 — le journal ne fait jamais échouer la tâche
            pass

    def avertir(nature: str, titre: str, message: str) -> None:
        try:
            envoyee = bool(envoyer(titre, message))
        except Exception:  # noqa: BLE001
            envoyee = False
        notifications.append(f"{titre} — {message}")
        noter("notification", nature=nature, envoyee=envoyee)

    noter("demarrage")
    try:
        try:
            profil = config.charger(profil_chemin)
        except config.ProfilInvalide as exc:
            erreur = f"profil invalide : {masquer_secrets(str(exc))}"
            noter("echec", type_erreur=type(exc).__name__, message=masquer_secrets(str(exc)), trace="")
            avertir(ECHEC, "Facturation — profil invalide", "Voir le journal de la tâche (journal_tache.jsonl, à côté du profil).")
        else:
            contexte["entite"] = profil.entite
            instant = maintenant or datetime.now(ZoneInfo(profil.fuseau))  # `maintenant` reste l'horloge injectée
            refresh_rates_export(profil, now=instant, noter=noter)
            code = _derouler(profil, maintenant=instant, contenu_ics=contenu_ics, attendre=attendre,
                             actions=actions, noter=noter, avertir=avertir)
    except BaseException as exc:  # noqa: BLE001 — la tâche planifiée ne lève jamais
        code, erreur = 1, f"{type(exc).__name__} : {masquer_secrets(str(exc))}"
        noter("echec", type_erreur=type(exc).__name__, message=masquer_secrets(str(exc)),
              trace=masquer_secrets(traceback.format_exc()))
        avertir(ECHEC, *notification.texte_echec())
    finally:
        noter("fin", code=code)
    return ResultatTache(execution=execution, debut=debut, fin=maintenant or datetime.now().astimezone(),
                         actions=tuple(actions), notifications=tuple(notifications), code=code, erreur=erreur)


# ──────────────────────────────────────────────────────────────────────
# Tâche du Planificateur de tâches
# ──────────────────────────────────────────────────────────────────────


def _windows() -> bool:
    return sys.platform == "win32"


def _ligne_de_commande(arguments: Sequence[str]) -> str:
    """Arguments d'une ligne de commande Windows : tout argument autre qu'un mot simple entre guillemets."""
    return " ".join(a if re.fullmatch(r"[\w.-]+", a) else f'"{a}"' for a in map(str, arguments))


def xml_tache(*, executable: Path, arguments: Sequence[str], dossier: Path, heure: str, utilisateur: str,
              ouverture_session: bool = True) -> str:
    """XML de tâche du Planificateur (version 1.2), déterministe : principal `InteractiveToken`
    (aucun mot de passe stocké), déclencheur quotidien à `heure`, et, avec `ouverture_session`, un
    déclencheur à l'ouverture de session de `utilisateur` (délai de 2 minutes)."""
    session = f"""
    <LogonTrigger>
      <Enabled>true</Enabled>
      <UserId>{escape(utilisateur)}</UserId>
      <Delay>PT2M</Delay>
    </LogonTrigger>""" if ouverture_session else ""
    return f"""<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo>
    <Description>Préparation des factures le 20 et rappels de validation (facturation_auto, F-20)</Description>
  </RegistrationInfo>
  <Triggers>
    <CalendarTrigger>
      <StartBoundary>2026-01-01T{escape(heure)}:00</StartBoundary>
      <Enabled>true</Enabled>
      <ScheduleByDay>
        <DaysInterval>1</DaysInterval>
      </ScheduleByDay>
    </CalendarTrigger>{session}
  </Triggers>
  <Principals>
    <Principal id="Author">
      <UserId>{escape(utilisateur)}</UserId>
      <LogonType>InteractiveToken</LogonType>
      <RunLevel>LeastPrivilege</RunLevel>
    </Principal>
  </Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <StartWhenAvailable>true</StartWhenAvailable>
    <Enabled>true</Enabled>
    <WakeToRun>false</WakeToRun>
    <ExecutionTimeLimit>PT30M</ExecutionTimeLimit>
  </Settings>
  <Actions Context="Author">
    <Exec>
      <Command>{escape(str(executable))}</Command>
      <Arguments>{escape(_ligne_de_commande(arguments))}</Arguments>
      <WorkingDirectory>{escape(str(dossier))}</WorkingDirectory>
    </Exec>
  </Actions>
</Task>
"""


def _nom(profil: Profil) -> str:
    return NOM_TACHE.format(entite=profil.entite)


def _interpreteur() -> Path:
    """`pythonw.exe` voisin de `sys.executable` (aucune console), sinon `python.exe`."""
    sans_console = Path(sys.executable).with_name("pythonw.exe")
    return sans_console if sans_console.is_file() else Path(sys.executable).with_name("python.exe")


def _arguments(profil: Profil) -> list[str]:
    return ["-m", "facturation", "tache", "executer", "--profil", str(Path(profil.chemin).absolute())]


def _utilisateur() -> str:
    domaine = os.environ.get("USERDOMAIN")
    return f"{domaine}\\{getpass.getuser()}" if domaine else getpass.getuser()


def _schtasks(lancer: Callable[..., subprocess.CompletedProcess], *arguments: str) -> tuple[int, str]:
    """(code, sorties standard et d'erreur) de `schtasks <arguments>`.

    Raises:
        PlanificationImpossible: `schtasks` n'a pas répondu dans le délai.
    """
    try:
        r = lancer(["schtasks", *arguments], capture_output=True, encoding=_CODEC_CONSOLE, errors="replace",
                   timeout=60)
    except subprocess.TimeoutExpired as exc:
        raise PlanificationImpossible(
            f"schtasks {arguments[0]} n'a pas répondu en {exc.timeout:g} s : réessayez dans un moment") from exc
    sorties = [s if isinstance(s, str) else (s or b"").decode(_CODEC_CONSOLE, errors="replace")
               for s in (r.stdout, r.stderr)]
    return r.returncode, "\n".join(s.strip() for s in sorties if s and s.strip())


def apercu_installation(profil: Profil, *, executable: Path | None = None) -> str:
    """Aperçu de la tâche à installer : nom, heure, déclencheurs et commande."""
    executable = executable or _interpreteur()
    return "\n".join((
        f"Tâche planifiée « {_nom(profil)} » (Planificateur de tâches Windows, session ouverte, aucun mot de passe) :",
        f"  déclencheurs : chaque jour à {profil.lancement_heure}, et à l'ouverture de session (après 2 minutes)",
        f"  rattrapage : au démarrage suivant si le PC était éteint (StartWhenAvailable)",
        f"  commande : {executable} {_ligne_de_commande(_arguments(profil))}",
        f"  dossier : {Path(profil.chemin).absolute().parent}",
    ))


def installer(profil: Profil, *, confirme: bool, executable: Path | None = None,
              lancer: Callable[..., subprocess.CompletedProcess] = subprocess.run) -> str:
    """Installe (ou remplace) la tâche planifiée de l'entité ; rend le compte rendu à afficher.

    Raises:
        PlanificationImpossible: hors Windows, refus de `schtasks`, ou tâche introuvable après
            installation ; le message cite l'erreur de Windows.
        ValueError: `confirme` faux (validation explicite requise) ; rien n'est lancé.
    """
    if not _windows():
        raise PlanificationImpossible("planification réservée à Windows (Planificateur de tâches)")
    executable = executable or _interpreteur()
    apercu = apercu_installation(profil, executable=executable)
    if confirme is not True:
        raise ValueError(f"validation explicite requise : aucune tâche installée.\n{apercu}")
    nom = _nom(profil)
    options = dict(executable=executable, arguments=_arguments(profil), dossier=Path(profil.chemin).absolute().parent,
                   heure=profil.lancement_heure, utilisateur=_utilisateur())

    def creer(ouverture_session: bool) -> tuple[int, str]:
        descripteur, fichier = tempfile.mkstemp(prefix="facturation_tache_", suffix=".xml")
        os.close(descripteur)
        try:
            Path(fichier).write_text(xml_tache(**options, ouverture_session=ouverture_session), encoding="utf-16")
            return _schtasks(lancer, "/Create", "/TN", nom, "/XML", fichier, "/F")
        finally:
            Path(fichier).unlink(missing_ok=True)

    declencheurs = [f"chaque jour à {profil.lancement_heure}", "ouverture de session"]
    avertissement = ""
    code, sortie = creer(True)
    if code != 0 and re.search(r"acc[eè]s refus|access is denied", sortie, re.IGNORECASE):
        declencheurs = declencheurs[:1]
        avertissement = ("\nAttention : Windows a refusé le déclencheur à l'ouverture de session ; la tâche n'a que "
                         "le déclencheur quotidien, et le rattrapage est assuré par StartWhenAvailable.")
        code, sortie = creer(False)
    if code != 0:
        raise PlanificationImpossible(f"schtasks a refusé la tâche « {nom} » : {sortie or f'code {code}'}")
    code, sortie = _schtasks(lancer, "/Query", "/TN", nom, "/XML")
    if code != 0:
        raise PlanificationImpossible(f"tâche « {nom} » introuvable après l'installation : {sortie or f'code {code}'}")
    journal.ajouter_evenement(chemins.journal_tache(profil.chemin), "installation", poste=master.poste_courant(),
                              entite=profil.entite, nom=nom, declencheurs=declencheurs)
    return f"{apercu}\nTâche « {nom} » installée ({', '.join(declencheurs)}).{avertissement}"


def desinstaller(profil: Profil, *, confirme: bool,
                 lancer: Callable[..., subprocess.CompletedProcess] = subprocess.run) -> None:
    """Supprime la tâche planifiée de l'entité (`schtasks /Delete /TN <nom> /F`).

    Raises:
        PlanificationImpossible: hors Windows, ou refus de `schtasks` (le message cite l'erreur).
        ValueError: `confirme` faux (validation explicite requise) ; rien n'est lancé.
    """
    if not _windows():
        raise PlanificationImpossible("planification réservée à Windows (Planificateur de tâches)")
    if confirme is not True:
        raise ValueError(f"validation explicite requise : la tâche « {_nom(profil)} » reste en place")
    code, sortie = _schtasks(lancer, "/Delete", "/TN", _nom(profil), "/F")
    if code != 0:
        raise PlanificationImpossible(f"suppression de la tâche « {_nom(profil)} » refusée : {sortie or f'code {code}'}")


def _texte_de(racine: ET.Element, nom: str) -> str:
    """Texte du premier élément de ce nom, quel que soit l'espace de noms ; "" s'il n'y en a pas."""
    trouve = next((e for e in racine.iter() if e.tag.rsplit("}", 1)[-1] == nom), None)
    return (trouve.text or "").strip() if trouve is not None else ""


def etat_tache(profil: Profil, *, lancer: Callable[..., subprocess.CompletedProcess] = subprocess.run) -> dict[str, str]:
    """État de la tâche de l'entité : présence, heure, commande, existence de l'interpréteur.

    Raises:
        PlanificationImpossible: hors Windows.
    """
    if not _windows():
        raise PlanificationImpossible("planification réservée à Windows (Planificateur de tâches)")
    nom = _nom(profil)
    code, sortie = _schtasks(lancer, "/Query", "/TN", nom, "/XML")
    if code != 0:
        # La réponse du Planificateur suit la langue de Windows (anglais sur un poste anglais) : jamais recopiée.
        return {"tâche": nom, "présente": "non",
                "détail": f"introuvable dans le Planificateur de tâches (code {code}) : installez-la avec "
                          "`facturation tache installer`"}
    try:
        racine = ET.fromstring(sortie.strip())
    except ET.ParseError as exc:
        return {"tâche": nom, "présente": "oui", "détail": f"définition illisible : {exc}"}
    interpreteur = _texte_de(racine, "Command")
    debut = _texte_de(racine, "StartBoundary")
    return {
        "tâche": nom,
        "présente": "oui",
        "heure": debut[11:16] if len(debut) >= 16 else "inconnue",
        "ouverture de session": "oui" if any(e.tag.endswith("LogonTrigger") for e in racine.iter()) else "non",
        "commande": f"{interpreteur} {_texte_de(racine, 'Arguments')}".strip(),
        "interpréteur": interpreteur,
        "interpréteur trouvé": "oui" if interpreteur and Path(interpreteur).is_file() else "non",
    }
