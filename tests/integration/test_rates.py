"""Une seule source de taux : `facturation taux` et l'export `_sorties/taux/taux.json` (F-67).

Données fictives seulement : le MASTER du jeu standard de `tests.aide_preparation` (écoles ABC, ECO,
FUT, SRG ; SIRET, IBAN et BIC factices de `tests.conftest`).

Critère vérifié : un changement de taux se fait une seule fois, dans le MASTER ; l'export, que lisent
les autres récapitulatifs, reprend cette valeur ; aucune coordonnée de l'émetteur (IBAN, BIC, SIRET)
n'entre dans l'export ; le MASTER n'est jamais modifié ; la tâche planifiée rafraîchit l'export chaque
jour, et un échec de l'export n'empêche jamais le reste de la tâche.
"""

from __future__ import annotations

import io
import json
import sys
from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest
from openpyxl import load_workbook

from facturation import chemins, fichiers, journal, rates
from tests import aide_preparation as aide
from tests.aide_emission import pcf_restaure  # noqa: F401  (fixture)

pytestmark = [pytest.mark.integration, pytest.mark.usefixtures("pcf_restaure")]

PARIS = ZoneInfo("Europe/Paris")
MAINTENANT = datetime(2026, 12, 11, 7, 0, tzinfo=PARIS)


@pytest.fixture
def commande(monkeypatch, capsys):
    """Lance `facturation …` dans le processus ; rend (code, sortie standard, sortie d'erreur)."""

    def lancer(profil, *args: str):
        from facturation import cli

        monkeypatch.setenv("FACTURATION_PROFIL", str(profil.chemin))
        monkeypatch.setattr(sys, "stdin", io.StringIO(""))
        capsys.readouterr()
        code = cli.main(list(args))
        sortie = capsys.readouterr()
        return code, sortie.out, sortie.err

    return lancer


def _changer_taux(chemin_master, cle: tuple[str, str, str], taux) -> None:
    """Modifie le `Taux HT/h` d'une ligne de `Tarifs` du MASTER fictif (comme Adrian dans Excel)."""
    wb = load_workbook(chemin_master)
    ws = wb["Tarifs"]
    entetes = [c.value for c in ws[1]]
    for ligne in ws.iter_rows(min_row=2):
        if tuple(ligne[entetes.index(c)].value for c in ("École", "Module / Matière", "Classe / Programme")) == cle:
            ligne[entetes.index("Taux HT/h")].value = taux
    wb.save(chemin_master)


def _export(p) -> dict:
    return json.loads(rates.export_path(p).read_text(encoding="utf-8"))


def _taux(document: dict) -> dict[str, float | None]:
    return {t["cle_tarif"]: t["taux_ht"] for t in document["taux"]}


def test_f67_taux_change_au_master_se_retrouve_dans_l_export(tmp_path, commande):
    """Critère F-67 — le taux changé une seule fois, dans le MASTER, est celui de l'export ; l'empreinte
    du MASTER suit ; le MASTER n'est jamais écrit par l'export."""
    p = aide.installer(tmp_path)
    code, sortie, _ = commande(p, "taux", "--exporter", "--json")
    assert code == 0, sortie
    avant = _export(p)
    assert _taux(avant)["ABC|Statistiques|M1"] == 12.34
    assert avant["master"]["empreinte_sha256"] == fichiers.empreinte_fichier(p.master)

    _changer_taux(p.master, ("ABC", "Statistiques", "M1"), "61,5 €/h")
    octets = p.master.read_bytes()
    code, _, _ = commande(p, "taux", "--exporter")
    assert code == 0
    apres = _export(p)
    assert _taux(apres)["ABC|Statistiques|M1"] == 61.5
    assert apres["master"]["empreinte_sha256"] == fichiers.empreinte_fichier(p.master) != avant["master"]["empreinte_sha256"]
    assert p.master.read_bytes() == octets, "l'export ne touche jamais au MASTER"
    # Les autres taux, inchangés au MASTER, le restent dans l'export.
    assert {k: v for k, v in _taux(apres).items() if k != "ABC|Statistiques|M1"} == \
           {k: v for k, v in _taux(avant).items() if k != "ABC|Statistiques|M1"}


def test_f67_export_sans_coordonnee_de_l_emetteur(tmp_path, commande):
    """Critère F-67 — aucune valeur du profil de l'émetteur (IBAN, BIC, SIRET) dans l'export, même
    collée par erreur dans une note ou une référence de `Tarifs`."""
    tarifs = aide.tarifs_standard()
    tarifs[0] = {**tarifs[0], "Réf. contrat": f"CTR-{aide.SIRET_FICTIF}"}
    tarifs[1] = {**tarifs[1], "Notes": f"virement sur {aide.IBAN_FICTIF} ({aide.BIC_FICTIF})"}
    p = aide.installer(tmp_path, tarifs=tarifs)
    code, sortie, _ = commande(p, "taux", "--exporter", "--json")
    assert code == 0
    for texte in (rates.export_path(p).read_text(encoding="utf-8"), sortie):
        compact = texte.replace(" ", "")
        for secret in (aide.SIRET_FICTIF, aide.IBAN_FICTIF.replace(" ", ""), aide.BIC_FICTIF):
            assert secret not in compact, secret
    document = _export(p)
    assert document["taux"][0]["reference_contrat"] == rates.COORDONNEE_RETIREE
    assert len([a for a in document["avertissements"] if "coordonnée de l'émetteur" in a]) == 2


def test_f67_document_qualifie_chaque_taux(tmp_path, commande):
    """Chaque taux porte son école (code et libellé), sa clé tarif, son unité, sa base HT, sa référence
    de contrat ; le document est horodaté et dit d'où il vient."""
    tarifs = aide.tarifs_standard()
    tarifs[0] = {**tarifs[0], "Réf. contrat": "CTR-FICTIF-01"}
    p = aide.installer(tmp_path, tarifs=tarifs)
    code, sortie, _ = commande(p, "taux", "--json")
    assert code == 0
    document = json.loads(sortie)
    assert document["commande"] == "taux" and document["entite"] == "ROSARI" and document["fichier"] is None
    assert document["format"] == rates.EXPORT_FORMAT and datetime.fromisoformat(document["exporte_le"])
    assert document["unite"] == "heure" and document["base"] == "HT"
    (abc,) = [t for t in document["taux"] if t["ecole"] == "ABC"]
    assert abc == {**abc, "ecole_libelle": "ÉCOLE FICTIVE A", "module": "Statistiques", "classe": "M1",
                   "cle_tarif": "ABC|Statistiques|M1", "taux_ht": 12.34, "reference_contrat": "CTR-FICTIF-01",
                   "erreur": None}
    (eco,) = [t for t in document["taux"] if t["ecole"] == "ECO"]
    assert eco["taux_ht"] == 45 and eco["taux_saisi"] == "45 €/h"
    assert not rates.export_path(p).exists(), "sans --exporter, rien n'est écrit"


def test_f67_taux_illisible_jamais_devine(tmp_path, commande):
    """Un taux vide ou illisible est exporté à `null` avec son erreur, jamais deviné ; code 3."""
    tarifs = aide.tarifs_standard()
    tarifs[2] = {**tarifs[2], "Taux HT/h": "à négocier"}
    p = aide.installer(tmp_path, tarifs=tarifs)
    code, _, _ = commande(p, "taux", "--exporter")
    assert code == 3
    document = _export(p)
    assert document["code"] == 3 and document["nb_illisibles"] == 1
    (fut,) = [t for t in document["taux"] if t["ecole"] == "FUT"]
    assert fut["taux_ht"] is None and "aucun taux n'est deviné" in fut["erreur"]


def test_f67_tarifs_ignore_refuse_l_export_et_garde_l_ancien(tmp_path, commande):
    """Onglet `Tarifs` ignoré (colonne exigée manquante) : rien n'est écrit, l'export précédent reste,
    code 1 (un export vide ferait croire que les taux ont disparu)."""
    p = aide.installer(tmp_path)
    assert commande(p, "taux", "--exporter")[0] == 0
    ancien = rates.export_path(p).read_bytes()
    wb = load_workbook(p.master)
    wb["Tarifs"]["D1"] = "Taux"
    wb.save(p.master)
    code, _, erreur = commande(p, "taux", "--exporter")
    assert code == 1 and "Tarifs" in erreur
    assert rates.export_path(p).read_bytes() == ancien


def test_f67_master_sans_reference_de_contrat_reste_lu(tmp_path, commande):
    """Règle MASTER (CONTRIBUTING § 6) : un `Tarifs` sans la colonne facultative `Réf. contrat` (MASTER
    ancien) s'exporte, la référence à `null`."""
    p = aide.installer(tmp_path)
    wb = load_workbook(p.master)
    ws = wb["Tarifs"]
    ws.delete_cols([c.value for c in ws[1]].index("Réf. contrat") + 1)
    wb.save(p.master)
    code, _, _ = commande(p, "taux", "--exporter")
    assert code == 0
    assert {t["reference_contrat"] for t in _export(p)["taux"]} == {None}


def test_f67_affichage_texte(tmp_path, commande):
    p = aide.installer(tmp_path)
    code, sortie, _ = commande(p, "taux")
    assert code == 0
    assert "ABC|Statistiques|M1 : 12,34 €/h HT" in sortie
    assert not rates.export_path(p).exists()


# ──────────────────────────────────────────────────────────────────────
# Tâche planifiée : rafraîchissement quotidien
# ──────────────────────────────────────────────────────────────────────


def _profil_tache(tmp_path):
    racine = tmp_path / "donnees"
    aide.master_standard(racine)
    dossier = tmp_path / "profil_tache"
    dossier.mkdir()
    chemin = dossier / "profil.toml"
    chemin.write_text(
        '[utilisateur]\nnom = "Personne Fictive"\nentite = "ROSARI"\n\n'
        f'[donnees]\nracine = "{racine.as_posix()}"\n\n[lancement]\njour = 20\nheure = "16:00"\n',
        encoding="utf-8",
    )
    from facturation import config

    return config.charger(chemin)


def _executer(p, jour: date):
    from facturation import planification

    instant = datetime(jour.year, jour.month, jour.day, 16, 0, tzinfo=PARIS)
    return planification.executer_tache(p.chemin, maintenant=instant, notifier=lambda titre, message: True,
                                        attendre=lambda s: None, contenu_ics=aide.ics())


def _evenements_export(p) -> list[dict]:
    return [e for e in journal.lire_evenements(chemins.journal_tache(p.chemin)) if e["type"] == "export_taux"]


def test_f67_tache_planifiee_rafraichit_l_export_un_jour_sans_action(tmp_path):
    """La tâche du poste écrit `taux.json` à chaque déclenchement, même un jour sans action, et le
    journalise (`export_taux`, statut « ok », nombre de taux)."""
    p = _profil_tache(tmp_path)
    r = _executer(p, date(2026, 12, 10))
    assert r.code == 0 and r.erreur is None
    assert _taux(_export(p))["ABC|Statistiques|M1"] == 12.34
    (evenement,) = _evenements_export(p)
    assert evenement["statut"] == "ok" and evenement["nb_taux"] == 4 and evenement["erreur"] is None


def test_f67_echec_de_l_export_n_empeche_pas_la_preparation(tmp_path, monkeypatch):
    """Un export des taux qui échoue est journalisé (statut « échec », message) ; la préparation du 20
    a lieu quand même, sans notification d'échec ni événement `echec`."""
    p = _profil_tache(tmp_path)

    def en_panne(profil, *, now):
        raise OSError("disque fictif plein")

    monkeypatch.setattr(rates, "refresh_export", en_panne)
    r = _executer(p, date(2026, 12, 20))
    assert r.code != 1, r.erreur
    assert [a.nature for a in r.actions] == ["préparer"]
    (evenement,) = _evenements_export(p)
    assert evenement["statut"] == "échec" and "disque fictif plein" in evenement["erreur"]
    types_ = [e["type"] for e in journal.lire_evenements(chemins.journal_tache(p.chemin))]
    assert "echec" not in types_ and "action" in types_
    assert not rates.export_path(p).exists()
