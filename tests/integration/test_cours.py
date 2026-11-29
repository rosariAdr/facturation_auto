"""Suivi `Cours` dans une émission complète, avec reprise et abandon (F-17b ; banque de tests : T-CRS-01
à T-CRS-03 et T-CRS-11 à T-CRS-13 sur le parcours d'émission, T-CRS-15 (l'étape `cours` du bloc A) et
T-CRS-16 (abandon après l'étape) ; la logique sur une feuille `Cours` seule est dans
`tests/unit/test_cours.py`).

Tests d'acceptation écrits avant l'implémentation : l'étape `cours` de F-17 est toujours « sans objet »
(« suivi Cours : à mettre à jour à la main en attendant F-17b ») ; ces tests attendent la mise à jour de
`Cours`, ou un avertissement qui nomme sa cause. Racine de données, MASTER et profils fictifs dans
`tmp_path` ; agenda .ics fictif injecté ; PDF produit par le convertisseur fictif de
`tests.aide_emission` : ni réseau, ni LibreOffice.

Jeu (celui de F-17, avec un onglet `Cours` fictif) :

| Ligne | École | Module / Classe | Facturées | À facturer | N° Facture liée | Attendu après émission |
|---|---|---|---|---|---|---|
| 2 | ABC (code) | Statistiques / M1 | 0 | 30 | vide | 9, 21, « R_ABC001 » |
| 3 | ABC | Projet / M2 | 0 | 10 | « — » | inchangée |
| 4 | ÉCOLE FICTIVE B (libellé) | économie / « L3 » | 3 | 17 | « R_ECO000 » | 9, 11, « R_ECO000, R_ECO001 » |
| 5 | ECO | Statistiques / M1 | 4 | 0 | « R_ECO000 » | inchangée |

Contrat (contrats des vagues 3 à 5, § 9, avec les § 15 et 16, qui priment ; Q-F1 tranchée « oui, avec les
règles proposées ») :
- étape à part, dans le bloc A, après `master`, avec son propre enregistrement atomique du MASTER ;
- sonde : le N° figure dans « N° Facture liée » de chaque ligne retenue → faite (rien n'est compté deux
  fois, même après un arrêt entre l'écriture et l'événement `faite`) ;
- mise à jour : Heures facturées += Σ, Heures à facturer = max(0, … − Σ), N° Facture liée += « , N° »
  (§ 15), Heures dispensées et Statut inchangés ;
- aucune ligne, plusieurs lignes, onglet absent ou dans `suivi_invalide` : étape « sans objet », avec
  l'avertissement « à mettre à jour à la main » ; la facture n'est jamais bloquée ;
- abandon après cette étape : message « retirez N° de Cours à la main ».

Lectures retenues (`💡 [proposé — à valider]`), là où le contrat se tait :
- l'avertissement est le détail de l'événement `emission` de l'étape `cours` (statut « sans objet »), et
  nomme la cause (cours introuvable, lignes en double, onglet absent, colonne manquante, libellé inconnu) ;
- une étape « sans objet » n'enregistre pas le MASTER ;
- le message d'abandon s'affiche dans la sortie de `facturation emettre --abandonner` (aperçu ou fin) ;
  l'outil ne retire pas lui-même le N° de `Cours` ; aucun message quand l'étape n'a rien écrit ;
- une cellule à formule dans `Cours` n'est pas testée ici : le contrôle de fidélité de F-17 (§ 15 et 17,
  `master.fidelite_aller_retour`) refuse déjà l'écriture d'un MASTER dont un onglet lu porte une formule,
  avant l'étape `cours` (T-CRS-04 est couvert par `tests/unit/test_cours.py`).
"""

from __future__ import annotations

import io
import re
from pathlib import Path

import pytest
from openpyxl import load_workbook

from facturation import fichiers, journal
from tests.aide_emission import (
    ABC,
    ECO,
    ETAPES,
    MOIS,
    N_ABC,
    N_ECO,
    cellules,
    cite,
    emettre,
    evenements_ecritures,
    faux_convertisseur,
    lignes_onglet,
    onglets,
    patcher_partout,
    pcf_restaure,  # noqa: F401  (fixture)
    scenario,
)

pytestmark = [pytest.mark.integration, pytest.mark.usefixtures("pcf_restaure")]

A_LA_MAIN = "à mettre à jour à la main"
# Cellules cibles (Heures facturées, Heures à facturer, N° Facture liée) des lignes 2 (ABC) et 4 (ECO).
CIBLES_ABC = ("F2", "G2", "H2")
CIBLES_ECO = ("F4", "G4", "H4")


def _ligne(ecole, module, classe, *, volume=30, dispensees=6, facturees=0, a_facturer=30, liee=None,
           devis=None, statut="En cours") -> dict:
    return {
        "École": ecole, "Module / Matière": module, "Classe / Groupe": classe, "Volume contractuel (h)": volume,
        "Heures dispensées (h)": dispensees, "Heures facturées (h)": facturees, "Heures à facturer (h)": a_facturer,
        "N° Facture liée": liee, "N° Devis lié": devis, "Statut": statut,
    }


def cours_fictif() -> list[dict]:
    return [
        _ligne("ABC", "Statistiques", "M1", volume=30, dispensees=6, facturees=0, a_facturer=30,
               devis="DEV-FICTIF-01", statut="En cours"),                                                   # 2
        _ligne("ABC", "Projet", "M2", volume=10, dispensees=0, facturees=0, a_facturer=10, liee="—",
               statut="À planifier"),                                                                       # 3
        _ligne("ÉCOLE FICTIVE B", "économie", " L3 ", volume=20, dispensees=3, facturees=3, a_facturer=17,
               liee="R_ECO000", statut="À facturer"),                                                       # 4
        _ligne("ECO", "Statistiques", "M1", volume=4, dispensees=4, facturees=4, a_facturer=0, liee="R_ECO000",
               statut="Payé"),                                                                              # 5
    ]


class Arret(BaseException):
    """Arrêt brutal simulé : dérive de `BaseException`, que rien n'attrape dans l'émission."""


# ──────────────────────────────────────────────────────────────────────
# Lecture
# ──────────────────────────────────────────────────────────────────────


def cours(p) -> list[dict]:
    """Lignes non vides de `Cours`, dans l'ordre (la première est la ligne Excel 2)."""
    return lignes_onglet(p.master, "Cours")


def cellules_cours(p) -> dict:
    return {coord: v for (onglet, coord), v in cellules(p.master).items() if onglet == "Cours"}


def sauf(dico: dict, cles) -> dict:
    return {k: v for k, v in dico.items() if k not in cles}


def evenements_cours(p, n_facture: str) -> list[dict]:
    return [e for e in evenements_ecritures(p, "emission") if e.get("n_facture") == n_facture and e.get("etape") == "cours"]


def statut_cours(p, n_facture: str) -> tuple[str | None, str]:
    """(statut, détail) du dernier événement `emission` de l'étape `cours` du N°."""
    evenements = evenements_cours(p, n_facture)
    assert evenements, f"aucun événement de l'étape cours pour {n_facture}"
    return evenements[-1].get("statut"), str(evenements[-1].get("detail") or "")


def etapes_faites(p, n_facture: str) -> list[str]:
    """Étapes journalisées « faite » pour le N°, dans l'ordre de leur premier événement."""
    vues: list[str] = []
    for e in evenements_ecritures(p, "emission"):
        if e.get("n_facture") == n_facture and e.get("statut") == "faite" and e.get("etape") not in vues:
            vues.append(e.get("etape"))
    return vues


def liste_liee(valeur) -> list[str]:
    return [morceau.strip() for morceau in str(valeur or "").split(",")]


def espionner_enregistrements(m: pytest.MonkeyPatch) -> list[Path]:
    enregistres: list[Path] = []
    original = fichiers.enregistrer_classeur_atomique

    def espion(wb, chemin):
        enregistres.append(Path(chemin))
        return original(wb, chemin)

    patcher_partout(m, fichiers, "enregistrer_classeur_atomique", espion)
    return enregistres


def enregistrements_du_master(p, enregistres: list[Path]) -> int:
    return sum(Path(c).resolve() == Path(p.master).resolve() for c in enregistres)


def assert_emise_sans_blocage(rapport, identifiant: str, n_facture: str) -> None:
    assert cite(rapport.emises, identifiant, n_facture), rapport
    for liste in (rapport.bloquees, rapport.en_echec, rapport.non_conformes):
        assert not cite(liste, identifiant, n_facture), rapport


def assert_sans_objet_avec_avertissement(p, n_facture: str, *causes: str) -> str:
    """L'étape `cours` du N° est « sans objet », avec l'avertissement qui nomme sa cause (pas le message
    d'attente de F-17)."""
    statut, detail = statut_cours(p, n_facture)
    assert statut == "sans objet", (statut, detail)
    assert A_LA_MAIN in detail, detail
    assert "F-17b" not in detail, detail
    for cause in causes:
        assert re.search(cause, detail, re.IGNORECASE), (cause, detail)
    return detail


# ──────────────────────────────────────────────────────────────────────
# T-CRS-15 — l'étape `cours` d'une émission complète
# ──────────────────────────────────────────────────────────────────────


def test_t_crs_15_emission_complete_met_cours_a_jour(tmp_path, monkeypatch):
    """T-CRS-15 — émission de ABC et ECO : la ligne de chaque cours reçoit ses heures (9 h et 6 h), Heures à
    facturer diminue (sans passer sous 0), le N° s'ajoute à « N° Facture liée » (après « R_ECO000 », avec
    une virgule) ; Heures dispensées, Statut, volume et devis inchangés. L'étape `cours` est « faite »,
    entre `master` et `pdf`, avec son propre enregistrement du MASTER (trois en tout : master, cours,
    finalisation)."""
    faux_convertisseur(monkeypatch)
    p, _ = scenario(tmp_path, cours=cours_fictif())

    with monkeypatch.context() as m:
        enregistres = espionner_enregistrements(m)
        rapport = emettre(p)

    assert_emise_sans_blocage(rapport, ABC, N_ABC)
    assert_emise_sans_blocage(rapport, ECO, N_ECO)
    abc, projet, eco, autre = cours(p)
    assert (abc["Heures facturées (h)"], abc["Heures à facturer (h)"], abc["N° Facture liée"]) == (9, 21, N_ABC)
    assert (abc["Heures dispensées (h)"], abc["Statut"], abc["Volume contractuel (h)"], abc["N° Devis lié"]) == (
        6, "En cours", 30, "DEV-FICTIF-01")
    assert (eco["Heures facturées (h)"], eco["Heures à facturer (h)"]) == (9, 11)
    assert liste_liee(eco["N° Facture liée"]) == ["R_ECO000", N_ECO], eco["N° Facture liée"]
    assert str(eco["N° Facture liée"]).startswith("R_ECO000")
    assert (eco["Heures dispensées (h)"], eco["Statut"]) == (3, "À facturer")
    assert projet == cours_fictif()[1] and autre == cours_fictif()[3]

    for n in (N_ABC, N_ECO):
        assert statut_cours(p, n)[0] == "faite"
        assert etapes_faites(p, n) == list(ETAPES), etapes_faites(p, n)
    # Deux factures : pour chacune, master, cours et finalisation enregistrent le MASTER.
    assert enregistrements_du_master(p, enregistres) == 6, enregistres


# ──────────────────────────────────────────────────────────────────────
# T-CRS-03 — les autres lignes et les autres onglets sont inchangés
# ──────────────────────────────────────────────────────────────────────


def test_t_crs_03_autres_lignes_et_autres_onglets_inchanges(tmp_path, monkeypatch):
    """T-CRS-03 — comparaison cellule à cellule : dans `Cours`, seules les cellules cibles des deux lignes
    retenues changent ; les autres onglets du MASTER sont identiques à ceux d'une émission sans ligne
    `Cours` (seules `Sessions` et `Factures` y changent, par l'étape `master`) ; aucun onglet ajouté."""
    faux_convertisseur(monkeypatch)
    reference, _ = scenario(tmp_path / "reference")
    emettre(reference)
    attendu = {k: v for k, v in cellules(reference.master).items() if k[0] != "Cours"}

    p, _ = scenario(tmp_path / "suivi", cours=cours_fictif())
    avant = cellules_cours(p)
    emettre(p)

    apres = cellules_cours(p)
    assert sauf(apres, CIBLES_ABC + CIBLES_ECO) == sauf(avant, CIBLES_ABC + CIBLES_ECO)
    assert all(apres.get(c) != avant.get(c) for c in CIBLES_ABC + CIBLES_ECO), (avant, apres)
    assert {k: v for k, v in cellules(p.master).items() if k[0] != "Cours"} == attendu
    assert onglets(p.master) == onglets(reference.master)


# ──────────────────────────────────────────────────────────────────────
# T-CRS-01 — reprise et rejeu : rien n'est compté deux fois
# ──────────────────────────────────────────────────────────────────────


def _arreter(m: pytest.MonkeyPatch, etape: str, moment: str) -> None:
    """Arrêt brutal juste après l'événement `faite` de l'étape (`moment="apres_evenement"`), ou juste avant
    lui, l'écriture faite (`moment="avant_evenement"`)."""
    original = journal.ajouter_evenement

    def evenement_interrompu(chemin, type_, **donnees):
        if type_ == "emission" and donnees.get("etape") == etape and donnees.get("statut") in ("faite", "sans objet"):
            if moment == "apres_evenement":
                original(chemin, type_, **donnees)
            raise Arret(f"arrêt simulé autour de l'événement de l'étape {etape}")
        return original(chemin, type_, **donnees)

    patcher_partout(m, journal, "ajouter_evenement", evenement_interrompu)


@pytest.mark.parametrize(
    "arret",
    ["avant-cours", "entre-ecriture-et-evenement", "pdf-en-echec"],
)
def test_t_crs_01_reprise_ne_compte_rien_deux_fois(tmp_path, monkeypatch, arret):
    """T-CRS-01 — émission de ABC interrompue avant l'étape `cours` (après l'événement `master/faite`),
    entre l'écriture de `Cours` et l'événement `faite` (la sonde lit le disque, pas le journal), ou par un
    PDF en échec après l'étape : la reprise émet R_ABC001, et la ligne de `Cours` ne reçoit ses 9 h et son
    N° qu'une fois. Une émission rejouée ensuite (« déjà émise ») ne change plus rien."""
    p, _ = scenario(tmp_path, valides=(ABC,), cours=cours_fictif())

    with monkeypatch.context() as m:
        if arret == "pdf-en-echec":
            faux_convertisseur(m, echec="conversion impossible (fictif)")
            emettre(p)
        else:
            faux_convertisseur(m)
            _arreter(m, "master" if arret == "avant-cours" else "cours",
                     "apres_evenement" if arret == "avant-cours" else "avant_evenement")
            with pytest.raises(Arret):
                emettre(p)

    faux_convertisseur(monkeypatch)
    rapport = emettre(p)

    assert_emise_sans_blocage(rapport, ABC, N_ABC)
    abc = cours(p)[0]
    assert (abc["Heures facturées (h)"], abc["Heures à facturer (h)"], abc["N° Facture liée"]) == (9, 21, N_ABC)
    assert statut_cours(p, N_ABC)[0] == "faite"

    une_fois = cellules(p.master)
    rejeu = emettre(p)
    assert cite(rejeu.deja_emises, ABC, N_ABC), rejeu
    assert cellules(p.master) == une_fois


# ──────────────────────────────────────────────────────────────────────
# T-CRS-02, T-CRS-11, T-CRS-12, T-CRS-13 — sans objet, jamais bloquante
# ──────────────────────────────────────────────────────────────────────


def test_t_crs_02_ligne_introuvable_listee_sans_blocage(tmp_path, monkeypatch):
    """T-CRS-02 — aucune ligne `Cours` pour (ABC, Statistiques, M1) : ABC est émise, l'étape `cours` est
    « sans objet » avec l'avertissement « à mettre à jour à la main » qui nomme le cours, `Cours` est
    inchangé pour ABC et le MASTER n'est pas enregistré pour rien ; ECO, qui a sa ligne, est mise à jour."""
    faux_convertisseur(monkeypatch)
    lignes = cours_fictif()
    lignes[0] = _ligne("ABC", "Statistiques", "M2")
    p, _ = scenario(tmp_path, cours=lignes)
    avant = cellules_cours(p)

    with monkeypatch.context() as m:
        enregistres = espionner_enregistrements(m)
        rapport = emettre(p)

    assert_emise_sans_blocage(rapport, ABC, N_ABC)
    assert_emise_sans_blocage(rapport, ECO, N_ECO)
    assert_sans_objet_avec_avertissement(p, N_ABC, "Statistiques", "M1")
    assert statut_cours(p, N_ECO)[0] == "faite"
    assert sauf(cellules_cours(p), CIBLES_ECO) == sauf(avant, CIBLES_ECO)
    # ABC : master et finalisation ; ECO : master, cours et finalisation.
    assert enregistrements_du_master(p, enregistres) == 5, enregistres


def test_t_crs_11_plusieurs_lignes_sans_objet(tmp_path, monkeypatch):
    """T-CRS-11 — deux lignes pour (ABC, Statistiques, M1) (lignes 2 et 6) : ABC est émise, aucune des deux
    lignes n'est modifiée, l'étape est « sans objet » avec l'avertissement qui nomme les lignes."""
    faux_convertisseur(monkeypatch)
    lignes = [*cours_fictif(), _ligne("ÉCOLE FICTIVE A", "STATISTIQUES", "m1", facturees=2, a_facturer=8)]
    p, _ = scenario(tmp_path, valides=(ABC,), cours=lignes)
    avant = cellules_cours(p)

    rapport = emettre(p)

    assert_emise_sans_blocage(rapport, ABC, N_ABC)
    detail = assert_sans_objet_avec_avertissement(p, N_ABC)
    assert re.search(r"\b2\b", detail) and re.search(r"\b6\b", detail), detail
    assert cellules_cours(p) == avant


def _retirer_onglet_cours(p) -> None:
    wb = load_workbook(p.master)
    del wb["Cours"]
    wb.save(p.master)


def _retirer_colonne_liee(p) -> None:
    wb = load_workbook(p.master)
    ws = wb["Cours"]
    colonne = [c.value for c in ws[1]].index("N° Facture liée") + 1
    ws.delete_cols(colonne)
    wb.save(p.master)


@pytest.mark.parametrize(
    ("alteration", "causes"),
    [
        (_retirer_onglet_cours, ("Cours", "absent")),
        (_retirer_colonne_liee, ("Cours", "N° Facture liée")),
    ],
    ids=["onglet-absent", "colonne-manquante"],
)
def test_t_crs_12_onglet_absent_ou_invalide_sans_objet(tmp_path, monkeypatch, alteration, causes):
    """T-CRS-12 — onglet `Cours` absent, ou dans `suivi_invalide` (colonne « N° Facture liée » manquante) :
    les deux factures sont émises, l'étape `cours` est « sans objet » avec l'avertissement qui nomme
    l'onglet et la cause ; l'onglet n'est ni créé ni réparé, et aucune autre cellule ne change."""
    faux_convertisseur(monkeypatch)
    p, _ = scenario(tmp_path, cours=cours_fictif())
    alteration(p)
    avant = cellules_cours(p)
    onglets_avant = onglets(p.master)

    rapport = emettre(p)

    for identifiant, n in ((ABC, N_ABC), (ECO, N_ECO)):
        assert_emise_sans_blocage(rapport, identifiant, n)
        assert_sans_objet_avec_avertissement(p, n, *(re.escape(c) for c in causes))
    assert cellules_cours(p) == avant
    assert set(onglets(p.master)) - set(onglets_avant) <= {"Factures"}, onglets(p.master)  # registre (F-25)


def test_t_crs_13_libelle_d_ecole_inconnu_sans_objet(tmp_path, monkeypatch):
    """T-CRS-13 — § 15 : une ligne `Cours` dont l'école est un libellé inconnu de `Écoles` n'est jamais
    devinée : ABC est émise, l'étape est « sans objet » avec l'avertissement qui cite la valeur, et `Cours`
    est inchangé."""
    faux_convertisseur(monkeypatch)
    inconnu = "École Inconnue Fictive"
    p, _ = scenario(tmp_path, valides=(ABC,), cours=[*cours_fictif(), _ligne(inconnu, "Statistiques", "M1")])
    avant = cellules_cours(p)

    rapport = emettre(p)

    assert_emise_sans_blocage(rapport, ABC, N_ABC)
    assert_sans_objet_avec_avertissement(p, N_ABC, re.escape(inconnu))
    assert cellules_cours(p) == avant


# ──────────────────────────────────────────────────────────────────────
# T-CRS-16 — abandon après l'étape `cours`
# ──────────────────────────────────────────────────────────────────────


def _cli(arguments: list[str], capsys) -> tuple[int, str]:
    from facturation import cli

    try:
        code = cli.main(arguments)
    except SystemExit as exc:
        code = exc.code
    sortie = capsys.readouterr()
    return code, sortie.out + sortie.err


_RETIREZ = re.compile(r"retirez\s+R_ABC001\s+de\s+(?:l'onglet\s+)?«?\s*Cours\s*»?\s+à\s+la\s+main", re.IGNORECASE)


def _arretee_au_pdf(tmp_path, monkeypatch, lignes_cours: list[dict]):
    """ABC « en émission » : numéro, classeur, MASTER et cours faits, l'étape `pdf` en échec."""
    p, _ = scenario(tmp_path, valides=(ABC,), cours=lignes_cours)
    with monkeypatch.context() as m:
        faux_convertisseur(m, echec="conversion impossible (fictif)")
        emettre(p)
    return p


def _abandonner(p, capsys) -> tuple[int, str]:
    return _cli(["emettre", "--mois", MOIS, "--abandonner", N_ABC, "--raison", "Contrôle rouge (fictif)", "--oui",
                 "--profil", str(p.chemin)], capsys)


def test_t_crs_16_abandon_apres_cours_demande_de_retirer_le_numero(tmp_path, monkeypatch, capsys):
    """T-CRS-16 — R_ABC001 abandonnée après l'étape `cours` : la commande dit « retirez R_ABC001 de Cours à
    la main » ; l'outil ne touche pas lui-même à `Cours` (la ligne garde ses 9 h et son N°)."""
    p = _arretee_au_pdf(tmp_path, monkeypatch, cours_fictif())
    assert cours(p)[0]["N° Facture liée"] == N_ABC  # l'étape cours est faite
    avant = cellules_cours(p)

    code, sortie = _abandonner(p, capsys)

    assert code == 0, sortie
    assert _RETIREZ.search(sortie), sortie
    assert cellules_cours(p) == avant


def test_t_crs_16_abandon_sans_mise_a_jour_de_cours_ne_demande_rien(tmp_path, monkeypatch, capsys):
    """T-CRS-16 — R_ABC001 abandonnée alors que l'étape `cours` est restée « sans objet » (aucune ligne pour
    ABC, avertissement journalisé) : rien n'a été inscrit dans `Cours`, donc la commande ne demande pas d'y
    retirer le N° (garde cassée une fois)."""
    lignes = cours_fictif()
    lignes[0] = _ligne("ABC", "Statistiques", "M2")
    p = _arretee_au_pdf(tmp_path, monkeypatch, lignes)
    assert_sans_objet_avec_avertissement(p, N_ABC, "Statistiques", "M1")

    code, sortie = _abandonner(p, capsys)

    assert code == 0, sortie
    assert "abandonnée" in sortie, sortie  # garde : la sortie est bien celle de l'abandon
    assert not _RETIREZ.search(sortie), sortie
