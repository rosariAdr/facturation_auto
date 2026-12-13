"""Tests de F-75 : date d'émission choisie à la préparation (`preparer --date-emission`).

Données fictives du jeu standard (`tests.aide_preparation`, mois 2026-12). Par défaut, les factures du
mois sont datées du 1er du mois suivant (ADR027) ; une date choisie s'applique à tous les brouillons,
l'échéance suit, et la date se garde aux préparations suivantes (tâche du 20 comprise) jusqu'à
`--date-emission defaut`. Une date antérieure au mois est refusée sans toucher à la préparation.
"""

from __future__ import annotations

import urllib.request
from datetime import date

import pytest

from facturation import chemins
from facturation import pcf_format as fmt
from tests.aide_preparation import MAINTENANT, MOIS, ics, installer, prp

pytestmark = pytest.mark.integration

LUNDI = date(2026, 12, 14)


@pytest.fixture(autouse=True)
def _isolement(monkeypatch):
    def refuser(*args, **kwargs):
        raise AssertionError("accès réseau interdit dans les tests : l'agenda est un fichier local")

    monkeypatch.setattr(urllib.request, "urlopen", refuser)
    ancienne = fmt._DATA_ROOT
    yield
    fmt._DATA_ROOT = ancienne
    fmt._MASTER_DATA_CACHE.clear()


def _cli(*arguments: str) -> int:
    from facturation import cli

    return cli.main(list(arguments))


def _dates(p) -> set[date]:
    return {b.date_emission for b in prp().lire_preparation(p, MOIS).brouillons}


def _options(p, tmp_path):
    fichier = tmp_path / "agenda_fictif.ics"
    fichier.write_bytes(ics())
    return ("--fichier", str(fichier), "--mois", MOIS, "--profil", str(p.chemin))


def test_t_dem_01_par_defaut_le_premier_du_mois_suivant(tmp_path):
    """T-DEM-01 — Sans option, rien ne change : le 1er du mois suivant (ADR027)."""
    p = installer(tmp_path)
    assert _cli("preparer", *_options(p, tmp_path)) == 3
    assert _dates(p) == {date(2027, 1, 1)}


def test_t_dem_02_date_choisie_echeance_et_empreinte(tmp_path):
    """T-DEM-02 — `--date-emission 14/12/2026` date tous les brouillons du 14/12 ; l'échéance se
    recalcule depuis cette date et l'empreinte de l'aperçu change (une validation ancienne ne vaut plus)."""
    p = installer(tmp_path)
    options = _options(p, tmp_path)
    assert _cli("preparer", *options) == 3
    avant = {b.identifiant: b for b in prp().lire_preparation(p, MOIS).brouillons}
    assert _cli("preparer", *options, "--date-emission", "14/12/2026") == 3
    apres = prp().lire_preparation(p, MOIS).brouillons
    assert apres and {b.date_emission for b in apres} == {LUNDI}
    for b in apres:
        assert b.empreinte != avant[b.identifiant].empreinte
        if b.echeance is not None and avant[b.identifiant].echeance is not None:
            assert b.echeance <= avant[b.identifiant].echeance


def test_t_dem_03_date_gardee_puis_defaut(tmp_path):
    """T-DEM-03 — La date choisie se garde à la préparation suivante sans option (celle de la tâche du
    20 comprise), puis `--date-emission defaut` revient au 1er du mois suivant."""
    p = installer(tmp_path)
    options = _options(p, tmp_path)
    assert _cli("preparer", *options, "--date-emission", "2026-12-14") == 3
    assert _cli("preparer", *options) == 3
    assert _dates(p) == {LUNDI}
    prp().lancer_preparation(p, MOIS, contenu_ics=ics(), maintenant=MAINTENANT)   # chemin de la tâche
    assert _dates(p) == {LUNDI}
    assert _cli("preparer", *options, "--date-emission", "defaut") == 3
    assert _dates(p) == {date(2027, 1, 1)}


def test_t_dem_04_date_anterieure_au_mois_refusee(tmp_path, capsys):
    """T-DEM-04 — Une date avant le 1er du mois préparé est une erreur d'usage (code 2) : la préparation
    précédente reste identique octet pour octet."""
    p = installer(tmp_path)
    options = _options(p, tmp_path)
    assert _cli("preparer", *options) == 3
    fichier = chemins.dossier_mois(p, MOIS) / "preparation.json"
    octets = fichier.read_bytes()
    capsys.readouterr()
    assert _cli("preparer", *options, "--date-emission", "30/11/2026") == 2
    assert "antérieure au mois préparé" in capsys.readouterr().err
    assert fichier.read_bytes() == octets
    with pytest.raises(prp().PreparationImpossible):
        prp().lancer_preparation(p, MOIS, contenu_ics=ics(), maintenant=MAINTENANT, date_emission=date(2026, 11, 30))


def test_t_dem_05_emission_datee_du_jour_choisi(tmp_path):
    """T-DEM-05 — À l'émission, le registre et la ligne `Factures` portent la date choisie."""
    from facturation import master, registre
    from tests.aide_preparation import ecrire_validation

    p = installer(tmp_path)
    assert _cli("preparer", *_options(p, tmp_path), "--date-emission", "14/12/2026") == 3
    preparation = prp().lire_preparation(p, MOIS)
    pret = next(b for b in preparation.brouillons if not b.blocages)
    ecrire_validation(p, pret.identifiant, pret.empreinte)
    assert _cli("emettre", "--mois", MOIS, "--facture", pret.identifiant, "--oui", "--sans-recontrole",
                "--profil", str(p.chemin)) in (0, 3)   # 3 : émise, cours à mettre à jour à la main
    lignes = registre.lire_registre(master.lire_master(p.master))
    ligne = next(l for l in lignes if l.ecole == pret.ecole)
    assert ligne.date_emission == LUNDI


def test_t_dem_06_valider_et_recontrole_gardent_la_date_choisie(tmp_path):
    """T-DEM-06 — `valider` et le recontrôle d'`emettre` refont la préparation : ils reprennent la date
    choisie, sinon le brouillon recalculé (daté du 1er du mois suivant) ne correspond plus à l'aperçu
    validé et la facture est refusée « a changé depuis la préparation » (constat de l'essai à blanc)."""
    from facturation import master, registre

    p = installer(tmp_path)
    options = _options(p, tmp_path)
    assert _cli("preparer", *options, "--date-emission", "14/12/2026") == 3
    pret = next(b for b in prp().lire_preparation(p, MOIS).brouillons if not b.blocages)
    assert _cli("valider", "--mois", MOIS, "--facture", pret.identifiant, "--oui", "--empreinte", pret.empreinte[:8], "--accepter-a-classer",
                "--fichier", options[1], "--profil", str(p.chemin)) in (0, 3)
    assert pret.identifiant in prp().etats_de_validation(p, prp().lire_preparation(p, MOIS)) and \
        prp().etats_de_validation(p, prp().lire_preparation(p, MOIS))[pret.identifiant] not in prp().ETATS_A_TRAITER
    assert _cli("emettre", "--mois", MOIS, "--facture", pret.identifiant, "--oui", "--fichier", options[1],
                "--profil", str(p.chemin)) in (0, 3)
    ligne = next(l for l in registre.lire_registre(master.lire_master(p.master)) if l.ecole == pret.ecole)
    assert ligne.date_emission == LUNDI


@pytest.mark.parametrize("autre", ["15/12/2026", "defaut", None])
def test_t_dem_07_facture_emise_garde_sa_date(tmp_path, autre):
    """T-DEM-07 — Une facture déjà émise au 14/12 se compare au recalcul à sa propre date : préparer le reste
    du mois à une autre date (ou sans date) ne la dit pas « changée depuis l'émission »."""
    p = installer(tmp_path)
    options = _options(p, tmp_path)
    assert _cli("preparer", *options, "--date-emission", "14/12/2026") == 3
    from tests.aide_preparation import ecrire_validation

    pret = next(b for b in prp().lire_preparation(p, MOIS).brouillons if not b.blocages)
    ecrire_validation(p, pret.identifiant, pret.empreinte)
    assert _cli("emettre", "--mois", MOIS, "--facture", pret.identifiant, "--oui", "--sans-recontrole",
                "--profil", str(p.chemin)) in (0, 3)
    _cli("preparer", *options, *(("--date-emission", autre) if autre else ()))
    emises = {i: change for i, _, change in prp().lire_preparation(p, MOIS).deja_emises}
    assert emises == {pret.identifiant: False}
