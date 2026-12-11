"""Préparation planifiée et notifications Windows : exécution, installation et commande `facturation tache`
(F-20 ; banque de tests : T-PLA-01, T-PLA-03, T-PLA-04, T-PLA-06, T-PLA-07, la part « exécution » de
T-PLA-09, T-PLA-10 et T-PLA-11, plus `etat_tache` et les points d'ATTENTION de `profil verifier` sur la
tâche ; T-PLA-12 à T-PLA-18 : constats de revue).

Tests d'acceptation écrits avant l'implémentation : chaque test importe `facturation.planification` (ou
`facturation.cli`) lui-même, pour que l'absence du module fasse échouer les tests sans bloquer la
collecte des autres. Racine de données, MASTER et profil fictifs créés dans `tmp_path`, hors de tout dépôt
(jeu de F-16a, `tests.aide_preparation`). Aucun effet sur le système pendant pytest :
- `schtasks` et `powershell` ne sont jamais lancés : `lancer` est un factice, et une garde remplace le
  `lancer` par défaut de `notifier`, `installer`, `desinstaller` et `etat_tache` ;
- `notifier` est un faux, `attendre` aussi (aucune vraie attente de 60 s) ;
- l'agenda est un contenu .ics fictif injecté (`contenu_ics`) ou rendu par un téléchargement remplacé ;
  toute connexion réseau est refusée et notée ;
- F-23 (`facturation.apres_emission`, développé en parallèle) est absent par défaut, ou remplacé par un
  module factice qui suit les signatures du § 10 (`lancer_recontrole`, `signalements_ouverts`).

Contrat (contrats des vagues 3 à 5, § 11, avec les § 15 et 16, qui priment) :
- `executer_tache` ne lève jamais : journal à côté du profil (`chemins.journal_tache`), même si le profil
  est invalide ou la racine absente, premier événement `demarrage`, dernier `fin` avec le code ; profil
  invalide → `echec`, « Facturation — profil invalide : voir le journal », code 1 ; agenda téléchargé une
  seule fois ; préparer : `lancer_preparation(profil, M, contenu_ics=…, ecoles=…)`, et sur `MasterVerrouille`
  jusqu'à 3 nouvelles tentatives espacées de 60 s, puis échec ; ensuite `lancer_recontrole` si F-23 est là ;
  rappel : la préparation de M est d'abord rafraîchie ; puis `reste_a_valider`, `echues` (F-25),
  `signalements_ouverts` (F-23), `texte_notification`, `notifier` ; `except BaseException` → `echec`
  (type, message et trace masqués), `texte_echec()`, code 1 ; jamais de validation ni d'émission ;
- `installer` : Windows seulement, sinon `PlanificationImpossible` ; aperçu, puis confirmation exigée ;
  XML en UTF-16 dans un fichier temporaire, `schtasks /Create /TN <nom> /XML <fichier> /F` ; accès refusé
  au déclencheur d'ouverture de session → nouvel essai sans lui, avertissement « rattrapage assuré par
  StartWhenAvailable » ; vérification `schtasks /Query /TN <nom> /XML`, événement `installation` ;
  `desinstaller` : `schtasks /Delete /TN <nom> /F` ; `etat_tache` : présence, heure, commande,
  existence de l'interpréteur ;
- `profil verifier` : ATTENTION si la tâche est absente, ou si elle pointe vers un interpréteur
  introuvable (Windows) ;
- `facturation tache installer|desinstaller [--oui]`, `tache etat`, `tache executer [--simuler --date
  JJ/MM/AAAA]` ; `--simuler` affiche les actions sans rien exécuter, notifier ni journaliser.

Lectures retenues (`💡 [proposé — à valider]`) :
- l'heure des événements est celle de `journal.ajouter_evenement` : les tests qui simulent plusieurs jours
  règlent cette horloge sur `maintenant`, comme sur le poste, où les deux sont la même horloge ;
- un jour sans action ne télécharge pas l'agenda et ne notifie rien (code 0) ; un jour avec une
  notification rend 0 ou 3 (§ 1.6), jamais 1 ;
- F-23 est importé au moment de l'exécution, comme dans `preparation.sections_annexes` ; il reçoit le
  contenu de l'agenda déjà téléchargé ;
- `installer` et `desinstaller` sans confirmation ne lancent rien (ils peuvent lever `ValueError`
  « validation explicite requise », comme le registre, ou `PlanificationImpossible`) ; un refus de
  `schtasks` autre que l'accès refusé, ou une vérification `/Query` en échec, lève
  `PlanificationImpossible` qui cite l'erreur, sans événement `installation` ;
- les sorties factices de `schtasks` sont du texte quand l'appel en demande, sinon des octets cp850
  (page de code de la console française) ;
- la plateforme se lit dans `sys.platform`, comme dans `config.py` et `verification.py`.
"""

from __future__ import annotations

import codecs
import importlib
import json
import platform
import re
import socket
import subprocess
import sys
import types
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

import facturation
from facturation import chemins, config, journal
from tests import aide_preparation as aide
from tests.aide_emission import patcher_partout

pytestmark = pytest.mark.integration

PARIS = ZoneInfo("Europe/Paris")
M = "2026-12"
NOM = "facturation_auto ROSARI"
_ICS = object()  # contenu .ics fictif standard


def pla():
    return importlib.import_module("facturation.planification")


def cli():
    return importlib.import_module("facturation.cli")


# ──────────────────────────────────────────────────────────────────────
# Données fictives
# ──────────────────────────────────────────────────────────────────────


def _profil(tmp_path: Path, racine: Path, *, jour: int = 20, entite: str = "ROSARI") -> config.Profil:
    """Profil fictif hors de la racine ; une espace dans le chemin (le chemin doit être entre guillemets)."""
    dossier = tmp_path / "Personne Fictive" / f"facturation_{entite}"
    dossier.mkdir(parents=True, exist_ok=True)
    chemin = dossier / "profil.toml"
    chemin.write_text(
        f'[utilisateur]\nnom = "Personne Fictive"\nentite = "{entite}"\n\n'
        f'[donnees]\nracine = "{racine.as_posix()}"\n\n'
        f'[lancement]\njour = {jour}\nheure = "16:00"\n',
        encoding="utf-8",
    )
    return config.charger(chemin)


def _installer(tmp_path: Path, *, jour: int = 20, **surcharges) -> config.Profil:
    racine = tmp_path / "donnees"
    aide.master_standard(racine, **surcharges)
    return _profil(tmp_path, racine, jour=jour)


def _a(jour: date, heure: int = 16) -> datetime:
    return datetime(jour.year, jour.month, jour.day, heure, 0, tzinfo=PARIS)


def _horloge(monkeypatch, instant: datetime) -> None:
    """Règle l'horloge du journal sur l'instant simulé (horodatage des événements)."""

    class Horloge(datetime):
        @classmethod
        def now(cls, tz=None):
            return instant if tz is None else instant.astimezone(tz)

    monkeypatch.setattr(journal, "datetime", Horloge)


class _Notifications:
    """`notifier` factice : garde (titre, message) et rend la valeur demandée."""

    def __init__(self, envoyee: bool = True) -> None:
        self.envoyee = envoyee
        self.appels: list[tuple[str, str]] = []

    def __call__(self, titre: str, message: str) -> bool:
        self.appels.append((titre, message))
        return self.envoyee

    @property
    def textes(self) -> list[str]:
        return [f"{titre}\n{message}" for titre, message in self.appels]


def _executer(monkeypatch, p: config.Profil, jour: date, *, heure: int = 16, notifications=None,
              attentes: list | None = None, contenu_ics=_ICS):
    _horloge(monkeypatch, _a(jour, heure))
    return pla().executer_tache(
        p.chemin, maintenant=_a(jour, heure),
        notifier=notifications if notifications is not None else _Notifications(),
        attendre=(attentes if attentes is not None else []).append,
        contenu_ics=aide.ics() if contenu_ics is _ICS else contenu_ics,
    )


def _evenements(chemin_profil: Path) -> list[dict]:
    return journal.lire_evenements(chemins.journal_tache(chemin_profil))


def _types(evenements) -> list[str]:
    return [e["type"] for e in evenements]


def _actions(resultat) -> list[tuple]:
    return [(a.nature, a.mois, a.motif, None if a.ecoles is None else tuple(a.ecoles)) for a in resultat.actions]


_MONTANT = re.compile(r"€|\d+[,.]\d{2}\b|\b111\b|\b270\b")


def _sans_montant_ni_code(texte: str) -> None:
    """Aucun montant ni code d'école (écran de verrouillage, Q-H4)."""
    assert not _MONTANT.search(texte), texte
    assert [code for code in ("ABC", "ECO", "FUT", "SRG") if code in texte] == [], texte


# ──────────────────────────────────────────────────────────────────────
# Remplacements : agenda, préparation, F-23, schtasks
# ──────────────────────────────────────────────────────────────────────


def _charger_liaisons() -> None:
    """Charge planification (et la commande `tache`, si elle existe) pour que `patcher_partout` voie
    leurs liaisons."""
    pla()
    try:
        importlib.import_module("facturation.commandes.tache")
    except ModuleNotFoundError as exc:
        if exc.name != "facturation.commandes.tache":
            raise


def _agenda_telecharge(monkeypatch, *, contenu: bytes | None = None, exception: BaseException | None = None):
    """Remplace `agenda.telecharger_ics` ; rend la liste des appels."""
    from facturation import agenda

    appels: list[str] = []

    def telecharger(profil, *args, **kwargs):
        appels.append(profil.entite)
        if exception is not None:
            raise exception
        return contenu if contenu is not None else aide.ics()

    _charger_liaisons()
    patcher_partout(monkeypatch, agenda, "telecharger_ics", telecharger)
    return appels


def _espionner_preparation(monkeypatch, effet=None):
    """Remplace `preparation.lancer_preparation` par un espion qui appelle la vraie fonction, ou
    `effet(n, vraie, profil, mois, **kwargs)` ; rend la liste des appels (mois, kwargs)."""
    from facturation import preparation

    vraie = preparation.lancer_preparation
    appels: list[tuple[str, dict]] = []

    def espion(profil, mois, **kwargs):
        appels.append((mois, kwargs))
        if effet is not None:
            return effet(len(appels), vraie, profil, mois, **kwargs)
        return vraie(profil, mois, **kwargs)

    _charger_liaisons()
    patcher_partout(monkeypatch, preparation, "lancer_preparation", espion)
    return appels


def _brancher_f23(monkeypatch, module) -> None:
    """`facturation.apres_emission` absent (None) ou remplacé par un module factice."""
    monkeypatch.setitem(sys.modules, "facturation.apres_emission", module)
    if module is None:
        monkeypatch.delattr(facturation, "apres_emission", raising=False)
    else:
        monkeypatch.setattr(facturation, "apres_emission", module, raising=False)
    planification = sys.modules.get("facturation.planification")
    if planification is not None:
        for nom in ("apres_emission", "lancer_recontrole", "signalements_ouverts"):
            if hasattr(planification, nom):
                valeur = module if nom == "apres_emission" else getattr(module, nom, None)
                monkeypatch.setattr(planification, nom, valeur)


def _f23(signalements: int = 0):
    """Module F-23 factice (signatures du § 10) ; rend (module, appels)."""
    appels: list[tuple] = []
    module = types.ModuleType("facturation.apres_emission")

    def lancer_recontrole(profil, *, du=None, au=None, contenu_ics=None, maintenant=None):
        appels.append(("recontrole", profil.entite, contenu_ics))
        return []

    def signalements_ouverts(profil):
        appels.append(("ouverts", profil.entite, None))
        return [SimpleNamespace(id=f"sig{i}") for i in range(signalements)]

    module.lancer_recontrole = lancer_recontrole
    module.signalements_ouverts = signalements_ouverts
    return module, appels


def _brancher_lancer(monkeypatch, nom: str, lancer) -> None:
    """Remplace le `lancer` par défaut de `planification.<nom>` (ou de `notification.notifier`)."""
    module = importlib.import_module("facturation.notification" if nom == "notifier" else "facturation.planification")
    fonction = getattr(module, nom)
    assert "lancer" in (fonction.__kwdefaults__ or {}), f"{nom} : `lancer` attendu en argument nommé"
    monkeypatch.setitem(fonction.__kwdefaults__, "lancer", lancer)


@pytest.fixture(autouse=True)
def sans_systeme(monkeypatch):
    """Aucun processus lancé, aucune connexion réseau ; F-23 absent par défaut."""
    connexions: list = []
    lancements: list = []

    def connecter(self, adresse):
        connexions.append(adresse)
        raise OSError("accès réseau interdit pendant les tests")

    def garde(*args, **kwargs):
        lancements.append(args[0] if args else kwargs.get("args"))
        raise AssertionError("processus lancé pendant les tests")

    monkeypatch.setattr(socket.socket, "connect", connecter)
    _brancher_f23(monkeypatch, None)
    for nom_module, noms in (("facturation.notification", ("notifier",)),
                             ("facturation.planification", ("installer", "desinstaller", "etat_tache"))):
        try:
            module = importlib.import_module(nom_module)
        except ModuleNotFoundError as exc:
            if exc.name != nom_module:
                raise
            continue
        for nom in noms:
            fonction = getattr(module, nom, None)
            if "lancer" in (getattr(fonction, "__kwdefaults__", None) or {}):
                monkeypatch.setitem(fonction.__kwdefaults__, "lancer", garde)
    return SimpleNamespace(connexions=connexions, lancements=lancements)


@pytest.fixture
def windows(monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(platform, "system", lambda: "Windows")
    # Windows simulé sur une machine Linux : `shutil.which` de Python 3.12 lit alors `_winapi`, absent hors de
    # Windows. La recherche de LibreOffice, sans rapport avec la planification, est donc neutralisée.
    from facturation import verification

    monkeypatch.setattr(verification, "trouver_libreoffice", lambda: None)


class _Schtasks:
    """`subprocess.run` factice pour `schtasks` : garde chaque commande et le XML de chaque `/Create`.

    `creer` : issue de chaque `/Create`, dans l'ordre (« ok », « refus » = accès refusé, « erreur ») ;
    `requete` : code de `/Query`, dont la sortie est `xml_requete`."""

    REFUS = "ERREUR : Accès refusé.\r\n"
    ERREUR = "ERREUR : argument fictif incorrect.\r\n"

    def __init__(self, *, creer=("ok",), requete: int = 0, xml_requete: str = "", supprimer: int = 0) -> None:
        self.creer = list(creer)
        self.requete = requete
        self.xml_requete = xml_requete
        self.supprimer = supprimer
        self.appels: list[list[str]] = []
        self.xml_crees: list[tuple[bool, str]] = []

    def __call__(self, *args, **kwargs):
        commande = [str(x) for x in (args[0] if args else kwargs["args"])]
        self.appels.append(commande)
        verbe = commande[1] if len(commande) > 1 else ""
        sortie, erreur, code = "", "", 0
        if verbe == "/Create":
            brut = Path(commande[commande.index("/XML") + 1]).read_bytes()
            self.xml_crees.append((brut[:2] in (codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE), brut.decode("utf-16")))
            issue = self.creer.pop(0) if self.creer else "ok"
            if issue == "refus":
                code, erreur = 1, self.REFUS
            elif issue == "erreur":
                code, erreur = 1, self.ERREUR
            else:
                sortie = "Opération réussie : la tâche planifiée a été créée.\r\n"
        elif verbe == "/Query":
            code = self.requete
            if code:
                erreur = "ERREUR : Le système ne parvient pas à trouver le fichier spécifié.\r\n"
            else:
                sortie = self.xml_requete
        elif verbe == "/Delete":
            code = self.supprimer
        if not any(kwargs.get(cle) for cle in ("text", "universal_newlines", "encoding")):
            sortie, erreur = sortie.encode("cp850"), erreur.encode("cp850")
        return subprocess.CompletedProcess(commande, code, sortie, erreur)

    @property
    def verbes(self) -> list[list[str]]:
        return [commande[1:] for commande in self.appels]


def _nom(element) -> str:
    return element.tag.rsplit("}", 1)[-1]


def _noeuds(racine, nom: str) -> list:
    return [e for e in racine.iter() if _nom(e) == nom]


def _texte_xml(racine, nom: str) -> str:
    (element,) = _noeuds(racine, nom)
    return (element.text or "").strip()


# ──────────────────────────────────────────────────────────────────────
# T-PLA-01 : exécution de la tâche
# ──────────────────────────────────────────────────────────────────────


def test_t_pla_01_le_20_prepare_et_notifie(tmp_path, monkeypatch, sans_systeme):
    """T-PLA-01 — Le 20 : la préparation de décembre est écrite, une notification part (des nombres, le
    mois, la commande, sans montant ni code d'école), et le journal à côté du profil porte `demarrage`,
    `action`, `notification` et `fin`, sous un même identifiant d'exécution."""
    p = _installer(tmp_path)
    notes = _Notifications()
    r = _executer(monkeypatch, p, date(2026, 12, 20), notifications=notes)

    assert r.erreur is None and r.code in (0, 3), r.erreur
    assert _actions(r) == [("préparer", M, "jour de préparation", None)]
    assert (chemins.dossier_mois(p, M) / "preparation.json").is_file()

    assert len(notes.appels) == 1 and len(r.notifications) == 1
    titre, message = notes.appels[0]
    assert "décembre" in message
    assert "2 à valider" in message
    assert re.search(r"\b1 créneaux? à classer", message), message
    assert "facturation valider --mois 2026-12" in message
    _sans_montant_ni_code(f"{titre}\n{message}")

    evenements = _evenements(p.chemin)
    assert evenements[0]["type"] == "demarrage" and evenements[-1]["type"] == "fin"
    assert evenements[-1]["code"] == r.code
    assert {"action", "notification"} <= set(_types(evenements))
    assert {e["execution"] for e in evenements} == {r.execution}
    (action,) = [e for e in evenements if e["type"] == "action"]
    assert (action["nature"], action["mois"], action["motif"], action["ecoles"]) == (
        "préparer", M, "jour de préparation", None)
    (notification,) = [e for e in evenements if e["type"] == "notification"]
    assert notification["envoyee"] is True
    assert "echec" not in _types(evenements)
    assert sans_systeme.connexions == [] and sans_systeme.lancements == []


def test_t_pla_01_rattrapage_le_23_une_seule_fois(tmp_path, monkeypatch):
    """T-PLA-01 — PC éteint du 20 au 22, démarrage le 23 : préparer (« rattrapage »), une seule fois malgré
    deux déclenchements le même jour ; une seule notification."""
    p = _installer(tmp_path)
    appels = _espionner_preparation(monkeypatch)
    notes = _Notifications()
    r1 = _executer(monkeypatch, p, date(2026, 12, 23), heure=9, notifications=notes)
    r2 = _executer(monkeypatch, p, date(2026, 12, 23), heure=16, notifications=notes)
    assert _actions(r1) == [("préparer", M, "rattrapage", None)]
    assert _actions(r2) == []
    assert [mois for mois, _ in appels] == [M]
    assert len(notes.appels) == 1
    assert r2.code == 0


def test_t_pla_01_le_25_rappel_apres_rafraichissement(tmp_path, monkeypatch):
    """T-PLA-01 — Le 25 avec 2 factures en attente : la préparation de décembre est d'abord rafraîchie,
    puis le « rappel du 25 » part ; un second déclenchement le même jour ne refait rien."""
    p = _installer(tmp_path)
    _executer(monkeypatch, p, date(2026, 12, 20))
    appels = _espionner_preparation(monkeypatch)
    notes = _Notifications()
    r = _executer(monkeypatch, p, date(2026, 12, 25), notifications=notes)
    assert _actions(r) == [("rappel", M, "rappel du 25", None)]
    assert [mois for mois, _ in appels] == [M]
    assert len(notes.appels) == 1 and "2 à valider" in notes.appels[0][1]
    _sans_montant_ni_code(notes.textes[0])

    r2 = _executer(monkeypatch, p, date(2026, 12, 25), heure=18, notifications=notes)
    assert _actions(r2) == []
    assert len(appels) == 1 and len(notes.appels) == 1


def test_t_pla_01_jour_sans_action(tmp_path, monkeypatch):
    """T-PLA-01 — Le 10 (avant le jour de préparation, aucune école à cycle) : ni préparation, ni
    téléchargement de l'agenda, ni notification ; journal `demarrage`, `export_taux` puis `fin`, code 0.

    Attente mise à jour par F-67 : chaque déclenchement rafraîchit l'export des taux, même un jour sans
    action ; l'événement `export_taux` s'insère donc entre `demarrage` et `fin`."""
    p = _installer(tmp_path)
    appels = _espionner_preparation(monkeypatch)
    telechargements = _agenda_telecharge(monkeypatch)
    notes = _Notifications()
    r = _executer(monkeypatch, p, date(2026, 12, 10), notifications=notes, contenu_ics=None)
    assert r.code == 0 and r.erreur is None
    assert _actions(r) == [] and notes.appels == []
    assert appels == [] and telechargements == []
    assert _types(_evenements(p.chemin)) == ["demarrage", "export_taux", "fin"]


# ──────────────────────────────────────────────────────────────────────
# T-PLA-03, T-PLA-04 : échecs
# ──────────────────────────────────────────────────────────────────────

ADRESSE_FICTIVE = "https://calendar.example.invalid/private-0123456789abcdef/basic.ics"


def test_t_pla_03_agenda_indisponible_puis_retente(tmp_path, monkeypatch):
    """T-PLA-03 — Agenda indisponible : événement `echec` sans `https://` dans le fichier (message et trace
    masqués), notification d'échec, code 1 ; au déclenchement suivant, l'agenda revenu, la préparation a
    lieu."""
    from facturation.agenda import AgendaIndisponible

    p = _installer(tmp_path)
    erreur = AgendaIndisponible(f"agenda injoignable ({ADRESSE_FICTIVE}) : délai dépassé")
    telechargements = _agenda_telecharge(monkeypatch, exception=erreur)
    notes = _Notifications()
    r = _executer(monkeypatch, p, date(2026, 12, 20), notifications=notes, contenu_ics=None)

    assert r.code == 1 and r.erreur
    assert "https://" not in r.erreur
    assert telechargements == ["ROSARI"]
    texte = chemins.journal_tache(p.chemin).read_text(encoding="utf-8")
    assert "https://" not in texte and "calendar.example.invalid" not in texte
    evenements = _evenements(p.chemin)
    (echec,) = [e for e in evenements if e["type"] == "echec"]
    assert "agenda" in f"{echec['type_erreur']} {echec['message']}".casefold()
    assert evenements[-1]["type"] == "fin" and evenements[-1]["code"] == 1
    assert len(notes.appels) == 1 and "échec" in notes.textes[0] and "journal" in notes.textes[0]
    assert not (chemins.dossier_mois(p, M) / "preparation.json").exists()

    _agenda_telecharge(monkeypatch)
    r2 = _executer(monkeypatch, p, date(2026, 12, 20), heure=17, notifications=notes, contenu_ics=None)
    assert _actions(r2) == [("préparer", M, "jour de préparation", None)]
    assert r2.code != 1, r2.erreur
    assert (chemins.dossier_mois(p, M) / "preparation.json").is_file()


@pytest.mark.parametrize("cas", ["profil illisible", "profil absent"])
def test_t_pla_04_profil_invalide_journal_a_cote_du_profil(tmp_path, cas):
    """T-PLA-04 — Profil invalide (ou absent) : le journal à côté du profil porte `demarrage`, `echec` et
    `fin` (code 1) ; notification « Facturation — profil invalide : voir le journal » ; rien n'est levé."""
    dossier = tmp_path / "Personne Fictive" / "facturation"
    dossier.mkdir(parents=True)
    chemin = dossier / "profil.toml"
    if cas == "profil illisible":
        chemin.write_text('[utilisateur]\nnom = "Personne Fictive"\n\n[lancement]\njour = 31\n', encoding="utf-8")
    notes = _Notifications()
    r = pla().executer_tache(chemin, maintenant=_a(date(2026, 12, 20)), notifier=notes, attendre=lambda s: None,
                             contenu_ics=aide.ics())
    assert r.code == 1
    evenements = journal.lire_evenements(dossier / chemins.NOM_JOURNAL_TACHE)
    types_ = _types(evenements)
    assert types_[0] == "demarrage" and "echec" in types_ and types_[-1] == "fin"
    assert evenements[-1]["code"] == 1
    assert len(notes.appels) == 1
    assert "profil invalide" in notes.textes[0] and "journal" in notes.textes[0]


def test_t_pla_04_racine_absente_journal_a_cote_du_profil(tmp_path, monkeypatch):
    """T-PLA-04 — Racine absente (lecteur Google Drive pas encore monté) : `echec` et `fin` (code 1) au
    journal à côté du profil, notification d'échec ; rien n'est créé à la place de la racine."""
    racine = tmp_path / "lecteur_absent"
    p = _profil(tmp_path, racine)
    notes = _Notifications()
    r = _executer(monkeypatch, p, date(2026, 12, 20), notifications=notes)
    assert r.code == 1 and r.erreur
    types_ = _types(_evenements(p.chemin))
    assert types_[0] == "demarrage" and "echec" in types_ and types_[-1] == "fin"
    assert len(notes.appels) == 1 and "échec" in notes.textes[0]
    assert not racine.exists()


class ArretBrutalFictif(BaseException):
    """Exception hors de la famille `Exception` (comme `KeyboardInterrupt`), sans arrêter pytest."""


def test_executer_tache_ne_leve_jamais(tmp_path, monkeypatch):
    """`except BaseException` : même une exception hors de la famille `Exception` est notée (`echec`, type
    nommé), notifiée, et rend le code 1 ; le dernier événement reste `fin`."""
    p = _installer(tmp_path)

    def interrompre(n, vraie, profil, mois, **kwargs):
        raise ArretBrutalFictif("arrêt fictif")

    _espionner_preparation(monkeypatch, effet=interrompre)
    notes = _Notifications()
    r = _executer(monkeypatch, p, date(2026, 12, 20), notifications=notes)
    assert r.code == 1
    evenements = _evenements(p.chemin)
    (echec,) = [e for e in evenements if e["type"] == "echec"]
    assert "ArretBrutalFictif" in echec["type_erreur"]
    assert evenements[-1]["type"] == "fin" and evenements[-1]["code"] == 1
    assert len(notes.appels) == 1 and "échec" in notes.textes[0]


# ──────────────────────────────────────────────────────────────────────
# T-PLA-07 : jamais de validation ni d'émission
# ──────────────────────────────────────────────────────────────────────


def test_t_pla_07_ni_valider_ni_emettre(tmp_path, monkeypatch):
    """T-PLA-07 — Préparation le 20, rappels le 25, le 28 et le 31 : `validation.valider` et
    `emission.emettre` ne sont jamais appelés (espions qui lèvent et notent l'appel)."""
    from facturation import emission, validation

    appels: list[str] = []

    def espion(nom):
        def appel(*args, **kwargs):
            appels.append(nom)
            raise AssertionError(f"{nom} appelé par la tâche planifiée")
        return appel

    _charger_liaisons()
    patcher_partout(monkeypatch, validation, "valider", espion("valider"))
    patcher_partout(monkeypatch, emission, "emettre", espion("emettre"))
    p = _installer(tmp_path)
    for jour in (20, 25, 28, 31):
        r = _executer(monkeypatch, p, date(2026, 12, jour))
        assert r.code != 1, (jour, r.erreur)
        assert r.actions, jour
    assert appels == []


# ──────────────────────────────────────────────────────────────────────
# T-PLA-09 : contenu des notifications, échec de notification ; F-23 et F-25
# ──────────────────────────────────────────────────────────────────────

FACTURE_ECHUE = {
    "N° facture": "R_ABC001", "École": "ABC", "Période": "Octobre 2026", "Date d'émission": datetime(2026, 11, 1),
    "Échéance": datetime(2026, 12, 1), "Total HT": 111.06, "Date d'envoi": datetime(2026, 11, 2), "Statut": "envoyée",
}


def test_t_pla_09_echues_et_signalements_sans_montant_ni_code(tmp_path, monkeypatch):
    """T-PLA-09 — Avec une facture échue au registre (F-25) et deux signalements ouverts (F-23 factice), la
    notification les compte, sans montant, sans N° ni code d'école."""
    p = _installer(tmp_path, factures=[FACTURE_ECHUE])
    module, _ = _f23(signalements=2)
    _brancher_f23(monkeypatch, module)
    notes = _Notifications()
    r = _executer(monkeypatch, p, date(2026, 12, 20), notifications=notes)
    assert r.code != 1, r.erreur
    titre, message = notes.appels[0]
    assert re.search(r"\b1\b[^.,;]*échue", message), message
    assert re.search(r"\b2\b[^.,;]*signalement", message, re.IGNORECASE), message
    assert "R_ABC001" not in message
    _sans_montant_ni_code(f"{titre}\n{message}")


def test_t_pla_09_echec_de_notification_journalise(tmp_path, monkeypatch):
    """T-PLA-09 — Une notification qui échoue (`notifier` rend False) est journalisée (`envoyee` faux),
    sans exception ni événement `echec` ; la préparation reste faite."""
    p = _installer(tmp_path)
    notes = _Notifications(envoyee=False)
    r = _executer(monkeypatch, p, date(2026, 12, 20), notifications=notes)
    assert len(notes.appels) == 1
    evenements = _evenements(p.chemin)
    (notification,) = [e for e in evenements if e["type"] == "notification"]
    assert notification["envoyee"] is False
    assert "echec" not in _types(evenements)
    assert r.erreur is None
    assert (chemins.dossier_mois(p, M) / "preparation.json").is_file()


def test_f23_recontrole_apres_preparation_agenda_telecharge_une_fois(tmp_path, monkeypatch):
    """Après la préparation, `lancer_recontrole` (F-23 factice) est appelé une fois, avec l'agenda déjà
    téléchargé : l'agenda n'est téléchargé qu'une seule fois par exécution."""
    p = _installer(tmp_path)
    module, appels = _f23()
    _brancher_f23(monkeypatch, module)
    telechargements = _agenda_telecharge(monkeypatch)
    r = _executer(monkeypatch, p, date(2026, 12, 20), contenu_ics=None)
    assert r.code != 1, r.erreur
    assert telechargements == ["ROSARI"]
    recontroles = [a for a in appels if a[0] == "recontrole"]
    assert recontroles == [("recontrole", "ROSARI", aide.ics())]


def test_f23_absent_la_tache_fonctionne(tmp_path, monkeypatch):
    """F-23 absent (import facultatif) : la tâche prépare et notifie, sans signalement."""
    p = _installer(tmp_path)
    notes = _Notifications()
    r = _executer(monkeypatch, p, date(2026, 12, 20), notifications=notes)
    assert r.code != 1, r.erreur
    assert len(notes.appels) == 1 and "signalement" not in notes.textes[0].casefold()


# ──────────────────────────────────────────────────────────────────────
# T-PLA-10 : MASTER verrouillé
# ──────────────────────────────────────────────────────────────────────


def _verrouille(echecs: int | None):
    """Effet de préparation : `PreparationImpossible` causée par `MasterVerrouille` pour les `echecs`
    premiers appels (tous si None), puis la vraie préparation."""
    from facturation.master import MasterVerrouille
    from facturation.preparation import PreparationImpossible

    def effet(n, vraie, profil, mois, **kwargs):
        if echecs is None or n <= echecs:
            try:
                raise MasterVerrouille("MASTER en cours d'écriture par POSTE-FICTIF (verrou d'émission)")
            except MasterVerrouille as exc:
                raise PreparationImpossible(f"préparation impossible : {exc}") from exc
        return vraie(profil, mois, **kwargs)

    return effet


def test_t_pla_10_master_verrouille_trois_tentatives_puis_echec(tmp_path, monkeypatch):
    """T-PLA-10 — `MasterVerrouille` à chaque essai : 3 nouvelles tentatives espacées de 60 s (`attendre`
    simulé), soit 4 appels, puis échec (code 1, `echec`, notification d'échec)."""
    p = _installer(tmp_path)
    appels = _espionner_preparation(monkeypatch, effet=_verrouille(None))
    attentes: list = []
    notes = _Notifications()
    r = _executer(monkeypatch, p, date(2026, 12, 20), attentes=attentes, notifications=notes)
    assert len(appels) == 4
    assert attentes == [60, 60, 60]
    assert r.code == 1 and "verrou" in r.erreur.casefold()
    assert "echec" in _types(_evenements(p.chemin))
    assert len(notes.appels) == 1 and "échec" in notes.textes[0]


def test_t_pla_10_verrou_libere_a_la_troisieme_tentative(tmp_path, monkeypatch):
    """T-PLA-10 — Verrou libéré au troisième essai : deux attentes de 60 s, puis la préparation réussit."""
    p = _installer(tmp_path)
    appels = _espionner_preparation(monkeypatch, effet=_verrouille(2))
    attentes: list = []
    r = _executer(monkeypatch, p, date(2026, 12, 20), attentes=attentes)
    assert len(appels) == 3 and attentes == [60, 60]
    assert r.code != 1, r.erreur
    assert (chemins.dossier_mois(p, M) / "preparation.json").is_file()


def test_t_pla_10_autre_cause_sans_nouvelle_tentative(tmp_path, monkeypatch):
    """T-PLA-10 — Une préparation impossible pour une autre cause (onglet mal formé) n'est pas retentée."""
    from facturation.preparation import PreparationImpossible

    def effet(n, vraie, profil, mois, **kwargs):
        try:
            raise ValueError("Correspondances, ligne 3 : type de clé « fictif » inconnu")
        except ValueError as exc:
            raise PreparationImpossible(f"préparation impossible : {exc}") from exc

    p = _installer(tmp_path)
    appels = _espionner_preparation(monkeypatch, effet=effet)
    attentes: list = []
    r = _executer(monkeypatch, p, date(2026, 12, 20), attentes=attentes)
    assert len(appels) == 1 and attentes == []
    assert r.code == 1


# ──────────────────────────────────────────────────────────────────────
# T-PLA-11 : école à cycle
# ──────────────────────────────────────────────────────────────────────


def test_t_pla_11_ecole_a_cycle_preparee_seule_le_13(tmp_path, monkeypatch):
    """T-PLA-11 — École à cycle avec une date limite au 18 : préparée seule le 13
    (`lancer_preparation(…, ecoles=["ABC"])`), notification sans le code de l'école ; rien le 14."""
    regles = [
        aide.regle("ABC", **{"Rythme": "cycle", "Début de cycle": 15, "Date limite d'envoi": "18",
                             "Délai de paiement": "45 jours fin de mois"}),
        aide.regle("ECO"),
        aide.regle("FUT", "Plus tard"),
    ]
    p = _installer(tmp_path, regles=regles)
    appels = _espionner_preparation(monkeypatch)
    notes = _Notifications()
    r = _executer(monkeypatch, p, date(2026, 12, 13), notifications=notes)
    assert r.code != 1, r.erreur
    assert _actions(r) == [("préparer", M, "date limite de ABC le 18/12", ("ABC",))]
    assert len(appels) == 1
    mois, options = appels[0]
    assert mois == M and list(options["ecoles"]) == ["ABC"]
    assert len(notes.appels) == 1
    _sans_montant_ni_code(notes.textes[0])

    r2 = _executer(monkeypatch, p, date(2026, 12, 14), notifications=notes)
    assert _actions(r2) == [] and len(appels) == 1


# ──────────────────────────────────────────────────────────────────────
# T-PLA-06 : installer, desinstaller (lancer factice)
# ──────────────────────────────────────────────────────────────────────


def _interpreteur(tmp_path: Path, *noms: str) -> Path:
    dossier = tmp_path / "Python Fictif"
    dossier.mkdir(parents=True, exist_ok=True)
    for nom in noms:
        (dossier / nom).write_bytes(b"")
    return dossier


def _sortie(capsys, retour) -> str:
    capture = capsys.readouterr()
    return f"{capture.out}\n{capture.err}\n{retour if isinstance(retour, str) else ''}"


def test_t_pla_06_installer_hors_windows(tmp_path, monkeypatch):
    """T-PLA-06 — Hors Windows : `PlanificationImpossible` qui le dit, sans rien lancer."""
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(platform, "system", lambda: "Linux")
    p = _installer(tmp_path)
    lancer = _Schtasks()
    with pytest.raises(pla().PlanificationImpossible, match="Windows"):
        pla().installer(p, confirme=True, executable=Path("/usr/bin/python3"), lancer=lancer)
    assert lancer.appels == []


def test_t_pla_06_installer_arguments_exacts_et_xml(tmp_path, windows, capsys):
    """T-PLA-06 — `schtasks /Create /TN <nom> /XML <fichier> /F` (XML en UTF-16, avec ses deux déclencheurs,
    l'interpréteur, `tache executer --profil "<chemin>"` et le dossier du profil), puis `schtasks /Query /TN
    <nom> /XML` ; événement `installation` au journal à côté du profil ; aperçu affiché (nom, heure,
    commande)."""
    p = _installer(tmp_path)
    executable = _interpreteur(tmp_path, "pythonw.exe") / "pythonw.exe"
    lancer = _Schtasks()
    retour = pla().installer(p, confirme=True, executable=executable, lancer=lancer)

    assert all(Path(c[0]).name.casefold() in ("schtasks", "schtasks.exe") for c in lancer.appels)
    fichier = lancer.appels[0][5]
    assert lancer.verbes == [["/Create", "/TN", NOM, "/XML", fichier, "/F"], ["/Query", "/TN", NOM, "/XML"]]
    ((bom, texte),) = lancer.xml_crees
    assert bom, "XML attendu en UTF-16 avec son indicateur d'ordre des octets"
    racine = ET.fromstring(texte)
    (calendrier,) = _noeuds(racine, "CalendarTrigger")
    assert len(_noeuds(racine, "LogonTrigger")) == 1
    assert "T16:00:00" in _texte_xml(calendrier, "StartBoundary")
    assert _texte_xml(racine, "Command") == str(executable)
    arguments = _texte_xml(racine, "Arguments")
    assert f'"{p.chemin}"' in arguments
    assert re.search(r"-m\W+facturation\W+tache\W+executer\W+--profil", arguments), arguments
    assert _texte_xml(racine, "WorkingDirectory") == str(p.chemin.parent)
    assert _texte_xml(racine, "LogonType") == "InteractiveToken"

    installations = [e for e in _evenements(p.chemin) if e["type"] == "installation"]
    assert [e["nom"] for e in installations] == [NOM]
    sortie = _sortie(capsys, retour)
    assert NOM in sortie and "16:00" in sortie and "tache executer" in sortie


def test_t_pla_06_installer_repli_sans_ouverture_de_session(tmp_path, windows, capsys):
    """T-PLA-06 — Accès refusé au déclencheur d'ouverture de session : nouvel essai sans lui (le déclencheur
    quotidien reste), avertissement « rattrapage assuré par StartWhenAvailable », vérification et
    événement `installation`."""
    p = _installer(tmp_path)
    executable = _interpreteur(tmp_path, "pythonw.exe") / "pythonw.exe"
    lancer = _Schtasks(creer=("refus", "ok"))
    retour = pla().installer(p, confirme=True, executable=executable, lancer=lancer)

    assert [v[0] for v in lancer.verbes] == ["/Create", "/Create", "/Query"]
    (_, premier), (_, second) = lancer.xml_crees
    assert len(_noeuds(ET.fromstring(premier), "LogonTrigger")) == 1
    assert _noeuds(ET.fromstring(second), "LogonTrigger") == []
    assert len(_noeuds(ET.fromstring(second), "CalendarTrigger")) == 1
    assert "StartWhenAvailable" in _sortie(capsys, retour)
    assert [e["nom"] for e in _evenements(p.chemin) if e["type"] == "installation"] == [NOM]


@pytest.mark.parametrize(
    "lancer, attendu, verbes",
    [
        (_Schtasks(creer=("erreur",)), "argument fictif incorrect", ["/Create"]),
        (_Schtasks(creer=("refus", "refus")), "Accès refusé", ["/Create", "/Create"]),
        (_Schtasks(requete=1), "trouver le fichier", ["/Create", "/Query"]),
    ],
    ids=["refus de schtasks", "accès refusé deux fois", "vérification en échec"],
)
def test_t_pla_06_installer_echec(tmp_path, windows, lancer, attendu, verbes):
    """T-PLA-06 — `schtasks` refuse la tâche (autre erreur, ou accès refusé même sans le déclencheur
    d'ouverture de session), ou la vérification ne la trouve pas : `PlanificationImpossible` qui cite
    l'erreur de Windows, sans événement `installation` ; aucune vérification après un refus.

    Constat de revue : le cas « accès refusé deux fois » attendait « refus », que contient toujours le
    préfixe « schtasks a refusé la tâche » ; il attend désormais le texte de Windows (« Accès refusé »).
    Garde cassée une fois (message sans la sortie de `schtasks` : rouge)."""
    p = _installer(tmp_path)
    executable = _interpreteur(tmp_path, "pythonw.exe") / "pythonw.exe"
    with pytest.raises(pla().PlanificationImpossible) as exc:
        pla().installer(p, confirme=True, executable=executable, lancer=lancer)
    assert attendu.casefold() in str(exc.value).casefold()
    assert [v[0] for v in lancer.verbes] == verbes
    assert "installation" not in _types(_evenements(p.chemin))


def test_t_pla_06_installer_sans_confirmation_ne_lance_rien(tmp_path, windows, capsys):
    """T-PLA-06 — Sans confirmation : l'aperçu (nom, heure, commande) est montré, rien n'est lancé."""
    p = _installer(tmp_path)
    executable = _interpreteur(tmp_path, "pythonw.exe") / "pythonw.exe"
    lancer = _Schtasks()
    retour = message = None
    try:
        retour = pla().installer(p, confirme=False, executable=executable, lancer=lancer)
    except (ValueError, pla().PlanificationImpossible) as exc:
        message = str(exc)
    assert lancer.appels == []
    sortie = f"{_sortie(capsys, retour)}\n{message or ''}"
    assert NOM in sortie and "16:00" in sortie and "tache executer" in sortie
    assert "installation" not in _types(_evenements(p.chemin))


@pytest.mark.parametrize("presents, attendu", [(("python.exe", "pythonw.exe"), "pythonw.exe"),
                                               (("python.exe",), "python.exe")])
def test_t_pla_06_interpreteur_par_defaut(tmp_path, windows, monkeypatch, presents, attendu):
    """T-PLA-06 — Sans `executable` : `pythonw.exe` voisin de `sys.executable`, sinon `python.exe`."""
    dossier = _interpreteur(tmp_path, *presents)
    monkeypatch.setattr(sys, "executable", str(dossier / "python.exe"))
    p = _installer(tmp_path)
    lancer = _Schtasks()
    pla().installer(p, confirme=True, lancer=lancer)
    ((_, texte),) = lancer.xml_crees
    assert _texte_xml(ET.fromstring(texte), "Command") == str(dossier / attendu)


def test_t_pla_06_desinstaller(tmp_path, windows):
    """T-PLA-06 — `schtasks /Delete /TN <nom> /F` ; sans confirmation, rien n'est lancé."""
    p = _installer(tmp_path)
    lancer = _Schtasks()
    try:
        pla().desinstaller(p, confirme=False, lancer=lancer)
    except (ValueError, pla().PlanificationImpossible):
        pass
    assert lancer.appels == []
    pla().desinstaller(p, confirme=True, lancer=lancer)
    assert [Path(c[0]).name.casefold() for c in lancer.appels] in (["schtasks"], ["schtasks.exe"])
    assert lancer.verbes == [["/Delete", "/TN", NOM, "/F"]]


# ──────────────────────────────────────────────────────────────────────
# etat_tache et profil verifier
# ──────────────────────────────────────────────────────────────────────


def _xml_installe(p: config.Profil, executable: Path) -> str:
    return pla().xml_tache(executable=executable,
                           arguments=["-m", "facturation", "tache", "executer", "--profil", str(p.chemin)],
                           dossier=p.chemin.parent, heure="16:00", utilisateur=r"POSTE-FICTIF\Personne")


def test_etat_tache_presente_et_absente(tmp_path, windows):
    """`etat_tache` interroge `schtasks /Query /TN <nom> /XML` et rend l'heure et la commande de la tâche ;
    une tâche absente ne rend ni heure ni commande."""
    p = _installer(tmp_path)
    executable = _interpreteur(tmp_path, "pythonw.exe") / "pythonw.exe"
    lancer = _Schtasks(xml_requete=_xml_installe(p, executable))
    etat = pla().etat_tache(p, lancer=lancer)
    assert lancer.verbes == [["/Query", "/TN", NOM, "/XML"]]
    assert all(isinstance(v, str) for v in etat.values())
    valeurs = "\n".join(etat.values())
    assert "16:00" in valeurs and str(executable) in valeurs

    absente = pla().etat_tache(p, lancer=_Schtasks(requete=1))
    assert "16:00" not in "\n".join(absente.values())


def test_f26b_tache_etat_en_francais_quand_la_tache_n_est_pas_installee(tmp_path, monkeypatch, capsys, windows):
    """F-26b — `tache etat` affichait tel quel le message du Planificateur, en anglais sur un Windows anglais :
    la tâche absente est dite en français, avec la commande qui l'installe ; rien de la réponse brute."""
    p = _installer(tmp_path)
    anglais = "ERROR: The system cannot find the file specified."

    def absente(*args, **kwargs):
        commande = list(args[0] if args else kwargs["args"])
        return subprocess.CompletedProcess(commande, 1, "", anglais)

    _brancher_lancer(monkeypatch, "etat_tache", absente)
    assert cli().main(["tache", "etat", "--profil", str(p.chemin)]) == 0
    sortie = capsys.readouterr().out
    assert "The system" not in sortie and "ERROR" not in sortie, sortie
    assert "présente : non" in sortie and "facturation tache installer" in sortie, sortie


def _constats_tache(p: config.Profil) -> list[str]:
    from facturation import verification

    return [f"{c.sujet} — {c.message}" for c in verification.verifier(p) if c.niveau == verification.ATTENTION]


def test_verifier_tache_absente(tmp_path, monkeypatch, windows):
    """`profil verifier` : ATTENTION « tâche absente » quand `schtasks /Query` ne la trouve pas."""
    p = _installer(tmp_path)
    _brancher_lancer(monkeypatch, "etat_tache", _Schtasks(requete=1))
    attentions = [c for c in _constats_tache(p) if "tâche" in c.casefold()]
    assert any("absente" in c.casefold() for c in attentions), attentions


def test_verifier_tache_interpreteur_introuvable(tmp_path, monkeypatch, windows):
    """`profil verifier` : ATTENTION quand la tâche pointe vers un interpréteur introuvable ; aucune quand
    l'interpréteur existe (garde cassée une fois)."""
    p = _installer(tmp_path)
    introuvable = tmp_path / "Ancien Python" / "pythonw.exe"
    _brancher_lancer(monkeypatch, "etat_tache", _Schtasks(xml_requete=_xml_installe(p, introuvable)))
    attentions = [c.casefold() for c in _constats_tache(p)]
    assert any("interpréteur" in c and "introuvable" in c for c in attentions), attentions

    present = _interpreteur(tmp_path, "pythonw.exe") / "pythonw.exe"
    _brancher_lancer(monkeypatch, "etat_tache", _Schtasks(xml_requete=_xml_installe(p, present)))
    attentions = [c.casefold() for c in _constats_tache(p)]
    assert not any("interpréteur" in c for c in attentions), attentions
    assert not any("tâche" in c and "absente" in c for c in attentions), attentions


# ──────────────────────────────────────────────────────────────────────
# Commande facturation tache
# ──────────────────────────────────────────────────────────────────────


def test_commande_tache_executer_simuler(tmp_path, monkeypatch, capsys, sans_systeme):
    """`facturation tache executer --simuler --date 20/12/2026` affiche les actions (préparer décembre)
    sans rien exécuter, notifier ni journaliser."""
    from facturation import notification

    p = _installer(tmp_path)
    notifications: list = []
    _charger_liaisons()
    patcher_partout(monkeypatch, notification, "notifier", lambda *a, **k: notifications.append(a) or True)
    appels = _espionner_preparation(monkeypatch)
    code = cli().main(["tache", "executer", "--profil", str(p.chemin), "--simuler", "--date", "20/12/2026"])
    sortie = capsys.readouterr().out
    assert code in (0, 3)
    assert "préparer" in sortie and ("décembre" in sortie or M in sortie), sortie
    assert appels == [] and notifications == []
    assert not chemins.journal_tache(p.chemin).exists()
    assert not chemins.dossier_mois(p, M).exists()
    assert sans_systeme.lancements == [] and sans_systeme.connexions == []


def test_commande_tache_executer_rend_le_code_de_la_tache(tmp_path, monkeypatch):
    """`facturation tache executer --profil P` lance `executer_tache` sur ce profil et rend son code."""
    p = _installer(tmp_path)
    appels: list = []

    def executer_tache(profil_chemin=None, **kwargs):
        appels.append((profil_chemin, kwargs))
        return pla().ResultatTache(execution="exec-fictive", debut=_a(date(2026, 12, 20)),
                                   fin=_a(date(2026, 12, 20)), actions=(), notifications=(), code=3, erreur=None)

    _charger_liaisons()
    patcher_partout(monkeypatch, pla(), "executer_tache", executer_tache)
    assert cli().main(["tache", "executer", "--profil", str(p.chemin)]) == 3
    assert len(appels) == 1 and Path(appels[0][0]) == p.chemin


def test_commande_tache_installer_desinstaller_etat(tmp_path, monkeypatch, capsys):
    """`tache installer --oui` et `tache desinstaller --oui` appellent `installer` et `desinstaller` avec
    confirmation, sur le profil donné ; `tache etat` affiche l'état ; `PlanificationImpossible` → code 1,
    message affiché."""
    p = _installer(tmp_path)
    appels: list = []

    def installer(profil, **kwargs):
        appels.append(("installer", profil.entite, kwargs.get("confirme")))
        return f"Tâche « {NOM} » installée"

    def desinstaller(profil, **kwargs):
        appels.append(("desinstaller", profil.entite, kwargs.get("confirme")))

    def etat_tache(profil, **kwargs):
        appels.append(("etat", profil.entite, None))
        return {"tâche": NOM, "heure": "16:00"}

    _charger_liaisons()
    for nom, faux in (("installer", installer), ("desinstaller", desinstaller), ("etat_tache", etat_tache)):
        patcher_partout(monkeypatch, pla(), nom, faux)

    assert cli().main(["tache", "installer", "--profil", str(p.chemin), "--oui"]) == 0
    assert cli().main(["tache", "desinstaller", "--profil", str(p.chemin), "--oui"]) == 0
    assert cli().main(["tache", "etat", "--profil", str(p.chemin)]) == 0
    assert "16:00" in capsys.readouterr().out
    assert appels == [("installer", "ROSARI", True), ("desinstaller", "ROSARI", True), ("etat", "ROSARI", None)]

    def impossible(profil, **kwargs):
        raise pla().PlanificationImpossible("planification réservée à Windows")

    patcher_partout(monkeypatch, pla(), "installer", impossible)
    assert cli().main(["tache", "installer", "--profil", str(p.chemin), "--oui"]) == 1
    capture = capsys.readouterr()
    assert "réservée à Windows" in capture.out + capture.err


# ──────────────────────────────────────────────────────────────────────
# Constats de revue (T-PLA-12 à T-PLA-18)
# ──────────────────────────────────────────────────────────────────────


def _profil_voisin(p: config.Profil, entite: str, nom_fichier: str) -> config.Profil:
    """Profil d'une autre entité rangé dans le même dossier que `p` (même racine, son propre MASTER) :
    les deux partagent le journal de la tâche, qui porte un nom fixe à côté du profil."""
    aide.master_standard(p.racine, entite)
    chemin = p.chemin.parent / nom_fichier
    chemin.write_text(
        f'[utilisateur]\nnom = "Personne Fictive"\nentite = "{entite}"\n\n'
        f'[donnees]\nracine = "{p.racine.as_posix()}"\n\n'
        f'[lancement]\njour = 20\nheure = "16:00"\n',
        encoding="utf-8",
    )
    return config.charger(chemin)


def test_t_pla_12_journal_partage_une_preparation_ne_vaut_que_pour_son_entite(tmp_path, monkeypatch):
    """T-PLA-12 — Deux profils dans le même dossier (ROSARI et KAPPA, fictifs) partagent le journal de la
    tâche. La préparation de décembre de ROSARI ne vaut pas pour KAPPA (ADR001, § 1.1) : le 20, KAPPA est
    préparée elle aussi.

    Constat de revue : `actions_prevues` passait tout le journal à `actions_du_jour` sans filtrer `entite`."""
    p_r = _installer(tmp_path)
    p_k = _profil_voisin(p_r, "KAPPA", "profil_kappa.toml")
    assert chemins.journal_tache(p_r.chemin) == chemins.journal_tache(p_k.chemin)

    r = _executer(monkeypatch, p_r, date(2026, 12, 20))
    assert r.code != 1, r.erreur
    assert pla().actions_prevues(p_k, aujourd_hui=date(2026, 12, 20)) == [
        pla().Action("préparer", M, "jour de préparation", None)]
    r_k = _executer(monkeypatch, p_k, date(2026, 12, 20), heure=17)
    assert _actions(r_k) == [("préparer", M, "jour de préparation", None)]
    assert (chemins.dossier_mois(p_k, M) / "preparation.json").is_file()


def test_t_pla_12_journal_partage_rattrapage_de_l_autre_entite(tmp_path, monkeypatch):
    """T-PLA-12 — KAPPA préparée le 20, ROSARI pas encore : le 21, ROSARI rattrape sa préparation."""
    p_r = _installer(tmp_path)
    p_k = _profil_voisin(p_r, "KAPPA", "profil_kappa.toml")
    r_k = _executer(monkeypatch, p_k, date(2026, 12, 20))
    assert r_k.code != 1, r_k.erreur
    r = _executer(monkeypatch, p_r, date(2026, 12, 21))
    assert _actions(r) == [("préparer", M, "rattrapage", None)]
    assert (chemins.dossier_mois(p_r, M) / "preparation.json").is_file()


def test_t_pla_12_journal_partage_la_notification_de_l_autre_entite_ne_vaut_pas_rappel(tmp_path, monkeypatch):
    """T-PLA-12 — ROSARI préparée le 20 (2 factures en attente) ; le 25 au matin, une notification de KAPPA
    part. Le « rappel du 25 » de ROSARI part quand même à 16 h : « au plus une notification par jour »
    s'entend par entité."""
    p_r = _installer(tmp_path)
    p_k = _profil_voisin(p_r, "KAPPA", "profil_kappa.toml")
    _executer(monkeypatch, p_r, date(2026, 12, 20))
    _horloge(monkeypatch, _a(date(2026, 12, 25), 9))
    journal.ajouter_evenement(chemins.journal_tache(p_k.chemin), "notification", poste="POSTE-FICTIF",
                              entite="KAPPA", execution="exec-kappa", nature="rappel", envoyee=True)
    notes = _Notifications()
    r = _executer(monkeypatch, p_r, date(2026, 12, 25), notifications=notes)
    assert _actions(r) == [("rappel", M, "rappel du 25", None)]
    assert len(notes.appels) == 1 and "2 à valider" in notes.appels[0][1]


def _regles_cycle(date_limite: str) -> list[dict]:
    return [
        aide.regle("ABC", **{"Rythme": "cycle", "Début de cycle": 15, "Date limite d'envoi": date_limite,
                             "Délai de paiement": "45 jours fin de mois"}),
        aide.regle("ECO"),
        aide.regle("FUT", "Plus tard"),
    ]


def test_t_pla_13_date_limite_illisible_notifiee_sans_code(tmp_path, monkeypatch):
    """T-PLA-13 — École à cycle du lot 1 dont la `Date limite d'envoi` vaut « 15 à 12 h » (la forme que
    `regles.py` donne en exemple, illisible pour F-20) : le 10, une notification signale la date limite
    illisible (§ 11), au lieu du silence ; elle ne nomme pas l'école (Q-H4, écran de verrouillage) et ne
    prépare rien.

    Constat de revue : `_jour_limite` rendait None sans aucun signal ; l'école était préparée le 20,
    après sa date limite, sans qu'Adrian le sache (le défaut que corrige l'ADR027).
    `💡 [proposé — à valider]` : notification sans code d'école, qui renvoie à `facturation profil verifier`
    (le § 11 dit « date limite illisible pour <code> », Q-H4 exclut le code : contradiction à trancher par
    Adrian)."""
    p = _installer(tmp_path, regles=_regles_cycle("15 à 12 h"))
    appels = _espionner_preparation(monkeypatch)
    notes = _Notifications()
    r = _executer(monkeypatch, p, date(2026, 12, 10), notifications=notes)
    assert r.code != 1, r.erreur
    assert appels == []
    assert len(notes.appels) == 1, notes.appels
    assert "date limite illisible" in notes.textes[0].casefold(), notes.textes[0]
    _sans_montant_ni_code(notes.textes[0])


def test_t_pla_13_date_limite_illisible_attention_dans_profil_verifier(tmp_path, monkeypatch, windows):
    """T-PLA-13 — La même règle donne, dans `profil verifier`, une ATTENTION qui dit où corriger (§ 1.6) :
    l'onglet `Règles_facturation`, la colonne « Date limite d'envoi » et l'école ABC.

    `💡 [proposé — à valider]` : quatrième cas d'ATTENTION, en plus des trois du § 11, pour que la
    notification sans code d'école mène à l'école concernée."""
    p = _installer(tmp_path, regles=_regles_cycle("15 à 12 h"))
    _brancher_lancer(monkeypatch, "etat_tache", _Schtasks(requete=1))
    constats = _constats_tache(p)
    assert any("Règles_facturation" in c and "Date limite d'envoi" in c and "ABC" in c for c in constats), constats


FACTURE_ABIMEE = {**FACTURE_ECHUE, "Date de paiement": "fin nov"}


def test_t_pla_14_registre_illisible_n_empeche_ni_preparation_ni_rappel(tmp_path, monkeypatch):
    """T-PLA-14 — Une cellule saisie à la main dans `Factures` (« fin nov » en `Date de paiement`) rend le
    registre illisible (F-25, facultatif). Le 20, la préparation est faite et « brouillons préparés »
    part ; le 25, le « rappel » part avec « 2 à valider » : les factures échues sont omises, sans
    notification d'échec ni code 1.

    Constat de revue : `registre.lire_registre` était appelé sans repli après la préparation."""
    p = _installer(tmp_path, factures=[FACTURE_ABIMEE])
    for jour, titre in ((20, "Facturation — brouillons préparés"), (25, "Facturation — rappel")):
        notes = _Notifications()
        r = _executer(monkeypatch, p, date(2026, 12, jour), notifications=notes)
        assert r.code != 1, (jour, r.erreur)
        assert len(notes.appels) == 1, (jour, notes.appels)
        assert notes.appels[0][0] == titre and "2 à valider" in notes.appels[0][1], (jour, notes.appels)
    assert (chemins.dossier_mois(p, M) / "preparation.json").is_file()
    assert "echec" not in _types(_evenements(p.chemin))


def test_t_pla_14_signalements_f23_en_panne_n_empechent_pas_la_notification(tmp_path, monkeypatch):
    """T-PLA-14 — `signalements_ouverts` (F-23, facultatif) en panne : la notification « brouillons
    préparés » part quand même, sans compter les signalements, et le code n'est pas 1."""
    p = _installer(tmp_path)
    module, _ = _f23()

    def en_panne(profil):
        raise OSError("signalements.jsonl illisible (fictif)")

    module.signalements_ouverts = en_panne
    _brancher_f23(monkeypatch, module)
    notes = _Notifications()
    r = _executer(monkeypatch, p, date(2026, 12, 20), notifications=notes)
    assert r.code != 1, r.erreur
    assert [t for t, _ in notes.appels] == ["Facturation — brouillons préparés"]
    assert "2 à valider" in notes.appels[0][1]


def test_t_pla_15_racine_absente_un_jour_sans_action(tmp_path, monkeypatch):
    """T-PLA-15 — Décembre préparé le 20 ; le 22, la racine n'est pas montée (lecteur Google Drive en retard,
    Q-H5). Aucune règle ne peut compter ce jour-là (mois préparé, avant le 25) : code 0, aucune
    notification, aucun événement `echec`.

    Constat de revue : `actions_prevues` lisait le MASTER à chaque déclenchement, même sans usage."""
    p = _installer(tmp_path)
    r = _executer(monkeypatch, p, date(2026, 12, 20))
    assert r.code != 1, r.erreur
    p.racine.rename(tmp_path / "lecteur_debranche")
    notes = _Notifications()
    r2 = _executer(monkeypatch, p, date(2026, 12, 22), notifications=notes)
    assert r2.code == 0 and r2.erreur is None, r2.erreur
    assert notes.appels == []
    assert [e for e in _evenements(p.chemin) if e["execution"] == r2.execution and e["type"] == "echec"] == []
    assert not p.racine.exists()


@pytest.mark.parametrize("action, nom", [("etat", "etat_tache"), ("installer", "installer"),
                                         ("desinstaller", "desinstaller")])
def test_t_pla_16_delai_de_schtasks_depasse_message_sans_trace(tmp_path, monkeypatch, capsys, windows, action, nom):
    """T-PLA-16 — `schtasks` ne répond pas dans le délai (`subprocess.TimeoutExpired`, qui n'hérite pas
    d'`OSError`) : `facturation tache <action>` rend 1 avec le message « Tâche planifiée — … » sur la sortie
    d'erreur, sans trace Python (§ 1.6).

    Constat de revue : seules `PlanificationImpossible`, `ValueError` et `OSError` étaient attrapées."""
    p = _installer(tmp_path)

    def bloque(*args, **kwargs):
        raise subprocess.TimeoutExpired(args[0] if args else kwargs.get("args"), 60)

    _brancher_lancer(monkeypatch, nom, bloque)
    options = ["--oui"] if action != "etat" else []
    assert cli().main(["tache", action, "--profil", str(p.chemin), *options]) == 1
    capture = capsys.readouterr()
    assert "Tâche planifiée" in capture.err, capture
    assert "Traceback" not in capture.out + capture.err


def test_t_pla_17_fin_d_execution_apres_le_debut(tmp_path, monkeypatch):
    """T-PLA-17 — Sans horloge injectée, `ResultatTache.fin` est l'instant de la fin : une préparation qui
    dure 5 minutes (horloge simulée) donne `fin - debut >= 5 min`, avec `debut` et `fin` au même décalage.

    Constat de revue : `fin` reprenait l'instant du chargement du profil, donc le début."""
    p = _installer(tmp_path)
    instant = [datetime(2026, 12, 20, 16, 0, tzinfo=PARIS)]

    class Horloge(datetime):
        @classmethod
        def now(cls, tz=None):  # comme datetime.now : naïve, à l'heure locale, sans `tz`
            return instant[0].astimezone(tz) if tz is not None else instant[0].astimezone().replace(tzinfo=None)

    monkeypatch.setattr(pla(), "datetime", Horloge)
    monkeypatch.setattr(journal, "datetime", Horloge)

    def cinq_minutes(n, vraie, profil, mois, **kwargs):
        resultat = vraie(profil, mois, **kwargs)
        instant[0] += timedelta(minutes=5)
        return resultat

    _espionner_preparation(monkeypatch, effet=cinq_minutes)
    r = pla().executer_tache(p.chemin, notifier=_Notifications(), attendre=[].append, contenu_ics=aide.ics())
    assert r.code != 1, r.erreur
    assert r.fin - r.debut >= timedelta(minutes=5), (r.debut, r.fin)
    assert r.debut.utcoffset() == r.fin.utcoffset()


def test_t_pla_18_journal_de_la_tache_abime(tmp_path, monkeypatch):
    """T-PLA-18 — Une ligne abîmée au milieu de `journal_tache.jsonl` : l'état est inconnu, la tâche ne
    devine pas. Comportement figé (lecture stricte des journaux, § 3.4) : code 1, événement `echec` dont le
    message cite le fichier et la ligne 2, notification d'échec ; la ligne abîmée reste en place, à réparer
    à la main.

    Constat de revue : aucun test ne figeait ce comportement."""
    p = _installer(tmp_path)
    chemin = chemins.journal_tache(p.chemin)
    chemin.write_bytes(b'{"v":1}\n{abime\n{"v":1}\n')
    notes = _Notifications()
    r = _executer(monkeypatch, p, date(2026, 12, 10), notifications=notes)
    assert r.code == 1
    lignes = chemin.read_bytes().split(b"\n")
    assert lignes[1] == b"{abime"
    ajoutes = [json.loads(ligne) for ligne in lignes[3:] if ligne.strip()]
    (echec,) = [e for e in ajoutes if e["type"] == "echec"]
    assert chemins.NOM_JOURNAL_TACHE in echec["message"] and "ligne 2" in echec["message"], echec["message"]
    assert ajoutes[-1]["type"] == "fin" and ajoutes[-1]["code"] == 1
    assert len(notes.appels) == 1 and "échec" in notes.textes[0]
