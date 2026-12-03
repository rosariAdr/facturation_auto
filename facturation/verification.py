"""verification.py — Contrôle d'une installation à partir d'un profil (F-02).

`facturation profil verifier` passe ces contrôles avant tout lancement : un
problème bloquant (ERREUR) empêcherait de préparer les factures, un point
d'ATTENTION ne bloque pas encore mais le deviendra à un lot suivant.

Depuis F-20, elle signale aussi en ATTENTION un jour de préparation autre que le 20 (ADR027) et,
sous Windows, une tâche planifiée absente ou qui pointe vers un interpréteur introuvable (lecture
seule : `schtasks /Query`). `💡 [proposé — à valider]` Elle signale aussi la `Date limite d'envoi`
illisible d'une école à cycle (onglet, colonne, école) : la notification de la tâche, elle, ne nomme
pas l'école (Q-H4).

Depuis P-0b, la vérification signale aussi en ATTENTION chaque onglet de suivi que l'outil
n'a pas pu lire (`Master.suivi_invalide`) et chaque perte qu'un enregistrement du MASTER par
l'outil entraînerait (`master.fidelite_aller_retour`, qui travaille sur une copie temporaire).
Un MASTER que `lire_master` refuse (colonne obligatoire manquante, fichier illisible…) est une
ERREUR : toute préparation échouerait (revue de P-0b). Un MASTER qui ne s'ouvre pas parce qu'il
est ouvert dans Excel ou verrouillé reste une ATTENTION, comme le classeur ouvert.

Depuis F-26b (recettes du 30/11 et du 01/12/2026), elle signale aussi : en ERREUR, une racine placée
dans un dépôt git (que les autres commandes refusent, `chemins.refuser_racine_dans_un_depot`) ; en
ATTENTION, le fichier de verrou d'Excel ou de LibreOffice laissé à côté du MASTER ou d'un classeur d'école,
avec sa date (`master.fichier_d_ouverture`), un onglet `Règles_facturation` ou `Correspondances` vide ou
absent (sans règles, aucune facture ne serait préparée ; sans correspondances, chaque séance serait à classer
à la main) et une école à cycle du lot sans `Date limite d'envoi`. Une école `Plus tard` ou `Hors facturation`
n'est plus dite « sans coordonnées » ni « incomplète ».

Rien n'est écrit : la vérification ne fait que lire.
"""

from __future__ import annotations

import shutil
import sys
import warnings
from dataclasses import dataclass
from pathlib import Path

from openpyxl import load_workbook

from facturation import chemins, config, master, regles
from facturation import pcf_format as fmt
from facturation.config import Profil

OK, ATTENTION, ERREUR = "OK", "ATTENTION", "ERREUR"

ONGLETS_OBLIGATOIRES = ("Coordonnées", "Sessions")
ONGLETS_SUIVI = ("Cours", "Tarifs", "Écoles", "Devis")

_EMPLACEMENTS_LIBREOFFICE_WINDOWS = (
    Path(r"C:\Program Files\LibreOffice\program\soffice.exe"),
    Path(r"C:\Program Files (x86)\LibreOffice\program\soffice.exe"),
)


@dataclass(frozen=True)
class Constat:
    niveau: str
    sujet: str
    message: str


def trouver_libreoffice() -> Path | None:
    """Chemin de l'exécutable LibreOffice, ou None s'il est introuvable."""
    for nom in ("soffice", "libreoffice"):
        trouve = shutil.which(nom)
        if trouve:
            return Path(trouve)
    if sys.platform == "win32":
        for chemin in _EMPLACEMENTS_LIBREOFFICE_WINDOWS:
            if chemin.exists():
                return chemin
    return None


def verifier(profil: Profil) -> list[Constat]:
    """Contrôle le profil, les données et les outils. Renvoie la liste des constats."""
    constats: list[Constat] = [
        Constat(OK, "Profil", f"{profil.chemin} — {profil.nom}, entité {profil.entite}"),
    ]
    constats += _verifier_donnees(profil)
    constats += _verifier_classeurs_ecoles(profil)
    constats += _verifier_gabarit(profil)
    constats += _verifier_agenda(profil)
    constats += _verifier_pdf(profil)
    constats += _verifier_planification(profil)
    return constats


def _verifier_donnees(profil: Profil) -> list[Constat]:
    if not profil.racine.is_dir():
        return [Constat(
            ERREUR, "Données",
            f"dossier introuvable : {profil.racine}. Si c'est un lecteur Google Drive "
            "pour ordinateur, vérifiez que l'application est lancée et la session ouverte.",
        )]
    constats = [Constat(OK, "Données", f"dossier trouvé : {profil.racine}")]
    try:
        chemins.refuser_racine_dans_un_depot(profil.racine)
    except ValueError as exc:  # préparer, émettre, valider, audit, registre et recontrôler la refusent
        constats.append(Constat(ERREUR, "Données", str(exc)))

    if not profil.master.is_file():
        constats.append(Constat(ERREUR, "MASTER", f"fichier introuvable : {profil.master}"))
        return constats

    ouvert = master.fichier_d_ouverture(profil.master)
    if ouvert is not None:
        logiciel, presence = ouvert
        constats.append(Constat(
            ATTENTION, "MASTER",
            f"le fichier semble ouvert dans {logiciel} ({presence}) : fermez-le avant toute écriture ; s'il "
            "n'est ouvert sur aucun poste, ce fichier est resté après une fermeture brutale : supprimez-le",
        ))

    try:
        wb = load_workbook(profil.master, read_only=True)
        onglets = set(wb.sheetnames)
        wb.close()
    except Exception as exc:  # fichier corrompu, verrouillé, non synchronisé…
        constats.append(Constat(ERREUR, "MASTER", f"illisible : {exc}"))
        return constats

    manquants = [o for o in ONGLETS_OBLIGATOIRES if o not in onglets]
    if manquants:
        constats.append(Constat(ERREUR, "MASTER", f"onglets obligatoires absents : {', '.join(manquants)}"))
        return constats
    absents_suivi = [o for o in ONGLETS_SUIVI if o not in onglets]
    if absents_suivi:
        constats.append(Constat(ATTENTION, "MASTER", f"onglets de suivi absents : {', '.join(absents_suivi)}"))
    constats.append(Constat(OK, "MASTER", f"{profil.master.name} lisible, {len(onglets)} onglets"))
    constats += _verifier_lecture_et_fidelite(profil)

    fmt.set_data_root(profil.racine)
    try:
        donnees = fmt._load_master_data(profil.entite, refresh=True)
    except RuntimeError as exc:
        constats.append(Constat(ERREUR, "Coordonnées", str(exc)))
        return constats
    constats.append(Constat(
        OK, "Coordonnées",
        f"émetteur « {donnees['emetteur']['nom']} », SIRET, IBAN et BIC présents",
    ))

    # Mentions obligatoires de la facture (ADR030) : sans elles, toute facture est bloquée.
    if not fmt.emetteur_porte_ei(donnees["emetteur"]["nom"]):
        constats.append(Constat(
            ERREUR, "Coordonnées",
            f"le nom de l'émetteur « {donnees['emetteur']['nom']} » ne porte pas la mention "
            "« EI » ni « Entrepreneur individuel » (ADR030) : factures bloquées",
        ))
    try:
        fmt.get_nda(entite=profil.entite)
    except ValueError as exc:
        constats.append(Constat(ERREUR, "Coordonnées", f"{exc} Factures bloquées (ADR030)."))

    # Une école remise à plus tard ou hors facturation n'est pas facturée : ses coordonnées ne bloquent rien.
    hors_lot = _ecoles_hors_lot(profil)
    destinataires = {code: dest for code, dest in donnees["destinataires"].items()
                     if str(code).strip().upper() not in hors_lot}
    incomplets = sorted(code for code, dest in destinataires.items() if dest is None)
    if incomplets:
        constats.append(Constat(
            ATTENTION, "Coordonnées",
            f"destinataires sans coordonnées (factures bloquées) : {', '.join(incomplets)}",
        ))
    partiels = sorted(
        f"{code} ({', '.join(manquants)})"
        for code, dest in destinataires.items()
        if dest is not None and (manquants := fmt.champs_destinataire_manquants(dest))
    )
    if partiels:
        constats.append(Constat(
            ATTENTION, "Coordonnées",
            f"destinataires incomplets (factures bloquées) : {', '.join(partiels)}",
        ))
    return constats


def _verifier_lecture_et_fidelite(profil: Profil) -> list[Constat]:
    """MASTER refusé par l'outil : une ERREUR. Onglets de suivi illisibles et pertes d'un
    enregistrement par l'outil : une ATTENTION chacun."""
    constats: list[Constat] = []
    try:
        lu = master.lire_master(profil.master)
    except master.MasterVerrouille as exc:  # classeur ouvert ou verrouillé : passager
        constats.append(Constat(ATTENTION, "MASTER", f"lecture par l'outil impossible : {exc}"))
    except (master.MasterInvalide, OSError) as exc:
        constats.append(Constat(
            ERREUR, "MASTER", f"refusé par l'outil, aucune facture ne peut être préparée : {exc}",
        ))
    else:
        for onglet, message in lu.suivi_invalide.items():
            constats.append(Constat(ATTENTION, "MASTER", f"onglet de suivi « {onglet} » ignoré : {message}"))
        # Première cause de la recette du 30/11 : sans elles, « aucune facture à préparer », sans autre mot.
        # Sans Correspondances, une séance classée à la main (décision « classer ») donne encore son brouillon.
        for onglet, lignes, effet in (
            ("Règles_facturation", lu.regles_facturation,
             "aucune école n'est au lot 1, `preparer` ne préparera aucune facture"),
            ("Correspondances", lu.correspondances,
             "aucune séance de l'agenda n'est reconnue d'office, chacune devra être classée à la main "
             "(`facturation classer`)"),
        ):
            if not lignes:
                constats.append(Constat(ATTENTION, onglet, f"onglet vide ou absent du MASTER : {effet}"))
    try:
        pertes = master.fidelite_aller_retour(profil.master)
    except (master.MasterInvalide, OSError) as exc:
        constats.append(Constat(ATTENTION, "MASTER", f"contrôle de fidélité impossible : {exc}"))
    else:
        for perte in pertes:
            constats.append(Constat(ATTENTION, "MASTER", f"un enregistrement par l'outil changerait le classeur : {perte}"))
    return constats


def _regles(profil: Profil) -> dict:
    """Règles de facturation du MASTER ; {} si elles ne se lisent pas (signalé ailleurs : ERREUR du MASTER, ou
    refus à la préparation). Une règle écartée l'est à la préparation, pas ici."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", regles.RegleEcartee)
            return regles.regles_par_ecole(master.lire_master(profil.master).regles_facturation)
    except Exception:  # noqa: BLE001 — la vérification ne fait que lire
        return {}


def _forme(valeur: object) -> str:
    return " ".join(str(valeur or "").split()).casefold()


def _ecoles_hors_lot(profil: Profil) -> set[str]:
    """Codes des écoles qui ont une ligne `Plus tard` ou `Hors facturation` dans `Règles_facturation` et aucune
    au lot 1. Lu sur les lignes telles quelles : une ligne illisible, écartée par `regles_par_ecole`, garde
    l'école hors facturation (MASTER_SCHEMA). Vide si le MASTER ne se lit pas."""
    try:
        lignes = master.lire_master(profil.master).regles_facturation
    except Exception:  # noqa: BLE001 — la vérification ne fait que lire ; l'erreur est signalée ailleurs
        return set()
    statuts: dict[str, set[str]] = {}
    for ligne in lignes:
        code = str(ligne.get("École") or "").strip().upper()
        if code:
            statuts.setdefault(code, set()).add(_forme(ligne.get("Statut lot")))
    hors = {_forme(s) for s in regles.STATUTS_HORS_LOT}
    return {code for code, vus in statuts.items() if vus & hors and _forme(regles.LOT_DEFAUT) not in vus}


def _verifier_classeurs_ecoles(profil: Profil) -> list[Constat]:
    """Fichier de verrou d'Excel ou de LibreOffice à côté d'un classeur d'école (`<ENTITE>/<dossier>/*.xlsx`) :
    sans ce contrôle, il n'apparaissait qu'à l'émission, après la validation."""
    if not profil.dossier_entite.is_dir():
        return []
    ignores = {profil.dossier_sorties, profil.master.parent / master.DOSSIER_SAUVEGARDES}
    constats: list[Constat] = []
    for classeur in sorted(profil.dossier_entite.glob("*/*.xlsx")):
        if classeur.name.startswith("~$") or classeur.parent in ignores:
            continue
        ouvert = master.fichier_d_ouverture(classeur)
        if ouvert is not None:
            logiciel, presence = ouvert
            constats.append(Constat(
                ATTENTION, "Classeur d'école",
                f"{classeur.parent.name}/{classeur.name} semble ouvert dans {logiciel} ({presence}) : fermez-le "
                "avant l'émission ; s'il n'est ouvert sur aucun poste, ce fichier est resté après une fermeture "
                "brutale : supprimez-le",
            ))
    return constats


def _verifier_gabarit(profil: Profil) -> list[Constat]:
    gabarit = fmt.gabarit_pour(profil.entite)
    if not gabarit.is_file():
        return [Constat(ERREUR, "Gabarit", f"introuvable : {gabarit}")]
    sorte = "standard" if gabarit == fmt.GABARIT_STANDARD else "propre à l'entité"
    return [Constat(OK, "Gabarit", f"{gabarit.name} ({sorte})")]


def _verifier_agenda(profil: Profil) -> list[Constat]:
    if profil.agenda_source == "api":
        return [Constat(ATTENTION, "Agenda", "source « api » : prévue en option, pas encore disponible")]
    fichier = profil.agenda_fichier_url_secrete
    if fichier is None:
        return [Constat(
            ATTENTION, "Agenda",
            "aucune adresse iCal secrète déclarée : lancez `facturation profil agenda` "
            "(nécessaire à partir du lot 1)",
        )]
    if not fichier.is_file():
        # Seul le nom s'affiche : le chemin complet pourrait contenir l'adresse elle-même (FA-10).
        return [Constat(
            ATTENTION, "Agenda",
            f"fichier d'adresse iCal introuvable : {fichier.name} "
            "(déclaré dans le profil, [agenda] fichier_url_secrete)",
        )]
    try:
        # utf-8-sig : un fichier retouché au Bloc-notes ou sous PowerShell 5 peut commencer par un BOM.
        adresse = fichier.read_text(encoding="utf-8-sig").strip()
    except (OSError, UnicodeDecodeError):
        # Ni l'erreur d'origine ni le contenu : ils pourraient citer l'adresse.
        return [Constat(
            ERREUR, "Agenda",
            f"{fichier.name} illisible (attendu : du texte UTF-8) : relancez `facturation profil agenda`",
        )]
    # L'adresse est un secret : on ne l'affiche jamais, on contrôle seulement sa forme.
    if not config.adresse_ical_valide(adresse):
        return [Constat(
            ERREUR, "Agenda",
            f"le contenu de {fichier.name} n'est pas une adresse iCal (https://….ics, sans espace) : "
            "relancez `facturation profil agenda`",
        )]
    return [Constat(OK, "Agenda", f"adresse iCal secrète présente dans {fichier.name} (non affichée)")]


def _verifier_pdf(profil: Profil) -> list[Constat]:
    if profil.pdf_moteur == "excel":
        return [Constat(ATTENTION, "PDF", "moteur « excel » : prévu en option (ADR021), pas encore disponible")]
    soffice = trouver_libreoffice()
    if soffice is None:
        return [Constat(ATTENTION, "PDF", "LibreOffice introuvable : nécessaire pour exporter les PDF")]
    return [Constat(OK, "PDF", f"LibreOffice trouvé : {soffice}")]


def _verifier_planification(profil: Profil) -> list[Constat]:
    """Jour de préparation (ADR027) et, sous Windows, tâche planifiée de l'entité (F-20)."""
    constats: list[Constat] = []
    if profil.lancement_jour != 20:
        constats.append(Constat(
            ATTENTION, "Lancement",
            f"jour = {profil.lancement_jour} dans le profil, [lancement] : ADR027 : mettez jour = 20 (préparation le 20)",
        ))
    from facturation import planification

    lues = _regles(profil)
    illisibles = planification.dates_illisibles(lues)
    absentes = planification.dates_absentes(lues)
    if absentes:
        constats.append(Constat(
            ATTENTION, "Règles_facturation",
            f"école à cycle sans « Date limite d'envoi » : {', '.join(absentes)} : pas de préparation anticipée, "
            f"préparation le {profil.lancement_jour} avec les autres ; indiquez un jour du mois (« 18 » ou « 18 12:00 »)",
        ))
    if illisibles:
        constats.append(Constat(
            ATTENTION, "Règles_facturation",
            f"colonne « Date limite d'envoi » illisible pour {', '.join(illisibles)} (école à cycle) : attendu un "
            f"jour du mois (« 18 » ou « 18 12:00 ») ; sinon, préparation le {profil.lancement_jour} avec les autres",
        ))
    if sys.platform != "win32":
        return constats

    try:
        etat = planification.etat_tache(profil)
    except Exception as exc:  # noqa: BLE001 — la vérification ne fait que lire
        return constats + [Constat(ATTENTION, "Tâche planifiée", f"état illisible : {exc}")]
    nom = etat.get("tâche", "")
    if etat.get("présente") != "oui":
        constats.append(Constat(
            ATTENTION, "Tâche planifiée", f"tâche « {nom} » absente : installez-la avec `facturation tache installer`",
        ))
    elif etat.get("interpréteur trouvé") != "oui":
        constats.append(Constat(
            ATTENTION, "Tâche planifiée",
            f"la tâche « {nom} » pointe vers un interpréteur introuvable ({etat.get('interpréteur') or 'aucun'}) : "
            "relancez `facturation tache installer`",
        ))
    else:
        constats.append(Constat(OK, "Tâche planifiée", f"« {nom} », chaque jour à {etat.get('heure')}"))
    return constats
