"""Horaires dans la facture, de l'agenda à l'émission (F-27b ; banque T-HOR, T-HOR-10 à T-HOR-18).

Critère (ROADMAP, F-27b ; ADR037, D2) : une facture fictive préparée puis émise par l'outil porte l'horaire de
chaque créneau, lu dans l'agenda, dans le tableau des séances ; la facture pilote tient sur une page ; une
facture sans horaire (spec plus ancienne) s'émet comme avant.

- l'horaire est l'heure locale du créneau (Europe/Paris), « HH:MM–HH:MM », imprimé sous la date ;
- aucun horaire quand la colonne Jour est masquée ; en regroupement « jour », les horaires des créneaux du
  jour, un par ligne ;
- l'horaire se déduit du début et de la fin de chaque séance, que l'empreinte du brouillon couvre déjà : un
  créneau déplacé change l'empreinte, donc demande une nouvelle validation ;
- un brouillon préparé avant F-27b (sans « horaires » dans `preparation.json` ni dans sa pièce d'émission)
  garde son empreinte et s'émet sans horaire, comme il a été validé ; recontrôlé sur l'agenda, il est
  « à revalider », puisque la facture porterait désormais des horaires qu'Adrian n'a pas vus.

Données fictives uniquement (`tests.aide_preparation`, `tests.aide_emission`) ; le PDF vient du convertisseur
fictif, sauf pour la facture pilote (T-HOR-17), rendue par LibreOffice et sautée sans lui.
"""

from __future__ import annotations

import json
import re
from dataclasses import replace
from datetime import datetime

import pytest
from openpyxl import load_workbook

from facturation import chemins, facture, fichiers, journal
from facturation import pcf_format as fmt
from facturation.verification import trouver_libreoffice
from tests import aide_preparation as aide
from tests.aide_emission import (
    ABC,
    ECO,
    N_ABC,
    ONGLET_ABC,
    cite,
    classeur_abc,
    emettre,
    faux_convertisseur,
    installer,
    patcher_partout,
    pcf_restaure,  # noqa: F401  (fixture)
    pdf_final,
    piece,
    preparer_mois,
    prp,
    valider_dans_le_journal,
)
from tests.aide_preparation import SeanceFictive, correspondance, ics, regle, standard, tarif

pytestmark = [pytest.mark.integration, pytest.mark.usefixtures("pcf_restaure")]

K = 11  # colonne Jour (K:L) du gabarit standard
PREMIERE = 20  # première ligne de cours


def _jours(p, n: int) -> list:
    """Valeurs de la colonne Jour des n premières séances de l'onglet de ABC."""
    ws = load_workbook(classeur_abc(p))[ONGLET_ABC]
    return [ws.cell(row=PREMIERE + i, column=K).value for i in range(n)]


def _tableau(b) -> list[str]:
    """Lignes du tableau « DÉTAIL DES SÉANCES » de l'aperçu (la liste des séances, au-dessus, montre toujours
    leurs horaires d'agenda)."""
    return [ligne for ligne in prp().apercu_facture(b).splitlines() if ligne.startswith("  | ")]


def _seances_de_la_spec(b) -> list[dict]:
    return [s for ligne in b.spec(b.numero_probable or "R_ABC001")["lignes"] for s in ligne["seances"]]


def _preparation_d_avant_f27b(p) -> None:
    """Réécrit `preparation.json` comme avant F-27b : brouillons sans « horaires », empreintes d'alors."""
    chemin = chemins.dossier_mois(p, aide.MOIS) / prp().NOM_PREPARATION
    donnees = fichiers.lire_json(chemin)
    for d in donnees["brouillons"]:
        d.pop("horaires", None)
        d["empreinte"] = prp().empreinte_brouillon(prp()._brouillon_de(d))
    fichiers.ecrire_json_atomique(chemin, donnees)


def _empreinte_d_avant_f27b(b) -> str:
    """`empreinte_brouillon` telle qu'écrite avant F-27b (copie figée) : les validations et les pièces d'alors
    portent ces empreintes."""
    m = "%Y-%m-%dT%H:%M%z"
    rep = lambda v: None if v is None else repr(float(v))  # noqa: E731
    return fichiers.empreinte({
        "entite": b.entite, "identifiant": b.identifiant, "ecole": b.ecole, "mois": b.mois,
        "periode": [b.periode[0], b.periode[1]], "periode_label": b.periode_label, "ecole_label": b.ecole_label,
        "contrat": b.contrat, "bon_commande": b.bon_commande, "destinataire": b.destinataire, "emetteur": b.emetteur,
        "siret": b.info.get("SIRET"), "iban": b.info.get("IBAN"), "bic": b.info.get("BIC"), "nda": b.nda,
        "date_emission": b.date_emission, "echeance": b.echeance, "masquer_jour": b.masquer_jour,
        "regroupement": b.regroupement,
        "lignes": [
            {"cle_seance": l.cle_seance, "date": l.date, "debut": f"{l.debut:{m}}", "fin": f"{l.fin:{m}}",
             "heures": rep(l.heures), "taux": rep(l.taux), "promotion": l.promotion, "libelle": l.libelle,
             "intitule": l.intitule, "cle_tarif": l.cle_tarif}
            for l in b.lignes
        ],
    })


# ──────────────────────────────────────────────────────────────────────
# Préparation
# ──────────────────────────────────────────────────────────────────────


def test_t_hor_10_spec_et_apercu_portent_l_horaire(tmp_path):
    """T-HOR-10 — la spec de chaque brouillon porte l'horaire de chaque créneau, en heure de Paris ; l'aperçu
    de la facture, qu'Adrian valide, le montre après la date."""
    p = aide.installer(tmp_path)
    prep = aide.preparer(p)
    abc, eco = aide.brouillon(prep, ABC), aide.brouillon(prep, ECO)

    assert [(s["date"], s["horaire"]) for s in _seances_de_la_spec(abc)] == [
        ("2026-12-03", "09:00–12:00"), ("2026-12-10", "09:00–12:00"), ("2026-12-22", "09:00–12:00")]
    assert {s["horaire"] for s in _seances_de_la_spec(eco)} == {"14:00–17:00"}
    assert [ligne[:29] for ligne in _tableau(abc)] == [
        "  | 03/12/2026 09:00–12:00 | ", "  | 10/12/2026 09:00–12:00 | ", "  | 22/12/2026 09:00–12:00 | "]


def test_t_hor_11_colonne_jour_masquee_sans_horaire(tmp_path):
    """T-HOR-11 — colonne Jour masquée (ABC) : ni horaire dans la spec, ni dans le tableau de l'aperçu ; ECO,
    affichée, garde les siens (le sélecteur n'est pas vide)."""
    p = aide.installer(tmp_path, regles=[regle("ABC", **{"Colonne Jour": "masquée"}), regle("ECO")])
    prep = aide.preparer(p)
    abc = aide.brouillon(prep, ABC)

    assert abc.masquer_jour
    assert all("horaire" not in s for s in _seances_de_la_spec(abc)), _seances_de_la_spec(abc)
    assert len(_tableau(abc)) == 3 and not any("09:00" in ligne for ligne in _tableau(abc)), _tableau(abc)
    eco = aide.brouillon(prep, ECO)
    assert {s.get("horaire") for s in _seances_de_la_spec(eco)} == {"14:00–17:00"}
    assert all("14:00–17:00" in ligne for ligne in _tableau(eco)), _tableau(eco)


def test_t_hor_12_regroupement_jour_un_horaire_par_creneau(tmp_path):
    """T-HOR-12 — regroupement « jour » : la ligne du 03/12 additionne ses deux créneaux et porte leurs deux
    horaires, un par ligne, dans l'ordre du début ; le 10/12, seul, porte le sien."""
    apres_midi = SeanceFictive("abc-1b", "2026-12-03", "14:00", "16:00", "Statistiques M1", "#ABC-M1-STATS")
    p = aide.installer(tmp_path, regles=[regle("ABC", Regroupement="jour"), regle("ECO")])
    prep = aide.preparer(p, ics([apres_midi, standard("abc-1"), standard("abc-2")]))

    assert [(s["date"], s["heures"], s["horaire"]) for s in _seances_de_la_spec(aide.brouillon(prep, ABC))] == [
        ("2026-12-03", 5.0, "09:00–12:00\n14:00–16:00"), ("2026-12-10", 3.0, "09:00–12:00")]


def test_t_hor_13_empreinte_couvre_l_horaire(tmp_path):
    """T-HOR-13 — un créneau décalé d'une heure, de même durée (mêmes heures et même montant), change l'horaire
    imprimé, donc l'empreinte, et la différence le dit. Un brouillon d'avant F-27b (sans `horaires`) garde
    l'empreinte d'alors et donne une spec sans horaire, relu de son JSON."""
    p = aide.installer(tmp_path)
    avant = aide.preparer(p)
    decale = standard("abc-1")._replace(debut="10:00", fin="13:00")
    apres = aide.preparer(p, ics([decale, *aide.seances_sauf("abc-1")]))
    a, n = aide.brouillon(avant, ABC), aide.brouillon(apres, ABC)

    assert (a.total_ht, a.total_heures) == (n.total_ht, n.total_heures)
    assert a.empreinte != n.empreinte
    assert any("10:00–13:00" in d.detail for d in prp().differences(avant, apres)), prp().differences(avant, apres)

    ancien = replace(a, horaires=False)
    assert prp().empreinte_brouillon(ancien) == _empreinte_d_avant_f27b(a)
    assert all("horaire" not in s for s in _seances_de_la_spec(ancien))
    donnees = fichiers.en_json(replace(ancien, empreinte=prp().empreinte_brouillon(ancien)))
    del donnees["horaires"]
    relu = prp()._brouillon_de(donnees)
    assert not relu.horaires and prp().empreinte_brouillon(relu) == relu.empreinte


# ──────────────────────────────────────────────────────────────────────
# Émission
# ──────────────────────────────────────────────────────────────────────


def test_t_hor_14_facture_emise_porte_les_horaires(tmp_path, monkeypatch):
    """T-HOR-14 — préparée puis émise : chaque séance porte, dans la colonne Jour, sa date et son horaire ; le
    contrôle après écriture est conforme, et relit l'horaire (un horaire altéré donne un écart sur sa cellule)."""
    faux_convertisseur(monkeypatch)
    p = installer(tmp_path)
    prep = preparer_mois(p)
    valider_dans_le_journal(p, prep, ABC)

    rapport = emettre(p)

    assert cite(rapport.emises, ABC, N_ABC) and rapport.non_conformes == (), rapport
    assert _jours(p, 3) == ["03/12/2026\n09:00–12:00", "10/12/2026\n09:00–12:00", "22/12/2026\n09:00–12:00"]
    abc = aide.brouillon(prep, ABC)
    fmt.set_data_root(p.racine)
    ws = load_workbook(classeur_abc(p))[ONGLET_ABC]
    assert facture.verifier_onglet(ws, abc.spec(N_ABC), abc.destinataire, entite="ROSARI") == []
    ws.cell(row=PREMIERE + 1, column=K).value = "10/12/2026\n09:00–11:00"
    ecarts = facture.verifier_onglet(ws, abc.spec(N_ABC), abc.destinataire, entite="ROSARI")
    assert len(ecarts) == 1 and "K21" in ecarts[0], ecarts


@pytest.mark.parametrize("recontrole", [False, True], ids=["sans-recontrole", "recontrole"])
def test_t_hor_15_brouillon_valide_avant_f27b(tmp_path, monkeypatch, recontrole):
    """T-HOR-15 — un brouillon préparé et validé avant F-27b : sans recontrôle, il s'émet tel qu'il a été
    validé, sans horaire (des dates dans la colonne Jour), contrôle conforme ; recontrôlé sur l'agenda, la
    facture porterait des horaires qu'Adrian n'a pas vus : elle n'est pas émise, et la nouvelle préparation
    nomme le changement."""
    faux_convertisseur(monkeypatch)
    p = installer(tmp_path)
    preparer_mois(p)
    _preparation_d_avant_f27b(p)
    ancienne = prp().lire_preparation(p, aide.MOIS)
    assert not aide.brouillon(ancienne, ABC).horaires
    valider_dans_le_journal(p, ancienne, ABC)

    rapport = emettre(p, recontrole=recontrole)

    if not recontrole:
        assert cite(rapport.emises, ABC, N_ABC) and rapport.non_conformes == (), rapport
        assert _jours(p, 3) == [datetime(2026, 12, d) for d in (3, 10, 22)]
        assert piece(p, N_ABC)["brouillon"].get("horaires") is not True  # la reprise resterait sans horaire
        return
    assert not cite(rapport.emises, ABC, N_ABC), rapport
    assert not classeur_abc(p).exists()
    nouvelle = preparer_mois(p)
    assert any(d.identifiant == ABC and "horaires" in d.detail for d in nouvelle.differences), nouvelle.differences


class _Arret(BaseException):
    """Arrêt brutal simulé : rien ne l'attrape."""


def test_t_hor_16_piece_d_avant_f27b_reprise_sans_horaire(tmp_path, monkeypatch):
    """T-HOR-16 — une émission d'avant F-27b arrêtée après sa pièce (sans « horaires ») reprend : l'onglet
    s'écrit sans horaire, comme le brouillon figé dans la pièce, et le contrôle est conforme."""
    faux_convertisseur(monkeypatch)
    p = installer(tmp_path)
    preparer_mois(p)
    _preparation_d_avant_f27b(p)
    valider_dans_le_journal(p, prp().lire_preparation(p, aide.MOIS), ABC)
    original = journal.ajouter_evenement

    def arret_apres_la_piece(chemin, type_, **donnees):
        if type_ == "emission" and donnees.get("etape") == "numero" and donnees.get("statut") == "faite":
            raise _Arret("arrêt simulé après la pièce d'émission")
        return original(chemin, type_, **donnees)

    with monkeypatch.context() as m:
        patcher_partout(m, journal, "ajouter_evenement", arret_apres_la_piece)
        with pytest.raises(_Arret):
            emettre(p, recontrole=False)
    chemin_piece = chemins.piece_emission(p, N_ABC)
    donnees = json.loads(chemin_piece.read_text(encoding="utf-8"))
    donnees["brouillon"].pop("horaires", None)  # pièce telle que l'écrivait l'outil avant F-27b
    fichiers.ecrire_json_atomique(chemin_piece, donnees)

    rapport = emettre(p)

    assert cite(rapport.emises, ABC, N_ABC) and rapport.non_conformes == (), rapport
    assert _jours(p, 3) == [datetime(2026, 12, d) for d in (3, 10, 22)]


@pytest.mark.parametrize("avant_f27b", [True, False], ids=["piece-d-avant-f27b", "piece-f27b"])
def test_t_hor_18_facture_emise_pas_dite_modifiee(tmp_path, monkeypatch, avant_f27b):
    """T-HOR-18 — une facture émise, puis le mois préparé à nouveau sur le même agenda : elle n'est pas dite
    « séances modifiées depuis l'émission » (« Recontrôler » dans À FAIRE), que sa pièce date d'avant F-27b,
    sans horaire, ou non. L'horaire n'est pas une séance modifiée."""
    faux_convertisseur(monkeypatch)
    p = installer(tmp_path)
    prep = preparer_mois(p)
    if avant_f27b:
        _preparation_d_avant_f27b(p)
        prep = prp().lire_preparation(p, aide.MOIS)
    valider_dans_le_journal(p, prep, ABC)
    assert cite(emettre(p, recontrole=False).emises, ABC, N_ABC)
    if avant_f27b:
        chemin_piece = chemins.piece_emission(p, N_ABC)
        donnees = json.loads(chemin_piece.read_text(encoding="utf-8"))
        donnees["brouillon"].pop("horaires", None)  # pièce telle que l'écrivait l'outil avant F-27b
        fichiers.ecrire_json_atomique(chemin_piece, donnees)

    nouvelle = preparer_mois(p)

    assert (ABC, N_ABC, False) in nouvelle.deja_emises, nouvelle.deja_emises
    taches = prp().taches_a_faire(nouvelle)
    assert not any("Recontrôler" in t for t in taches), taches


# ──────────────────────────────────────────────────────────────────────
# Facture pilote : 17 séances avec horaires, une page
# ──────────────────────────────────────────────────────────────────────

MATIN, APRES_MIDI = ("09:00", "12:30"), ("13:30", "17:00")
MODULES = (  # (code, module, promotion, taux, jours de décembre, deux créneaux par jour)
    ("#ABC-M1-A", "Module A : notions fondamentales du cours", "M1 S1", 12.34, (1, 3, 7, 9, 11), False),
    ("#ABC-M2-B", "Module B : remise à niveau et exercices guidés", "M2 S1", 12.34, (14, 15), True),
    ("#ABC-M2-C", "Module C : atelier de mise en pratique sur cas fictifs", "M2 S1", 12.34, (16,), True),
    ("#ABC-M2-D", "Module D : synthèse et évaluation", "M2 S2", 65, (17, 18, 21), True),
)


def seances_pilote() -> list[SeanceFictive]:
    """Les 17 créneaux fictifs de la facture pilote (5 + 4 + 2 + 6), comme T-FMT-07b."""
    seances = []
    for code, module, promotion, _, jours, deux in MODULES:
        for jour in jours:
            for n, (debut, fin) in enumerate((MATIN, APRES_MIDI) if deux else (MATIN,)):
                seances.append(SeanceFictive(f"pilote-{code[5:]}-{jour}-{n}", f"2026-12-{jour:02d}", debut, fin,
                                             f"Cours {module[:8]}", code))
    return seances


def master_pilote() -> dict:
    return dict(
        regles=[regle("ABC")],
        correspondances=[correspondance(code, "code", "ABC", module, promotion) for code, module, promotion, *_ in MODULES],
        tarifs=[tarif("ABC", module, promotion, taux) for _, module, promotion, taux, *_ in MODULES],
    )


@pytest.mark.skipif(trouver_libreoffice() is None, reason="LibreOffice absent")
def test_t_hor_17_facture_pilote_sur_une_page(tmp_path):
    """T-HOR-17 — la facture pilote fictive, 17 séances avec horaires, préparée puis émise (PDF rendu par
    LibreOffice) : chaque séance porte son horaire, et le PDF final tient sur une page."""
    contenu = ics(seances_pilote())
    p = installer(tmp_path, **master_pilote())
    prep = preparer_mois(p, contenu)
    valider_dans_le_journal(p, prep, ABC)

    rapport = emettre(p, contenu)

    assert cite(rapport.emises, ABC, N_ABC) and rapport.non_conformes == (), rapport
    jours = _jours(p, 17)
    assert all(isinstance(j, str) and re.fullmatch(r"\d\d/12/2026\n\d\d:\d\d–\d\d:\d\d", j) for j in jours), jours
    pdf = pdf_final(p, "ABC", ONGLET_ABC).read_bytes()
    pages = len(re.findall(rb"/Type\s*/Page(?!s)", pdf))
    assert pages == 1, f"{pages} pages"
