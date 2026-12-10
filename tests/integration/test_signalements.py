"""Signalements après émission : recontrôle, persistance et commandes `facturation recontroler` et
`facturation signalements` (F-23, `facturation/apres_emission.py` et `facturation/commandes/signalements.py` ;
banque de tests : T-SIG-01, T-SIG-04 et T-SIG-07 vus par `lancer_recontrole`, T-SIG-05, T-SIG-06, T-SIG-09
et T-SIG-15 à T-SIG-25, et, pour les constats de revue, T-SIG-26 à T-SIG-29, T-SIG-32 à T-SIG-34 et
T-SIG-37 ; T-SIG-38 (F-26) ; `detecter`, pure, est dans tests/unit/test_apres_emission.py).

Tests d'acceptation écrits avant l'implémentation : chaque test importe `facturation.apres_emission` (ou
`facturation.cli`) lui-même, pour que l'absence du module fasse échouer les tests sans bloquer la collecte
des autres. Racine de données, MASTER, pièces d'émission au format de F-17 et profils fictifs créés dans
`tmp_path`, hors de tout dépôt (`tests.aide_signalements`) ; T-SIG-06 passe par une vraie émission
(`emission.emettre`, convertisseur PDF fictif). L'agenda est un contenu .ics fictif injecté
(`contenu_ics`, `--fichier`) ou rendu par un téléchargement remplacé : aucun accès réseau.

Contrat (contrats des vagues 3 à 5, § 1 et § 10, avec les § 15 et 16, qui priment) :
- `lancer_recontrole(profil, *, du=None, au=None, contenu_ics=None, maintenant=None)` rend les
  signalements nouveaux ; fenêtre par défaut du 1er du mois M−2 à la fin du mois M+1 (Q-I2), agenda lu
  sur la fenêtre avec 2 jours de marge ; un événement annulé (exclu par `lire_ics`) est « supprimé » ;
- aucune écriture dans le MASTER ni dans les classeurs ; persistance dans `_sorties/signalements.jsonl`,
  en ajout seul, sous `verrou_ecriture` : `constat` pour un id nouveau seulement, `disparu` quand
  l'agenda est revenu à l'état facturé, `traitement` pour la suite donnée par Adrian ;
  `_sorties/signalements.txt` réécrit de façon atomique ; ouvert = constat sans traitement ni
  disparition ;
- `signalements_ouverts(profil)`, `traiter(profil, id, *, suite, commentaire="")`,
  `section_apercu(profil, *, aujourd_hui)` (lit les signalements enregistrés, sans relire l'agenda) ;
- § 1.1 : entité explicite, fichier d'état d'une autre entité refusé (`ValueError`), racine dans un dépôt
  refusée au début d'une commande qui écrit ; § 1.5 : verrou d'un autre poste → `MasterVerrouille` ;
- `facturation recontroler [--mois AAAA-MM | --du … --au …] [--fichier AGENDA.ics] [--profil]` liste les
  signalements nouveaux et ouverts, dit « ne pas envoyer en l'état » pour une facture pas encore
  envoyée, et rend 3 s'il reste un signalement ouvert, 0 sinon (1 : erreur, 2 : usage, § 1.6) ;
  `facturation signalements [--tous] [--profil]` ; `facturation signalements traiter ID --suite "…"
  [--commentaire "…"]`.

Lectures retenues (`💡 [proposé — à valider]`), là où le contrat se tait :
- M est le mois de `maintenant` ; `du` et `au` donnés remplacent la fenêtre par défaut ; une période
  inversée est une `ValueError` qui le dit ; les bornes de la marge sont incluses (29/11 lu pour une
  fenêtre qui commence le 01/12, 28/11 non) ;
- `lancer_recontrole` laisse remonter `AgendaIndisponible`, `MasterVerrouille` et la `ValueError` d'une
  racine dans un dépôt, sans rien écrire ;
- `traiter` refuse un id inconnu et une suite hors de `SUITES` par une `ValueError` qui les nomme (la
  seconde cite aussi les suites admises), sans rien écrire ; un signalement traité ne rouvre pas au
  recontrôle suivant ; `premier_constat` reste la date du premier constat ;
- `section_apercu` rend None sans signalement ouvert, sinon (titre, lignes) où les lignes citent le N° ;
- `signalements.txt` cite le N° et la nature de chaque signalement ouvert ;
- `--mois` de `recontroler` désigne la période examinée (du 1er au dernier jour du mois), comme pour
  `audit`, et ne se combine pas avec `--du` / `--au` (erreur d'usage, code 2) ;
- `facturation signalements` rend 3 s'il reste un signalement ouvert, 0 sinon (§ 1.6) ; `traiter` rend
  0 quand il a enregistré la suite, 1 sur un id inconnu, 1 ou 2 sur une suite inconnue ; `--tous` montre
  aussi les signalements traités, avec leur suite ;
- dans les commandes, l'échéance des factures fictives est lointaine (31/12/2099), pour que le statut
  affiché ne dépende pas de la date du poste ; le profil de `signalements traiter` passe par
  `FACTURATION_PROFIL` (place de `--profil` après une sous-action non fixée par le contrat).
"""

from __future__ import annotations

import copy
import shutil
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest

from facturation import chemins, journal, master
from facturation.agenda import AgendaIndisponible
from tests import aide_preparation as aide
from tests.aide_emission import (
    ABC,
    N_ABC,
    N_ECO,
    SEANCES_EMISSION,
    agenda_fictif,
    arborescence,
    cellules,
    cite,
    classeur_abc,
    classeur_eco,
    ecrire_verrou_autre_poste,
    emettre,
    faux_convertisseur,
    mapping_texte,
    pcf_restaure,  # noqa: F401  (fixture)
    piece,
    scenario,
    sha256,
)
from tests.aide_preparation import PARIS, SeanceFictive, ics, standard
from tests.aide_signalements import (
    DEPLACEE_DANS,
    DEPLACEE_HORS,
    DUREE_MODIFIEE,
    HIST_1,
    HIST_2_SANS_REGLE,
    MAINTENANT_RECONTROLE,
    N_HIST,
    NE_PAS_ENVOYER,
    NON_RECONNUE,
    SOURCE_PIECE,
    SOURCE_SESSIONS,
    SUITES,
    SUPPRIMEE,
    ae,
    avec_cours_econometrie,
    de_la_facture,
    deplacee,
    ecrire_piece_copiee,
    emettre_fictif,
    evenements,
    fichier_signalements,
    fichier_texte,
    historique,
    ics_annule,
    ligne_historique,
    remplacee,
    sans,
    un_seul,
)

pytestmark = [pytest.mark.integration, pytest.mark.usefixtures("pcf_restaure")]

MOIS = "2026-12"
# Échéances lointaines : le statut affiché par les commandes (date du poste) reste « émise ».
LOINTAINES = {N_ABC: {"Échéance": date(2099, 12, 31)}, N_ECO: {"Échéance": date(2099, 12, 31)}}


def recontroler(p, agenda=SEANCES_EMISSION, *, contenu: bytes | None = None, **options):
    """`lancer_recontrole` sur le contenu .ics de l'agenda donné, à l'heure du 15/01/2027 par défaut."""
    options.setdefault("maintenant", MAINTENANT_RECONTROLE)
    return ae().lancer_recontrole(p, contenu_ics=contenu if contenu is not None else ics(agenda), **options)


def ouverts(p) -> list:
    return ae().signalements_ouverts(p)


def _a(jour: str) -> datetime:
    return datetime.strptime(jour, "%Y-%m-%d").replace(hour=12, tzinfo=PARIS)


# ──────────────────────────────────────────────────────────────────────
# T-SIG-01 et T-SIG-04 — le recontrôle enregistre ce qu'il constate, et rien d'autre
# ──────────────────────────────────────────────────────────────────────


def test_t_sig_01_recontrole_enregistre_le_constat(tmp_path):
    """T-SIG-01 — abc-2 supprimée : `lancer_recontrole` rend un signalement nouveau (« supprimée »,
    R_ABC001), l'enregistre par un seul événement `constat` (entité ROSARI, N° dans le signalement), et
    il est ouvert."""
    p = emettre_fictif(tmp_path)
    s = un_seul(recontroler(p, sans("abc-2")), N_ABC)
    assert (s.nature, s.cle_seance) == (SUPPRIMEE, aide.cle(standard("abc-2")))
    (constat,) = evenements(p, "constat")
    assert (constat["id"], constat["entite"]) == (s.id, "ROSARI")
    assert N_ABC in mapping_texte(constat["signalement"])
    assert [o.id for o in ouverts(p)] == [s.id]


def test_t_sig_01_evenement_annule_compte_comme_supprime(tmp_path):
    """T-SIG-01 — abc-2 est toujours dans l'agenda, mais annulée (STATUS:CANCELLED) : `lire_ics`
    l'exclut, elle est « supprimée »."""
    p = emettre_fictif(tmp_path)
    s = un_seul(recontroler(p, contenu=ics_annule(SEANCES_EMISSION, "abc-2")), N_ABC)
    assert (s.nature, s.cle_seance) == (SUPPRIMEE, aide.cle(standard("abc-2")))


def test_t_sig_04_recontrole_sans_changement_aucun_constat(tmp_path):
    """T-SIG-04 — agenda identique à l'état facturé : rien de nouveau, aucun `constat`, rien d'ouvert.
    Garde cassée : sur un second jeu, abc-2 supprimée donne un constat."""
    p = emettre_fictif(tmp_path / "inchange")
    assert recontroler(p) == []
    assert evenements(p, "constat") == []
    assert ouverts(p) == []
    garde = emettre_fictif(tmp_path / "garde")
    un_seul(recontroler(garde, sans("abc-2")), N_ABC)
    assert len(evenements(garde, "constat")) == 1


# ──────────────────────────────────────────────────────────────────────
# T-SIG-05 — pas de doublon ; un signalement traité sort des ouverts
# ──────────────────────────────────────────────────────────────────────


def test_t_sig_05_pas_de_doublon_et_traite_sort_des_ouverts(tmp_path):
    """T-SIG-05 — le même constat, trois jours plus tard, n'est pas nouveau : aucun second `constat`,
    un seul ouvert, premier constat inchangé. `traiter` (« avoir à faire ») l'enregistre et le sort des
    ouverts ; un recontrôle suivant, agenda toujours modifié, ne le rouvre pas."""
    p = emettre_fictif(tmp_path)
    s = un_seul(recontroler(p, sans("abc-2")), N_ABC)

    assert recontroler(p, sans("abc-2"), maintenant=MAINTENANT_RECONTROLE + timedelta(days=3)) == []
    assert [e["id"] for e in evenements(p, "constat")] == [s.id]
    (ouvert,) = ouverts(p)
    assert (ouvert.id, ouvert.n_facture, ouvert.nature) == (s.id, N_ABC, SUPPRIMEE)
    assert ouvert.premier_constat == MAINTENANT_RECONTROLE

    ae().traiter(p, s.id, suite="avoir à faire", commentaire="Avoir fictif à préparer")
    assert ouverts(p) == []
    (traitement,) = evenements(p, "traitement")
    assert (traitement["id"], traitement["suite"], traitement["commentaire"]) == (
        s.id, "avoir à faire", "Avoir fictif à préparer")

    assert recontroler(p, sans("abc-2"), maintenant=MAINTENANT_RECONTROLE + timedelta(days=6)) == []
    assert ouverts(p) == []
    assert len(evenements(p, "constat")) == 1


# ──────────────────────────────────────────────────────────────────────
# T-SIG-06 — aucune écriture dans le MASTER ni dans les classeurs (vraie émission)
# ──────────────────────────────────────────────────────────────────────


def test_t_sig_06_master_et_classeurs_identiques_cellule_a_cellule(tmp_path, monkeypatch):
    """T-SIG-06 — après une vraie émission (R_ABC001, R_ECO001), un recontrôle qui signale abc-2
    supprimée laisse le MASTER et les deux classeurs d'école identiques cellule à cellule (et octet à
    octet), et aucun fichier n'est créé, modifié ni supprimé, hors `signalements.jsonl` et
    `signalements.txt` (ni sauvegarde, ni PDF, ni pièce d'émission, ni `preparation.json`, ni
    journal). La pièce écrite par F-17 se relit : source « pièce d'émission », statut « émise »."""
    faux_convertisseur(monkeypatch)
    p, _ = scenario(tmp_path)
    assert cite(emettre(p).emises, ABC, N_ABC)  # garde : la facture est bien émise
    classeurs = [p.master, classeur_abc(p), classeur_eco(p)]
    avant = {chemin: cellules(chemin) for chemin in classeurs}
    empreintes = {chemin: sha256(chemin) for chemin in classeurs}
    ecrits = {f"{p.entite}/_sorties/signalements.jsonl", f"{p.entite}/_sorties/signalements.txt"}
    reste = {k: v for k, v in arborescence(p.racine).items() if k not in ecrits}
    assert any("/_sorties/emissions/" in k for k in reste)  # garde : `_sorties/` est bien comparé

    s = un_seul(recontroler(p, sans("abc-2")), N_ABC)

    assert (s.nature, s.source, s.statut_facture) == (SUPPRIMEE, SOURCE_PIECE, "émise")
    for chemin in classeurs:
        assert cellules(chemin) == avant[chemin], chemin
        assert sha256(chemin) == empreintes[chemin], chemin
    assert {k: v for k, v in arborescence(p.racine).items() if k not in ecrits} == reste


# ──────────────────────────────────────────────────────────────────────
# T-SIG-07 — facture historique, par le recontrôle
# ──────────────────────────────────────────────────────────────────────


def test_t_sig_07_facture_historique_vue_par_le_recontrole(tmp_path):
    """T-SIG-07 — R_ABC007 (octobre 2026, payée, sans pièce), recontrôlée le 20/11/2026 (fenêtre de
    septembre à décembre) : hist-2 absente de l'agenda est signalée, source « Sessions (rapprochement
    approché) »."""
    p = emettre_fictif(tmp_path, emises=(), **historique("payée"))
    s = un_seul(recontroler(p, [HIST_1], maintenant=_a("2026-11-20")), N_HIST)
    assert (s.nature, s.source, s.statut_facture) == (SUPPRIMEE, SOURCE_SESSIONS, "payée")


# ──────────────────────────────────────────────────────────────────────
# T-SIG-09 — agenda revenu à l'état facturé
# ──────────────────────────────────────────────────────────────────────


def test_t_sig_09_agenda_revenu_a_l_etat_facture_disparu(tmp_path):
    """T-SIG-09 — abc-2 supprimée puis remise dans l'agenda : le recontrôle suivant ne rend rien de
    nouveau, enregistre un événement `disparu` pour ce signalement, qui n'est plus ouvert ; aucun second
    `constat`."""
    p = emettre_fictif(tmp_path)
    s = un_seul(recontroler(p, sans("abc-2")), N_ABC)
    assert [o.id for o in ouverts(p)] == [s.id]  # garde

    assert recontroler(p, maintenant=MAINTENANT_RECONTROLE + timedelta(days=1)) == []

    assert [e["id"] for e in evenements(p, "disparu")] == [s.id]
    assert ouverts(p) == []
    assert len(evenements(p, "constat")) == 1


# ──────────────────────────────────────────────────────────────────────
# T-SIG-15 — fenêtre examinée
# ──────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("maintenant", "examinee"),
    [
        (_a("2026-10-31"), False),  # M = octobre : du 01/08 au 30/11
        (_a("2026-11-01"), True),   # M = novembre : décembre est M+1
        (_a("2027-02-28"), True),   # M = février : décembre est M−2
        (_a("2027-03-01"), False),  # M = mars : du 01/01 au 30/04
    ],
    ids=["M-octobre", "M-novembre", "M-fevrier", "M-mars"],
)
def test_t_sig_15_fenetre_par_defaut_de_m_moins_2_a_m_plus_1(tmp_path, maintenant, examinee):
    """T-SIG-15 — sans `du` ni `au`, la facture de décembre 2026 (abc-2 supprimée) n'est examinée que
    si décembre tombe entre le mois M−2 et le mois M+1 de `maintenant` : bornes de la fenêtre des deux
    côtés (les cas « hors fenêtre » sont gardés par les cas « dans la fenêtre », sur le même jeu)."""
    p = emettre_fictif(tmp_path)
    signales = de_la_facture(recontroler(p, sans("abc-2"), maintenant=maintenant), N_ABC)
    assert len(signales) == (1 if examinee else 0), signales


@pytest.mark.parametrize(("jour", "nature"), [("2026-11-29", DEPLACEE_HORS), ("2026-11-28", SUPPRIMEE)],
                         ids=["marge-29-11", "hors-marge-28-11"])
def test_t_sig_15_agenda_lu_avec_deux_jours_de_marge(tmp_path, jour, nature):
    """T-SIG-15 — le 15/02/2027, la fenêtre va du 01/12/2026 au 31/03/2027 et l'agenda est lu à partir
    du 29/11/2026 : abc-1 déplacée au 29/11 y est retrouvée par son UID (« déplacée hors période ») ;
    déplacée au 28/11, elle n'est pas lue (« supprimée »)."""
    p = emettre_fictif(tmp_path)
    agenda = remplacee("abc-1", deplacee("abc-1", jour))
    s = un_seul(recontroler(p, agenda, maintenant=_a("2027-02-15")), N_ABC)
    assert (s.nature, s.cle_seance) == (nature, aide.cle(standard("abc-1")))


@pytest.mark.parametrize(("du", "au", "examinee"),
                         [(date(2026, 12, 1), date(2026, 12, 31), True), (date(2027, 1, 1), date(2027, 1, 31), False)],
                         ids=["decembre", "janvier"])
def test_t_sig_15_periode_donnee(tmp_path, du, au, examinee):
    """T-SIG-15 — `du` et `au` donnés remplacent la fenêtre par défaut : la facture de décembre est
    examinée sur décembre, pas sur janvier."""
    p = emettre_fictif(tmp_path)
    signales = de_la_facture(recontroler(p, sans("abc-2"), du=du, au=au), N_ABC)
    assert len(signales) == (1 if examinee else 0), signales


def test_t_sig_15_periode_inversee_refusee(tmp_path):
    """T-SIG-15 — `du` postérieur à `au` : `ValueError` qui dit la période inversée, rien d'écrit."""
    p = emettre_fictif(tmp_path)
    with pytest.raises(ValueError, match="(?i)invers"):
        recontroler(p, sans("abc-2"), du=date(2026, 12, 31), au=date(2026, 12, 1))
    assert not fichier_signalements(p).exists()


# ──────────────────────────────────────────────────────────────────────
# T-SIG-16 à T-SIG-18 — agenda, verrou, racine
# ──────────────────────────────────────────────────────────────────────


def test_t_sig_16_agenda_telecharge_quand_rien_n_est_injecte(tmp_path, monkeypatch):
    """T-SIG-16 — sans `contenu_ics`, l'agenda est téléchargé, une seule fois."""
    p = emettre_fictif(tmp_path)
    appels = agenda_fictif(monkeypatch, ics(sans("abc-2")))
    un_seul(ae().lancer_recontrole(p, maintenant=MAINTENANT_RECONTROLE), N_ABC)
    assert appels == [1]


def test_t_sig_16_agenda_injoignable_rien_n_est_ecrit(tmp_path, monkeypatch):
    """T-SIG-16 — agenda injoignable : `AgendaIndisponible` remonte, aucun fichier de la racine n'est
    créé ni modifié."""
    p = emettre_fictif(tmp_path)
    agenda_fictif(monkeypatch, injoignable=True)
    avant = aide.arborescence(p.racine)
    with pytest.raises(AgendaIndisponible):
        ae().lancer_recontrole(p, maintenant=MAINTENANT_RECONTROLE)
    assert aide.arborescence(p.racine) == avant


def test_t_sig_17_verrou_d_un_autre_poste(tmp_path):
    """T-SIG-17 (§ 1.5) — le verrou de l'entité est tenu par un autre poste : `MasterVerrouille`,
    aucun signalement enregistré, verrou laissé tel quel."""
    p = emettre_fictif(tmp_path)
    verrou = ecrire_verrou_autre_poste(p)
    contenu = verrou.read_text(encoding="utf-8")
    with pytest.raises(master.MasterVerrouille):
        recontroler(p, sans("abc-2"))
    assert not fichier_signalements(p).exists()
    assert verrou.read_text(encoding="utf-8") == contenu


def test_t_sig_18_racine_dans_un_depot_refusee(tmp_path):
    """T-SIG-18 (§ 1.1) — racine de données placée dans un dépôt git : `ValueError` qui le dit, rien
    d'écrit."""
    p = emettre_fictif(tmp_path / "depot")
    (tmp_path / "depot" / ".git").mkdir()
    avant = aide.arborescence(p.racine)
    with pytest.raises(ValueError, match="dépôt"):
        recontroler(p, sans("abc-2"))
    assert aide.arborescence(p.racine) == avant


# ──────────────────────────────────────────────────────────────────────
# T-SIG-19 — traiter
# ──────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("suite", SUITES)
def test_t_sig_19_chaque_suite_ferme_le_signalement(tmp_path, suite):
    """T-SIG-19 — chacune des trois suites est acceptée : un événement `traitement` (id, suite,
    commentaire), et le signalement n'est plus ouvert."""
    p = emettre_fictif(tmp_path)
    s = un_seul(recontroler(p, sans("abc-2")))
    ae().traiter(p, s.id, suite=suite, commentaire="Commentaire fictif")
    assert ouverts(p) == []
    (traitement,) = evenements(p, "traitement")
    assert (traitement["id"], traitement["suite"], traitement["commentaire"]) == (s.id, suite, "Commentaire fictif")


def test_t_sig_19_traiter_refuse_un_id_ou_une_suite_inconnus(tmp_path):
    """T-SIG-19 — un id inconnu, ou une suite hors de `SUITES` : `ValueError` qui les nomme (et cite
    les suites admises), aucun `traitement` enregistré, le signalement reste ouvert."""
    p = emettre_fictif(tmp_path)
    s = un_seul(recontroler(p, sans("abc-2")))
    with pytest.raises(ValueError, match="000000000000"):
        ae().traiter(p, "000000000000", suite="sans suite")
    with pytest.raises(ValueError) as refus:
        ae().traiter(p, s.id, suite="autre chose")
    assert "autre chose" in str(refus.value) and "avoir à faire" in str(refus.value)
    assert evenements(p, "traitement") == []
    assert [o.id for o in ouverts(p)] == [s.id]


# ──────────────────────────────────────────────────────────────────────
# T-SIG-20 à T-SIG-22 — section de l'aperçu, entité, signalements.txt
# ──────────────────────────────────────────────────────────────────────


def test_t_sig_20_section_apercu_sans_relire_l_agenda(tmp_path, monkeypatch):
    """T-SIG-20 — `section_apercu` rend None tant que rien n'est ouvert, puis (titre, lignes) qui citent
    R_ABC001, et de nouveau None une fois le signalement traité ; l'agenda n'est jamais téléchargé."""
    p = emettre_fictif(tmp_path)
    appels = agenda_fictif(monkeypatch, injoignable=True)
    jour = MAINTENANT_RECONTROLE.date()
    assert ae().section_apercu(p, aujourd_hui=jour) is None

    s = un_seul(recontroler(p, sans("abc-2")))
    section = ae().section_apercu(p, aujourd_hui=jour)
    assert section is not None
    titre, lignes = section
    assert isinstance(titre, str) and titre.strip()
    assert isinstance(lignes, list) and all(isinstance(ligne, str) for ligne in lignes)
    assert N_ABC in "\n".join(lignes)

    ae().traiter(p, s.id, suite="sans suite")
    assert ae().section_apercu(p, aujourd_hui=jour) is None
    assert appels == []


def test_t_sig_21_signalements_d_une_autre_entite_refuses(tmp_path):
    """T-SIG-21 (§ 1.1) — `signalements.jsonl` porte un constat de l'entité KAUR : la lecture pour ROSARI
    est refusée, `ValueError` qui nomme l'entité trouvée."""
    p = emettre_fictif(tmp_path)
    journal.ajouter_evenement(fichier_signalements(p), "constat", poste="POSTE-TEST", entite="KAUR",
                              id="0123456789ab", signalement={"n_facture": "K_ABC001"})
    with pytest.raises(ValueError, match="KAUR"):
        ae().signalements_ouverts(p)


def test_t_sig_22_signalements_txt_cite_le_signalement(tmp_path):
    """T-SIG-22 — après le recontrôle, `_sorties/signalements.txt` existe et cite le N° et la nature du
    signalement ouvert."""
    p = emettre_fictif(tmp_path)
    recontroler(p, sans("abc-2"))
    texte = fichier_texte(p).read_text(encoding="utf-8-sig")
    assert N_ABC in texte and SUPPRIMEE in texte, texte


# ──────────────────────────────────────────────────────────────────────
# T-SIG-23 à T-SIG-25 — commandes
# ──────────────────────────────────────────────────────────────────────


def _cli(arguments: list[str], capsys, monkeypatch, p=None) -> tuple[int, str, str]:
    """Lance `facturation …` dans le processus ; rend (code, sortie, erreurs). Avec `p`, le profil
    passe par `FACTURATION_PROFIL`."""
    from facturation import cli

    if p is not None:
        monkeypatch.setenv("FACTURATION_PROFIL", str(p.chemin))
    capsys.readouterr()
    try:
        code = cli.main(arguments)
    except SystemExit as exc:
        code = exc.code if isinstance(exc.code, int) else (0 if exc.code is None else 1)
    sortie = capsys.readouterr()
    return code, sortie.out, sortie.err


def _fichier(tmp_path: Path, agenda) -> Path:
    chemin = tmp_path / "agenda_fictif.ics"
    chemin.write_bytes(ics(agenda))
    return chemin


def _recontroler_cli(tmp_path, p, agenda, capsys, monkeypatch) -> tuple[int, str, str]:
    return _cli(["recontroler", "--mois", MOIS, "--fichier", str(_fichier(tmp_path, agenda)),
                 "--profil", str(p.chemin)], capsys, monkeypatch)


def _sans_apostrophe_courbe(texte: str) -> str:
    return texte.replace("’", "'").casefold()


@pytest.mark.parametrize(("agenda", "attendu"), [(SEANCES_EMISSION, 0), (sans("abc-2"), 3)],
                         ids=["inchange-0", "supprimee-3"])
def test_t_sig_23_commande_recontroler_code_de_retour(tmp_path, monkeypatch, capsys, agenda, attendu):
    """T-SIG-23 — `facturation recontroler --mois 2026-12 --fichier …` : 0 sans signalement ; 3 avec abc-2
    supprimée, et la sortie cite R_ABC001 et la nature."""
    p = emettre_fictif(tmp_path, factures=LOINTAINES)
    code, sortie, erreur = _recontroler_cli(tmp_path, p, agenda, capsys, monkeypatch)
    assert code == attendu, sortie + erreur
    if attendu == 3:
        assert N_ABC in sortie and SUPPRIMEE in sortie, sortie


@pytest.mark.parametrize(("factures", "avertit"),
                         [({}, True), ({"Date d'envoi": date(2027, 1, 5), "Statut": "envoyée"}, False)],
                         ids=["emise", "envoyee"])
def test_t_sig_23_ne_pas_envoyer_en_l_etat_seulement_avant_l_envoi(tmp_path, monkeypatch, capsys, factures, avertit):
    """T-SIG-23 — abc-2 supprimée : pour R_ABC001 pas encore envoyée, la commande dit « ne pas envoyer en
    l'état » ; une fois envoyée, elle ne le dit pas (chaque cas garde l'autre). Code 3 dans les deux cas."""
    p = emettre_fictif(tmp_path, factures={N_ABC: {**LOINTAINES[N_ABC], **factures}})
    code, sortie, erreur = _recontroler_cli(tmp_path, p, sans("abc-2"), capsys, monkeypatch)
    assert code == 3 and N_ABC in sortie, sortie + erreur
    assert (NE_PAS_ENVOYER in _sans_apostrophe_courbe(sortie)) is avertit, sortie


def test_t_sig_24_commandes_signalements_lister_traiter_tous(tmp_path, monkeypatch, capsys):
    """T-SIG-24 — `facturation signalements` liste le signalement ouvert (code 3) ; `signalements traiter
    ID --suite "avoir à faire" --commentaire …` l'enregistre (code 0) ; ensuite `signalements` ne le
    montre plus (code 0), `signalements --tous` le montre avec sa suite, et `recontroler` rend 0 (plus
    rien d'ouvert)."""
    p = emettre_fictif(tmp_path, factures=LOINTAINES)
    s = un_seul(recontroler(p, sans("abc-2")))
    profil = ["--profil", str(p.chemin)]

    code, sortie, erreur = _cli(["signalements", *profil], capsys, monkeypatch)
    assert code == 3 and s.id in sortie and N_ABC in sortie, sortie + erreur

    code, sortie, erreur = _cli(["signalements", "traiter", s.id, "--suite", "avoir à faire",
                                 "--commentaire", "Avoir fictif"], capsys, monkeypatch, p)
    assert code == 0, sortie + erreur
    (traitement,) = evenements(p, "traitement")
    assert (traitement["id"], traitement["suite"], traitement["commentaire"]) == (s.id, "avoir à faire", "Avoir fictif")

    code, sortie, erreur = _cli(["signalements", *profil], capsys, monkeypatch)
    assert code == 0 and s.id not in sortie, sortie + erreur
    code, sortie, erreur = _cli(["signalements", "--tous", *profil], capsys, monkeypatch)
    assert s.id in sortie and "avoir à faire" in sortie, sortie + erreur

    code, sortie, erreur = _recontroler_cli(tmp_path, p, sans("abc-2"), capsys, monkeypatch)
    assert code == 0, sortie + erreur


def test_t_sig_25_commande_traiter_id_ou_suite_inconnus(tmp_path, monkeypatch, capsys):
    """T-SIG-25 — `signalements traiter` d'un id inconnu : code 1, message qui cite l'id ; d'une suite
    inconnue : code 1 ou 2, message qui cite la suite ; aucun `traitement` enregistré."""
    p = emettre_fictif(tmp_path)
    s = un_seul(recontroler(p, sans("abc-2")))

    code, sortie, erreur = _cli(["signalements", "traiter", "000000000000", "--suite", "sans suite"],
                                capsys, monkeypatch, p)
    assert code == 1 and "000000000000" in sortie + erreur, sortie + erreur

    code, sortie, erreur = _cli(["signalements", "traiter", s.id, "--suite", "autre chose"], capsys, monkeypatch, p)
    assert code in (1, 2) and "autre chose" in sortie + erreur, sortie + erreur
    assert evenements(p, "traitement") == []


@pytest.mark.parametrize("cas", ["fichier-absent", "mois-et-periode", "agenda-injoignable", "verrou"])
def test_t_sig_25_commande_recontroler_erreurs(tmp_path, monkeypatch, capsys, cas):
    """T-SIG-25 — `facturation recontroler` : fichier .ics absent (code 1, le message nomme le fichier),
    `--mois` avec `--du` / `--au` (code 2, le message cite `--mois`), agenda injoignable (code 1, message
    sans trace Python), verrou d'un autre poste (code 1, le message nomme le poste) ; aucun signalement
    enregistré."""
    p = emettre_fictif(tmp_path, factures=LOINTAINES)
    profil = ["--profil", str(p.chemin)]
    if cas == "fichier-absent":
        arguments, attendu, cite_ = ["recontroler", "--mois", MOIS, "--fichier", str(tmp_path / "absent.ics")], 1, "absent.ics"
    elif cas == "mois-et-periode":
        arguments, attendu, cite_ = ["recontroler", "--mois", MOIS, "--du", "01/12/2026", "--au", "31/12/2026"], 2, "--mois"
    elif cas == "agenda-injoignable":
        agenda_fictif(monkeypatch, injoignable=True)
        arguments, attendu, cite_ = ["recontroler", "--mois", MOIS], 1, "injoignable"
    else:
        ecrire_verrou_autre_poste(p)
        arguments = ["recontroler", "--mois", MOIS, "--fichier", str(_fichier(tmp_path, sans("abc-2")))]
        attendu, cite_ = 1, "AUTRE-POSTE-FICTIF"

    code, sortie, erreur = _cli([*arguments, *profil], capsys, monkeypatch)

    assert code == attendu, sortie + erreur
    if cite_ is not None:
        assert cite_ in sortie + erreur, sortie + erreur
    assert "Traceback" not in sortie + erreur
    assert not fichier_signalements(p).exists()


# ──────────────────────────────────────────────────────────────────────
# Constats de revue de F-23 (29/11/2026)
# ──────────────────────────────────────────────────────────────────────


def _remplacer_master(p, autre) -> None:
    """Le MASTER de `p` remplacé par celui d'un autre état fictif (Adrian a modifié le classeur)."""
    shutil.copyfile(autre.master, p.master)


@pytest.mark.parametrize(("mois", "total"), [("2026-09", Decimal("0")), ("2026-11", Decimal("-37.02"))],
                         ids=["piece-hors-fenetre", "piece-dans-la-fenetre"])
def test_t_sig_26_recontrole_seance_d_une_serie_deplacee_dans_la_periode(tmp_path, mois, total):
    """T-SIG-26 — série hebdomadaire (un seul UID) : R_ABC000 a facturé abc-2 le 10 du mois `mois`
    (septembre, hors de la fenêtre du 15/01/2027 ; ou novembre, dedans) ; abc-2 du 10/12 passe au
    17/12. R_ABC001 a un seul signalement, « déplacée dans la période », écarts nuls ; le total des
    écarts signalés vaut celui de la seule séance qui manque (0, ou −37,02 € pour le 10/11), pas −37,02 € de
    plus pour une séance qui a bien eu lieu."""
    p = emettre_fictif(tmp_path)
    ecrire_piece_copiee(p, "R_ABC000", [deplacee("abc-2", f"{mois}-10")], periode=chemins.mois_valide(mois))
    resultat = recontroler(p, remplacee("abc-2", deplacee("abc-2", "2026-12-17")))
    s = un_seul(de_la_facture(resultat, N_ABC))
    assert (s.nature, s.delta_heures, s.delta_ht) == (DEPLACEE_DANS, 0, 0)
    assert sum(x.delta_ht for x in resultat) == total, resultat


ABC_4 = SeanceFictive("abc-4", "2026-12-17", "09:00", "12:00", "Statistiques M1", "#ABC-M1-STATS")


@pytest.mark.parametrize("cas", ["classer-un-creneau-a-classer", "classer-sous-une-autre-cle-tarif", "exclure"])
def test_t_sig_27_decisions_du_mois_respectees(tmp_path, cas):
    """T-SIG-27 — décisions de F-16b au journal de décembre, appliquées par la préparation, donc par la
    facture émise : « Réunion pédagogique » classée pour ABC (1 h), abc-1 classée sous la clé tarif
    d'Économétrie M2, ou abc-4 (17/12) exclue. Le recontrôle, sur le même agenda, ne signale rien : ni
    « reclassée » (vers « à classer », ou vers la clé tarif de `Correspondances`), ni « ajoutée dans
    une période facturée ». Garde : la décision a bien servi à l'émission."""
    surcharges = {}
    if cas == "classer-un-creneau-a-classer":
        seance = standard("inconnu-1")
        decision = ("classer", aide.cle(seance), aide.valeurs_classer())
    elif cas == "classer-sous-une-autre-cle-tarif":
        seance = standard("abc-1")
        decision = ("classer", aide.cle(seance),
                    aide.valeurs_classer(module="Économétrie", promotion="M2", cle_tarif="ABC|Économétrie|M2"))
        surcharges = avec_cours_econometrie()
    else:
        seance = ABC_4
        decision = ("exclure", aide.cle(seance), {"raison": "Séance fictive offerte"})
    agenda = list(dict.fromkeys([*SEANCES_EMISSION, seance]))
    p = emettre_fictif(tmp_path, seances=agenda, decisions=[decision], **surcharges)
    lignes = {ligne["uid"]: ligne for ligne in piece(p, N_ABC)["brouillon"]["lignes"]}
    if cas == "exclure":
        assert seance.uid not in lignes, lignes
    else:
        assert lignes[seance.uid]["classee_par"] == "décision", lignes

    assert recontroler(p, agenda) == []
    assert evenements(p, "constat") == []


@pytest.mark.parametrize("contexte", ["fenetre-de-decembre", "facturee-en-janvier"])
def test_t_sig_28_ligne_deja_traitee_ne_rouvre_pas_sous_une_autre_nature(tmp_path, contexte):
    """T-SIG-28 — abc-1 passe du 03/12 au 07/01/2027 ; le signalement de la ligne de R_ABC001 est traité
    (« avoir à faire »). Au recontrôle suivant, l'agenda n'a pas bougé, seul le contexte change : la
    fenêtre (premier recontrôle sur décembre, qui ne lit pas le 07/01 ; le suivant sur la fenêtre par
    défaut), ou la séance du 07/01 facturée entre-temps par R_ABC002 (janvier). La même ligne
    facturée, aux mêmes écarts (−3 h, −37,02 €), ne rouvre pas sous une autre nature : rien de nouveau,
    rien d'ouvert (sinon, un second avoir pour la même séance)."""
    p = emettre_fictif(tmp_path)
    janvier = deplacee("abc-1", "2027-01-07")
    agenda = remplacee("abc-1", janvier)
    if contexte == "fenetre-de-decembre":
        s = un_seul(recontroler(p, agenda, du=date(2026, 12, 1), au=date(2026, 12, 31)), N_ABC)
    else:
        s = un_seul(recontroler(p, agenda), N_ABC)
        assert s.nature == DEPLACEE_HORS
    assert (s.delta_heures, s.delta_ht) == (-3, Decimal("-37.02"))
    ae().traiter(p, s.id, suite="avoir à faire")
    if contexte == "facturee-en-janvier":
        ecrire_piece_copiee(p, "R_ABC002", [janvier], periode=(date(2027, 1, 1), date(2027, 1, 31)))

    assert recontroler(p, agenda, maintenant=MAINTENANT_RECONTROLE + timedelta(days=1)) == []
    assert ouverts(p) == []


@pytest.mark.parametrize(("envoi", "avertit"), [(None, True), (date(2025, 12, 20), False)],
                         ids=["echue-jamais-envoyee", "echue-envoyee"])
def test_t_sig_29_ne_pas_envoyer_une_facture_echue_jamais_envoyee(tmp_path, monkeypatch, capsys, envoi, avertit):
    """T-SIG-29 — R_ABC001, échéance du 15/01/2026 passée (statut affiché « échue », quelle que soit la
    date du poste), abc-2 supprimée : sans date d'envoi, la facture n'est pas encore envoyée, la
    commande dit « ne pas envoyer en l'état » ; avec une date d'envoi, elle ne le dit pas (chaque cas
    garde l'autre)."""
    colonnes = {"Échéance": date(2026, 1, 15), **({"Date d'envoi": envoi} if envoi else {})}
    p = emettre_fictif(tmp_path, factures={N_ABC: colonnes, N_ECO: LOINTAINES[N_ECO]})
    code, sortie, erreur = _recontroler_cli(tmp_path, p, sans("abc-2"), capsys, monkeypatch)
    assert code == 3 and N_ABC in sortie, sortie + erreur
    assert (NE_PAS_ENVOYER in _sans_apostrophe_courbe(sortie)) is avertit, sortie


def test_t_sig_29_plus_d_avertissement_une_fois_la_facture_envoyee(tmp_path, monkeypatch, capsys):
    """T-SIG-29 — abc-2 supprimée, constatée quand R_ABC001 était « émise » : la commande dit « ne pas
    envoyer en l'état ». Adrian envoie ensuite la facture (date d'envoi au MASTER) : le recontrôle
    suivant, même agenda, ne le dit plus (le statut n'est pas celui, figé, du constat)."""
    p = emettre_fictif(tmp_path / "avant", factures=LOINTAINES)
    code, sortie, erreur = _recontroler_cli(tmp_path, p, sans("abc-2"), capsys, monkeypatch)
    assert code == 3 and NE_PAS_ENVOYER in _sans_apostrophe_courbe(sortie), sortie + erreur  # garde

    envoyee = {N_ABC: {**LOINTAINES[N_ABC], "Date d'envoi": date(2027, 1, 5)}, N_ECO: LOINTAINES[N_ECO]}
    _remplacer_master(p, emettre_fictif(tmp_path / "envoyee", factures=envoyee))
    code, sortie, erreur = _recontroler_cli(tmp_path, p, sans("abc-2"), capsys, monkeypatch)
    assert code == 3 and N_ABC in sortie, sortie + erreur
    assert NE_PAS_ENVOYER not in _sans_apostrophe_courbe(sortie), sortie


def test_t_sig_32_facture_a_cheval_sur_la_periode_jamais_ecartee_en_silence(tmp_path, monkeypatch, capsys):
    """T-SIG-32 — R_ABC001 facture les 03/12, 10/12 et 22/12 ; `recontroler --du 04/12/2026 --au
    31/12/2026` (comme la période d'une école au rythme « cycle », qui ne commence pas le 1er), abc-2
    du 10/12 supprimée. La commande nomme R_ABC001 : elle l'examine, ou dit qu'elle l'a écartée ; elle
    ne répond pas « nouveaux : 0 ; ouverts : 0 » sans un mot sur la facture."""
    p = emettre_fictif(tmp_path, factures=LOINTAINES)
    code, sortie, erreur = _cli(["recontroler", "--du", "04/12/2026", "--au", "31/12/2026",
                                 "--fichier", str(_fichier(tmp_path, sans("abc-2"))), "--profil", str(p.chemin)],
                                capsys, monkeypatch)
    assert N_ABC in sortie + erreur, sortie + erreur


def test_t_sig_33_facture_historique_traitee_ne_rouvre_pas_quand_sessions_change_d_ordre(tmp_path):
    """T-SIG-33 — R_ABC007 (sans pièce) : hist-2 supprimée, signalée le 20/11/2026, traitée « sans
    suite ». Adrian insère ensuite dans `Sessions`, au-dessus, une ligne d'une autre facture : le rang
    Excel des lignes de R_ABC007 change, pas la ligne facturée. Le recontrôle suivant ne rend rien de
    nouveau et rien n'est ouvert."""
    hist = historique("payée")
    p = emettre_fictif(tmp_path / "avant", emises=(), **hist)
    s = un_seul(recontroler(p, [HIST_1], maintenant=_a("2026-11-20")), N_HIST)
    ae().traiter(p, s.id, suite="sans suite")

    autre = ligne_historique(SeanceFictive("abc-sept", "2026-09-15", "09:00", "12:00", "Statistiques M1"),
                             debut="09:00", fin="12:00", n_facture="R_ABC005")
    _remplacer_master(p, emettre_fictif(tmp_path / "apres", emises=(), sessions_en_plus=[autre, *hist["sessions_en_plus"]],
                                        factures_en_plus=hist["factures_en_plus"]))
    assert recontroler(p, [HIST_1], maintenant=_a("2026-11-21")) == []
    assert ouverts(p) == []


def test_t_sig_34_etat_apres_qui_change_encore_n_est_pas_disparu(tmp_path):
    """T-SIG-34 — abc-1 raccourcie à 11 h 30 (constat A), puis à 11 h au recontrôle suivant (constat B,
    nouvel id) : l'agenda n'est pas revenu à l'état facturé, A n'est pas enregistré « disparu » (§ 10 :
    `disparu` veut dire que l'agenda est revenu à l'état facturé). B est ouvert."""
    p = emettre_fictif(tmp_path)
    a = un_seul(recontroler(p, remplacee("abc-1", deplacee("abc-1", "2026-12-03", fin="11:30"))), N_ABC)
    b = un_seul(recontroler(p, remplacee("abc-1", deplacee("abc-1", "2026-12-03", fin="11:00")),
                            maintenant=MAINTENANT_RECONTROLE + timedelta(days=1)), N_ABC)
    assert (a.nature, b.nature) == (DUREE_MODIFIEE, DUREE_MODIFIEE) and a.id != b.id  # garde
    assert a.id not in [e["id"] for e in evenements(p, "disparu")]
    assert b.id in [o.id for o in ouverts(p)]


def test_t_sig_37_constat_retouche_a_la_main_signale_sans_trace_python(tmp_path, monkeypatch, capsys):
    """T-SIG-37 — `signalements.jsonl` porte un constat retouché à la main (date facturée écrite
    « 03/12/2026 ») : `facturation signalements` rend 1, avec un message qui nomme le fichier et l'id,
    sans trace Python."""
    p = emettre_fictif(tmp_path)
    recontroler(p, sans("abc-2"))
    (constat,) = evenements(p, "constat")
    retouche = copy.deepcopy(constat["signalement"])
    retouche["id"] = "0123456789ab"
    retouche["avant"]["date"] = "03/12/2026"
    journal.ajouter_evenement(fichier_signalements(p), "constat", poste="POSTE-TEST", entite=p.entite,
                              id="0123456789ab", signalement=retouche)

    code, sortie, erreur = _cli(["signalements", "--profil", str(p.chemin)], capsys, monkeypatch)
    assert code == 1, sortie + erreur
    assert "0123456789ab" in sortie + erreur and "signalements.jsonl" in sortie + erreur, sortie + erreur
    assert "Traceback" not in sortie + erreur


# ──────────────────────────────────────────────────────────────────────
# T-SIG-38 — F-26 : séance facturée non reconnue, par le recontrôle
# ──────────────────────────────────────────────────────────────────────


def test_t_sig_38_recontrole_dit_non_reconnue_jamais_supprimee(tmp_path):
    """T-SIG-38 (F-26) — R_ABC007 (octobre 2026, payée, sans pièce), recontrôlée le 20/11/2026 : la séance
    de la ligne « 9h »–« 12h » est dans l'agenda au même créneau, sous un intitulé non reconnu. Le constat
    enregistré et `signalements.txt` disent « non reconnue », jamais « supprimée ». Garde : sans la
    séance, le recontrôle suivant dit « supprimée »."""
    p = emettre_fictif(tmp_path, emises=(), **historique("payée"))
    s = un_seul(recontroler(p, [HIST_1, HIST_2_SANS_REGLE], maintenant=_a("2026-11-20")), N_HIST)
    assert (s.nature, s.source) == (NON_RECONNUE, SOURCE_SESSIONS)
    texte = fichier_texte(p).read_text(encoding="utf-8")
    assert NON_RECONNUE in texte and SUPPRIMEE not in texte, texte

    retiree = un_seul(recontroler(p, [HIST_1], maintenant=_a("2026-11-21")), N_HIST)
    assert retiree.nature == SUPPRIMEE
