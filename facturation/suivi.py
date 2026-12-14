"""suivi.py — Page de suivi de la facturation (F-35, volet F-65), en lecture seule.

Décisions d'Adrian (10/12/2026) : pas d'application ; une page HTML autonome, régénérée par le
moteur (`facturation suivi`), ouverte dans le navigateur, sans serveur ni JavaScript.

- `construire_modele(profil, …)` lit le MASTER (registre `Factures`, `Sessions`, `Cours`, `Devis`) et, si
  l'agenda est disponible, rejoue l'audit agenda ↔ facturé en mémoire (`audit.auditer`) ; il ne
  prend aucun verrou et n'écrit rien, ni dans le MASTER, ni dans un classeur, ni sous `_sorties/`.
- `page_html(modele)` rend la page : factures émises, payées, échues ; heures faites et pas encore
  facturées ; anomalies et créneaux non reconnus ; chiffre d'affaires par école ; puis heures
  facturées contre volume contractuel (onglet `Cours`) ; enfin heures commandées, facturées et restantes
  par bon de commande (onglet `Devis`, F-65). Couleurs, polices et espacements viennent
  de `facturation.jetons`, seule source du design system.
- `lignes_export(modele)` : une ligne par facture (numéro, école, mois, échéance, envoi,
  paiement, montant HT, statut), prête pour une future synchronisation Notion (F-68), qui n'est
  pas faite ici.
- `ecrire_page(profil, modele)` écrit la page sous `<racine>/<ENTITE>/_sorties/suivi/`, jamais
  dans le dépôt.

Décidé (F-35) :
- un bloc dont la source est illisible (registre, agenda indisponible, correspondance mal formée)
  reste sur la page à l'état « bloqué », avec la raison ; les autres blocs sont rendus ;
- sans `--mois`, toutes les factures du registre et l'audit du 1er du mois M−3 à hier (période par
  défaut de `facturation audit`) ; avec `--mois`, les factures de ce mois (même lecture que
  `registre --mois`) et l'audit de ce mois ;
- origines : les dates d'envoi et de paiement et le montant d'une facture émise sont « validés par
  Adrian » (saisis par lui, ou facture validée avant émission) ; statuts, retards, sommes, heures,
  anomalies et pourcentages sont « calculés par le moteur » ; rien n'est encore « proposé par le
  LLM » : l'origine figure dans la légende ;
- états : payée ou abandonnée → fait ; émise, envoyée, en émission → en cours ; à compléter → à
  faire ; échue → urgent ; source illisible → bloqué ; une anomalie est urgente, un créneau non
  reconnu ou des heures non facturées sont à faire ;
- heures d'un module « fin de module » pas encore fini (F-76) : d'après les `modules_in_progress` de
  la préparation la plus récente des mois de la période (et du mois qui suit), une séance tenue non
  facturée de l'école, entre la première et la dernière séance du module, est montrée à part,
  « en cours » (« en attente de fin de module »), et ne compte pas dans les heures à facturer ;
- volume contractuel : aucune alerte (décision d'Adrian du 10/12/2026) ; « en cours » sous le
  volume, « fait » une fois le volume atteint ou dépassé (le mot le dit) ; une ligne sans volume est « à faire » (volume non renseigné), jamais
  devinée.

Bons de commande (F-65, décision d'Adrian : affichage seul, sans alerte ni seuil) :
- une ligne par ligne de l'onglet `Devis` qui porte un `N° Devis`, un `PO reçu` ou des heures
  commandées : école, devis, bon de commande (`PO reçu`, tel que saisi), heures commandées (colonne
  facultative `Heures commandées (h)`), heures facturées, heures restantes ;
- heures facturées : somme des `Durée_h` de `Sessions` dont le `N°_Facture` figure dans
  `N° Facture générée` (plusieurs N° séparés par une virgule, un point-virgule ou un retour à la
  ligne), N° abandonnés exclus, comme l'audit ; toutes périodes confondues, même avec `--mois` ;
- états : « en cours » sous les heures commandées, « fait » une fois atteintes ou dépassées (le mot
  le dit, les heures restantes ne descendent pas sous 0) ; « à faire » si les heures commandées
  ne sont pas renseignées (« heures non renseignées ») ou si une durée de `Sessions` manque ;
- un onglet `Devis` illisible met le bloc à l'état « bloqué » avec la raison, sans changer le code
  de sortie (aucune alerte) ; un onglet absent laisse le bloc vide.
"""

from __future__ import annotations

import html
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import TYPE_CHECKING, Any
from zoneinfo import ZoneInfo

from facturation import chemins, fichiers, jetons
from facturation.jetons import A_FAIRE, ADRIAN, BLOQUE, EN_COURS, FAIT, MOTEUR, URGENT

if TYPE_CHECKING:
    from facturation.config import Profil

DOSSIER_SUIVI = "suivi"

_ETAT_DU_STATUT = {
    "payée": FAIT, "abandonnée": FAIT, "émise": EN_COURS, "envoyée": EN_COURS, "en émission": EN_COURS,
    "à compléter": A_FAIRE, "échue": URGENT,
}
_NOMBRE_RE = re.compile(r"[+-]?\d+(?:[.,]\d+)?")


# ──────────────────────────────────────────────────────────────────────
# Modèle
# ──────────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class FactureSuivi:
    """Une facture du registre, vue par la page."""

    n_facture: str
    ecole: str
    periode: str
    mois: str                 # AAAA-MM désigné par la période (ou la date d'émission), "" sinon
    date_emission: date | None
    echeance: date | None
    date_envoi: date | None
    date_paiement: date | None
    montant_ht: Decimal | None
    statut: str               # statut affiché par le registre (« échue », « payée »…)
    etat: str                 # vocabulaire unique de `jetons.ETATS`
    retard_jours: int | None


@dataclass(frozen=True)
class HeuresEcole:
    """Heures faites et pas encore facturées d'une école (audit : « tenue non facturée »)."""

    ecole: str
    seances: int
    heures: Decimal
    incalculables: int        # séances dont les heures n'ont pas pu être calculées
    dans_un_brouillon: int    # séances déjà dans un brouillon non émis


@dataclass(frozen=True)
class PendingModuleHours:
    """Heures faites d'un module « fin de module » pas encore fini (F-76) : facturées le mois de sa
    dernière séance, jamais avant ; montrées à part, sans action attendue."""

    school: str
    contract: str
    last_session: date
    sessions: int
    hours: Decimal
    incalculable: int


@dataclass(frozen=True)
class Constat:
    """Une anomalie ou un créneau non reconnu : texte, source et état."""

    texte: str
    source: str
    etat: str


@dataclass(frozen=True)
class CaEcole:
    """Chiffre d'affaires HT d'une école (factures non abandonnées du registre)."""

    ecole: str
    nb_factures: int
    facture: Decimal
    encaisse: Decimal
    a_encaisser: Decimal
    echu: Decimal


@dataclass(frozen=True)
class VolumeCours:
    """Heures facturées contre volume contractuel d'une ligne de `Cours`."""

    ecole: str
    module: str
    classe: str
    reference: str            # N° Devis lié
    volume: Decimal | None
    facturees: Decimal | None
    part: Decimal | None      # facturées / volume
    etat: str
    mot: str                  # « sous le volume », « volume atteint »…


@dataclass(frozen=True)
class BonCommande:
    """Heures commandées, facturées et restantes d'une ligne de `Devis` (F-65), sans alerte."""

    rang: int                 # ligne Excel de `Devis`
    ecole: str
    module: str
    devis: str                # N° Devis
    bon: str                  # PO reçu, tel que saisi
    commandees: Decimal | None
    facturees: Decimal        # durées connues des lignes de `Sessions` rattachées
    restantes: Decimal | None # max(0, commandées − facturées) ; None si l'un des deux manque
    factures: tuple[str, ...] # N° de `N° Facture générée`
    nb_lignes: int            # lignes de `Sessions` rattachées (hors abandonnées)
    sans_duree: int           # lignes rattachées dont la durée est vide
    sans_ligne: tuple[str, ...]  # N° sans aucune ligne dans `Sessions`
    etat: str
    mot: str


@dataclass
class Bloc:
    """Un bloc de la page : disponible, ou bloqué avec sa raison."""

    raison_blocage: str = ""

    @property
    def bloque(self) -> bool:
        return bool(self.raison_blocage)


@dataclass
class ModeleSuivi:
    """Tout ce que montre la page, calculé une fois à la génération."""

    entite: str
    genere_le: datetime
    mois: str | None
    nom_master: str
    periode_audit: tuple[date, date]
    factures: list[FactureSuivi] = field(default_factory=list)
    bloc_factures: Bloc = field(default_factory=Bloc)
    heures: list[HeuresEcole] = field(default_factory=list)
    heures_hors_lot: list[HeuresEcole] = field(default_factory=list)   # écoles « Plus tard », sans règle…
    pending_modules: list[PendingModuleHours] = field(default_factory=list)   # F-76 : modules pas finis
    bloc_heures: Bloc = field(default_factory=Bloc)
    anomalies: list[Constat] = field(default_factory=list)
    non_reconnus: list[Constat] = field(default_factory=list)
    bloc_anomalies: Bloc = field(default_factory=Bloc)
    ca: list[CaEcole] = field(default_factory=list)
    volumes: list[VolumeCours] = field(default_factory=list)
    bloc_volumes: Bloc = field(default_factory=Bloc)
    bons: list[BonCommande] = field(default_factory=list)
    bloc_bons: Bloc = field(default_factory=Bloc)

    @property
    def echues(self) -> list[FactureSuivi]:
        return [f for f in self.factures if f.statut == "échue"]

    @property
    def attend_adrian(self) -> bool:
        """Vrai si une action attend Adrian : facture échue, anomalie ou bloc bloqué.

        Le bloc des bons de commande n'y compte pas, même bloqué : il ne donne aucune alerte (F-65)."""
        blocs = (self.bloc_factures, self.bloc_heures, self.bloc_anomalies, self.bloc_volumes)
        return bool(self.echues or self.anomalies or any(b.bloque for b in blocs))


# ──────────────────────────────────────────────────────────────────────
# Construction (lecture seule)
# ──────────────────────────────────────────────────────────────────────


def _periode_audit(mois: str | None, aujourd_hui: date) -> tuple[date, date]:
    if mois is not None:
        return chemins.mois_valide(mois)
    from facturation.commandes.audit import _periode_par_defaut

    return _periode_par_defaut(aujourd_hui)


def _mois_de(ligne: Any) -> str:
    from facturation.commandes.registre import _mois_de_la_periode

    designe = _mois_de_la_periode(ligne.periode)
    if designe is not None:
        return f"{designe[0]}-{designe[1]:02d}"
    if ligne.date_emission is not None:
        return f"{ligne.date_emission.year}-{ligne.date_emission.month:02d}"
    return ""


def _factures(modele: ModeleSuivi, m: Any, aujourd_hui: date) -> None:
    from facturation import registre, sessions
    from facturation.commandes.registre import _dans_le_mois

    source = f"onglet « Factures » du MASTER ({modele.nom_master})"
    try:
        lignes = registre.lire_registre(m)
    except ValueError as exc:
        modele.bloc_factures.raison_blocage = f"registre illisible : {exc}"
        modele.anomalies.append(Constat(f"Registre illisible : {exc}", source, URGENT))
        return
    seances, illisibles = sessions.lire_sessions(m)
    if modele.mois is not None:
        retenues = [ligne for ligne in lignes if _dans_le_mois(ligne, modele.mois)]
    else:
        retenues = list(lignes)
    for ligne in retenues:
        statut = registre.statut_affiche(ligne, aujourd_hui=aujourd_hui)
        modele.factures.append(FactureSuivi(
            n_facture=ligne.n_facture, ecole=ligne.ecole, periode=ligne.periode, mois=_mois_de(ligne),
            date_emission=ligne.date_emission, echeance=ligne.echeance, date_envoi=ligne.date_envoi,
            date_paiement=ligne.date_paiement, montant_ht=ligne.total_ht, statut=statut,
            etat=_ETAT_DU_STATUT.get(statut, A_FAIRE), retard_jours=registre.retard_jours(ligne, aujourd_hui=aujourd_hui),
        ))
    # Échues en tête (par échéance), puis l'ordre du registre.
    modele.factures.sort(key=lambda f: (0, f.echeance or date.max) if f.statut == "échue" else (1, date.max))

    par_numero: dict[str, list] = {}
    for seance in seances:
        cle = registre.cle_numero(seance.n_facture)
        if cle:
            par_numero.setdefault(cle, []).append(seance)
    textes = []
    for ligne in retenues:
        textes += registre.anomalies([ligne], par_numero.get(registre.cle_numero(ligne.n_facture), []))
    if modele.mois is None:
        au_registre = {registre.cle_numero(ligne.n_facture) for ligne in lignes}
        orphelines = [s for cle, liste in par_numero.items() if cle not in au_registre for s in liste]
        textes += registre.anomalies([], orphelines)
        textes += [f"Sessions, ligne {rang} : {message}" for rang, message in illisibles]
    modele.anomalies += [Constat(texte, f"registre ↔ Sessions ({modele.nom_master})", URGENT) for texte in textes]

    par_ecole: dict[str, dict[str, Any]] = {}
    for f in modele.factures:
        if f.statut == "abandonnée" or f.montant_ht is None:
            continue
        cumul = par_ecole.setdefault(f.ecole or "—", {"n": 0, "facture": Decimal(0), "encaisse": Decimal(0),
                                                      "echu": Decimal(0)})
        cumul["n"] += 1
        cumul["facture"] += f.montant_ht
        if f.statut == "payée":
            cumul["encaisse"] += f.montant_ht
        if f.statut == "échue":
            cumul["echu"] += f.montant_ht
    modele.ca = sorted(
        (CaEcole(ecole, c["n"], c["facture"], c["encaisse"], c["facture"] - c["encaisse"], c["echu"])
         for ecole, c in par_ecole.items()),
        key=lambda ca: (-ca.facture, ca.ecole),
    )


def _audit(modele: ModeleSuivi, profil: "Profil", m: Any, contenu_ics: bytes | None, maintenant: datetime) -> None:
    from facturation import agenda, audit

    du, au = modele.periode_audit
    try:
        contenu = contenu_ics if contenu_ics is not None else agenda.telecharger_ics(profil)
        seances = agenda.lire_ics(contenu, debut=du, fin=au, fuseau=profil.fuseau)
        brouillons, _ = audit._brouillons_non_emis(profil, du, au)
        rapport = audit.auditer(entite=profil.entite, du=du, au=au, seances=seances, master=m,
                                maintenant=maintenant, brouillons=brouillons)
    except (agenda.AgendaIndisponible, ValueError, OSError) as exc:
        raison = fichiers.masquer_secrets(f"audit agenda ↔ facturé impossible : {exc}")
        modele.bloc_heures.raison_blocage = raison
        modele.bloc_anomalies.raison_blocage = raison
        return

    source = f"audit agenda ↔ Sessions du {du:%d/%m/%Y} au {au:%d/%m/%Y}"
    modules = _modules_in_progress(profil, du, au)
    par_module: dict[tuple[str, str], dict[str, Any]] = {}
    par_ecole: dict[str, dict[str, Any]] = {}
    for ecart in rapport.ecarts:
        module = (_pending_module(modules, ecart.ecole, ecart.date)
                  if ecart.nature == audit.TENUE_NON_FACTUREE and not ecart.dans_brouillon else None)
        if module is not None:
            cumul = par_module.setdefault((module.school, module.contract),
                                          {"m": module, "n": 0, "h": Decimal(0), "inc": 0})
            cumul["n"] += 1
            if ecart.heures_agenda is None:
                cumul["inc"] += 1
            else:
                cumul["h"] += Decimal(str(ecart.heures_agenda))
        elif ecart.nature == audit.TENUE_NON_FACTUREE:
            cumul = par_ecole.setdefault(ecart.ecole or "—", {"n": 0, "h": Decimal(0), "inc": 0, "br": 0})
            cumul["n"] += 1
            if ecart.heures_agenda is None:
                cumul["inc"] += 1
            else:
                cumul["h"] += Decimal(str(ecart.heures_agenda))
            if ecart.dans_brouillon:
                cumul["br"] += 1
        elif ecart.nature == audit.TENUE_NON_RECONNUE:
            modele.non_reconnus.append(Constat(f"{ecart.date:%d/%m/%Y} — {ecart.detail}", source, A_FAIRE))
        else:
            ecole = f" {ecart.ecole}" if ecart.ecole else ""
            modele.anomalies.append(Constat(f"{ecart.date:%d/%m/%Y}{ecole} [{ecart.nature}] — {ecart.detail}",
                                            source, URGENT))
    for ligne in rapport.lignes_non_datees:
        modele.anomalies.append(Constat(f"Sessions, ligne {ligne.rang} : date de séance vide (non rapprochée)",
                                        source, URGENT))
    for (_, _), c in sorted(par_module.items()):
        modele.pending_modules.append(PendingModuleHours(c["m"].school, c["m"].contract, c["m"].last_session,
                                                         c["n"], c["h"], c["inc"]))
    du_lot = _ecoles_du_lot(m)
    for ecole, c in sorted(par_ecole.items()):
        ligne = HeuresEcole(ecole, c["n"], c["h"], c["inc"], c["br"])
        (modele.heures if du_lot is None or ecole.upper() in du_lot else modele.heures_hors_lot).append(ligne)


def _modules_in_progress(profil: "Profil", du: date, au: date) -> list[Any]:
    """Modules « fin de module » pas encore finis (F-76), d'après la préparation la plus récente des
    mois de la période d'audit et du mois qui la suit ; [] sans préparation lisible.

    Une préparation illisible est ignorée ici : la page ne fait que montrer ces heures à part, elle
    ne les compte jamais comme facturées."""
    from facturation import preparation

    rang_du, rang_au = du.year * 12 + du.month - 1, au.year * 12 + au.month
    for rang in range(rang_au, rang_du - 1, -1):
        mois = f"{rang // 12}-{rang % 12 + 1:02d}"
        try:
            prep = preparation.lire_preparation(profil, mois)
        except Exception:  # noqa: BLE001 — préparation illisible : rien à montrer à part
            continue
        if prep is not None:
            return list(getattr(prep, "modules_in_progress", ()))
    return []


def _pending_module(modules: Sequence[Any], ecole: str | None, jour: date) -> Any | None:
    """Le module en cours de l'école dont la séance du `jour` fait partie (entre sa première et sa
    dernière séance), ou None."""
    for module in modules:
        if ecole and module.school == ecole.upper() and module.first_session <= jour <= module.last_session:
            return module
    return None


def _ecoles_du_lot(m: Any) -> set[str] | None:
    """Codes (majuscules) des écoles `Lot 1` de `Règles_facturation` ; None si l'onglet est illisible
    (tout reste alors dans le tableau principal, comme dans l'audit)."""
    from facturation import regles

    try:
        return {e.upper() for e in regles.ecoles_du_lot(regles.regles_par_ecole(m.regles_facturation))}
    except (ValueError, AttributeError):
        return None


def _nombre(valeur: Any) -> Decimal | None:
    """Nombre d'une cellule de `Cours` : nombre, ou texte « 3,5 » ; None si vide ou illisible."""
    if isinstance(valeur, bool) or valeur is None:
        return None
    if isinstance(valeur, (int, float, Decimal)):
        return Decimal(str(valeur))
    texte = str(valeur).strip().replace(" ", "").replace(" ", "")
    if _NOMBRE_RE.fullmatch(texte):
        try:
            return Decimal(texte.replace(",", "."))
        except InvalidOperation:
            return None
    return None


def _volumes(modele: ModeleSuivi, m: Any) -> None:
    from facturation import sessions

    if "Cours" in getattr(m, "suivi_invalide", {}):
        modele.bloc_volumes.raison_blocage = f"onglet « Cours » ignoré : {m.suivi_invalide['Cours']}"
        return
    for brute in m.cours:
        ecole_brute = brute.get("École")
        try:
            ecole = sessions.code_ecole(ecole_brute, m.ecoles) or str(ecole_brute or "")
        except ValueError:
            ecole = str(ecole_brute or "")
        volume = _nombre(brute.get("Volume contractuel (h)"))
        facturees = _nombre(brute.get("Heures facturées (h)"))
        part = None
        if volume is None or volume <= 0:
            etat, mot = A_FAIRE, "volume non renseigné"
        elif facturees is None:
            etat, mot = A_FAIRE, "heures facturées non renseignées"
        else:
            part = facturees / volume
            # Aucune alerte (décision d'Adrian du 10/12/2026) : la page montre seulement où l'on en est.
            if part >= 1:
                etat, mot = FAIT, "volume atteint" if part == 1 else "volume dépassé"
            else:
                etat, mot = EN_COURS, "sous le volume"
        modele.volumes.append(VolumeCours(
            ecole=ecole, module=str(brute.get("Module / Matière") or ""), classe=str(brute.get("Classe / Groupe") or ""),
            reference=str(brute.get("N° Devis lié") or ""), volume=volume, facturees=facturees, part=part,
            etat=etat, mot=mot,
        ))


_SEPARATEURS_NUMEROS = re.compile(r"[,;\n\r]+")
COL_HEURES_COMMANDEES = "Heures commandées (h)"


def _texte(valeur: Any) -> str:
    if valeur is None:
        return ""
    if isinstance(valeur, bool):
        return "oui" if valeur else "non"
    if isinstance(valeur, float) and valeur.is_integer():
        return str(int(valeur))
    return str(valeur).strip()


def _heures_commandees(valeur: Any) -> tuple[Decimal | None, str]:
    """(heures, "") ; (None, raison) si la cellule est vide, nulle, négative ou illisible.

    Accepte un nombre ou un texte « 20 », « 20,5 », « 20 h »."""
    if valeur is None or (isinstance(valeur, str) and not valeur.strip()):
        return None, "heures non renseignées"
    texte = valeur
    if isinstance(valeur, str):
        texte = valeur.strip().rstrip("hH").strip()
    heures = _nombre(texte)
    if heures is None:
        return None, f"heures commandées illisibles (« {_texte(valeur)} »)"
    if heures <= 0:
        return None, "heures non renseignées"
    return heures, ""


def _bons(modele: ModeleSuivi, m: Any) -> None:
    from facturation import registre, sessions

    if "Devis" in getattr(m, "suivi_invalide", {}):
        modele.bloc_bons.raison_blocage = f"onglet « Devis » ignoré : {m.suivi_invalide['Devis']}"
        return
    lignes, _ = sessions.lire_sessions(m)
    par_numero: dict[str, list] = {}
    for ligne in lignes:
        cle = registre.cle_numero(ligne.n_facture)
        if cle and not ligne.abandonnee:
            par_numero.setdefault(cle, []).append(ligne)
    abandonnes = {registre.cle_numero(n) for n in sessions.numeros_abandonnes(m.factures)}
    devis = list(getattr(m, "devis", []) or [])
    rangs = list(getattr(m, "rangs", {}).get("devis") or [])
    if len(rangs) != len(devis):
        rangs = list(range(2, len(devis) + 2))
    for rang, brute in zip(rangs, devis):
        n_devis, bon = _texte(brute.get("N° Devis")), _texte(brute.get("PO reçu"))
        cellule_heures = brute.get(COL_HEURES_COMMANDEES)
        if not (n_devis or bon or _texte(cellule_heures)):
            continue  # ligne de total ou de commentaire : pas un devis
        ecole_brute = brute.get("École")
        try:
            ecole = sessions.code_ecole(ecole_brute, m.ecoles) or _texte(ecole_brute)
        except ValueError:
            ecole = _texte(ecole_brute)
        numeros = tuple(n.strip() for n in _SEPARATEURS_NUMEROS.split(_texte(brute.get("N° Facture générée")))
                        if n.strip())
        rattachees, sans_ligne = [], []
        for numero in numeros:
            cle = registre.cle_numero(numero)
            if cle in abandonnes:
                continue
            trouvees = par_numero.get(cle, [])
            rattachees += trouvees
            if not trouvees:
                sans_ligne.append(numero)
        sans_duree = sum(1 for ligne in rattachees if ligne.duree_h is None)
        facturees = sum((Decimal(str(ligne.duree_h)) for ligne in rattachees if ligne.duree_h is not None), Decimal(0))
        commandees, raison = _heures_commandees(cellule_heures)
        restantes = None
        # Aucune alerte ni seuil (décision d'Adrian, F-65) : la page montre seulement où l'on en est.
        if commandees is None:
            etat, mot = A_FAIRE, raison
        elif sans_duree:
            etat, mot = A_FAIRE, f"heures facturées incomplètes ({sans_duree} ligne(s) de Sessions sans durée)"
        elif facturees >= commandees:
            restantes = Decimal(0)
            etat = FAIT
            mot = ("heures commandées atteintes" if facturees == commandees
                   else f"heures commandées dépassées de {_heures(facturees - commandees)}")
        else:
            restantes = commandees - facturees
            etat, mot = EN_COURS, "sous les heures commandées"
        modele.bons.append(BonCommande(
            rang=rang, ecole=ecole, module=_texte(brute.get("Module")), devis=n_devis, bon=bon,
            commandees=commandees, facturees=facturees, restantes=restantes, factures=numeros,
            nb_lignes=len(rattachees), sans_duree=sans_duree, sans_ligne=tuple(sans_ligne), etat=etat, mot=mot,
        ))


def construire_modele(profil: "Profil", *, mois: str | None = None, contenu_ics: bytes | None = None,
                      maintenant: datetime | None = None) -> ModeleSuivi:
    """Modèle de la page de suivi, lu dans le MASTER et l'agenda, sans rien écrire.

    Raises:
        ValueError: mois invalide, racine dans un dépôt git, MASTER invalide (`MasterInvalide`).
        FileNotFoundError: racine ou MASTER introuvable.
        master.MasterVerrouille: MASTER impossible à ouvrir.
    """
    from facturation.master import lire_master

    chemins.refuser_racine_dans_un_depot(profil.racine)
    if mois is not None:
        chemins.mois_valide(mois)
    if maintenant is None:
        maintenant = datetime.now(ZoneInfo(profil.fuseau))
    aujourd_hui = maintenant.date()
    m = lire_master(profil.master)
    modele = ModeleSuivi(entite=profil.entite, genere_le=maintenant, mois=mois, nom_master=profil.master.name,
                         periode_audit=_periode_audit(mois, aujourd_hui))
    _factures(modele, m, aujourd_hui)
    _audit(modele, profil, m, contenu_ics, maintenant)
    _volumes(modele, m)
    _bons(modele, m)
    return modele


# ──────────────────────────────────────────────────────────────────────
# Export (F-68, synchronisation Notion à venir)
# ──────────────────────────────────────────────────────────────────────


def _iso(jour: date | None) -> str:
    return jour.isoformat() if jour is not None else ""


def lignes_export(modele: ModeleSuivi) -> list[dict[str, str]]:
    """Une ligne par facture, en textes simples (dates ISO, montant au point décimal, "" si vide) :
    numero, ecole, mois, echeance, envoi, paiement, montant_ht, statut."""
    return [
        {
            "numero": f.n_facture,
            "ecole": f.ecole,
            "mois": f.mois,
            "echeance": _iso(f.echeance),
            "envoi": _iso(f.date_envoi),
            "paiement": _iso(f.date_paiement),
            "montant_ht": "" if f.montant_ht is None else f"{f.montant_ht.quantize(Decimal('0.01'))}",
            "statut": f.statut,
        }
        for f in modele.factures
    ]


# ──────────────────────────────────────────────────────────────────────
# Rendu HTML
# ──────────────────────────────────────────────────────────────────────


def _e(texte: Any) -> str:
    return html.escape(str(texte), quote=True)


def _jj(jour: date | None) -> str:
    return jour.strftime("%d/%m/%Y") if jour is not None else "—"


def _euros(montant: Decimal | None) -> str:
    if montant is None:
        return "—"
    arrondi = montant.quantize(Decimal("0.01"))
    entier, _, decimales = f"{abs(arrondi):.2f}".partition(".")
    milliers = f"{int(entier):,}".replace(",", " ")
    return f"{'-' if arrondi < 0 else ''}{milliers},{decimales} €"


def _heures(valeur: Decimal | None) -> str:
    if valeur is None:
        return "—"
    texte = f"{valeur.quantize(Decimal('0.01')):f}".rstrip("0").rstrip(".")
    return f"{texte.replace('.', ',')} h"


def _etat(etat: str, mot: str | None = None) -> str:
    forme = jetons.ETATS[etat]
    libelle = forme.mot if mot is None or mot == forme.mot else f"{forme.mot} · {mot}"
    return (f'<span class="etat etat-{forme.classe}" data-etat="{_e(forme.mot)}">'
            f'<span class="forme" aria-hidden="true">{forme.symbole}</span> {_e(libelle)}</span>')


def _origine(origine: str) -> str:
    forme = jetons.ORIGINES[origine]
    return (f'<span class="origine origine-{forme.classe}" title="{_e(forme.mot)}" '
            f'aria-label="{_e(forme.mot)}">{forme.symbole}</span>')


def _source(modele: ModeleSuivi, origine: str, texte: str) -> str:
    forme = jetons.ORIGINES[origine]
    return (f'<p class="source">{_origine(origine)} {_e(forme.mot)} — source : {_e(texte)} — '
            f'généré le {modele.genere_le:%d/%m/%Y à %H:%M}</p>')


def _bloque(bloc: Bloc) -> str:
    return f'<p class="bloque-raison">{_etat(BLOQUE)} {_e(bloc.raison_blocage)}</p>'


_CSS = """
*{box-sizing:border-box}
body{margin:0;background:var(--couleur-papier);color:var(--couleur-encre);font-family:var(--police-texte);
 font-size:15px;line-height:1.45}
main{max-width:1100px;margin:0 auto;padding:var(--espace-xl) var(--espace-l)}
h1,h2{font-family:var(--police-titres);font-weight:400;margin:0 0 var(--espace-s)}
h1{font-size:2.4rem} h2{font-size:1.7rem;border-bottom:1px solid var(--couleur-doux);padding-bottom:var(--espace-xs)}
section{margin-top:var(--espace-xl);break-inside:avoid-page}
.meta,.source{color:var(--couleur-attenue);font-size:.85rem;margin:var(--espace-xs) 0}
.chiffre,td.n{font-family:var(--police-chiffres);font-variant-numeric:tabular-nums}
.tuiles{display:flex;flex-wrap:wrap;gap:var(--espace-m);margin:var(--espace-m) 0}
.tuile{flex:1 1 180px;border:1px solid var(--couleur-doux);padding:var(--espace-m);background:transparent}
.tuile .chiffre{font-size:2rem;display:block}
.tuile .libelle{color:var(--couleur-attenue);font-size:.9rem}
.tuile.urgent{border:2px solid var(--couleur-accent)}
/* Un tableau large défile dans son cadre : sur un téléphone, le corps de la page ne déborde pas (F-33). */
.defile{overflow-x:auto;max-width:100%}
table{width:100%;border-collapse:collapse;margin:var(--espace-s) 0}
th,td{text-align:left;padding:var(--espace-xs) var(--espace-s);border-bottom:1px solid var(--couleur-doux);vertical-align:top}
th{font-weight:600;color:var(--couleur-attenue);font-size:.85rem}
td.n,th.n{text-align:right}
tr.urgent td{font-weight:600}
.etat{white-space:nowrap}
.etat-urgent{color:var(--couleur-accent);font-weight:700}
.etat-bloque{font-weight:700;text-decoration:underline}
.etat-fait,.etat-a-faire,.etat-en-cours{color:var(--couleur-encre)}
.origine{display:inline-block;min-width:1.2em;text-align:center;font-size:.85em}
.origine-llm{border:1px dashed var(--couleur-encre);padding:0 2px}
.origine-adrian{border:1px solid var(--couleur-encre);border-radius:50%;padding:0 3px}
.legende{display:flex;flex-wrap:wrap;gap:var(--espace-l);border:1px solid var(--couleur-doux);padding:var(--espace-s) var(--espace-m)}
.legende ul{list-style:none;margin:0;padding:0;display:flex;flex-wrap:wrap;gap:var(--espace-m)}
.legende strong{display:block;font-size:.85rem;color:var(--couleur-attenue)}
ul.constats{padding-left:0;list-style:none} ul.constats li{margin:var(--espace-s) 0}
.barre{display:inline-block;width:120px;height:.7em;border:1px solid var(--couleur-encre);vertical-align:middle}
.barre span{display:block;height:100%;background:var(--couleur-encre)}
.vide{color:var(--couleur-attenue);font-style:italic}
@media print{body{background:transparent;font-size:11pt} main{padding:0} section{margin-top:var(--espace-l)}}
"""


def _legende() -> str:
    origines = "".join(f"<li>{_origine(cle)} {_e(f.mot)}</li>" for cle, f in jetons.ORIGINES.items())
    etats = "".join(f"<li>{_etat(cle)}</li>" for cle in jetons.ETATS)
    return (f'<aside class="legende" data-bloc="legende"><div><strong>Origine des chiffres</strong><ul>{origines}</ul>'
            f'</div><div><strong>États</strong><ul>{etats}</ul></div></aside>')


def _tuile(libelle: str, valeur: str, origine: str, *, urgent: bool = False, etat: str | None = None) -> str:
    classe = "tuile urgent" if urgent else "tuile"
    mot = f" {_etat(etat)}" if etat else ""
    return (f'<div class="{classe}"><span class="chiffre">{_e(valeur)}</span>'
            f'<span class="libelle">{_origine(origine)} {_e(libelle)}</span>{mot}</div>')


def _bloc_factures(modele: ModeleSuivi) -> str:
    source = f"onglet « Factures » du MASTER ({modele.nom_master})"
    corps = ['<section id="factures" data-bloc="factures"><h2>Factures émises, payées, échues</h2>']
    if modele.bloc_factures.bloque:
        corps.append(_bloque(modele.bloc_factures))
    else:
        actives = [f for f in modele.factures if f.statut != "abandonnée"]
        payees = [f for f in actives if f.statut == "payée"]
        echues = modele.echues
        a_encaisser = sum((f.montant_ht for f in actives if f.statut != "payée" and f.montant_ht is not None), Decimal(0))
        corps.append('<div class="tuiles">')
        corps.append(_tuile("factures émises (hors abandonnées)", str(len(actives)), MOTEUR))
        corps.append(_tuile("factures payées", str(len(payees)), MOTEUR))
        corps.append(_tuile("factures échues non payées", str(len(echues)), MOTEUR, urgent=bool(echues),
                            etat=URGENT if echues else FAIT))
        corps.append(_tuile("reste à encaisser HT", _euros(a_encaisser), MOTEUR))
        corps.append("</div>")
        if not modele.factures:
            corps.append('<p class="vide">Aucune facture au registre pour cette période.</p>')
        else:
            corps.append(
                '<div class="defile"><table><thead><tr><th>N°</th><th>École</th><th>Mois</th><th>Échéance</th>'
                f"<th>Envoi {_origine(ADRIAN)}</th><th>Paiement {_origine(ADRIAN)}</th>"
                f'<th class="n">Montant HT {_origine(ADRIAN)}</th><th>État {_origine(MOTEUR)}</th></tr></thead><tbody>'
            )
            for f in modele.factures:
                retard = f" (+{f.retard_jours} j)" if f.retard_jours else ""
                classe = ' class="urgent"' if f.etat == URGENT else ""
                corps.append(
                    f'<tr{classe} data-facture="{_e(f.n_facture)}"><td>{_e(f.n_facture)}</td><td>{_e(f.ecole)}</td>'
                    f"<td>{_e(f.mois or f.periode)}</td><td>{_jj(f.echeance)}</td><td>{_jj(f.date_envoi)}</td>"
                    f'<td>{_jj(f.date_paiement)}</td><td class="n">{_euros(f.montant_ht)}</td>'
                    f"<td>{_etat(f.etat, f.statut + retard)}</td></tr>"
                )
            corps.append("</tbody></table></div>")
    corps.append(_source(modele, MOTEUR, f"{source} ; statuts et retards au {modele.genere_le:%d/%m/%Y}"))
    corps.append("</section>")
    return "".join(corps)


def _bloc_heures(modele: ModeleSuivi) -> str:
    du, au = modele.periode_audit
    corps = ['<section id="heures" data-bloc="heures"><h2>Heures faites, pas encore facturées</h2>']
    if modele.bloc_heures.bloque:
        corps.append(_bloque(modele.bloc_heures))
    elif not modele.heures and not modele.heures_hors_lot and not modele.pending_modules:
        corps.append(f'<p class="vide">{_etat(FAIT)} Aucune séance tenue sans facture sur la période.</p>')
    elif modele.heures:
        total = sum((h.heures for h in modele.heures), Decimal(0))
        corps.append('<div class="tuiles">')
        corps.append(_tuile("heures tenues non facturées", _heures(total), MOTEUR, etat=A_FAIRE))
        corps.append("</div>")
        corps.append('<div class="defile"><table><thead><tr><th>École</th><th class="n">Séances</th><th class="n">Heures</th>'
                     "<th>Dont</th><th>État</th></tr></thead><tbody>")
        for h in modele.heures:
            dont = []
            if h.dans_un_brouillon:
                dont.append(f"{h.dans_un_brouillon} dans un brouillon non émis")
            if h.incalculables:
                dont.append(f"{h.incalculables} aux heures incalculables")
            corps.append(f'<tr><td>{_e(h.ecole)}</td><td class="n">{h.seances}</td><td class="n">{_heures(h.heures)}</td>'
                         f"<td>{_e(' ; '.join(dont) or '—')}</td><td>{_etat(A_FAIRE)}</td></tr>")
        corps.append("</tbody></table></div>")
    if not modele.bloc_heures.bloque and modele.pending_modules:
        corps.append('<h3 id="heures-modules">Modules pas encore finis (rythme « fin de module »), facturés à leur '
                     'dernière séance</h3><div class="defile"><table><thead><tr><th>École</th><th>Contrat</th>'
                     '<th class="n">Séances</th><th class="n">Heures</th><th>Facture</th><th>État</th></tr></thead><tbody>')
        for pm in modele.pending_modules:
            facture = f"le mois du {pm.last_session:%d/%m/%Y}"
            if pm.incalculable:
                facture += f" ; {pm.incalculable} aux heures incalculables"
            corps.append(f'<tr><td>{_e(pm.school)}</td><td>{_e(pm.contract)}</td><td class="n">{pm.sessions}</td>'
                         f'<td class="n">{_heures(pm.hours)}</td><td>{_e(facture)}</td>'
                         f"<td>{_etat(EN_COURS, 'en attente de fin de module')}</td></tr>")
        corps.append("</tbody></table></div>")
    if not modele.bloc_heures.bloque and modele.heures_hors_lot:
        corps.append('<h3 id="heures-hors-lot">Écoles hors du lot (« Plus tard », sans règle), à part</h3>'
                     '<div class="defile"><table><thead><tr><th>École</th><th class="n">Séances</th><th class="n">Heures</th>'
                     "<th>État</th></tr></thead><tbody>")
        for h in modele.heures_hors_lot:
            corps.append(f'<tr><td>{_e(h.ecole)}</td><td class="n">{h.seances}</td><td class="n">{_heures(h.heures)}</td>'
                         f"<td>{_etat(A_FAIRE, 'hors lot')}</td></tr>")
        corps.append("</tbody></table></div>")
    corps.append(_source(modele, MOTEUR, f"agenda et onglet « Sessions », du {du:%d/%m/%Y} au {au:%d/%m/%Y}"))
    corps.append("</section>")
    return "".join(corps)


def _liste_constats(constats: Sequence[Constat]) -> str:
    return '<ul class="constats">' + "".join(
        f"<li>{_etat(c.etat)} {_origine(MOTEUR)} {_e(c.texte)} <span class=\"source\">({_e(c.source)})</span></li>"
        for c in constats
    ) + "</ul>"


def _bloc_anomalies(modele: ModeleSuivi) -> str:
    corps = ['<section id="anomalies" data-bloc="anomalies"><h2>Anomalies et créneaux non reconnus</h2>']
    if modele.bloc_anomalies.bloque:
        corps.append(_bloque(modele.bloc_anomalies))
    corps.append(f"<h3>Anomalies : {len(modele.anomalies)}</h3>")
    corps.append(_liste_constats(modele.anomalies) if modele.anomalies
                 else f'<p class="vide">{_etat(FAIT)} Aucune anomalie.</p>')
    corps.append(f"<h3>Créneaux non reconnus : {len(modele.non_reconnus)}</h3>")
    if modele.non_reconnus:
        corps.append(_liste_constats(modele.non_reconnus))
        corps.append('<p class="meta">À classer avec <code>facturation classer</code> : un créneau non reconnu '
                     "n'est jamais facturé.</p>")
    elif not modele.bloc_anomalies.bloque:
        corps.append(f'<p class="vide">{_etat(FAIT)} Aucun créneau à classer.</p>')
    corps.append(_source(modele, MOTEUR, "registre, onglet « Sessions » et audit agenda ↔ facturé"))
    corps.append("</section>")
    return "".join(corps)


def _bloc_ca(modele: ModeleSuivi) -> str:
    corps = ['<section id="ca" data-bloc="ca"><h2>Chiffre d\'affaires par école</h2>']
    if modele.bloc_factures.bloque:
        corps.append(_bloque(modele.bloc_factures))
    elif not modele.ca:
        corps.append('<p class="vide">Aucun montant au registre pour cette période.</p>')
    else:
        plus_grand = max(ca.facture for ca in modele.ca) or Decimal(1)
        corps.append('<div class="defile"><table><thead><tr><th>École</th><th class="n">Factures</th><th class="n">Facturé HT</th>'
                     '<th class="n">Encaissé</th><th class="n">À encaisser</th><th class="n">Dont échu</th>'
                     "<th>Part</th></tr></thead><tbody>")
        for ca in modele.ca:
            largeur = int(max(Decimal(0), ca.facture) / plus_grand * 100) if plus_grand > 0 else 0
            echu = _euros(ca.echu) + (f" {_etat(URGENT)}" if ca.echu > 0 else "")
            corps.append(
                f'<tr data-ecole="{_e(ca.ecole)}"><td>{_e(ca.ecole)}</td><td class="n">{ca.nb_factures}</td>'
                f'<td class="n">{_euros(ca.facture)}</td><td class="n">{_euros(ca.encaisse)}</td>'
                f'<td class="n">{_euros(ca.a_encaisser)}</td><td class="n">{echu}</td>'
                f'<td><span class="barre" aria-hidden="true"><span style="width:{largeur}%"></span></span></td></tr>'
            )
        total = sum((ca.facture for ca in modele.ca), Decimal(0))
        corps.append(f'<tr><td><strong>Total</strong></td><td></td><td class="n"><strong>{_euros(total)}</strong></td>'
                     "<td></td><td></td><td></td><td></td></tr></tbody></table></div>")
    corps.append(_source(modele, MOTEUR, f"somme des « Total HT » de l'onglet « Factures » ({modele.nom_master}), "
                                         "factures abandonnées exclues"))
    corps.append("</section>")
    return "".join(corps)


def _bloc_volumes(modele: ModeleSuivi) -> str:
    corps = ['<section id="volumes" data-bloc="volumes"><h2>Heures facturées contre volume contractuel</h2>']
    if modele.bloc_volumes.bloque:
        corps.append(_bloque(modele.bloc_volumes))
    elif not modele.volumes:
        corps.append('<p class="vide">Onglet « Cours » vide : aucun volume à suivre.</p>')
    else:
        corps.append('<p class="meta">Suivi sans alerte. '
                     "Le volume se lit par ligne de cours ; les heures commandées par bon de commande sont dans "
                     "le bloc « Bons de commande ».</p>")
        corps.append('<div class="defile"><table><thead><tr><th>École</th><th>Module</th><th>Classe</th><th>Devis lié</th>'
                     '<th class="n">Facturées</th><th class="n">Volume</th><th class="n">Part</th><th>État</th>'
                     "</tr></thead><tbody>")
        for v in modele.volumes:
            part = "—" if v.part is None else f"{int((v.part * 100).to_integral_value())} %"
            classe = ' class="urgent"' if v.etat == URGENT else ""
            corps.append(f"<tr{classe}><td>{_e(v.ecole)}</td><td>{_e(v.module)}</td><td>{_e(v.classe)}</td>"
                         f'<td>{_e(v.reference or "—")}</td><td class="n">{_heures(v.facturees)}</td>'
                         f'<td class="n">{_heures(v.volume)}</td><td class="n">{part}</td>'
                         f"<td>{_etat(v.etat, v.mot)}</td></tr>")
        corps.append("</tbody></table></div>")
    corps.append(_source(modele, MOTEUR, f"onglet « Cours » du MASTER ({modele.nom_master}), colonnes « Heures "
                                         "facturées (h) » et « Volume contractuel (h) »"))
    corps.append("</section>")
    return "".join(corps)


def _bloc_bons(modele: ModeleSuivi) -> str:
    corps = ['<section id="bons-de-commande" data-bloc="bons-de-commande"><h2>Bons de commande</h2>']
    if modele.bloc_bons.bloque:
        corps.append(_bloque(modele.bloc_bons))
    elif not modele.bons:
        corps.append('<p class="vide">Onglet « Devis » absent ou vide : aucun bon de commande à suivre.</p>')
    else:
        corps.append('<p class="meta">Suivi sans alerte ni seuil : heures commandées, facturées et restantes, '
                     "par ligne de l'onglet « Devis », toutes périodes confondues.</p>")
        corps.append(
            "<div class=\"defile\"><table><thead><tr><th>École</th><th>Module</th><th>N° Devis</th>"
            f"<th>Bon de commande (PO reçu) {_origine(ADRIAN)}</th>"
            f'<th class="n">Commandées {_origine(ADRIAN)}</th><th class="n">Facturées {_origine(MOTEUR)}</th>'
            f'<th class="n">Restantes {_origine(MOTEUR)}</th><th>Factures rattachées</th>'
            f"<th>État {_origine(MOTEUR)}</th></tr></thead><tbody>"
        )
        for b in modele.bons:
            if b.factures:
                rattachees = f"{', '.join(b.factures)} ({b.nb_lignes} ligne(s) de Sessions)"
                if b.sans_ligne:
                    rattachees += f" ; sans ligne dans Sessions : {', '.join(b.sans_ligne)}"
            else:
                rattachees = "aucune"
            commandees = _heures(b.commandees) if b.commandees is not None else "heures non renseignées"
            corps.append(
                f'<tr data-bon="{_e(b.rang)}"><td>{_e(b.ecole or "—")}</td><td>{_e(b.module or "—")}</td>'
                f'<td>{_e(b.devis or "—")}</td><td>{_e(b.bon or "—")}</td>'
                f'<td class="n">{_e(commandees)}</td><td class="n">{_heures(b.facturees)}</td>'
                f'<td class="n">{_heures(b.restantes)}</td><td>{_e(rattachees)}</td>'
                f"<td>{_etat(b.etat, b.mot)}</td></tr>"
            )
        corps.append("</tbody></table></div>")
    corps.append(_source(modele, MOTEUR, f"onglet « Devis » du MASTER ({modele.nom_master}), colonnes « PO reçu », "
                                         f"« {COL_HEURES_COMMANDEES} » (saisies par Adrian) et « N° Facture générée » ; "
                                         "heures facturées : « Durée_h » de l'onglet « Sessions », N° abandonnés exclus"))
    corps.append("</section>")
    return "".join(corps)


def page_html(modele: ModeleSuivi) -> str:
    """Page HTML autonome (CSS inline, sans JavaScript ni ressource externe)."""
    portee = f"mois {modele.mois}" if modele.mois else "toutes les factures du registre"
    du, au = modele.periode_audit
    titre = f"Suivi de facturation — entité {modele.entite}"
    return (
        '<!DOCTYPE html>\n<html lang="fr"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>{_e(titre)}</title><style>\n{jetons.variables_css()}{_CSS}</style></head><body><main>"
        f"<header><h1>{_e(titre)}</h1>"
        f'<p class="meta" data-genere-le="{modele.genere_le.isoformat()}">Généré le {modele.genere_le:%d/%m/%Y à %H:%M} '
        f"par <code>facturation suivi</code> — {_e(portee)} ; audit du {du:%d/%m/%Y} au {au:%d/%m/%Y} — "
        f"MASTER {_e(modele.nom_master)}, lu sans écriture. Page figée : relancez la commande pour la mettre à jour.</p>"
        f"</header>{_legende()}{_bloc_factures(modele)}{_bloc_heures(modele)}{_bloc_anomalies(modele)}"
        f"{_bloc_ca(modele)}{_bloc_volumes(modele)}{_bloc_bons(modele)}</main></body></html>\n"
    )


def chemin_page(profil: "Profil", mois: str | None) -> Path:
    """`<racine>/<ENTITE>/_sorties/suivi/suivi[_AAAA-MM].html`."""
    nom = f"suivi_{mois}.html" if mois else "suivi.html"
    return chemins.dossier_sorties(profil) / DOSSIER_SUIVI / nom


def ecrire_page(profil: "Profil", modele: ModeleSuivi) -> Path:
    """Écrit la page (atomique) sous `_sorties/suivi/` et rend son chemin ; jamais dans un dépôt."""
    chemins.refuser_racine_dans_un_depot(profil.racine)
    chemin = chemin_page(profil, modele.mois)
    fichiers.ecrire_texte_atomique(chemin, page_html(modele))
    return chemin


__all__ = [
    "Bloc", "BonCommande", "CaEcole", "Constat", "FactureSuivi", "HeuresEcole", "ModeleSuivi", "VolumeCours",
    "chemin_page", "construire_modele", "ecrire_page", "lignes_export", "page_html",
]
