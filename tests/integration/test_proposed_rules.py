"""Tests de F-60 et F-63 : règles du MASTER proposées à partir des pièces (banque T-RGP).

Données fictives du jeu standard (`tests.aide_preparation`, mois 2026-12, écoles `ABC`, `ECO`, `FUT`,
`SRG`) ; le « LLM » est remplacé par un fichier de propositions fixe, tiré d'un contrat d'essai fictif
(`tests/fixtures/contrat_fictif.txt`). Critères : chaque école a une fiche proposée, chaque ligne cite
sa pièce ; en cas de conflit le bon de commande fait foi et l'écart est signalé ; rien n'est écrit sous
0,90, ni ce qui change un montant d'un brouillon, ni un taux existant modifié, ni un taux tiré d'une
autre pièce qu'un contrat ou un bon de commande, sans l'accord d'Adrian (ADR042) ; sauvegarde datée et
journal à chaque écriture.
"""

from __future__ import annotations

import copy
import hashlib
import io
import json
import sys
import urllib.request
from datetime import date
from pathlib import Path

import pytest

from facturation import chemins, journal, master
from facturation import pcf_format as fmt
from facturation import proposed_rules as PR
from tests.aide_preparation import MOIS, SEANCES_STANDARD, ics, installer

pytestmark = pytest.mark.integration

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
CONTRAT = FIXTURES / "contrat_fictif.txt"
PROPOSITIONS_CONTRAT = FIXTURES / "regles_proposees_contrat_fictif.json"
MODELE = "modele-fictif-1"


@pytest.fixture(autouse=True)
def _isolement(monkeypatch):
    def refuser(*args, **kwargs):
        raise AssertionError("accès réseau interdit dans les tests : l'agenda est un fichier local")

    monkeypatch.setattr(urllib.request, "urlopen", refuser)
    ancienne = fmt._DATA_ROOT
    yield
    fmt._DATA_ROOT = ancienne
    fmt._MASTER_DATA_CACHE.clear()


@pytest.fixture
def poste(tmp_path):
    p = installer(tmp_path)
    agenda = tmp_path / "agenda_fictif.ics"
    agenda.write_bytes(ics(SEANCES_STANDARD))
    return p, agenda


def _cli(capsys, *arguments: str) -> tuple[int, str, str]:
    from facturation import cli

    try:
        code = cli.main(list(arguments))
    except SystemExit as exc:
        code = exc.code if isinstance(exc.code, int) else 1
    capture = capsys.readouterr()
    return code, capture.out, capture.err


def _proposer(capsys, poste, fichier: Path, *options: str) -> tuple[int, dict]:
    p, agenda = poste
    code, sortie, _ = _cli(capsys, "regles", "proposer", "--fichier", str(fichier), "--json",
                           *(options or ("--oui",)), "--mois", MOIS, "--agenda", str(agenda), "--profil", str(p.chemin))
    return code, json.loads(sortie)


def _fichier(tmp_path: Path, propositions: list[dict], nom: str = "propositions.json") -> Path:
    chemin = tmp_path / nom
    chemin.write_text(json.dumps({"version_format": 1, "propositions": propositions}, ensure_ascii=False),
                      encoding="utf-8")
    return chemin


def _source(extrait: str, type_: str = "mail", reference: str = "mail fictif du 01/12/2026") -> dict:
    return {"type": type_, "reference": reference, "date": "2026-12-01", "extrait": extrait}


def _proposition(ident: str, onglet: str, valeurs: dict, extrait: str, confiance: float = 0.95, **plus) -> dict:
    return {"id": ident, "onglet": onglet, "action": "ajouter", "valeurs": valeurs, "source": _source(extrait),
            "confiance": confiance, "modele": MODELE, **plus}


ECOLE_NOUVELLE = {"École": "ÉCOLE FICTIVE NOUVELLE", "Code facturation": "NOU", "Email contact": "compta@ecole-n.example"}
EXTRAIT_ECOLE = "Contact facturation : compta@ecole-n.example"


def _empreinte_dossier(dossier: Path) -> dict[str, str]:
    """sha256 de chaque fichier du dossier de l'entité : rien ne doit y bouger au --dry-run."""
    return {f.relative_to(dossier).as_posix(): hashlib.sha256(f.read_bytes()).hexdigest()
            for f in sorted(dossier.rglob("*")) if f.is_file()}


def _sauvegardes(p) -> list[Path]:
    dossier = p.master.parent / master.DOSSIER_SAUVEGARDES
    return sorted(dossier.glob("*.xlsx")) if dossier.is_dir() else []


def _evenements(p) -> list[dict]:
    return journal.lire_evenements(chemins.journal_ecritures(p), types={PR.JOURNAL_EVENT})


def _par_id(rapport: dict) -> dict[str, dict]:
    return {r["id"]: r for r in rapport["propositions"]}


# ──────────────────────────────────────────────────────────────────────
# Parcours du critère : contrat d'essai → propositions → aperçu → écriture
# ──────────────────────────────────────────────────────────────────────


def test_t_rgp_01_contrat_essai_bonne_proposition_et_application(poste, capsys):
    """T-RGP-01 — Le contrat d'essai fictif donne la fiche école attendue (école, règles, tarif,
    correspondance), chaque ligne citant sa pièce ; l'aperçu ne change aucun montant ; à --oui, tout est
    écrit (≥ 0,90) avec une sauvegarde datée et le journal : le taux nouveau, cité dans le contrat, suit
    le seuil comme les autres lignes (ADR042, 11/12/2026), et la correspondance qui le cite avec lui."""
    p, _ = poste
    contrat = CONTRAT.read_text(encoding="utf-8")
    fichier = json.loads(PROPOSITIONS_CONTRAT.read_text(encoding="utf-8"))
    assert {x["onglet"] for x in fichier["propositions"]} == {"Écoles", "Règles_facturation", "Tarifs",
                                                              "Correspondances"}
    for x in fichier["propositions"]:   # chaque ligne cite sa pièce : l'extrait vient du contrat
        assert x["source"]["extrait"] in contrat, x["id"]
    octets = p.master.read_bytes()

    code, apercu = _proposer(capsys, poste, PROPOSITIONS_CONTRAT, "--dry-run")
    assert code == 0
    assert (apercu["a_appliquer"], apercu["a_demander"], apercu["refusees"]) == (["P1", "P2", "P3", "P4"], [], [])
    assert apercu["apercu"]["montant_change"] is False
    assert p.master.read_bytes() == octets and not _sauvegardes(p)

    code, rapport = _proposer(capsys, poste, PROPOSITIONS_CONTRAT, "--oui")
    assert code == 0
    assert rapport["appliquees"] == ["P1", "P2", "P3", "P4"] and rapport["a_demander"] == []
    assert rapport["questions"] == []

    sauvegardes = _sauvegardes(p)
    assert len(sauvegardes) == 1 and sauvegardes[0].read_bytes() == octets
    lu = master.lire_master(p.master)
    assert {"Code facturation": "NOU", "Email contact": "compta@ecole-n.example"}.items() <= next(
        e for e in lu.ecoles if e.get("Code facturation") == "NOU").items()
    regle = next(r for r in lu.regles_facturation if r.get("École") == "NOU")
    assert (regle["N° de contrat"], regle["Délai de paiement"]) == ("CTR-FICTIF-0042", "30 jours fin de mois")
    assert any(t.get("École") == "NOU" for t in lu.tarifs)
    assert any(c.get("Clé") == "#NOU-M2-DATA" for c in lu.correspondances)
    evenements = _evenements(p)
    assert [e["proposition"] for e in evenements] == ["P1", "P2", "P3", "P4"]
    assert all(e["source"]["reference"] == "contrat_fictif_CTR-FICTIF-0042.pdf" for e in evenements)
    assert evenements[0]["confiance"] == 0.97 and evenements[0]["modele"] == MODELE
    assert evenements[0]["sauvegarde"].startswith(master.DOSSIER_SAUVEGARDES)


def test_t_rgp_02_confiance_sous_le_seuil_rien_ecrit(poste, tmp_path, capsys):
    """T-RGP-02 — Une proposition à 0,80 n'est jamais écrite, même avec --oui : listée à demander (code 7)."""
    p, _ = poste
    octets = p.master.read_bytes()
    fichier = _fichier(tmp_path, [_proposition("E1", "Écoles", ECOLE_NOUVELLE, EXTRAIT_ECOLE, 0.80)])
    code, rapport = _proposer(capsys, poste, fichier, "--oui")
    assert code == 7
    assert rapport["a_demander"] == ["E1"] and rapport["appliquees"] == []
    assert any("confiance 0,80" in m for m in _par_id(rapport)["E1"]["motifs"])
    assert p.master.read_bytes() == octets and not _sauvegardes(p) and not _evenements(p)


def test_t_rgp_03_proposition_qui_change_un_montant_rien_ecrit(poste, tmp_path, capsys):
    """T-RGP-03 — Une correspondance qui ferait facturer la réunion du 11/12 change le montant du
    brouillon ABC : elle n'est pas écrite, et l'écart est montré par brouillon."""
    p, _ = poste
    octets = p.master.read_bytes()
    fichier = _fichier(tmp_path, [_proposition(
        "C1", "Correspondances",
        {"Clé": "Réunion pédagogique", "Type de clé": "exact", "École": "ABC", "Module": "Statistiques",
         "Promotion": "M1", "Clé tarif": "ABC|Statistiques|M1"},
        "La réunion pédagogique se facture comme une heure de Statistiques M1.", 0.97)])
    code, rapport = _proposer(capsys, poste, fichier, "--oui")
    assert code == 7 and rapport["appliquees"] == []
    changes = _par_id(rapport)["C1"]["brouillons_changes"]
    assert [c["identifiant"] for c in changes] == ["ABC-2026-12"] and changes[0]["montant_change"] is True
    apercu = {b["identifiant"]: b for b in rapport["apercu"]["brouillons"]}
    assert apercu["ABC-2026-12"]["montant_change"] is True
    assert apercu["ECO-2026-12"]["montant_change"] is False
    assert any("change un montant" in m for m in _par_id(rapport)["C1"]["motifs"])
    assert p.master.read_bytes() == octets and not _sauvegardes(p)


BON = "BC-FICTIF-0001"
DEVIS_ECO = {"École": "ECO", "Module": "Économie", "PO reçu": BON, "Heures commandées (h)": 24}
EXTRAIT_BON = f"Bon de commande {BON} — Économie L3 : 24 heures commandées."


def _avec_heures_commandees(p) -> None:
    """Ajoute à `Devis` la colonne facultative `Heures commandées (h)` (F-65), absente du MASTER fictif."""
    from openpyxl import load_workbook

    wb = load_workbook(p.master)
    ws = wb["Devis"]
    ws.cell(row=1, column=ws.max_column + 1, value="Heures commandées (h)")
    wb.save(p.master)
    wb.close()


def _conflit(retenu: str = "bon_de_commande") -> list[dict]:
    return [{"champ": "Heures commandées (h)", "retenu": retenu, "lectures": [
        {"source": _source("Volume : 20 heures pour Économie L3.", "contrat", "contrat fictif ECO"), "valeur": 20},
        {"source": _source(EXTRAIT_BON, "bon_de_commande", BON), "valeur": 24},
    ]}]


def test_t_rgp_04_conflit_contrat_bon_le_bon_fait_foi_et_l_ecart_est_signale(poste, tmp_path, capsys):
    """T-RGP-04 — Contrat (20 h) et bon de commande (24 h) divergent : la proposition retient le bon,
    l'écart est porté au rapport, et la ligne attend Adrian ; sans conflit, la même ligne s'écrit seule."""
    p, _ = poste
    _avec_heures_commandees(p)
    octets = p.master.read_bytes()
    avec = _proposition("D1", "Devis", DEVIS_ECO, EXTRAIT_BON, 0.95, conflits=_conflit())
    avec["source"] = _source(EXTRAIT_BON, "bon_de_commande", BON)
    code, rapport = _proposer(capsys, poste, _fichier(tmp_path, [avec]), "--oui")
    assert code == 7 and rapport["appliquees"] == []
    conflit = _par_id(rapport)["D1"]["conflits"][0]
    assert conflit["en_faveur_du_bon"] is True and conflit["propose"] == 24
    assert "20" in conflit["ecart"] and "24" in conflit["ecart"] and "résolu en faveur du bon" in conflit["ecart"]
    assert p.master.read_bytes() == octets

    sans = copy.deepcopy(avec)
    del sans["conflits"]
    code, rapport = _proposer(capsys, poste, _fichier(tmp_path, [sans], "sans.json"), "--oui")
    assert code == 0 and rapport["appliquees"] == ["D1"]


def test_t_rgp_05_conflit_non_resolu_en_faveur_du_bon(poste, tmp_path, capsys):
    """T-RGP-05 — Une proposition qui garde la valeur du contrat contre celle du bon est signalée « non
    résolu en faveur du bon de commande » et n'est jamais écrite."""
    p, _ = poste
    _avec_heures_commandees(p)
    contre = _proposition("D2", "Devis", {**DEVIS_ECO, "Heures commandées (h)": 20},
                          "Volume : 20 heures pour Économie L3, bon BC-FICTIF-0001.", 0.99, conflits=_conflit("contrat"))
    octets = p.master.read_bytes()
    code, rapport = _proposer(capsys, poste, _fichier(tmp_path, [contre]), "--oui")
    assert code == 7 and rapport["appliquees"] == []
    assert any("non résolu en faveur du bon de commande" in m for m in _par_id(rapport)["D2"]["motifs"])
    assert p.master.read_bytes() == octets


def test_t_rgp_06_modification_d_un_taux_jamais_seule(poste, tmp_path, capsys):
    """T-RGP-06 — Changer le taux d'une ligne de Tarifs hors des brouillons du mois (aucun montant ne
    change), à 0,99, n'est jamais écrit seul."""
    p, _ = poste
    octets = p.master.read_bytes()
    modification = {"id": "T1", "onglet": "Tarifs", "action": "modifier",
                    "cle": {"École": "FUT", "Module / Matière": "Projet", "Classe / Programme": "B2"},
                    "valeurs": {"Taux HT/h": 52}, "source": _source("Nouveau taux du projet B2 : 52 € HT de l'heure."),
                    "confiance": 0.99, "modele": MODELE}
    code, rapport = _proposer(capsys, poste, _fichier(tmp_path, [modification]), "--oui")
    assert code == 7 and rapport["appliquees"] == []
    t1 = _par_id(rapport)["T1"]
    assert t1["brouillons_changes"] == [] and t1["avant"] == {"Taux HT/h": 50}
    assert any("modifie un taux" in m for m in t1["motifs"])
    assert p.master.read_bytes() == octets


def test_t_rgp_07_proposition_sans_source_refusee(poste, tmp_path, capsys):
    """T-RGP-07 — Sans pièce source, ou avec une valeur absente de l'extrait, le fichier est refusé
    (code 1) : le moteur n'invente rien."""
    p, _ = poste
    octets = p.master.read_bytes()
    sans = _proposition("E1", "Écoles", ECOLE_NOUVELLE, EXTRAIT_ECOLE)
    del sans["source"]
    code, rapport = _proposer(capsys, poste, _fichier(tmp_path, [sans]), "--oui")
    assert code == 1 and any("pièce source absente" in m for m in rapport["motifs"])

    invente = _proposition("E2", "Écoles", ECOLE_NOUVELLE, "Contact facturation : voir le site de l'école.")
    code, rapport = _proposer(capsys, poste, _fichier(tmp_path, [invente], "invente.json"), "--oui")
    assert code == 1 and any("ne se lit pas dans l'extrait" in m for m in rapport["motifs"])
    assert p.master.read_bytes() == octets and not _sauvegardes(p)


def test_t_rgp_08_dry_run_laisse_le_master_reel_intact(poste, tmp_path, capsys):
    """T-RGP-08 — `--dry-run` d'une proposition applicable : code 0, rien ne bouge dans le dossier de
    l'entité (empreinte de chaque fichier, MASTER compris)."""
    p, _ = poste
    avant = _empreinte_dossier(p.dossier_entite)
    fichier = _fichier(tmp_path, [_proposition("E1", "Écoles", ECOLE_NOUVELLE, EXTRAIT_ECOLE)])
    code, rapport = _proposer(capsys, poste, fichier, "--dry-run")
    assert code == 0 and rapport["a_appliquer"] == ["E1"] and rapport["appliquees"] == []
    assert _empreinte_dossier(p.dossier_entite) == avant


def test_t_rgp_09_oui_cree_une_sauvegarde_et_journalise(poste, tmp_path, capsys):
    """T-RGP-09 — `--oui` écrit la ligne applicable, après une sauvegarde datée identique au MASTER d'avant,
    et journalise l'écriture avec sa pièce."""
    p, _ = poste
    octets = p.master.read_bytes()
    fichier = _fichier(tmp_path, [_proposition("E1", "Écoles", ECOLE_NOUVELLE, EXTRAIT_ECOLE)])
    code, rapport = _proposer(capsys, poste, fichier, "--oui")
    assert code == 0 and rapport["appliquees"] == ["E1"]
    sauvegardes = _sauvegardes(p)
    assert len(sauvegardes) == 1 and sauvegardes[0].read_bytes() == octets
    assert Path(rapport["sauvegarde"]).name == sauvegardes[0].name
    assert p.master.read_bytes() != octets
    (evenement,) = _evenements(p)
    assert (evenement["onglet"], evenement["action"], evenement["source"]["extrait"]) == ("Écoles", "ajouter",
                                                                                         EXTRAIT_ECOLE)


def test_t_rgp_10_modification_appliquee_et_cle_absente_refusee(poste, tmp_path, capsys):
    """T-RGP-10 — Une modification par clé stable (délai de paiement de FUT, hors brouillons) s'écrit ;
    une clé absente du MASTER fait refuser le fichier, sans rien écrire."""
    p, _ = poste
    absente = {"id": "R9", "onglet": "Règles_facturation", "action": "modifier",
               "cle": {"École": "ZZZ", "N° de contrat": ""}, "valeurs": {"Délai de paiement": "30 jours"},
               "source": _source("Paiement à 30 jours."), "confiance": 0.99, "modele": MODELE}
    octets = p.master.read_bytes()
    code, rapport = _proposer(capsys, poste, _fichier(tmp_path, [absente]), "--oui")
    assert code == 1 and rapport["refusees"][0]["id"] == "R9" and "clé absente" in rapport["refusees"][0]["motif"]
    assert p.master.read_bytes() == octets

    bonne = {**absente, "id": "R1", "cle": {"École": "FUT", "N° de contrat": ""}}
    code, rapport = _proposer(capsys, poste, _fichier(tmp_path, [bonne], "bonne.json"), "--oui")
    assert code == 0 and rapport["appliquees"] == ["R1"]
    regle = next(r for r in master.lire_master(p.master).regles_facturation if r.get("École") == "FUT")
    assert regle["Délai de paiement"] == "30 jours" and regle["Statut lot"] == "Plus tard"
    (evenement,) = _evenements(p)
    assert evenement["avant"] == {"Délai de paiement": None} and evenement["cle"]["École"] == "FUT"


@pytest.mark.parametrize("defaut, motif", [
    ({"onglet": "Coordonnées"}, "hors du fichier"),
    ({"action": "supprimer"}, "ne supprime jamais"),
    ({"valeurs": {**ECOLE_NOUVELLE, "Couleur": "bleu"}}, "colonne(s) inconnue(s)"),
    ({"valeurs": {**ECOLE_NOUVELLE, "Contact": "IBAN FR76 0000 0000 0000 0000 0000 000"}}, "valeur bancaire"),
    ({"commentaire": "SIRET 000 000 000 00000"}, "valeur bancaire"),
])
def test_t_rgp_11_fichier_refuse(poste, tmp_path, capsys, defaut, motif):
    """T-RGP-11 — Onglet hors du fichier, suppression, colonne inconnue, valeur bancaire (où qu'elle
    soit) : le fichier entier est refusé, rien n'est écrit."""
    p, _ = poste
    octets = p.master.read_bytes()
    proposition = {**_proposition("E1", "Écoles", ECOLE_NOUVELLE, EXTRAIT_ECOLE), **defaut}
    code, rapport = _proposer(capsys, poste, _fichier(tmp_path, [proposition]), "--oui")
    assert code == 1 and any(motif in m for m in rapport["motifs"]), rapport["motifs"]
    assert p.master.read_bytes() == octets


def test_t_rgp_12_usage_et_question(poste, tmp_path, capsys, monkeypatch):
    """T-RGP-12 — Un seuil sous 0,90 est une erreur d'usage (code 2) ; sans --oui, la réponse « non »
    n'écrit rien (code 1), et l'aperçu texte dit si un montant change."""
    p, agenda = poste
    fichier = _fichier(tmp_path, [_proposition("E1", "Écoles", ECOLE_NOUVELLE, EXTRAIT_ECOLE)])
    code, _, erreur = _cli(capsys, "regles", "proposer", "--fichier", str(fichier), "--seuil", "0.5", "--profil",
                           str(p.chemin))
    assert code == 2 and "0,90" in erreur
    octets = p.master.read_bytes()
    monkeypatch.setattr(sys, "stdin", io.StringIO("non\n"))
    code, sortie, _ = _cli(capsys, "regles", "proposer", "--fichier", str(fichier), "--mois", MOIS, "--agenda",
                           str(agenda), "--profil", str(p.chemin))
    assert code == 1 and "Rien n'est écrit." in sortie and "montant inchangé" in sortie
    assert p.master.read_bytes() == octets and not _sauvegardes(p)


def test_t_rgp_13_master_change_depuis_l_apercu(poste, tmp_path):
    """T-RGP-13 — Si le MASTER a changé depuis l'aperçu (empreinte), l'écriture est refusée sans
    sauvegarde ni écriture."""
    p, _ = poste
    fichier = _fichier(tmp_path, [_proposition("E1", "Écoles", ECOLE_NOUVELLE, EXTRAIT_ECOLE)])
    reviews = PR.examine(p, PR.read_file(fichier))
    PR.classify(reviews)
    assert reviews[0].status == PR.TO_APPLY
    octets = p.master.read_bytes()
    with pytest.raises(PR.WriteRefused, match="a changé depuis l'aperçu"):
        PR.write_to_master(p, reviews, expected_fingerprint="0" * 64, today=date(2026, 12, 11))
    assert p.master.read_bytes() == octets and not _sauvegardes(p)


def test_t_rgp_14_ecole_inconnue_refusee(poste, tmp_path, capsys):
    """T-RGP-14 — Une ligne de règles pour une école qui n'existe ni au MASTER ni dans le fichier est
    refusée : l'école se propose d'abord dans `Écoles`."""
    p, _ = poste
    octets = p.master.read_bytes()
    fichier = _fichier(tmp_path, [_proposition("R1", "Règles_facturation", {"École": "ZZZ", "Statut lot": "Lot 1"},
                                               "Contrat fictif de l'école ZZZ.")])
    code, rapport = _proposer(capsys, poste, fichier, "--oui")
    assert code == 1 and "inconnue" in rapport["refusees"][0]["motif"]
    assert p.master.read_bytes() == octets


@pytest.mark.parametrize("type_piece, ecrit", [
    ("contrat", True), ("bon_de_commande", True), ("mail", False), ("facture_passee", False),
])
def test_t_rgp_15_taux_nouveau_seul_si_cite_dans_un_contrat_ou_un_bon(poste, tmp_path, capsys, type_piece, ecrit):
    """T-RGP-15 — Un taux nouveau (ligne de `Tarifs` ajoutée), à 0,95, sans conflit et sans montant de
    brouillon changé, s'écrit seul s'il est cité dans un contrat ou un bon de commande ; tiré d'un mail ou
    d'une facture passée, il attend Adrian (ADR042, décision du 11/12/2026)."""
    p, _ = poste
    fichier = json.loads(PROPOSITIONS_CONTRAT.read_text(encoding="utf-8"))
    ecole, tarif = (copy.deepcopy(x) for x in fichier["propositions"] if x["id"] in ("P1", "P3"))
    tarif["source"]["type"] = type_piece
    octets = p.master.read_bytes()
    code, rapport = _proposer(capsys, poste, _fichier(tmp_path, [ecole, tarif]), "--oui")
    lu = master.lire_master(p.master)
    if ecrit:
        assert code == 0 and rapport["appliquees"] == ["P1", "P3"]
        assert any(t.get("École") == "NOU" and t.get("Taux HT/h") == 55 for t in lu.tarifs)
    else:
        assert code == 7 and rapport["appliquees"] == ["P1"] and rapport["a_demander"] == ["P3"]
        assert any("seul un contrat ou un bon de commande" in m for m in _par_id(rapport)["P3"]["motifs"])
        assert not any(t.get("École") == "NOU" for t in lu.tarifs)
    assert len(_sauvegardes(p)) == 1 and _sauvegardes(p)[0].read_bytes() == octets


# ──────────────────────────────────────────────────────────────────────
# Défauts relevés à la revue d'avant v0.2.0
# ──────────────────────────────────────────────────────────────────────


def _lignes_devis(p, *lignes: dict) -> None:
    from openpyxl import load_workbook

    wb = load_workbook(p.master)
    ws = wb["Devis"]
    entetes = [c.value for c in ws[1]]
    for ligne in lignes:
        ws.append([ligne.get(e) for e in entetes])
    wb.save(p.master)
    wb.close()


def _po_recu(numero_devis: str, bon: str = BON) -> dict:
    return {"id": "D1", "onglet": "Devis", "action": "modifier", "cle": {"École": "ECO", "N° Devis": numero_devis},
            "valeurs": {"PO reçu": bon}, "source": _source(f"Bon de commande {bon}.", "bon_de_commande", bon),
            "confiance": 0.97, "modele": MODELE}


def test_t_rgp_16_bon_recu_sur_une_ligne_de_devis_existante(poste, tmp_path, capsys):
    """T-RGP-16 — Le bon de commande reçu se note sur la ligne désignée par École + N° Devis ; il est
    refusé si une autre ligne de la même école le porte déjà (la clé École + PO reçu serait ambiguë)."""
    p, _ = poste
    _lignes_devis(p, {"École": "ECO", "Module": "Économie", "N° Devis": "DV-FICTIF-1"},
                  {"École": "ECO", "Module": "Gestion", "N° Devis": "DV-FICTIF-2", "PO reçu": "BC-FICTIF-0009"})
    octets = p.master.read_bytes()
    code, rapport = _proposer(capsys, poste, _fichier(tmp_path, [_po_recu("DV-FICTIF-1", "BC-FICTIF-0009")]), "--oui")
    assert code == 1 and "BC-FICTIF-0009" in rapport["refusees"][0]["motif"], rapport
    assert p.master.read_bytes() == octets

    code, rapport = _proposer(capsys, poste, _fichier(tmp_path, [_po_recu("DV-FICTIF-1")], "bon.json"), "--oui")
    assert code == 0 and rapport["appliquees"] == ["D1"], rapport
    devis = next(d for d in master.lire_master(p.master).devis if d.get("N° Devis") == "DV-FICTIF-1")
    assert devis["PO reçu"] == BON


def test_t_rgp_22_reference_deja_notee_remplacee_a_demander(poste, tmp_path, capsys):
    """T-RGP-22 — Remplacer un bon déjà noté par un autre attend Adrian ; deux propositions qui désignent la
    même ligne par ses deux clés sont refusées."""
    p, _ = poste
    _lignes_devis(p, {"École": "ECO", "Module": "Économie", "N° Devis": "DV-FICTIF-1", "PO reçu": "BC-FICTIF-0009"})
    octets = p.master.read_bytes()
    code, rapport = _proposer(capsys, poste, _fichier(tmp_path, [_po_recu("DV-FICTIF-1")]), "--oui")
    assert code == 7 and any("déjà notée" in m for m in _par_id(rapport)["D1"]["motifs"]), rapport

    un = {**_po_recu("DV-FICTIF-1"), "valeurs": {"Statut": "accepté"}}
    deux = {**un, "id": "D2", "cle": {"École": "ECO", "PO reçu": "BC-FICTIF-0009"}, "valeurs": {"Statut": "refusé"}}
    code, rapport = _proposer(capsys, poste, _fichier(tmp_path, [un, deux], "deux.json"), "--oui")
    assert code == 1 and "même ligne que la proposition D1" in rapport["refusees"][0]["motif"], rapport
    assert p.master.read_bytes() == octets


def test_t_rgp_17_colonne_de_la_cle_jamais_modifiee(poste, tmp_path, capsys):
    """T-RGP-17 — La colonne qui désigne la ligne ne se modifie pas : fichier refusé."""
    proposition = _po_recu("DV-FICTIF-1")
    proposition["valeurs"] = {"N° Devis": "DV-FICTIF-3"}
    proposition["source"]["extrait"] = "Devis DV-FICTIF-3"
    code, rapport = _proposer(capsys, poste, _fichier(tmp_path, [proposition]), "--oui")
    assert code == 1 and any("ne change jamais une colonne de clé" in m for m in rapport["motifs"])


@pytest.mark.parametrize("extrait, ecrit", [
    ("Le séminaire Alpha compte pour 7,5 heures.", True), ("Le séminaire Alpha est au forfait.", False),
    ("Le séminaire Alpha S7,5 est au forfait.", False),
])
def test_t_rgp_18_forfait_cite_ou_demande(poste, tmp_path, capsys, extrait, ecrit):
    """T-RGP-18 — La `Valeur` d'une correspondance (heures d'un forfait, coefficient) fait les heures
    facturées : absente de l'extrait, elle attend Adrian, même si aucun brouillon du mois ne change."""
    fichier = _fichier(tmp_path, [_proposition("C1", "Correspondances", {
        "Clé": "Séminaire Alpha", "Type de clé": "exact", "École": "ABC", "Module": "Statistiques", "Promotion": "M1",
        "Clé tarif": "ABC|Statistiques|M1", "Mode heures": "forfait", "Valeur": 7.5}, extrait)])
    code, rapport = _proposer(capsys, poste, fichier, "--oui")
    if ecrit:
        assert code == 0 and rapport["appliquees"] == ["C1"], rapport
    else:
        assert code == 7 and rapport["appliquees"] == []
        assert any("« Valeur »" in m for m in _par_id(rapport)["C1"]["motifs"])


def test_t_rgp_19_ligne_ecrite_seulement_apres_ecriture(poste, tmp_path, capsys):
    """T-RGP-19 — `ligne_ecrite` n'apparaît qu'une fois la ligne écrite au vrai MASTER, jamais à l'aperçu."""
    fichier = _fichier(tmp_path, [_proposition("E1", "Écoles", ECOLE_NOUVELLE, EXTRAIT_ECOLE)])
    _, apercu = _proposer(capsys, poste, fichier, "--dry-run")
    assert "ligne_ecrite" not in _par_id(apercu)["E1"]
    _, ecrit = _proposer(capsys, poste, fichier, "--oui")
    assert _par_id(ecrit)["E1"]["ligne_ecrite"] > 1


def test_t_rgp_20_master_ecrit_mais_journal_en_echec(poste, tmp_path, capsys, monkeypatch):
    """T-RGP-20 — MASTER écrit, journal en échec : code 2 (pas 1, qui veut dire « rien n'est écrit »),
    propositions marquées appliquées et sauvegarde citée, pour ne pas relancer l'écriture."""
    p, _ = poste
    octets = p.master.read_bytes()

    ajouter = PR.journal.ajouter_evenement

    def plein(chemin, type_, **donnees):
        if type_ == PR.JOURNAL_EVENT:
            raise OSError("disque plein")
        return ajouter(chemin, type_, **donnees)

    monkeypatch.setattr(PR.journal, "ajouter_evenement", plein)
    fichier = _fichier(tmp_path, [_proposition("E1", "Écoles", ECOLE_NOUVELLE, EXTRAIT_ECOLE)])
    code, rapport = _proposer(capsys, poste, fichier, "--oui")
    assert code == 2 and rapport["code"] == 2 and "a été écrit" in rapport["erreur"]
    assert rapport["appliquees"] == ["E1"] and rapport["a_appliquer"] == []
    assert p.master.read_bytes() != octets
    assert Path(rapport["sauvegarde"]).name == _sauvegardes(p)[0].name


def test_t_rgp_21_master_ouvert_dans_excel(poste, tmp_path, capsys, monkeypatch):
    """T-RGP-21 — Classeur ouvert dans Excel au moment d'enregistrer : message et code 1, pas de plantage."""
    from facturation import fichiers

    def ouvert(*args, **kwargs):
        raise fichiers.ClasseurVerrouille("classeur ouvert dans Excel : fermez-le")

    monkeypatch.setattr(fichiers, "enregistrer_classeur_atomique", ouvert)
    fichier = _fichier(tmp_path, [_proposition("E1", "Écoles", ECOLE_NOUVELLE, EXTRAIT_ECOLE)])
    code, rapport = _proposer(capsys, poste, fichier, "--oui")
    assert code == 1 and "ouvert dans Excel" in rapport["erreur"] and rapport["appliquees"] == []


@pytest.mark.parametrize("suivant_prepare, attendu", [(True, "2026-12"), (False, "2026-11")],
                         ids=["mois-suivant-prepare", "mois-suivant-absent"])
def test_t_rgp_23_mois_de_l_apercu_par_defaut(tmp_path, suivant_prepare, attendu):
    """T-RGP-23 — Sans `--mois`, l'aperçu porte sur les brouillons en cours : le 13/12, avant le jour de
    lancement (le 20), `mois_par_defaut` rend novembre, souvent déjà émis ; décembre, s'il est déjà
    préparé, est retenu à sa place. Sans préparation de décembre, novembre reste le mois contrôlé."""
    from facturation.commandes.rules import mois_controle
    from facturation.preparation import NOM_PREPARATION

    p = installer(tmp_path)
    assert p.lancement_jour > 13
    if suivant_prepare:
        dossier = chemins.dossier_mois(p, "2026-12")
        dossier.mkdir(parents=True, exist_ok=True)
        (dossier / NOM_PREPARATION).write_text("{}", encoding="utf-8")

    assert mois_controle(p, date(2026, 12, 13)) == attendu
