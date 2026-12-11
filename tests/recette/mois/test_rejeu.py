"""F-64 — Le rejeu détecte les écarts, ne touche jamais aux vraies données, et refuse ce qu'il doit refuser.

Chaque test part d'un mois de référence fictif déjà émis (`tests.recette.mois.jeux`, émis une fois par
module puis copié), fige ses attendus, puis rejoue :
- une règle ou un taux changés **dans la copie** (`rejeu.rejouer(…, retouche=…)`) donnent l'écart attendu,
  de la bonne nature, avec sa cause probable, et le code 5 (règle du dépôt : une garde ne vaut que cassée) ;
- un taux changé dans la racine après le figeage donne le code 5 et un résumé lisible ;
- attendus déjà figés : refus sans `--remplacer` (code 1, fichier intact) ; attendus absents : code 6 ;
- le MASTER réel garde son empreinte, et la vraie racine ne reçoit que le rapport sous `_recette/rapports/`
  (rien sous `_sorties/emissions`) ; la copie est hors de tout dépôt git, et un dossier temporaire placé
  dans un dépôt est refusé ;
- `--decisions` rejoue le mois à partir d'un fichier (export `decisions journal`) ; un bon de commande
  absent du fichier est repris de la facture émise (info, pas d'écart : limites du rejeu,
  `test_replay_limits.py`).

Gardes cassées une fois (§ 5) : `rejeu._comparer_facture` vidé (aucun écart produit) → six tests rouges
(code 0 au lieu de 5, natures absentes), puis rétabli ; la copie remplacée par le vrai profil (le rejeu
travaille dans la vraie racine) → `test_vraie_racine_intacte` rouge, puis rétabli ; les PDF recopiés dans
la copie → `test_copie_hors_depot_git` rouge (assertion négative), puis rétabli.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from openpyxl import load_workbook

from facturation import chemins, fichiers, rejeu
from tests import aide_preparation as ap
from tests.aide_emission import pcf_restaure  # noqa: F401 — fixture
from tests.recette.mois import jeux

pytestmark = [pytest.mark.recette, pytest.mark.usefixtures("pcf_restaure")]


@pytest.fixture(scope="module")
def septembre(tmp_path_factory) -> jeux.MoisEmis:
    return jeux.emettre_mois(tmp_path_factory.mktemp("septembre"), jeux.JURY_TRANCHES)


@pytest.fixture(scope="module")
def octobre(tmp_path_factory) -> jeux.MoisEmis:
    return jeux.emettre_mois(tmp_path_factory.mktemp("octobre"), jeux.BON_COMMANDE_DELAI)


@pytest.fixture
def fige(septembre, tmp_path) -> jeux.MoisEmis:
    """Copie du mois de septembre émis, attendus figés."""
    m = jeux.copier(septembre, tmp_path)
    rejeu.figer(m.profil, "2026-09")
    return m


def _rejouer(m: jeux.MoisEmis, retouche=None, **options):
    return rejeu.rejouer(m.profil, m.jeu.mois, contenu_ics=m.agenda.read_bytes(), retouche=retouche, **options)


def _cellule(chemin: Path, onglet: str, colonne: str, filtre: str, valeur) -> None:
    """Écrit `valeur` dans la colonne des lignes de l'onglet dont une cellule vaut `filtre`."""
    wb = load_workbook(chemin)
    ws = wb[onglet]
    indice = [c.value for c in ws[1]].index(colonne) + 1
    for rangee in ws.iter_rows(min_row=2):
        if any(c.value == filtre for c in rangee):
            ws.cell(rangee[0].row, indice).value = valeur
    wb.save(chemin)


def _natures(rapport, gravite=rejeu.ECART) -> set[tuple[str, str]]:
    return {(e.nature, e.n_facture) for e in rapport.ecarts if e.gravite == gravite}


def test_sans_retouche_aucun_ecart(fige):
    rapport = _rejouer(fige)
    assert rapport.identique, rapport.ecarts
    assert rapport.retraits["lignes_sessions"] == 5 and rapport.retraits["pieces_emission"] >= 3
    assert rapport.retraits["onglets"] == 3


def test_un_taux_change_dans_la_copie_est_un_ecart(fige):
    rapport = _rejouer(fige, lambda copie: _cellule(copie.master, "Tarifs", "Taux HT/h", "JUR", 45))
    assert _natures(rapport) == {(rejeu.TAUX, "R_JUR001"), (rejeu.TOTAL, "R_JUR001")}
    taux = next(e for e in rapport.ecarts if e.nature == rejeu.TAUX)
    assert (taux.attendu, taux.obtenu) == (40.0, 45.0) and "JUR|Jury|M2" in taux.cause_probable
    total = next(e for e in rapport.ecarts if e.nature == rejeu.TOTAL)
    assert (total.attendu, total.obtenu) == ("300.00", "337.50")


def test_la_regle_du_forfait_changee_est_un_ecart_d_heures(fige):
    rapport = _rejouer(fige, lambda copie: _cellule(copie.master, "Correspondances", "Valeur",
                                                    "Jury de soutenance", 7))
    heures = [e for e in rapport.ecarts if e.nature == rejeu.HEURES]
    assert [(e.n_facture, e.attendu, e.obtenu) for e in heures] == [("R_JUR001", 7.5, 7.0)]
    assert "Correspondances" in heures[0].cause_probable


def test_une_regle_retiree_laisse_la_seance_dans_la_file_a_classer(fige):
    rapport = _rejouer(fige, lambda copie: _cellule(copie.master, "Correspondances", "Clé", "Algèbre B1",
                                                    "Algèbre B2"))
    assert (rejeu.ECOLE_SANS_BROUILLON, "R_TRA001") in _natures(rapport)
    non_reconnues = [e for e in rapport.ecarts if e.nature == rejeu.SEANCE_NON_RECONNUE]
    assert len(non_reconnues) == 2 and "file à classer" in non_reconnues[0].cause_probable


def test_un_delai_change_est_un_ecart_d_echeance(fige):
    rapport = _rejouer(fige, lambda copie: _cellule(copie.master, "Règles_facturation", "Délai de paiement",
                                                    "ABC", "30 jours"))
    assert _natures(rapport) == {(rejeu.ECHEANCE, "R_ABC001")}


def test_un_numero_de_plus_dans_la_serie_est_un_ecart_de_numero(fige):
    def ajouter_facture(copie):
        wb = load_workbook(copie.master)
        wb["Factures"].append(["R_ABC005", "ABC", None, "Août 2026", None, None, None, None, None, "abandonnée",
                               "numéro fictif"])
        wb.save(copie.master)

    rapport = _rejouer(fige, ajouter_facture)
    numero = [e for e in rapport.ecarts if e.nature == rejeu.NUMERO]
    assert [(e.gravite, e.attendu, e.obtenu) for e in numero] == [(rejeu.ECART, "R_ABC001", "R_ABC006")]


def test_un_taux_change_dans_la_racine_apres_figer_donne_le_code_5(fige):
    _cellule(fige.profil.master, "Tarifs", "Taux HT/h", "TRA", 32)
    code, sortie = jeux.commande("rejouer", "--mois", "2026-09", "--fichier", str(fige.agenda), *fige.commun)
    assert code == 5, sortie
    assert "R_TRA001 (TRA) : 3 écart(s)" in sortie
    assert "taux : séance du 10/09/2026 09:00–11:15 : attendu 30 €/h, obtenu 32 €/h" in sortie
    assert "R_JUR001 (JUR) : identique" in sortie
    assert "Rien n'a été validé ni émis" in sortie


def test_attendus_deja_figes_refus_sans_remplacer(fige):
    cible = rejeu.fichier_attendus(fige.profil, "2026-09")
    avant = cible.read_bytes()
    code, sortie = jeux.commande("rejouer", "figer", "--mois", "2026-09", *fige.commun)
    assert code == 1 and "déjà figés" in sortie and "--remplacer" in sortie
    assert cible.read_bytes() == avant
    code, sortie = jeux.commande("rejouer", "figer", "--mois", "2026-09", "--remplacer", *fige.commun)
    assert code == 0, sortie
    assert json.loads(cible.read_text("utf-8"))["factures"] == json.loads(avant)["factures"]


def test_attendus_absents_code_6(septembre, tmp_path):
    m = jeux.copier(septembre, tmp_path)
    code, document = jeux.sortie_json("rejouer", "--mois", "2026-09", "--fichier", str(m.agenda), "--json",
                                      *m.commun)
    assert code == 6 and document["code"] == 6 and "rejouer figer" in document["erreur"]
    assert not (m.profil.dossier_entite / "_recette" / "rapports").exists()


def test_figer_sans_facture_emise(septembre, tmp_path):
    m = jeux.copier(septembre, tmp_path)
    code, sortie = jeux.commande("rejouer", "figer", "--mois", "2026-08", *m.commun)
    assert code == 1 and "aucune facture émise" in sortie
    assert not rejeu.fichier_attendus(m.profil, "2026-08").exists()


def test_vraie_racine_intacte(septembre, tmp_path):
    """Figer puis rejouer : MASTER réel à la même empreinte ; la racine ne reçoit que `_recette/`."""
    m = jeux.copier(septembre, tmp_path)
    avant = ap.arborescence(m.profil.racine)
    empreinte_master = fichiers.empreinte_fichier(m.profil.master)
    emissions = sorted(p.name for p in chemins.dossier_emissions(m.profil).iterdir())

    assert jeux.commande("rejouer", "figer", "--mois", "2026-09", *m.commun)[0] == 0
    code, sortie = jeux.commande("rejouer", "--mois", "2026-09", "--fichier", str(m.agenda), *m.commun)
    assert code == 0, sortie

    assert fichiers.empreinte_fichier(m.profil.master) == empreinte_master
    assert sorted(p.name for p in chemins.dossier_emissions(m.profil).iterdir()) == emissions
    apres = ap.arborescence(m.profil.racine)
    ajoutes = sorted(set(apres) - set(avant))
    assert [a for a in ajoutes if not a.startswith("ROSARI/_recette/")] == []
    assert len([a for a in ajoutes if a.startswith("ROSARI/_recette/rapports/2026-09_")]) == 1
    assert {k: v for k, v in apres.items() if k in avant} == avant


def test_copie_hors_depot_git(fige):
    rapport = _rejouer(fige, garder_copie=True)
    try:
        assert rapport.copie.is_dir() and rapport.copie.name.startswith(rejeu.PREFIXE_COPIE)
        chemins.refuser_racine_dans_un_depot(rapport.copie)   # ne lève pas : hors de tout dépôt
        racine_depot = Path(__file__).resolve().parents[3]
        assert racine_depot not in rapport.copie.resolve().parents
        assert not (rapport.copie / "donnees" / "ROSARI" / "_recette").exists()
        assert not list((rapport.copie / "donnees").rglob("*.pdf"))
    finally:
        rejeu._supprimer_arbre(rapport.copie)
    sans = _rejouer(fige)
    assert not sans.copie.exists()


def test_dossier_temporaire_dans_un_depot_refuse(fige, tmp_path, monkeypatch):
    depot = tmp_path / "depot"
    (depot / ".git").mkdir(parents=True)
    monkeypatch.setattr("tempfile.tempdir", str(depot))
    code, sortie = jeux.commande("rejouer", "--mois", "2026-09", "--fichier", str(fige.agenda), *fige.commun)
    assert code == 1 and "dépôt git" in sortie
    assert [p.name for p in depot.iterdir()] == [".git"]
    assert not (fige.profil.dossier_entite / "_recette" / "rapports").exists()


def test_rejeu_avec_fichier_de_decisions(octobre, tmp_path):
    """L'export `decisions journal` du mois, appliqué à la copie, redonne le mois ; sans le bon d'une ligne
    dans le fichier, la référence est reprise de la facture émise (avant le correctif : blocage et bon de
    commande en écart, ce qui comptait une limite du rejeu comme un défaut de facturation)."""
    m = jeux.copier(octobre, tmp_path)
    rejeu.figer(m.profil, "2026-10")
    code, sortie = jeux.commande("decisions", "journal", "--mois", "2026-10", *m.commun)
    assert code == 0, sortie
    export = json.loads(sortie)
    fichier = tmp_path / "rejeu_octobre.json"
    fichier.write_text(json.dumps(export, ensure_ascii=False), encoding="utf-8")
    code, document = jeux.sortie_json("rejouer", "--mois", "2026-10", "--fichier", str(m.agenda),
                                      "--decisions", str(fichier), "--json", *m.commun)
    assert code == 0, document
    assert document["decisions"]["appliquees"] == 2
    assert document["retraits_dans_la_copie"]["decisions_du_mois"].startswith("retirées")

    export["decisions"] = [d for d in export["decisions"] if d["cible"].endswith("LIGNE1")]
    fichier.write_text(json.dumps(export, ensure_ascii=False), encoding="utf-8")
    code, document = jeux.sortie_json("rejouer", "--mois", "2026-10", "--fichier", str(m.agenda),
                                      "--decisions", str(fichier), "--json", *m.commun)
    assert code == 0, document["ecarts"]
    assert document["bons_repris"] == {"R_BCO002": jeux.BC_LIGNE_2}
    infos = {(e["nature"], e["n_facture"]) for e in document["ecarts"] if e["gravite"] == rejeu.INFO}
    assert (rejeu.BON_COMMANDE_REPRIS, "R_BCO002") in infos


def test_rapport_sans_coordonnees_bancaires(fige):
    rapport = _rejouer(fige)
    texte = rapport.fichier.read_text("utf-8") + rejeu.resume_texte(rapport)
    texte += rejeu.fichier_attendus(fige.profil, "2026-09").read_text("utf-8")
    for valeur in (ap.IBAN_FICTIF, ap.IBAN_FICTIF.replace(" ", ""), ap.SIRET_FICTIF, ap.BIC_FICTIF):
        assert valeur not in texte
