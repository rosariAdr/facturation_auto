"""Page de suivi `facturation suivi` (F-35, volet F-65) : parcours sur données fictives.

Aucune donnée réelle : écoles ABC, ECO, FUT, SRG du jeu de `tests.aide_preparation`, montants
inventés, agenda .ics fictif injecté (aucun accès réseau). Process allégé : un parcours qui
vérifie les quatre blocs, la facture échue signalée par l'accent et un mot, le CA par école,
l'alerte de volume, l'export, et la lecture seule (empreinte du MASTER inchangée).

Garde principale cassée une fois (§ 5) : dans `suivi._ETAT_DU_STATUT`, « échue » passé de
`URGENT` à `EN_COURS` → `test_parcours_page_quatre_blocs` échoue (la ligne R_ABC001 n'a plus
l'état « urgent »), puis rétabli.
"""

from __future__ import annotations

import hashlib
import io
import re
from contextlib import redirect_stdout
from datetime import date, datetime
from pathlib import Path

import pytest

from facturation import jetons
from facturation import pcf_format as fmt
from tests import aide_preparation as ap

pytestmark = pytest.mark.integration

MAINTENANT = datetime(2026, 12, 20, 16, 0, tzinfo=ap.PARIS)


@pytest.fixture(autouse=True)
def _racine_pcf_retablie(monkeypatch):
    monkeypatch.delenv("PCF_DATA_ROOT", raising=False)
    ancienne = fmt._DATA_ROOT
    yield
    fmt._DATA_ROOT = ancienne
    fmt._MASTER_DATA_CACHE.clear()


def _session(n_facture: str, ecole: str, jour: date, total: float) -> dict:
    return {
        "Date_log": date(2026, 9, 1), "École": ecole, "Période_facture": "Août 2026", "N°_Facture": n_facture,
        "Date_séance": jour, "Début": "09:00", "Fin": "12:00", "Durée_h": 3, "Promotion": "M1",
        "Module / UE": "Module fictif", "Taux": total / 3, "Total HT": total, "Summary calendrier verbatim": "Fictif",
    }


def _facture(n: str, ecole: str, total: float, **autres) -> dict:
    ligne = {"N° facture": n, "École": ecole, "Période": "Août 2026", "Date d'émission": date(2026, 9, 1),
             "Échéance": date(2026, 10, 1), "Total HT": total, "Statut": "émise"}
    ligne.update(autres)
    return ligne


COURS = [
    ["ABC", "Statistiques", "M1", 20, 18, 18, 0, "R_ABC001", "DEV-FICTIF-1", "en cours"],
    ["ECO", "Économie", "L3", 30, 6, 6, 0, "R_ECO001", "", "en cours"],
    ["ECO", "Atelier", "L2", None, 0, 0, 0, "", "", ""],
]


def _installer(tmp_path: Path) -> ap.config.Profil:
    return ap.installer(
        tmp_path,
        sessions=[_session("R_ABC001", "ABC", date(2026, 8, 4), 100.0),
                  _session("R_ECO001", "ECO", date(2026, 8, 5), 250.0),
                  _session("R_ECO002", "ECO", date(2026, 8, 6), 40.0),
                  _session("R_ABC002", "ABC", date(2026, 8, 7), 60.0)],  # absente du registre : anomalie
        factures=[
            _facture("R_ABC001", "ABC", 100.0, **{"Date d'envoi": date(2026, 9, 2)}),
            _facture("R_ECO001", "ECO", 250.0, **{"Date d'envoi": date(2026, 9, 2), "Date de paiement": date(2026, 9, 20),
                                                  "Statut": "payée"}),
            _facture("R_ECO002", "ECO", 40.0, **{"Échéance": date(2027, 1, 31)}),
        ],
        cours=COURS,
    )


def _modele(p):
    from facturation import suivi

    return suivi.construire_modele(p, contenu_ics=ap.ics(), maintenant=MAINTENANT)


def _section(page: str, bloc: str) -> str:
    trouve = re.search(rf'<section id="{bloc}" data-bloc="{bloc}">(.*?)</section>', page, re.S)
    assert trouve, f"bloc {bloc} absent"
    return trouve.group(1)


def test_parcours_page_quatre_blocs(tmp_path):
    from facturation import suivi

    p = _installer(tmp_path)
    modele = _modele(p)
    chemin = suivi.ecrire_page(p, modele)
    page = chemin.read_text(encoding="utf-8")

    # Écrite sous la racine de données, dans _sorties/suivi/.
    assert chemin == p.dossier_sorties / "suivi" / "suivi.html"
    for bloc in ("factures", "heures", "anomalies", "ca", "volumes"):
        _section(page, bloc)

    # Facture échue : accent (état urgent) et mot, en tête du tableau.
    factures = _section(page, "factures")
    ligne_abc = re.search(r'<tr class="urgent" data-facture="R_ABC001">(.*?)</tr>', factures, re.S)
    assert ligne_abc, "la facture échue doit porter la classe urgent"
    assert 'data-etat="urgent"' in ligne_abc.group(1) and "échue" in ligne_abc.group(1)
    assert factures.index("R_ABC001") < factures.index("R_ECO001")
    ligne_eco = re.search(r'<tr data-facture="R_ECO001">(.*?)</tr>', factures, re.S).group(1)
    assert 'data-etat="fait"' in ligne_eco and "payée" in ligne_eco
    assert [f.n_facture for f in modele.echues] == ["R_ABC001"]

    # Heures faites non facturées : ABC 03/12 et 10/12, 3 h chacune (22/12 hors période d'audit).
    heures = _section(page, "heures")
    abc = next(h for h in modele.heures if h.ecole == "ABC")
    assert (abc.seances, abc.heures) == (2, 6)
    # Écoles hors du lot (« Plus tard », sans règle) montrées à part (décision d'Adrian du 10/12/2026).
    assert {h.ecole for h in modele.heures} == {"ABC", "ECO"}
    assert {h.ecole for h in modele.heures_hors_lot} == {"FUT", "SRG"}
    assert 'id="heures-hors-lot"' in heures and "hors lot" in heures
    assert "ABC" in heures and "6 h" in heures

    # Créneau non reconnu.
    assert "Réunion pédagogique" in _section(page, "anomalies")
    assert len(modele.non_reconnus) == 1
    anomalie = next(a for a in modele.anomalies if "R_ABC002" in a.texte)
    assert anomalie.etat == "urgent"
    assert re.search(r'data-etat="urgent".{0,400}R_ABC002', _section(page, "anomalies"), re.S)

    # CA par école : ABC 100 (échu), ECO 250 encaissés + 40 à encaisser.
    ca = {c.ecole: c for c in modele.ca}
    assert (ca["ABC"].facture, ca["ABC"].echu, ca["ABC"].encaisse) == (100, 100, 0)
    assert (ca["ECO"].facture, ca["ECO"].encaisse, ca["ECO"].a_encaisser) == (290, 250, 40)
    bloc_ca = _section(page, "ca")
    assert "290,00 €" in bloc_ca and "100,00 €" in bloc_ca

    # Volumes (F-65) : 18/20 h → en cours, sans alerte (décision du 10/12/2026) ; volume vide → à faire.
    volumes = {(v.ecole, v.module): v for v in modele.volumes}
    assert (volumes[("ABC", "Statistiques")].etat, volumes[("ABC", "Statistiques")].mot) == ("en cours", "sous le volume")
    assert volumes[("ECO", "Atelier")].etat == "à faire"

    # Design system : jetons, trois origines, cinq états, date de génération, sans JavaScript.
    for valeur in jetons.COULEURS.values():
        assert valeur in page
    for forme in jetons.ORIGINES.values():
        assert forme.mot in page
    for etat in jetons.ETATS:
        assert f'data-etat="{etat}"' in page
    assert "Généré le 20/12/2026 à 16:00" in page
    assert page.count("source :") >= 5
    assert "<script" not in page.lower() and "http" not in page


def test_export_une_ligne_par_facture(tmp_path):
    from facturation import suivi

    lignes = suivi.lignes_export(_modele(_installer(tmp_path)))
    abc = next(ligne for ligne in lignes if ligne["numero"] == "R_ABC001")
    assert abc == {"numero": "R_ABC001", "ecole": "ABC", "mois": "2026-08", "echeance": "2026-10-01",
                   "envoi": "2026-09-02", "paiement": "", "montant_ht": "100.00", "statut": "échue"}
    assert len(lignes) == 3


def test_commande_n_ecrit_rien_dans_le_master(tmp_path, monkeypatch):
    from facturation import cli

    p = _installer(tmp_path)
    ics = tmp_path / "agenda.ics"
    ics.write_bytes(ap.ics())
    empreinte = hashlib.sha256(p.master.read_bytes()).hexdigest()
    avant = sorted(x.relative_to(p.dossier_entite) for x in p.dossier_entite.rglob("*"))
    ouvertes = []
    monkeypatch.setattr("webbrowser.open", lambda uri: ouvertes.append(uri) or True)
    monkeypatch.setenv("FACTURATION_PROFIL", str(p.chemin))
    sortie = io.StringIO()
    with redirect_stdout(sortie):
        code = cli.main(["suivi", "--fichier", str(ics), "--ouvrir"])

    assert code == 3  # une facture échue attend Adrian
    page = p.dossier_sorties / "suivi" / "suivi.html"
    assert f"Page écrite : {page}" in sortie.getvalue()
    assert ouvertes == [page.resolve().as_uri()]
    assert hashlib.sha256(p.master.read_bytes()).hexdigest() == empreinte
    apres = sorted(x.relative_to(p.dossier_entite) for x in p.dossier_entite.rglob("*"))
    nouveaux = set(apres) - set(avant)
    assert nouveaux == {Path("_sorties"), Path("_sorties/suivi"), Path("_sorties/suivi/suivi.html")}


def test_agenda_indisponible_bloc_bloque(tmp_path):
    from facturation import suivi

    p = _installer(tmp_path)  # profil sans adresse iCal : l'agenda ne se télécharge pas
    modele = suivi.construire_modele(p, maintenant=MAINTENANT)
    page = suivi.page_html(modele)
    assert modele.bloc_heures.bloque and modele.attend_adrian
    assert 'data-etat="bloqué"' in _section(page, "heures")
    assert "R_ABC001" in _section(page, "factures")  # les autres blocs restent rendus


def test_jetons_seule_source_des_couleurs():
    source = Path(__file__).resolve().parents[2] / "facturation" / "suivi.py"
    assert not re.search(r"#[0-9a-fA-F]{3,8}\b", source.read_text(encoding="utf-8"))
