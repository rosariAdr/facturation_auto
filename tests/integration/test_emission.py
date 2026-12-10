"""Émission après validation, avec reprise : parcours, sondes, abandon, classeurs d'école et commandes
`facturation valider`, `facturation emettre`, `facturation etat` (F-17 ; banque de tests : T-EMI-01 à
T-EMI-19, T-VAL-05, T-VAL-09, la part « émission » de T-VAL-07, le contrôle de fidélité des classeurs
d'école du § 17 (T-EMI-21 à T-EMI-23), `etat_du_mois` après émission (T-EMI-28) et `facturation etat`
(T-EMI-29) ; T-EMI-20 est la banque existante de `nouvelle_facture`, inchangée). Les constats de la revue
croisée de F-17 ajoutent T-EMI-30 à T-EMI-33, les variantes T-EMI-15b, 15c, 17b et 18b, la part
« émission » de T-FMT-28, et complètent T-EMI-05, T-EMI-07, T-EMI-15 et T-VAL-06.

Tests d'acceptation écrits avant l'implémentation : chaque test importe `facturation.emission` (ou
`facturation.validation`, `facturation.pdf`, `facturation.cli`) lui-même, pour que l'absence du module
fasse échouer les tests sans bloquer la collecte des autres. Racine de données, MASTER, classeurs et
profils fictifs créés dans `tmp_path`, hors de tout dépôt ; l'agenda est un contenu .ics fictif injecté
(`contenu_ics`, `--fichier`) ou rendu par un téléchargement remplacé ; le PDF est produit par un
convertisseur fictif (`aide_emission.faux_convertisseur`) : ni réseau, ni LibreOffice.

Contrat (contrats des vagues 3 à 5, § 1, 8.4 à 8.9, avec les § 15 à 17, qui priment ; § 16 : en
attendant l'expert-comptable, une facture numérotée mais jamais émise est abandonnée sans réutiliser son
numéro, et aucune facture émise n'est modifiée) :
- candidates : brouillons validés `oui` à l'empreinte courante sans pièce émise, plus les factures « en
  émission » à reprendre ; les autres sont sautées, avec leur motif, et ne retiennent jamais les autres
  (ADR031) ;
- recontrôle (facture sans pièce) : `fraicheur_master` toujours ; avec `recontrole`, `preparer` sur un
  agenda lu une seule fois par exécution et un MASTER frais : l'empreinte doit être la même, sinon
  `EmissionBloquee` ; agenda injoignable : factures non commencées bloquées, sauf `contenu_ics` ou
  `recontrole=False` (noté au journal) ; une facture commencée n'est jamais recontrôlée ; aucun numéro
  n'est consommé par une facture bloquée ;
- sept étapes (sonde, action, événement `emission`) : `numero`, `classeur`, `master`, `cours` (sans objet
  en F-17), `pdf` (hors verrou), `controle` (toujours refait), `finalisation` ; la vérité est lue sur
  le disque ;
- `MasterVerrouille` à l'entrée d'un bloc, ou `OSError`, arrêtent toute l'exécution ; `ClasseurVerrouille`
  ne bloque que sa facture ;
- `abandonner` : seulement une facture « en émission », confirmation exigée ; ligne `Factures`
  « abandonnée » avec la raison ; pièce et PDF en attente dans `abandonnees/` ; onglet intact ; lignes
  `Sessions` gardées et ignorées ; numéro jamais réutilisé (ADR029) ;
- `refaire_onglet` : seulement si la pièce existe hors abandon, l'onglet non conforme, l'étape `master`
  pas faite et aucun PDF final ; sauvegarde du classeur, retrait de l'onglet, même numéro à la reprise ;
- § 17 : chaque classeur d'école est contrôlé (`master.fidelite_aller_retour`) avant d'y écrire : une
  partie non vide perdue (image, graphique, dessin avec ancre) refuse l'écriture, sans rien modifier, avec
  un message qui nomme le classeur et la partie ; les parties vides des exports Google ne bloquent pas ;
- jamais d'email : `ecrire_a_envoyer` écrit `_sorties/<mois>/a_envoyer.txt`, qui finit par « Rien n'a
  été envoyé : programmez l'envoi vous-même ».

Lectures retenues (validées par Adrian le 28/11/2026) :
- les listes du rapport désignent une facture par son identifiant ou par son N° (seul, ou en tête d'un
  tuple) : les tests acceptent les deux ;
- une facture refusée par un classeur ouvert, un contrôle de fidélité ou une formule est « bloquée » ou
  « en échec » : les tests acceptent l'une ou l'autre liste ;
- `MasterVerrouille` (verrou d'un autre poste) sort d'`emettre` ; une `OSError` d'enregistrement aussi,
  ou est rendue en échec : le test de reprise accepte les deux ;
- arrêt brutal simulé par une exception qui dérive de `BaseException` (rien ne l'attrape), levée sur
  l'écriture d'une pièce (`fichiers.creer_json_exclusif`) ou sur l'événement `emission` d'une étape
  (`journal.ajouter_evenement`) ; après un arrêt entre l'écriture du PDF et son événement `faite`, la
  sonde `pdf` dit « à faire » (elle compare au sha256 de cet événement) ;
- après un abandon, la facture est revalidée (préparation relancée, nouvelle validation) avant d'être
  émise sous le numéro suivant ;
- une formule dans `Sessions` (onglet lu par l'outil) bloque l'écriture du MASTER, par le contrôle de
  fidélité ou par le refus d'écraser une cellule à formule (§ 1.4, § 15) ;
- `Factures.Période` n'est pas fixée par le contrat : le test accepte « Déc 2026 » ou « Décembre 2026 ».
"""

from __future__ import annotations

import errno
import io
import json
import os
import re
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from openpyxl import load_workbook

from facturation import chemins, fichiers, journal, master, registre
from facturation import pcf_format as fmt
from facturation.numerotation import prochain_numero
from tests import aide_preparation as aide
from tests.aide_emission import (
    ABC,
    DATE_LOG,
    DESSIN_FORME,
    DESSIN_IMAGE,
    ECO,
    ETAPES,
    MOIS,
    N_ABC,
    N_ECO,
    ONGLET_ABC,
    ONGLET_ECO,
    SEANCES_EMISSION,
    a_la_date,
    agenda_fictif,
    ajouter_dessin,
    ajouter_graphique,
    arborescence,
    cellules,
    cite,
    classeur_abc,
    classeur_eco,
    contenu_emission,
    creer_classeur_ecole,
    ecrire_verrou_autre_poste,
    emettre,
    emi,
    etat,
    evenements_ecritures,
    factures_du_numero,
    faux_convertisseur,
    installer,
    non_aboutie,
    onglets,
    parties,
    patcher_partout,
    pcf_restaure,  # noqa: F401  (fixture)
    pdf,
    pdf_final,
    pdf_fictif,
    piece,
    pieces_du_dossier,
    preparer_mois,
    profil_avec,
    prp,
    sans_libreoffice,
    sauvegardes,
    scenario,
    sessions_du_numero,
    sha256,
    texte_de,
    val,
    valider_dans_le_journal,
)
from tests.aide_preparation import SeanceFictive, brouillon, correspondance, ics, regle, standard, tarif, tarifs_standard

pytestmark = [pytest.mark.integration, pytest.mark.usefixtures("pcf_restaure")]


class Arret(BaseException):
    """Arrêt brutal simulé (coupure, fenêtre fermée) : aucun `except Exception` ne l'attrape."""


def _prochain(p, ecole: str = "ABC") -> str:
    return prochain_numero(emi().numeros_connus(p, ecole), prefixe=p.prefixe_facture, code_ecole=ecole)


def _pdfs_de_l_ecole(p, ecole: str) -> list[str]:
    dossier = chemins.classeur_ecole(p, ecole).parent
    return sorted(f.name for f in dossier.glob("*.pdf")) if dossier.is_dir() else []


# ──────────────────────────────────────────────────────────────────────
# Parcours complet
# ──────────────────────────────────────────────────────────────────────


def test_t_emi_14_parcours_complet(tmp_path, monkeypatch):
    """T-EMI-14 et parcours complet — deux brouillons validés, émis sous R_ABC001 et R_ECO001 : pièce et
    pièce finale au format du § 3.4, onglet conforme dans le classeur de l'école, lignes `Sessions` et
    ligne `Factures` « émise », PDF final à côté du classeur (le PDF en attente est parti), événements
    `emission` de chaque étape et `emise`, état « émise », aucun verrou laissé, code 0.

    Depuis F-17b, le parcours complet tient aussi l'onglet `Cours` : le MASTER fictif porte une ligne
    `Cours` pour chaque cours facturé (sans elle, l'émission avertit « à mettre à jour à la main » et rend 3)."""
    from tests.integration.test_cours import cours_fictif

    faux = faux_convertisseur(monkeypatch)
    p, prep = scenario(tmp_path, cours=cours_fictif())
    abc = brouillon(prep, ABC)

    rapport = emettre(p)

    assert cite(rapport.emises, ABC, N_ABC) and cite(rapport.emises, ECO, N_ECO), rapport
    assert (rapport.sautees, rapport.bloquees, rapport.en_echec, rapport.non_conformes) == ((), (), (), ())
    assert rapport.code_retour == 0
    assert len(faux.appels) == 2

    # Pièces (§ 3.4)
    assert pieces_du_dossier(p) == ["R_ABC001.json", "R_ECO001.json"]
    pc = piece(p, N_ABC)
    assert (pc["format"], pc["entite"], pc["n_facture"], pc["identifiant"], pc["mois"]) == (1, "ROSARI", N_ABC, ABC, MOIS)
    assert (pc["empreinte"], pc["onglet"], pc["classeur"]) == (abc.empreinte, ONGLET_ABC, "ABC/ROSARI_ABC.xlsx")
    assert set(pc["validation"]) >= {"horodatage", "poste"}
    assert pc["brouillon"]["identifiant"] == ABC and pc["brouillon"]["empreinte"] == abc.empreinte
    finale = json.loads(chemins.piece_finale(p, N_ABC).read_text(encoding="utf-8"))
    assert (finale["format"], finale["n_facture"], finale["pdf"]) == (1, N_ABC, f"ABC/{ONGLET_ABC}.pdf")
    assert finale["pdf_sha256"] == sha256(pdf_final(p, "ABC", ONGLET_ABC))
    assert "sauvegardes" in finale and "emise_le" in finale

    # Classeur et PDF
    assert onglets(classeur_abc(p)) == [ONGLET_ABC] and onglets(classeur_eco(p)) == [ONGLET_ECO]
    fmt.set_data_root(p.racine)
    ws = load_workbook(classeur_abc(p))[ONGLET_ABC]
    from facturation import facture

    assert facture.verifier_onglet(ws, abc.spec(N_ABC), abc.destinataire, entite="ROSARI") == []
    assert pdf_final(p, "ABC", ONGLET_ABC).read_bytes() == pdf_fictif(ONGLET_ABC)
    assert not chemins.pdf_en_attente(p, N_ABC).exists()
    assert _pdfs_de_l_ecole(p, "ABC") == [f"{ONGLET_ABC}.pdf"]

    # MASTER
    lignes = sorted(sessions_du_numero(p, N_ABC), key=lambda l: a_la_date(l["Date_séance"]))
    assert [(a_la_date(l["Date_séance"]), l["Début"], l["Fin"], l["Durée_h"], l["Total HT"]) for l in lignes] == [
        (date(2026, 12, 3), "09:00", "12:00", 3, 37.02), (date(2026, 12, 10), "09:00", "12:00", 3, 37.02),
        (date(2026, 12, 22), "09:00", "12:00", 3, 37.02),
    ]
    assert {(l["Date_log"], l["École"], l["Période_facture"], l["Promotion"], l["Module / UE"], l["Taux"],
             l["Summary calendrier verbatim"]) for l in lignes} == {
        (DATE_LOG, "ABC", "Décembre 2026", "M1", "Statistiques", 12.34, "Statistiques M1")}
    (registre,) = factures_du_numero(p, N_ABC)
    assert (registre["École"], registre["Statut"], registre["Total HT"]) == ("ABC", "émise", 111.06)
    assert (a_la_date(registre["Date d'émission"]), a_la_date(registre["Échéance"])) == (date(2027, 1, 1), date(2027, 2, 28))
    assert registre["Période"] in ("Déc 2026", "Décembre 2026")
    assert registre["Date d'envoi"] is None and registre["Date de paiement"] is None

    # Journal et état
    evenements = [e for e in evenements_ecritures(p, "emission") if e["n_facture"] == N_ABC]
    statuts = {e["etape"]: e["statut"] for e in evenements if e["statut"] in ("faite", "sans objet")}
    assert statuts == {etape: "faite" for etape in ETAPES}  # F-17b : l'étape cours est faite
    assert {e["execution"] for e in evenements} == {rapport.execution}
    emise = [e for e in evenements_ecritures(p, "emise") if e["n_facture"] == N_ABC]
    assert len(emise) == 1 and emise[0]["pdf_sha256"] == finale["pdf_sha256"]
    e = etat(p, ABC)
    assert (e.statut, e.n_facture) == ("émise", N_ABC)
    assert e.etapes == {etape: "faite" for etape in ETAPES}
    assert pdf_final(p, "ABC", ONGLET_ABC) in (Path(e.pdf), p.dossier_entite / Path(e.pdf)), e.pdf
    assert any(s.startswith("sauvegardes/") for s in sauvegardes(p)), "le MASTER est sauvegardé avant d'être écrit"
    assert not p.master.with_suffix(".verrou").exists()


# ──────────────────────────────────────────────────────────────────────
# T-EMI-01 — seules les factures validées ; numéros consécutifs
# ──────────────────────────────────────────────────────────────────────

C1, C2 = "ABC-2026-12-CT0001", "ABC-2026-12-CT0002"
SEANCE_M2 = SeanceFictive("abc-m2", "2026-12-14", "09:00", "11:00", "Économétrie M2", "#ABC-M2-ECONO")


def _contrats_abc() -> dict:
    """Deux lignes de règles pour ABC, une par contrat (§ 16), et ECO sans contrat."""
    return dict(
        regles=[regle("ABC", **{"N° de contrat": "CT-0001", "Une facture par contrat": "oui"}),
                regle("ABC", **{"N° de contrat": "CT-0002", "Une facture par contrat": "oui"}),
                regle("ECO")],
        tarifs=[tarif("ABC", "Statistiques", "M1", 12.34, "CT-0001"), tarif("ABC", "Économétrie", "M2", 23.45, "CT-0002"),
                tarif("ECO", "Économie", "L3", 45)],
        correspondances=[correspondance("#ABC-M1-STATS", "code", "ABC", "Statistiques", "M1"),
                         correspondance("#ABC-M2-ECONO", "code", "ABC", "Économétrie", "M2"),
                         correspondance("Économie L3", "exact", "ECO", "Économie", "L3")],
    )


def test_t_emi_01_seules_les_factures_validees_numeros_consecutifs(tmp_path, monkeypatch):
    """T-EMI-01 — trois brouillons (deux contrats ABC, ECO), deux validés : seuls les deux sont émis, sous
    R_ABC001 et R_ABC002 (ordre école puis identifiant) ; ECO est sautée (« à valider ») et reste « à
    valider », sans pièce ni classeur ; code 3."""
    faux_convertisseur(monkeypatch)
    contenu = ics([standard("abc-1"), standard("abc-2"), SEANCE_M2, standard("eco-1")])
    p, prep = scenario(tmp_path, valides=(C1, C2), contenu=contenu, **_contrats_abc())
    assert {b.identifiant for b in prep.brouillons} == {C1, C2, ECO}  # garde

    rapport = emettre(p, contenu)

    assert cite(rapport.emises, C1, "R_ABC001") and cite(rapport.emises, C2, "R_ABC002")
    assert not cite(rapport.emises, ECO, N_ECO)
    assert re.search(r"(?i)valider", texte_de(rapport.sautees, ECO)), rapport.sautees
    assert rapport.code_retour == 3
    assert (piece(p, "R_ABC001")["identifiant"], piece(p, "R_ABC002")["identifiant"]) == (C1, C2)
    assert pieces_du_dossier(p) == ["R_ABC001.json", "R_ABC002.json"]
    assert onglets(classeur_abc(p)) == ["R_ABC001 Déc 2026", "R_ABC002 Déc 2026"]
    assert not classeur_eco(p).exists() and sessions_du_numero(p, N_ECO) == []
    assert etat(p, ECO).statut == "à valider"
    assert etat(p, C1).statut == etat(p, C2).statut == "émise"


# ──────────────────────────────────────────────────────────────────────
# T-EMI-02 — recontrôle : destinataire rendu incomplet
# ──────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("recontrole", [True, False], ids=["recontrole", "sans-recontrole"])
def test_t_emi_02_destinataire_incomplet_apres_validation(tmp_path, monkeypatch, recontrole):
    """T-EMI-02 — l'adresse du destinataire de ABC vidée après la validation : ABC est bloquée au
    recontrôle (motif qui nomme le destinataire), sans pièce ni numéro consommé (le suivant reste
    R_ABC001), sans classeur ni ligne au MASTER ; ECO est émise ; code 3. Sans recontrôle de l'agenda,
    `fraicheur_master` bloque quand même."""
    faux_convertisseur(monkeypatch)
    p, _ = scenario(tmp_path)
    aide.changer_coordonnee(p.master, "Destinataire", "ABC", "Adresse L1", None)

    rapport = emettre(p, recontrole=recontrole)

    motif = texte_de(rapport.bloquees, ABC, N_ABC)
    assert re.search(r"(?i)destinataire|adresse", motif), rapport.bloquees
    assert cite(rapport.emises, ECO, N_ECO)
    assert rapport.code_retour == 3
    assert pieces_du_dossier(p) == ["R_ECO001.json"]
    assert _prochain(p) == "R_ABC001", "aucun numéro consommé par une facture bloquée"
    assert not classeur_abc(p).exists() and sessions_du_numero(p, N_ABC) == []
    assert etat(p, ABC).statut != "émise"


# ──────────────────────────────────────────────────────────────────────
# T-EMI-03 — émission rejouée
# ──────────────────────────────────────────────────────────────────────


def test_t_emi_03_emission_rejouee_sans_doublon(tmp_path, monkeypatch):
    """T-EMI-03 — `emettre` relancé après une émission complète : les deux factures sont « déjà émises »,
    aucune n'est émise à nouveau ; aucun fichier ne change hors des journaux (ni MASTER, ni classeur,
    ni PDF, ni pièce), aucune nouvelle sauvegarde, aucune conversion ; code 0."""
    faux = faux_convertisseur(monkeypatch)
    p, _ = scenario(tmp_path)
    emettre(p)
    hors_journaux = ("journal.jsonl", "a_envoyer.txt")
    avant, sauvegardes_avant = arborescence(p.racine, sauf=hors_journaux), sauvegardes(p)

    rapport = emettre(p)

    assert cite(rapport.deja_emises, ABC, N_ABC) and cite(rapport.deja_emises, ECO, N_ECO)
    assert rapport.emises == () and rapport.code_retour == 0
    assert arborescence(p.racine, sauf=hors_journaux) == avant
    assert sauvegardes(p) == sauvegardes_avant
    assert len(faux.appels) == 2
    assert len(sessions_du_numero(p, N_ABC)) == 3 and len(factures_du_numero(p, N_ABC)) == 1


# ──────────────────────────────────────────────────────────────────────
# T-EMI-04 — reprise sur les 7 étapes × 2 points d'arrêt
# ──────────────────────────────────────────────────────────────────────

SONDEES = ("numero", "classeur", "master", "pdf", "finalisation")
FAITES_SUR_DISQUE = {"numero", "classeur", "master", "finalisation"}  # le PDF demande aussi son événement
_REFERENCE: dict = {}


def _etat_final(p) -> dict:
    pc = piece(p, N_ABC)
    finale = json.loads(chemins.piece_finale(p, N_ABC).read_text(encoding="utf-8"))
    return {
        "master": cellules(p.master),
        "classeur": cellules(classeur_abc(p)),
        "pdf": pdf_final(p, "ABC", ONGLET_ABC).read_bytes(),
        "piece": {k: pc[k] for k in ("n_facture", "identifiant", "mois", "entite", "empreinte", "onglet", "classeur",
                                     "brouillon")},
        "finale": {k: finale[k] for k in ("n_facture", "pdf", "pdf_sha256")},
        "pieces": pieces_du_dossier(p),
    }


def _reference(tmp_path_factory) -> dict:
    """État final d'une émission de ABC sans arrêt, calculé une fois."""
    if not _REFERENCE:
        ancienne = fmt._DATA_ROOT
        with pytest.MonkeyPatch.context() as m:
            faux_convertisseur(m)
            p, _ = scenario(tmp_path_factory.mktemp("reference_emission"), valides=(ABC,))
            emettre(p)
            _REFERENCE.update(_etat_final(p))
        fmt._DATA_ROOT = ancienne
    return _REFERENCE


def _arreter(m: pytest.MonkeyPatch, p, etape: str, moment: str) -> None:
    """Arrêt brutal avant l'écriture de l'étape, ou entre son écriture et son événement `faite`."""
    if moment == "avant" and etape == "numero":
        original_piece = fichiers.creer_json_exclusif

        def piece_interrompue(chemin, donnees):
            if Path(chemin).parent == chemins.dossier_emissions(p):
                raise Arret("arrêt simulé avant la pièce d'émission")
            return original_piece(chemin, donnees)

        patcher_partout(m, fichiers, "creer_json_exclusif", piece_interrompue)
        return
    cible = ETAPES[ETAPES.index(etape) - 1] if moment == "avant" else etape
    original = journal.ajouter_evenement

    def evenement_interrompu(chemin, type_, **donnees):
        if type_ == "emission" and donnees.get("etape") == cible and donnees.get("statut") in ("faite", "sans objet"):
            if moment == "avant":
                original(chemin, type_, **donnees)  # l'étape précédente est finie ; celle-ci n'a pas commencé
            raise Arret(f"arrêt simulé {moment} l'étape {etape}")
        return original(chemin, type_, **donnees)

    patcher_partout(m, journal, "ajouter_evenement", evenement_interrompu)


def _espionner_enregistrements(m: pytest.MonkeyPatch) -> list[Path]:
    enregistres: list[Path] = []
    original = fichiers.enregistrer_classeur_atomique

    def espion(wb, chemin):
        enregistres.append(Path(chemin))
        return original(wb, chemin)

    patcher_partout(m, fichiers, "enregistrer_classeur_atomique", espion)
    return enregistres


@pytest.mark.parametrize("moment", ["avant", "apres"])
@pytest.mark.parametrize("etape", ETAPES)
def test_t_emi_04_reprise_sur_chaque_etape(tmp_path, tmp_path_factory, monkeypatch, etape, moment):
    """T-EMI-04 — arrêt brutal avant l'écriture de l'étape, ou entre l'écriture et l'événement `faite` :
    l'état affiché est juste (étapes faites sur le disque, statut, N°) ; la reprise ne refait que les
    étapes restantes (conversions et enregistrements comptés) ; l'état final est identique, cellule à
    cellule, à celui d'une émission sans arrêt, sous le même numéro."""
    reference = _reference(tmp_path_factory)
    faux = faux_convertisseur(monkeypatch)
    p, _ = scenario(tmp_path, valides=(ABC,))
    i = ETAPES.index(etape)
    faites = set(ETAPES[:i]) | ({etape} if moment == "apres" and etape in FAITES_SUR_DISQUE else set())

    with monkeypatch.context() as m:
        _arreter(m, p, etape, moment)
        try:
            emettre(p)
        except Arret:
            pass

    e = etat(p, ABC)
    for sondee in SONDEES:
        # Une étape interrompue peut aussi se dire « en échec », si l'arrêt a été journalisé.
        attendus = ("faite",) if sondee in faites else ("à faire", "en échec")
        assert e.etapes[sondee] in attendus, (sondee, e.etapes)
    assert e.etapes["cours"] == "sans objet"
    if "numero" not in faites:
        assert (e.statut, e.n_facture) == ("prête à émettre", None)
    else:
        assert (e.statut, e.n_facture) == ("émise" if "finalisation" in faites else "en émission", N_ABC)

    conversions_avant = len(faux.appels)
    with monkeypatch.context() as m:
        enregistres = _espionner_enregistrements(m)
        rapport = emettre(p)

    assert cite(rapport.emises, ABC, N_ABC) or ("finalisation" in faites and cite(rapport.deja_emises, ABC, N_ABC))
    assert len(faux.appels) - conversions_avant == (0 if "pdf" in faites else 1)
    classeur, master_ = classeur_abc(p), p.master
    assert sum(_meme_chemin(c, classeur) for c in enregistres) == (0 if "classeur" in faites else 1), enregistres
    assert sum(_meme_chemin(c, master_) for c in enregistres) == (
        ("master" not in faites) + ("finalisation" not in faites)), enregistres
    assert _etat_final(p) == reference
    assert etat(p, ABC).statut == "émise"


# ──────────────────────────────────────────────────────────────────────
# T-EMI-05 — mention altérée : contrôle non conforme
# ──────────────────────────────────────────────────────────────────────


def _alterer_la_tva(m: pytest.MonkeyPatch, prefixe: str = "R_ABC") -> None:
    """La mention de TVA écrite par `apply_mentions` altérée dans les onglets de ABC seulement."""
    original = fmt.apply_mentions

    def mentions_alterees(ws, **options):
        original(ws, **options)
        if ws.title.startswith(prefixe):
            ws["C85"] = "TVA : mention altérée (fictive)"

    patcher_partout(m, fmt, "apply_mentions", mentions_alterees)


def test_t_emi_05_mention_alteree_controle_non_conforme(tmp_path, monkeypatch):
    """T-EMI-05 — la mention de TVA altérée à l'écriture de ABC : `ControleNonConforme`, facture non
    conforme (code 2), « en émission » avec « NON CONFORME », aucun PDF à côté du classeur, jamais
    « émise » au registre ; ECO, écrite par le même parcours sans altération, est émise (garde cassée).
    Relancée sans altération, ABC reste bloquée : onglet présent mais non conforme, à refaire ou à
    abandonner ; même numéro, aucun autre consommé."""
    faux_convertisseur(monkeypatch)
    p, _ = scenario(tmp_path)

    with monkeypatch.context() as m:
        _alterer_la_tva(m)
        rapport = emettre(p)

    assert cite(rapport.non_conformes, ABC, N_ABC), rapport
    assert cite(rapport.emises, ECO, N_ECO)
    assert rapport.code_retour == 2
    assert _pdfs_de_l_ecole(p, "ABC") == [] and not pdf_final(p, "ABC", ONGLET_ABC).exists()
    e = etat(p, ABC)
    assert e.statut == "en émission" and "NON CONFORME" in e.message, (e.statut, e.message)
    assert all(l["Statut"] != "émise" for l in factures_du_numero(p, N_ABC))
    evenements = [ev for ev in evenements_ecritures(p, "emission") if ev["n_facture"] == N_ABC]
    assert any(ev["statut"] in ("échec", "bloquée") for ev in evenements), evenements

    relance = emettre(p)

    motif = non_aboutie(relance, ABC, N_ABC)
    assert re.search(r"refaire-onglet", motif) and re.search(r"abandonner", motif), motif
    assert _pdfs_de_l_ecole(p, "ABC") == []
    assert pieces_du_dossier(p) == ["R_ABC001.json", "R_ECO001.json"]


def test_t_emi_05_pdf_abime_controle_non_conforme(tmp_path, monkeypatch):
    """T-EMI-05 (étape `controle`) — un PDF produit trop petit (sans le contrôle de `exporter_onglet_pdf`,
    remplacé ici) : l'étape `controle` le refuse (taille, en-tête), facture non conforme, code 2, aucun
    PDF à côté du classeur, registre jamais « émise »."""
    faux_convertisseur(monkeypatch, contenu=b"%PDF-1.4\n%%EOF\n")
    p, _ = scenario(tmp_path, valides=(ABC,))

    rapport = emettre(p)

    assert cite(rapport.non_conformes, ABC, N_ABC), rapport
    assert rapport.code_retour == 2
    assert _pdfs_de_l_ecole(p, "ABC") == []
    assert [l["Statut"] for l in factures_du_numero(p, N_ABC)] == ["en émission"]
    assert etat(p, ABC).statut == "en émission"


# ──────────────────────────────────────────────────────────────────────
# T-EMI-06 — brouillon modifié après la validation
# ──────────────────────────────────────────────────────────────────────


def _agenda_change() -> bytes:
    deplacee = SeanceFictive("abc-2", "2026-12-11", "09:00", "12:00", "Statistiques M1", "#ABC-M1-STATS")
    return ics([deplacee if s.uid == "abc-2" else s for s in SEANCES_EMISSION])


def test_t_emi_06_preparation_relancee_validation_perimee(tmp_path, monkeypatch):
    """T-EMI-06 — préparation relancée sur un agenda changé après la validation de ABC : validation
    périmée, ABC sautée (« à revalider »), sans pièce ni numéro ; ECO, inchangée, est émise."""
    faux_convertisseur(monkeypatch)
    p, _ = scenario(tmp_path)
    preparer_mois(p, _agenda_change())

    rapport = emettre(p, _agenda_change())

    assert re.search(r"(?i)revalider", texte_de(rapport.sautees, ABC, N_ABC)), rapport.sautees
    assert cite(rapport.emises, ECO, N_ECO) and not cite(rapport.emises, ABC, N_ABC)
    assert pieces_du_dossier(p) == ["R_ECO001.json"] and _prochain(p) == "R_ABC001"
    assert etat(p, ABC).statut == "à revalider"


def test_t_emi_06_agenda_change_sans_relancer_la_preparation(tmp_path, monkeypatch):
    """T-EMI-06 — l'agenda a changé depuis la validation, sans nouvelle préparation : au recontrôle,
    l'empreinte recalculée diffère, ABC est bloquée (« relancez `facturation preparer`, puis
    revalidez »), sans pièce ni numéro ; ECO est émise."""
    faux_convertisseur(monkeypatch)
    p, _ = scenario(tmp_path)

    rapport = emettre(p, _agenda_change())

    motif = texte_de(rapport.bloquees, ABC, N_ABC)
    assert "facturation preparer" in motif and re.search(r"(?i)revalid", motif), rapport.bloquees
    assert cite(rapport.emises, ECO, N_ECO)
    assert pieces_du_dossier(p) == ["R_ECO001.json"] and _prochain(p) == "R_ABC001"


# ──────────────────────────────────────────────────────────────────────
# T-VAL-07 (émission) — statut jamais repris de preparation.json
# ──────────────────────────────────────────────────────────────────────


def test_t_val_07_emission_recalcule_les_blocages(tmp_path, monkeypatch):
    """T-VAL-07 (émission) — ABC bloqué (bon de commande requis) ; son blocage retiré et un statut
    « prêt » écrits à la main dans `preparation.json`, et une validation injectée au journal : l'émission
    recalcule les blocages à partir des entrées et n'émet pas ABC (aucune pièce, aucun classeur) ; ECO
    est émise."""
    faux_convertisseur(monkeypatch)
    regles = [regle("ABC", **{"Bon de commande requis": "oui"}), regle("ECO"), regle("FUT", "Plus tard")]
    p = installer(tmp_path, regles=regles)
    prep = preparer_mois(p)
    assert brouillon(prep, ABC).statut == "bloqué"  # garde
    chemin = chemins.dossier_mois(p, MOIS) / "preparation.json"
    donnees = fichiers.lire_json(chemin)
    for b in donnees["brouillons"]:
        if b["identifiant"] == ABC:
            b.update(blocages=[], statut="prêt")
    fichiers.ecrire_json_atomique(chemin, donnees)
    assert brouillon(prp().lire_preparation(p, MOIS), ABC).statut == "prêt"  # la retouche passe la relecture
    valider_dans_le_journal(p, prep, ABC, ECO)

    rapport = emettre(p)

    assert not cite(rapport.emises, ABC, N_ABC)
    assert cite(rapport.sautees, ABC, N_ABC) or cite(rapport.bloquees, ABC, N_ABC), rapport
    assert cite(rapport.emises, ECO, N_ECO)
    assert pieces_du_dossier(p) == ["R_ECO001.json"] and not classeur_abc(p).exists()


# ──────────────────────────────────────────────────────────────────────
# T-EMI-07 — numérotation
# ──────────────────────────────────────────────────────────────────────


def _facture_passee(n_facture: str, mois: int, statut: str = "émise") -> dict:
    return {"N° facture": n_facture, "École": "ABC", "Période": f"{('Janv', 'Févr', 'Mars', 'Avr', 'Mai', 'Juin', 'Juil')[mois - 1]} 2026",
            "Date d'émission": date(2026, mois + 1, 1), "Échéance": date(2026, mois + 2, 28), "Total HT": 37.02,
            "Statut": statut}


def test_t_emi_07_numero_suivant_trou_jamais_comble(tmp_path, monkeypatch):
    """T-EMI-07 — R_ABC001 à R_ABC007 au registre, sauf R_ABC005 (trou) : la facture émise prend
    R_ABC008 ; le trou R_ABC005 n'est jamais réutilisé."""
    faux_convertisseur(monkeypatch)
    factures = [_facture_passee(f"R_ABC00{i}", i) for i in (1, 2, 3, 4, 6, 7)]
    p, _ = scenario(tmp_path, valides=(ABC,), factures=factures)

    rapport = emettre(p)

    assert cite(rapport.emises, ABC, "R_ABC008"), rapport
    assert pieces_du_dossier(p) == ["R_ABC008.json"]
    assert onglets(classeur_abc(p)) == ["R_ABC008 Déc 2026"]
    assert factures_du_numero(p, "R_ABC005") == [] and not chemins.piece_emission(p, "R_ABC005").exists()


@pytest.mark.parametrize("titre", [
    "PAID R_ABC003 Nov 2026", "R_ABC003-Déc 2026", "R_ABC003(Déc)", "PAID_R_ABC003 Déc", "PAID-R_ABC003-Nov",
    "R_ABC003_Nov2026",
])
def test_t_emi_07_numero_vu_seulement_dans_le_titre_d_un_autre_classeur(tmp_path, monkeypatch, titre):
    """T-EMI-07 — R_ABC003 n'existe que dans le titre d'un onglet d'un autre classeur du dossier de
    l'école (« PAID … », ou collé à un tiret, une parenthèse, un souligné) : il est sauté, la facture prend
    R_ABC004.

    Constats de revue : l'ancien test mettait aussi R_ABC004 dans la cellule N° du classeur cible, si bien
    qu'il restait vert sans lire les autres classeurs (scindé ici) ; et seuls les titres découpés par des
    espaces étaient lus (« R_ABC003-Déc 2026 » laissait prendre R_ABC001)."""
    from openpyxl import Workbook

    faux_convertisseur(monkeypatch)
    p, _ = scenario(tmp_path, valides=(ABC,))
    dossier = classeur_abc(p).parent
    dossier.mkdir(parents=True)
    autre = Workbook()
    autre.active.title = titre
    autre.save(dossier / "Factures anciennes fictives.xlsx")

    assert _prochain(p) == "R_ABC004"
    rapport = emettre(p)
    assert cite(rapport.emises, ABC, "R_ABC004"), rapport


def test_t_emi_07_numero_vu_seulement_dans_la_cellule_n_du_classeur_cible(tmp_path, monkeypatch):
    """T-EMI-07 — R_ABC004 n'existe que dans la cellule N° d'un onglet du classeur cible : il est sauté, la
    facture prend R_ABC005."""
    faux_convertisseur(monkeypatch)
    p, _ = scenario(tmp_path, valides=(ABC,))
    cible = creer_classeur_ecole(p, "ABC")
    wb = load_workbook(cible)
    wb.create_sheet("Facture manuelle")["D17"] = "R_ABC004"
    wb.save(cible)

    rapport = emettre(p)

    assert cite(rapport.emises, ABC, "R_ABC005"), rapport
    assert onglets(cible) == ["Notes", "Facture manuelle", "R_ABC005 Déc 2026"]


# ──────────────────────────────────────────────────────────────────────
# T-EMI-08 — verrou d'un autre poste ; classeur d'école ouvert
# ──────────────────────────────────────────────────────────────────────


def test_t_emi_08_verrou_d_un_autre_poste(tmp_path, monkeypatch):
    """T-EMI-08 — verrou d'écriture posé par un autre poste : `MasterVerrouille` arrête l'exécution ;
    aucune écriture (hors journaux) : ni pièce, ni classeur, ni MASTER, ni sauvegarde ; le verrou de
    l'autre poste reste."""
    faux = faux_convertisseur(monkeypatch)
    p, _ = scenario(tmp_path)
    verrou = ecrire_verrou_autre_poste(p)
    avant = arborescence(p.racine, sauf=("journal.jsonl",))

    with pytest.raises(master.MasterVerrouille):
        emettre(p)

    assert arborescence(p.racine, sauf=("journal.jsonl",)) == avant
    assert faux.appels == [] and verrou.exists()


def test_t_emi_08_classeur_d_ecole_ouvert(tmp_path, monkeypatch):
    """T-EMI-08 — classeur de ABC ouvert dans Excel (`~$`) : ABC seule est bloquée (le message nomme le
    classeur), son classeur reste intact, le MASTER ne reçoit aucune ligne pour elle ; ECO est émise.
    Le classeur fermé, la reprise émet ABC sous R_ABC001."""
    faux_convertisseur(monkeypatch)
    p, _ = scenario(tmp_path)
    cible = creer_classeur_ecole(p, "ABC")
    octets = cible.read_bytes()
    proprietaire = cible.parent / f"~${cible.name}"
    proprietaire.write_bytes(b"verrou Excel fictif")

    rapport = emettre(p)

    assert cible.name in non_aboutie(rapport, ABC, N_ABC)
    assert cite(rapport.emises, ECO, N_ECO)
    assert cible.read_bytes() == octets
    assert sessions_du_numero(p, N_ABC) == [] and factures_du_numero(p, N_ABC) == []

    proprietaire.unlink()
    reprise = emettre(p)
    assert cite(reprise.emises, ABC, N_ABC)
    assert onglets(cible) == ["Notes", ONGLET_ABC]


# ──────────────────────────────────────────────────────────────────────
# T-EMI-09 — os.replace qui échoue
# ──────────────────────────────────────────────────────────────────────


def _meme_chemin(a, b) -> bool:
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


@pytest.mark.parametrize("cible", ["master", "classeur"])
def test_t_emi_09_remplacement_qui_echoue_puis_reprise(tmp_path, monkeypatch, cible):
    """T-EMI-09 — `os.replace` échoue (disque plein) à l'enregistrement du MASTER, ou du classeur de
    l'école : l'original reste identique octet pour octet, aucun fichier temporaire ne traîne à côté ;
    la reprise aboutit (lignes `Sessions` écrites une seule fois)."""
    faux_convertisseur(monkeypatch)
    p, _ = scenario(tmp_path, valides=(ABC,))
    creer_classeur_ecole(p, "ABC")
    chemin = p.master if cible == "master" else classeur_abc(p)
    octets = chemin.read_bytes()
    vrai_replace = os.replace

    def replace_qui_echoue(source, destination, *args, **kwargs):
        if _meme_chemin(destination, chemin):
            raise OSError(errno.ENOSPC, "plus de place sur le disque (fictif)")
        return vrai_replace(source, destination, *args, **kwargs)

    with monkeypatch.context() as m:
        m.setattr(os, "replace", replace_qui_echoue)
        try:
            emettre(p)
        except OSError:
            pass

    assert chemin.read_bytes() == octets
    assert [f.name for f in chemin.parent.iterdir() if f.name.startswith(chemin.name) and f != chemin] == []
    rapport = emettre(p)
    assert cite(rapport.emises, ABC, N_ABC), rapport
    assert len(sessions_du_numero(p, N_ABC)) == 3 and len(factures_du_numero(p, N_ABC)) == 1
    assert onglets(classeur_abc(p)) == ["Notes", ONGLET_ABC]
    assert pieces_du_dossier(p) == ["R_ABC001.json"]


# ──────────────────────────────────────────────────────────────────────
# T-EMI-10 — LibreOffice absent, moteur excel
# ──────────────────────────────────────────────────────────────────────


def test_t_emi_10_libreoffice_absent_puis_reprise(tmp_path, monkeypatch):
    """T-EMI-10 — LibreOffice introuvable : l'étape `pdf` échoue (« LibreOffice introuvable »), la facture
    reste « en émission » (étape `pdf` en échec), code 3. La reprise avec un convertisseur (fictif)
    aboutit sous le même numéro, en une seule conversion."""
    p, _ = scenario(tmp_path, valides=(ABC,))
    with monkeypatch.context() as m:
        sans_libreoffice(m)
        rapport = emettre(p)

    assert cite(rapport.en_echec, ABC, N_ABC), rapport
    texte = texte_de(rapport.en_echec, ABC, N_ABC)
    assert "pdf" in texte and "LibreOffice introuvable" in texte, texte
    assert rapport.code_retour == 3
    e = etat(p, ABC)
    assert (e.statut, e.etapes["pdf"]) == ("en émission", "en échec")
    assert _pdfs_de_l_ecole(p, "ABC") == []

    faux = faux_convertisseur(monkeypatch)
    reprise = emettre(p)
    assert cite(reprise.emises, ABC, N_ABC) and len(faux.appels) == 1
    assert pieces_du_dossier(p) == ["R_ABC001.json"]


def test_t_emi_10_moteur_excel_pas_encore_disponible(tmp_path, monkeypatch):
    """T-EMI-10 — profil au moteur PDF `excel` : l'étape `pdf` échoue (« moteur excel pas encore
    disponible (Q7) »), sans appeler le convertisseur ; avec le moteur `libreoffice`, la reprise aboutit."""
    faux = faux_convertisseur(monkeypatch)
    p, _ = scenario(tmp_path, valides=(ABC,))

    rapport = emettre(profil_avec(p, pdf_moteur="excel"))

    texte = texte_de(rapport.en_echec, ABC, N_ABC)
    assert "pdf" in texte and re.search(r"(?i)excel", texte), rapport
    assert faux.appels == []
    reprise = emettre(p)
    assert cite(reprise.emises, ABC, N_ABC) and len(faux.appels) == 1


# ──────────────────────────────────────────────────────────────────────
# T-EMI-11 — entités
# ──────────────────────────────────────────────────────────────────────


def test_t_emi_11_entites_jamais_melangees(tmp_path, monkeypatch):
    """T-EMI-11 — une préparation ROSARI copiée sous KAUR est refusée par un profil KAUR
    (`PreparationIllisible` qui nomme ROSARI), sans rien écrire. Avec sa propre préparation, un profil
    KAUR émet en `K_` sous `KAUR/`, et rien ne change sous `ROSARI/`."""
    faux_convertisseur(monkeypatch)
    p, _ = scenario(tmp_path / "rosari", valides=(ABC,))
    aide.master_standard(p.racine, "KAUR")
    kaur = aide.profil(tmp_path, p.racine, "KAUR")
    copie = chemins.dossier_mois(kaur, MOIS) / "preparation.json"
    copie.parent.mkdir(parents=True)
    copie.write_bytes((chemins.dossier_mois(p, MOIS) / "preparation.json").read_bytes())
    avant = arborescence(p.racine, sauf=("journal.jsonl",))

    with pytest.raises(prp().PreparationIllisible) as refus:
        emettre(kaur)
    assert "ROSARI" in str(refus.value)
    assert arborescence(p.racine, sauf=("journal.jsonl",)) == avant

    copie.unlink()
    prep_kaur = preparer_mois(kaur)
    valider_dans_le_journal(kaur, prep_kaur, ABC)
    rosari = arborescence(p.dossier_entite)
    rapport = emettre(kaur)

    assert cite(rapport.emises, ABC, "K_ABC001"), rapport
    assert pieces_du_dossier(kaur) == ["K_ABC001.json"]
    assert onglets(chemins.classeur_ecole(kaur, "ABC")) == ["K_ABC001 Déc 2026"]
    assert len(sessions_du_numero(kaur, "K_ABC001")) == 3
    assert arborescence(p.dossier_entite) == rosari, "rien ne change sous ROSARI/"


# ──────────────────────────────────────────────────────────────────────
# T-EMI-12 — Sessions : une ligne par séance, arrondis, autres lignes inchangées
# ──────────────────────────────────────────────────────────────────────


def test_t_emi_12_sessions_une_ligne_par_seance_et_autres_lignes_intactes(tmp_path, monkeypatch):
    """T-EMI-12 — regroupement « jour » et taux de 33,33 € : trois lignes `Sessions` (une par séance)
    écrites après les lignes existantes, au format du § 15 (`Date_séance` en date JJ/MM/AAAA) ; chacune
    porte l'arrondi de son montant (Σ = 150,00) quand la ligne `Factures` porte le total arrondi une seule
    fois (149,99) ; la facture est émise ; les lignes existantes et les autres onglets sont inchangés
    (ADR003)."""
    faux_convertisseur(monkeypatch)
    seances = [
        SeanceFictive("abc-a", "2026-12-03", "09:00", "10:30", "Statistiques M1", "#ABC-M1-STATS"),
        SeanceFictive("abc-b", "2026-12-03", "13:00", "14:30", "Statistiques M1", "#ABC-M1-STATS"),
        SeanceFictive("abc-c", "2026-12-10", "09:00", "10:30", "Statistiques M1", "#ABC-M1-STATS"),
        standard("eco-1"),
    ]
    novembre = [SeanceFictive("eco-n1", "2026-11-10", "14:00", "17:00", "Économie L3"),
                SeanceFictive("eco-n2", "2026-11-17", "14:00", "17:00", "Économie L3")]
    existantes = [aide.ligne_sessions(s, ecole="ECO", n_facture="R_ECO001", debut_="14:00", fin_="17:00", taux=45)
                  for s in novembre]
    regles = [regle("ABC", Regroupement="jour"), regle("ECO"), regle("FUT", "Plus tard")]
    tarifs = [tarif("ABC", "Statistiques", "M1", 33.33), *tarifs_standard()[1:]]
    p, prep = scenario(tmp_path, valides=(ABC,), contenu=ics(seances), regles=regles, tarifs=tarifs,
                       sessions=existantes)
    assert brouillon(prep, ABC).total_ht == Decimal("149.99")  # garde
    avant = cellules(p.master)

    rapport = emettre(p, ics(seances))

    assert cite(rapport.emises, ABC, N_ABC), rapport
    apres = cellules(p.master)
    hors_ecrits = {k: v for k, v in avant.items() if k[0] not in ("Sessions", "Factures")}
    assert {k: v for k, v in apres.items() if k[0] not in ("Sessions", "Factures")} == hors_ecrits
    assert {k: v for k, v in apres.items() if k[0] == "Sessions" and int(re.sub(r"\D", "", k[1])) <= 3} == {
        k: v for k, v in avant.items() if k[0] == "Sessions"}, "les lignes existantes de Sessions sont inchangées"
    ws = load_workbook(p.master)["Sessions"]
    assert [ws.cell(row=r, column=4).value for r in range(4, 7)] == [N_ABC] * 3, "écrites après la dernière ligne"
    assert all(ws.cell(row=r, column=5).number_format.upper() == "DD/MM/YYYY" for r in range(4, 7))
    lignes = sessions_du_numero(p, N_ABC)
    assert sorted((a_la_date(l["Date_séance"]), l["Début"], l["Durée_h"], l["Total HT"]) for l in lignes) == [
        (date(2026, 12, 3), "09:00", 1.5, 50), (date(2026, 12, 3), "13:00", 1.5, 50), (date(2026, 12, 10), "09:00", 1.5, 50),
    ]
    assert all(isinstance(l["Date_log"], str) and l["Date_log"] == DATE_LOG for l in lignes)
    assert sum(Decimal(repr(l["Total HT"])) for l in lignes) == Decimal("150.00")
    assert Decimal(repr(factures_du_numero(p, N_ABC)[0]["Total HT"])) == Decimal("149.99")


# ──────────────────────────────────────────────────────────────────────
# T-EMI-13 — cellule cible à formule
# ──────────────────────────────────────────────────────────────────────


def test_t_emi_13_formule_dans_sessions_bloque_sans_rien_ecrire(tmp_path, monkeypatch):
    """T-EMI-13 — une formule posée dans `Sessions` (« Total HT » de la ligne qui suit la dernière ligne) :
    ABC est bloquée (le motif parle de formule), le MASTER reste identique octet pour octet, aucune ligne
    pour son numéro, aucun PDF.

    Constat de revue : une formule compte comme une valeur pour `derniere_ligne_remplie`, donc les lignes
    écrites partent après elle et la cellule n'est jamais une cible ; le blocage vient du contrôle de
    fidélité du MASTER (« cellule(s) à formule », § 15), pas du refus d'écraser une cellule cible."""
    faux_convertisseur(monkeypatch)
    novembre = SeanceFictive("eco-n1", "2026-11-10", "14:00", "17:00", "Économie L3")
    p, _ = scenario(tmp_path, valides=(ABC,),
                    sessions=[aide.ligne_sessions(novembre, ecole="ECO", n_facture="R_ECO001", taux=45)])
    wb = load_workbook(p.master)
    wb["Sessions"]["L3"] = "=H3*K3"
    wb.save(p.master)
    octets = p.master.read_bytes()

    rapport = emettre(p)

    assert re.search(r"(?i)formule", non_aboutie(rapport, ABC, N_ABC))
    assert p.master.read_bytes() == octets
    assert sessions_du_numero(p, N_ABC) == [] and factures_du_numero(p, N_ABC) == []
    assert _pdfs_de_l_ecole(p, "ABC") == []


# ──────────────────────────────────────────────────────────────────────
# T-EMI-14 — registre : en émission, puis émise ; MASTER incohérent
# ──────────────────────────────────────────────────────────────────────


def test_t_emi_14_registre_en_emission_puis_emise(tmp_path, monkeypatch):
    """T-EMI-14 — l'étape `pdf` en échec : la ligne `Factures` est écrite au statut « en émission »
    (N°, école, dates, total), aucun PDF final ; la reprise la passe à « émise » après la finalisation,
    sans ajouter de ligne."""
    p, _ = scenario(tmp_path, valides=(ABC,))
    with monkeypatch.context() as m:
        faux_convertisseur(m, echec="conversion impossible (fictif)")
        rapport = emettre(p)
    assert cite(rapport.en_echec, ABC, N_ABC), rapport

    (ligne,) = factures_du_numero(p, N_ABC)
    assert (ligne["École"], ligne["Statut"], ligne["Total HT"]) == ("ABC", "en émission", 111.06)
    assert (a_la_date(ligne["Date d'émission"]), a_la_date(ligne["Échéance"])) == (date(2027, 1, 1), date(2027, 2, 28))
    assert not pdf_final(p, "ABC", ONGLET_ABC).exists()

    faux_convertisseur(monkeypatch)
    emettre(p)
    assert [l["Statut"] for l in factures_du_numero(p, N_ABC)] == ["émise"]
    assert len(sessions_du_numero(p, N_ABC)) == 3


def test_t_emi_14_master_incoherent_rien_remplace(tmp_path, monkeypatch):
    """T-EMI-14 (sonde `master`) — après une émission arrêtée à l'étape `pdf`, la ligne `Factures` du N°
    retirée à la main : les lignes `Sessions` sont là sans elle, la sonde bloque la facture (« MASTER
    incohérent pour R_ABC001 »), et rien n'est remplacé d'office (MASTER identique)."""
    p, _ = scenario(tmp_path, valides=(ABC,))
    with monkeypatch.context() as m:
        faux_convertisseur(m, echec="conversion impossible (fictif)")
        emettre(p)
    wb = load_workbook(p.master)
    ws = wb["Factures"]
    rang = next(c.row for c in ws["A"] if c.value == N_ABC)
    ws.delete_rows(rang)
    wb.save(p.master)
    octets = p.master.read_bytes()
    faux_convertisseur(monkeypatch)

    rapport = emettre(p)

    motif = non_aboutie(rapport, ABC, N_ABC)
    assert re.search(r"(?i)MASTER incohérent", motif) and N_ABC in motif, motif
    assert p.master.read_bytes() == octets
    assert _pdfs_de_l_ecole(p, "ABC") == []


# ──────────────────────────────────────────────────────────────────────
# T-EMI-15 — abandon
# ──────────────────────────────────────────────────────────────────────


def _emission_arretee_au_pdf(tmp_path, monkeypatch):
    """ABC « en émission » : numéro, classeur et MASTER faits, l'étape `pdf` en échec."""
    p, _ = scenario(tmp_path, valides=(ABC,))
    with monkeypatch.context() as m:
        faux_convertisseur(m, echec="conversion impossible (fictif)")
        emettre(p)
    assert etat(p, ABC).statut == "en émission"  # garde
    return p


def test_t_emi_15_abandon_puis_numero_suivant(tmp_path, monkeypatch):
    """T-EMI-15 — abandon de R_ABC001 « en émission » : ligne `Factures` « abandonnée » avec la raison en
    note, pièce rangée dans `abandonnees/`, événement `abandon`, onglet intact, lignes `Sessions` gardées.
    La préparation suivante ignore ces lignes (les séances reviennent dans le brouillon) ; revalidée, la
    facture est émise sous R_ABC002 ; R_ABC001 n'est jamais réutilisé."""
    p = _emission_arretee_au_pdf(tmp_path, monkeypatch)
    onglet_avant = cellules(classeur_abc(p))

    emi().abandonner(p, N_ABC, raison="Contrôle rouge (fictif)", confirme=True)

    (ligne,) = factures_du_numero(p, N_ABC)
    assert ligne["Statut"] == "abandonnée" and "Contrôle rouge (fictif)" in str(ligne["Note"])
    assert not chemins.piece_emission(p, N_ABC).exists()
    assert (chemins.dossier_abandonnees(p) / f"{N_ABC}.json").exists()
    assert not chemins.pdf_en_attente(p, N_ABC).exists()
    (abandon,) = evenements_ecritures(p, "abandon")
    assert (abandon["n_facture"], abandon["identifiant"], abandon["raison"]) == (N_ABC, ABC, "Contrôle rouge (fictif)")
    assert cellules(classeur_abc(p)) == onglet_avant, "l'onglet reste intact (Q-E2)"
    assert len(sessions_du_numero(p, N_ABC)) == 3, "les lignes Sessions restent (piste d'audit)"
    assert etat(p, ABC).statut != "émise"

    nouvelle = preparer_mois(p)
    abc = brouillon(nouvelle, ABC)
    assert len(abc.lignes) == 3 and not nouvelle.deja_facturees, "les lignes du N° abandonné sont ignorées"
    valider_dans_le_journal(p, nouvelle, ABC)
    faux_convertisseur(monkeypatch)
    rapport = emettre(p)

    assert cite(rapport.emises, ABC, "R_ABC002"), rapport
    assert onglets(classeur_abc(p)) == [ONGLET_ABC, "R_ABC002 Déc 2026"]
    assert _prochain(p) == "R_ABC003"
    assert [l["Statut"] for l in factures_du_numero(p, N_ABC)] == ["abandonnée"]


def test_t_emi_15_abandon_refuse_pour_une_facture_emise(tmp_path, monkeypatch):
    """T-EMI-15 — abandon d'une facture émise : refusé (le message dit qu'elle est émise), rien ne change
    hors des journaux (§ 16 : aucune facture émise n'est modifiée)."""
    faux_convertisseur(monkeypatch)
    p, _ = scenario(tmp_path, valides=(ABC,))
    emettre(p)
    avant = arborescence(p.racine, sauf=("journal.jsonl",))

    with pytest.raises((ValueError, RuntimeError)) as refus:
        emi().abandonner(p, N_ABC, raison="Essai (fictif)", confirme=True)

    assert "émise" in str(refus.value), str(refus.value)
    assert arborescence(p.racine, sauf=("journal.jsonl",)) == avant
    assert evenements_ecritures(p, "abandon") == []


@pytest.mark.parametrize("cas", ["sans-confirmation", "numero-inconnu"])
def test_t_emi_15_abandon_refuse_sans_confirmation_ou_numero_inconnu(tmp_path, monkeypatch, cas):
    """T-EMI-15 (cas limites) — sans confirmation, ou pour un N° sans pièce : refus, rien ne change."""
    p = _emission_arretee_au_pdf(tmp_path, monkeypatch)
    avant = arborescence(p.racine, sauf=("journal.jsonl",))
    numero, confirme = (N_ABC, False) if cas == "sans-confirmation" else ("R_ABC042", True)

    with pytest.raises((ValueError, RuntimeError)) as refus:
        emi().abandonner(p, numero, raison="Essai (fictif)", confirme=confirme)

    if cas == "numero-inconnu":
        assert "R_ABC042" in str(refus.value)
    else:
        assert re.search(r"(?i)confirm|validation explicite", str(refus.value)), str(refus.value)
    assert arborescence(p.racine, sauf=("journal.jsonl",)) == avant
    assert evenements_ecritures(p, "abandon") == []


# ──────────────────────────────────────────────────────────────────────
# T-EMI-16 — refaire l'onglet
# ──────────────────────────────────────────────────────────────────────


def test_t_emi_16_refaire_onglet_meme_numero(tmp_path, monkeypatch):
    """T-EMI-16 — onglet non conforme (mention altérée), étape `master` pas faite : `refaire_onglet`
    sauvegarde le classeur (sauvegarde rendue, dans `<ECOLE>/sauvegardes/`), retire cet onglet seul et
    journalise `onglet_refait` ; l'émission suivante refait l'onglet sous le même numéro, sans trou."""
    faux_convertisseur(monkeypatch)
    p, _ = scenario(tmp_path, valides=(ABC,))
    creer_classeur_ecole(p, "ABC")
    with monkeypatch.context() as m:
        _alterer_la_tva(m)
        emettre(p)
    assert onglets(classeur_abc(p)) == ["Notes", ONGLET_ABC] and sessions_du_numero(p, N_ABC) == []  # garde
    avant = classeur_abc(p).read_bytes()

    sauvegarde = Path(emi().refaire_onglet(p, N_ABC, confirme=True))

    assert sauvegarde.read_bytes() == avant and sauvegarde.parent == classeur_abc(p).parent / "sauvegardes"
    assert onglets(classeur_abc(p)) == ["Notes"]
    (refait,) = evenements_ecritures(p, "onglet_refait")
    assert refait["n_facture"] == N_ABC
    rapport = emettre(p)
    assert cite(rapport.emises, ABC, N_ABC), rapport
    assert onglets(classeur_abc(p)) == ["Notes", ONGLET_ABC]
    assert pieces_du_dossier(p) == ["R_ABC001.json"] and _prochain(p) == "R_ABC002"


@pytest.mark.parametrize("cas", ["master-faite", "onglet-conforme", "sans-confirmation"])
def test_t_emi_16_refaire_onglet_refuse(tmp_path, monkeypatch, cas):
    """T-EMI-16 — `refaire_onglet` refusé si l'étape `master` est faite, si l'onglet est conforme, ou sans
    confirmation : rien ne change hors des journaux, aucun événement `onglet_refait`."""
    faux_convertisseur(monkeypatch)
    p, _ = scenario(tmp_path, valides=(ABC,))
    if cas == "master-faite":
        with monkeypatch.context() as m:
            faux_convertisseur(m, echec="conversion impossible (fictif)")
            emettre(p)
        assert sessions_du_numero(p, N_ABC)  # garde : l'étape master est faite
    elif cas == "onglet-conforme":
        with monkeypatch.context() as m:
            _arreter(m, p, "master", "avant")
            try:
                emettre(p)
            except Arret:
                pass
        assert onglets(classeur_abc(p)) == [ONGLET_ABC] and not sessions_du_numero(p, N_ABC)  # garde
    else:
        with monkeypatch.context() as m:
            _alterer_la_tva(m)
            emettre(p)
    avant = arborescence(p.racine, sauf=("journal.jsonl",))

    with pytest.raises((ValueError, RuntimeError)):
        emi().refaire_onglet(p, N_ABC, confirme=cas != "sans-confirmation")

    assert arborescence(p.racine, sauf=("journal.jsonl",)) == avant
    assert evenements_ecritures(p, "onglet_refait") == []


# ──────────────────────────────────────────────────────────────────────
# T-EMI-17 — agenda injoignable
# ──────────────────────────────────────────────────────────────────────


def test_t_emi_17_agenda_injoignable_factures_non_commencees_bloquees(tmp_path, monkeypatch):
    """T-EMI-17 — agenda injoignable, sans fichier : les factures non commencées sont bloquées (motif
    qui parle de l'agenda), sans pièce ni numéro ; avec le contenu d'un fichier, elles passent."""
    faux_convertisseur(monkeypatch)
    p, _ = scenario(tmp_path)
    agenda_fictif(monkeypatch, injoignable=True)

    rapport = emettre(p, contenu_ics=None)

    for identifiant, numero in ((ABC, N_ABC), (ECO, N_ECO)):
        assert re.search(r"(?i)agenda", texte_de(rapport.bloquees, identifiant, numero)), rapport.bloquees
    assert pieces_du_dossier(p) == [] and rapport.code_retour == 3

    avec_fichier = emettre(p, contenu_ics=contenu_emission())
    assert cite(avec_fichier.emises, ABC, N_ABC) and cite(avec_fichier.emises, ECO, N_ECO)


def test_t_emi_17_sans_recontrole_note_au_journal(tmp_path, monkeypatch):
    """T-EMI-17 — agenda injoignable mais `recontrole=False` (`--sans-recontrole`) : les factures passent,
    l'agenda n'est pas lu, et l'absence de recontrôle est notée au journal des écritures."""
    faux_convertisseur(monkeypatch)
    p, _ = scenario(tmp_path)
    telechargements = agenda_fictif(monkeypatch, injoignable=True)

    rapport = emettre(p, contenu_ics=None, recontrole=False)

    assert cite(rapport.emises, ABC, N_ABC) and cite(rapport.emises, ECO, N_ECO), rapport
    assert telechargements == []
    texte = json.dumps(evenements_ecritures(p), ensure_ascii=False)
    assert re.search(r"(?i)sans[ -]recontr", texte), "l'absence de recontrôle doit être notée au journal"


def test_t_emi_17_facture_commencee_reprise_sans_recontrole(tmp_path, monkeypatch):
    """T-EMI-17 — ABC commencée (étape `pdf` en échec), puis l'agenda change et devient injoignable : ABC
    est reprise sans recontrôle (son contenu est figé dans la pièce) et émise sous R_ABC001."""
    p = _emission_arretee_au_pdf(tmp_path, monkeypatch)
    faux_convertisseur(monkeypatch)
    agenda_fictif(monkeypatch, injoignable=True)

    rapport = emettre(p, contenu_ics=None)

    assert cite(rapport.emises, ABC, N_ABC), rapport
    assert pieces_du_dossier(p) == ["R_ABC001.json"]


def test_t_emi_17_agenda_lu_une_seule_fois_par_execution(tmp_path, monkeypatch):
    """T-EMI-17 (§ 8.5) — deux factures à recontrôler, agenda téléchargé : un seul téléchargement."""
    faux_convertisseur(monkeypatch)
    p, _ = scenario(tmp_path)
    telechargements = agenda_fictif(monkeypatch)

    rapport = emettre(p, contenu_ics=None)

    assert cite(rapport.emises, ABC, N_ABC) and cite(rapport.emises, ECO, N_ECO)
    assert len(telechargements) == 1


# ──────────────────────────────────────────────────────────────────────
# T-EMI-18 — a_envoyer.txt
# ──────────────────────────────────────────────────────────────────────


def test_t_emi_18_a_envoyer_complet(tmp_path, monkeypatch):
    """T-EMI-18 — `ecrire_a_envoyer` : pour chaque facture émise du mois, N°, école, total HT, échéance,
    chemin du PDF, canal d'envoi et pièces jointes (`Règles_facturation`), date limite d'envoi, email de
    contact (`Écoles`) ; une facture non émise n'y est pas (garde cassée) ; le fichier finit par « Rien
    n'a été envoyé : programmez l'envoi vous-même »."""
    faux_convertisseur(monkeypatch)
    regles = [regle("ABC", **{"Délai de paiement": "45 jours fin de mois", "Canal d'envoi": "Plateforme fictive",
                              "Pièces jointes": "Feuille d'émargement fictive", "Date limite d'envoi": "5 à 12 h"}),
              regle("ECO"), regle("FUT", "Plus tard")]
    ecoles = [{"École": "ÉCOLE FICTIVE A", "Code facturation": "ABC", "Email contact": "contact@ecole-a.example"},
              *aide.ecoles_standard()[1:]]
    p, _ = scenario(tmp_path, valides=(ABC,), regles=regles, ecoles=ecoles)
    emettre(p)

    chemin = Path(emi().ecrire_a_envoyer(p, MOIS))

    assert chemin == chemins.dossier_mois(p, MOIS) / "a_envoyer.txt"
    texte = chemin.read_text(encoding="utf-8")
    for attendu in (N_ABC, "ABC", f"{ONGLET_ABC}.pdf", "Plateforme fictive", "Feuille d'émargement fictive",
                    "5 à 12 h", "contact@ecole-a.example"):
        assert attendu in texte, f"« {attendu} » absent de a_envoyer.txt :\n{texte}"
    assert re.search(r"111[,.]06", texte), texte
    assert "28/02/2027" in texte or "2027-02-28" in texte, texte
    assert N_ECO not in texte and "ECO-2026-12" not in texte, "seules les factures émises sont à envoyer"
    assert re.search(r"Rien n'a été envoyé : programmez l'envoi vous-même\.?\s*\Z", texte), texte[-200:]


# ──────────────────────────────────────────────────────────────────────
# État : émise, abandonnée, incohérente
# ──────────────────────────────────────────────────────────────────────


def test_t_emi_28_etat_abandonnee_et_incoherente(tmp_path, monkeypatch):
    """T-EMI-28 (§ 8.7) — `etat_du_mois` : une facture abandonnée est « abandonnée » ; une facture émise dont
    le PDF final a changé depuis l'émission est « incohérente », avec un message qui nomme le fichier."""
    p = _emission_arretee_au_pdf(tmp_path, monkeypatch)
    emi().abandonner(p, N_ABC, raison="Contrôle rouge (fictif)", confirme=True)
    assert etat(p, ABC).statut == "abandonnée"

    q, _ = scenario(tmp_path / "autre", valides=(ECO,))
    faux_convertisseur(monkeypatch)
    emettre(q)
    final = pdf_final(q, "ECO", ONGLET_ECO)
    final.write_bytes(final.read_bytes() + b"% retouche a la main\n")

    e = etat(q, ECO)
    assert e.statut == "incohérente" and final.name in e.message, (e.statut, e.message)


# ──────────────────────────────────────────────────────────────────────
# T-EMI-21 à 23 — classeurs d'école : contrôle de fidélité avant écriture (§ 17)
# ──────────────────────────────────────────────────────────────────────


def _sans_pillow(m: pytest.MonkeyPatch) -> None:
    import openpyxl.reader.drawings as dessins

    m.setattr(dessins, "PILImage", None)


def _graphiques_ignores(m: pytest.MonkeyPatch) -> None:
    import openpyxl.reader.excel as lecteur

    m.setattr(lecteur, "find_images", lambda archive, chemin: ([], []))


@pytest.mark.parametrize(
    ("cas", "partie"),
    [("image-sans-pillow", r"(?i)image|media"), ("graphique-perdu", r"(?i)graphique|chart"),
     ("forme-ancree", r"(?i)dessin|drawing")],
)
def test_t_emi_21_classeur_qui_perdrait_une_partie_refuse(tmp_path, monkeypatch, cas, partie):
    """T-EMI-21 (§ 17) — classeur d'école dont l'enregistrement perdrait une partie non vide (image sans
    Pillow, graphique qu'openpyxl ne relit pas, forme ancrée) : écriture refusée, motif qui nomme le
    classeur et la partie, classeur identique octet pour octet, aucune ligne au MASTER pour ce numéro ;
    ECO est émise."""
    faux_convertisseur(monkeypatch)
    p, _ = scenario(tmp_path)
    cible = creer_classeur_ecole(p, "ABC")
    if cas == "graphique-perdu":
        ajouter_graphique(cible)
    else:
        ajouter_dessin(cible, DESSIN_IMAGE if cas == "image-sans-pillow" else DESSIN_FORME,
                       image=cas == "image-sans-pillow")
    octets = cible.read_bytes()

    with monkeypatch.context() as m:
        if cas == "image-sans-pillow":
            _sans_pillow(m)
        elif cas == "graphique-perdu":
            _graphiques_ignores(m)
        rapport = emettre(p)

    motif = non_aboutie(rapport, ABC, N_ABC)
    assert cible.name in motif and re.search(partie, motif), motif
    assert cible.read_bytes() == octets
    assert sessions_du_numero(p, N_ABC) == [] and _pdfs_de_l_ecole(p, "ABC") == []
    assert cite(rapport.emises, ECO, N_ECO)


@pytest.mark.parametrize("cas", ["image", "graphique"])
def test_t_emi_22_image_et_graphique_conserves(tmp_path, monkeypatch, cas):
    """T-EMI-22 (§ 17) — Pillow installé, l'image d'un classeur d'école survit, comme un graphique
    qu'openpyxl relit : la facture est émise et la partie est toujours dans l'archive."""
    faux_convertisseur(monkeypatch)
    p, _ = scenario(tmp_path, valides=(ABC,))
    cible = creer_classeur_ecole(p, "ABC")
    if cas == "image":
        ajouter_dessin(cible, DESSIN_IMAGE, image=True)
    else:
        ajouter_graphique(cible)

    rapport = emettre(p)

    assert cite(rapport.emises, ABC, N_ABC), rapport
    restantes = parties(cible)
    if cas == "image":
        assert any(n.startswith("xl/media/") for n in restantes), restantes
    else:
        assert any(n.startswith("xl/charts/") for n in restantes), restantes
    assert ONGLET_ABC in onglets(cible)


def test_t_emi_23_dessin_vide_d_un_export_google_ne_bloque_pas(tmp_path, monkeypatch):
    """T-EMI-23 (§ 17) — un dessin sans ancre et une partie `xl/metadata` (exports Google Sheets, sans
    effet visible), qu'openpyxl perd : ils ne bloquent pas, la facture est émise."""
    faux_convertisseur(monkeypatch)
    p, _ = scenario(tmp_path, valides=(ABC,))
    cible = creer_classeur_ecole(p, "ABC")
    ajouter_dessin(cible, "", metadata=True)

    rapport = emettre(p)

    assert cite(rapport.emises, ABC, N_ABC), rapport
    assert onglets(cible) == ["Notes", ONGLET_ABC]


# ──────────────────────────────────────────────────────────────────────
# Commandes : emettre, etat, valider
# ──────────────────────────────────────────────────────────────────────


def _cli(arguments: list[str], capsys, *, entree: str | None = None, monkeypatch=None) -> tuple[int, str, str]:
    from facturation import cli

    if entree is not None:
        monkeypatch.setattr("sys.stdin", io.StringIO(entree))
    try:
        code = cli.main(arguments)
    except SystemExit as exc:
        code = exc.code
    sortie = capsys.readouterr()
    return code, sortie.out, sortie.err


def _fichier_agenda(tmp_path, contenu: bytes | None = None) -> Path:
    chemin = tmp_path / "agenda_fictif.ics"
    chemin.write_bytes(contenu if contenu is not None else contenu_emission())
    return chemin


def test_t_emi_18_commande_emettre_rien_n_a_ete_envoye(tmp_path, monkeypatch, capsys):
    """T-EMI-18 (commande) — `facturation emettre --fichier … --oui` : entête du mois, ABC émise,
    `a_envoyer.txt` écrit, « Rien n'a été envoyé » affiché ; ECO non validée : code 3."""
    faux_convertisseur(monkeypatch)
    p, _ = scenario(tmp_path, valides=(ABC,))

    code, sortie, _ = _cli(["emettre", "--mois", MOIS, "--fichier", str(_fichier_agenda(tmp_path)), "--oui",
                            "--profil", str(p.chemin)], capsys)

    assert code == 3, sortie
    assert sortie.splitlines()[0] == "Mois : décembre 2026 — entité ROSARI"
    assert "Rien n'a été envoyé" in sortie and N_ABC in sortie
    assert N_ABC in (chemins.dossier_mois(p, MOIS) / "a_envoyer.txt").read_text(encoding="utf-8")
    assert pieces_du_dossier(p) == ["R_ABC001.json"]


def test_t_emi_03_commande_annonce_deja_emise(tmp_path, monkeypatch, capsys):
    """T-EMI-03 (commande) — relancée après l'émission, `facturation emettre` annonce « déjà émise »."""
    faux_convertisseur(monkeypatch)
    p, _ = scenario(tmp_path)
    emettre(p)
    code, sortie, _ = _cli(["emettre", "--mois", MOIS, "--fichier", str(_fichier_agenda(tmp_path)), "--oui",
                            "--profil", str(p.chemin)], capsys)
    assert code == 0 and "déjà émise" in sortie, sortie


@pytest.mark.parametrize("entree", ["non\n", ""], ids=["non", "fin-de-saisie"])
def test_t_emi_19_commande_sans_confirmation_n_ecrit_rien(tmp_path, monkeypatch, capsys, entree):
    """T-EMI-19 / Q-E5 — sans `--oui`, la commande demande « oui » : « non » ou la fin de la saisie
    n'écrivent rien (hors journaux)."""
    faux = faux_convertisseur(monkeypatch)
    p, _ = scenario(tmp_path, valides=(ABC,))
    agenda = _fichier_agenda(tmp_path)
    avant = arborescence(p.racine, sauf=("journal.jsonl",))

    _cli(["emettre", "--mois", MOIS, "--fichier", str(agenda), "--profil", str(p.chemin)], capsys,
         entree=entree, monkeypatch=monkeypatch)

    assert arborescence(p.racine, sauf=("journal.jsonl",)) == avant
    assert faux.appels == []


def test_t_emi_19_dry_run_n_ecrit_rien(tmp_path, monkeypatch, capsys):
    """T-EMI-19 — `facturation emettre --dry-run` : affiche le plan (facture et numéro probable), et
    l'empreinte de chaque fichier de la racine est inchangée (journaux compris)."""
    faux = faux_convertisseur(monkeypatch)
    p, _ = scenario(tmp_path, valides=(ABC,))
    agenda = _fichier_agenda(tmp_path)
    avant = arborescence(p.racine)

    code, sortie, _ = _cli(["emettre", "--mois", MOIS, "--fichier", str(agenda), "--dry-run", "--oui",
                            "--profil", str(p.chemin)], capsys)

    assert arborescence(p.racine) == avant
    assert ABC in sortie and N_ABC in sortie, sortie
    assert faux.appels == [] and code in (0, 3)


def test_t_emi_15_commande_abandonner(tmp_path, monkeypatch, capsys):
    """T-EMI-15 (commande) — `facturation emettre --abandonner R_ABC001 --raison "…" --oui` : la facture
    est abandonnée (ligne `Factures`, pièce dans `abandonnees/`)."""
    p = _emission_arretee_au_pdf(tmp_path, monkeypatch)
    code, sortie, erreur = _cli(["emettre", "--mois", MOIS, "--abandonner", N_ABC, "--raison", "Contrôle rouge (fictif)",
                                 "--oui", "--profil", str(p.chemin)], capsys)
    assert code == 0, sortie + erreur
    assert [l["Statut"] for l in factures_du_numero(p, N_ABC)] == ["abandonnée"]
    assert (chemins.dossier_abandonnees(p) / f"{N_ABC}.json").exists()


@pytest.mark.parametrize("option", ["abandonner", "refaire-onglet"])
def test_f_17c_dry_run_respecte_par_abandonner_et_refaire_onglet(tmp_path, monkeypatch, capsys, option):
    """F-17c (R-01) — `emettre --abandonner … --dry-run --oui` et `--refaire-onglet … --dry-run --oui` : aperçu
    seul, code 0, aucun fichier de la racine modifié (journaux compris)."""
    if option == "abandonner":
        p = _emission_arretee_au_pdf(tmp_path, monkeypatch)
        extra = ["--raison", "Contrôle rouge (fictif)"]
    else:  # onglet non conforme, étape `master` pas faite (comme T-EMI-16)
        faux_convertisseur(monkeypatch)
        p, _ = scenario(tmp_path, valides=(ABC,))
        creer_classeur_ecole(p, "ABC")
        with monkeypatch.context() as m:
            _alterer_la_tva(m)
            emettre(p)
        extra = []
    avant = arborescence(p.racine)

    code, sortie, erreur = _cli(["emettre", "--mois", MOIS, f"--{option}", N_ABC, *extra, "--dry-run", "--oui",
                                 "--profil", str(p.chemin)], capsys)

    assert arborescence(p.racine) == avant, sortie + erreur
    assert "[dry-run] Rien n'a été écrit." in sortie and code == 0, sortie + erreur


def test_t_emi_29_commande_etat(tmp_path, monkeypatch, capsys):
    """T-EMI-29 (§ 8.9) — `facturation etat` affiche l'état de chaque facture du mois, sans rien écrire."""
    p, prep = scenario(tmp_path, valides=(ABC,))
    avant = arborescence(p.racine)
    code, sortie, erreur = _cli(["etat", "--mois", MOIS, "--profil", str(p.chemin)], capsys)
    assert sortie.strip(), erreur
    assert sortie.splitlines()[0] == "Mois : décembre 2026 — entité ROSARI"
    assert "prête à émettre" in sortie and "à valider" in sortie, sortie
    assert arborescence(p.racine) == avant
    assert code in (0, 3)


def test_t_val_09_commande_valider_non_interactive(tmp_path, monkeypatch, capsys):
    """T-VAL-09 (commande) — `facturation valider --facture F1 --oui --empreinte <8>` : ABC validée, code 3
    tant que ECO reste à valider ; ECO validée ensuite par son identifiant : code 0. Une empreinte fausse :
    code 1, rien d'enregistré."""
    agenda_fictif(monkeypatch)
    p, prep = scenario(tmp_path, valides=())
    profil = ["--profil", str(p.chemin), "--mois", MOIS]

    code, _, erreur = _cli(["valider", "--facture", ABC, "--oui", "--empreinte", "00000000", *profil], capsys)
    assert code == 1 and val().validations(p, MOIS) == {}, erreur

    code, sortie, _ = _cli(["valider", "--facture", "F1", "--oui", "--empreinte",
                            brouillon(prep, ABC).empreinte[:8], *profil], capsys)
    assert code == 3, sortie
    code, sortie, _ = _cli(["valider", "--facture", ECO, "--oui", "--empreinte",
                            brouillon(prep, ECO).empreinte[:8], *profil], capsys)
    assert code == 0, sortie
    assert set(val().validations(p, MOIS)) == {ABC, ECO}


def test_t_val_05_mode_interactif_reponse_invalide_redemandee(tmp_path, monkeypatch, capsys):
    """T-VAL-05 — `facturation valider` sans décision, sur une entrée simulée : une réponse invalide
    (« peut-être ») est redemandée, « oui » valide ABC à l'empreinte de l'aperçu affiché, « passer »
    laisse ECO ; code 3 (ECO reste à valider)."""
    agenda_fictif(monkeypatch)
    p, prep = scenario(tmp_path, valides=())

    code, sortie, _ = _cli(["valider", "--mois", MOIS, "--profil", str(p.chemin)], capsys,
                           entree="peut-être\noui\npasser\n", monkeypatch=monkeypatch)

    assert sortie.count("Valider cette facture ?") == 3, sortie
    validations = val().validations(p, MOIS)
    assert set(validations) == {ABC} and validations[ABC].empreinte == brouillon(prep, ABC).empreinte
    assert code == 3


def test_t_val_05_mode_interactif_fin_de_saisie_n_enregistre_rien(tmp_path, monkeypatch, capsys):
    """T-VAL-05 — fin de la saisie (EOF) à la première question : rien n'est enregistré."""
    agenda_fictif(monkeypatch)
    p, _ = scenario(tmp_path, valides=())
    _cli(["valider", "--mois", MOIS, "--profil", str(p.chemin)], capsys, entree="", monkeypatch=monkeypatch)
    assert val().validations(p, MOIS) == {}
    assert journal.lire_evenements(chemins.journal_mois(p, MOIS), types=["validation"]) == []


def test_t_val_05_mode_interactif_bloquee_montree_sans_etre_proposee(tmp_path, monkeypatch, capsys):
    """T-VAL-05 — une facture bloquée est montrée avec ses blocages, sans être proposée : une seule
    question (ECO) ; aucune option « tout valider » dans l'aide de la commande."""
    agenda_fictif(monkeypatch)
    p, _ = scenario(tmp_path, valides=(), tarifs=[tarif("ECO", "Économie", "L3", "45 €/h")])

    _, sortie, _ = _cli(["valider", "--mois", MOIS, "--profil", str(p.chemin)], capsys,
                        entree="quitter\n", monkeypatch=monkeypatch)

    assert "taux introuvable" in sortie, sortie
    assert sortie.count("Valider cette facture ?") == 1, sortie
    _, aide_commande, _ = _cli(["valider", "--help"], capsys)
    assert "--tout" not in aide_commande and "tout valider" not in aide_commande.casefold(), aide_commande


@pytest.mark.parametrize("entree", ["oui\nquitter\n", "non\nquitter\n", "corriger\nCommentaire fictif\nquitter\n"],
                         ids=["oui", "non", "corriger"])
def test_t_val_06_mode_interactif_apercu_change_pendant_la_relecture(tmp_path, monkeypatch, capsys, entree):
    """T-VAL-06 (mode interactif, § 8.9) — la préparation est relancée sur un agenda changé pendant que la
    question est posée : ni « oui », ni « non », ni « corriger » ne s'enregistrent sur le nouvel aperçu,
    qu'Adrian n'a jamais vu ; rien n'est enregistré pour ABC.

    Constat de revue : seul « oui » contrôlait l'empreinte de l'aperçu affiché ; un « non » enregistré sur
    un contenu jamais relu laissait ABC « refusée » (sans action), alors qu'elle doit redevenir « à
    valider » (T-VAL-04)."""
    agenda_fictif(monkeypatch)
    p, _ = scenario(tmp_path, valides=())

    class SaisieQuiRelance(io.StringIO):
        relancee = False

        def readline(self, *args):
            if not self.relancee:
                SaisieQuiRelance.relancee = True
                agenda_fictif(monkeypatch, _agenda_change())
                preparer_mois(p, _agenda_change())
            return super().readline(*args)

    monkeypatch.setattr("sys.stdin", SaisieQuiRelance(entree))
    _cli(["valider", "--mois", MOIS, "--profil", str(p.chemin)], capsys)

    assert SaisieQuiRelance.relancee  # garde : la préparation a bien été relancée pendant la question
    assert ABC not in val().validations(p, MOIS)


# ──────────────────────────────────────────────────────────────────────
# Constats de revue de F-17
# ──────────────────────────────────────────────────────────────────────

RAISON = "Contrôle rouge (fictif)"


def _ajouter_lignes(chemin: Path, onglet: str, lignes: list[dict]) -> None:
    """Ajoute des lignes à un onglet, par nom de colonne : une saisie faite à la main, hors de l'outil."""
    wb = load_workbook(chemin)
    ws = wb[onglet]
    entetes = [c.value for c in ws[1]]
    for ligne in lignes:
        ws.append([ligne.get(e) for e in entetes])
    wb.save(chemin)


def _convertisseur_qui_altere(monkeypatch, alteration) -> None:
    """Convertisseur fictif qui, le PDF produit, altère le disque : l'écart n'apparaît qu'à l'étape
    `controle`, après les relectures des étapes `classeur` et `master`."""
    faux = faux_convertisseur(monkeypatch)

    def convertir(classeur, onglet, destination, **options):
        sha = faux(classeur, onglet, destination, **options)
        alteration()
        return sha

    patcher_partout(monkeypatch, pdf(), "exporter_onglet_pdf", convertir)


@pytest.mark.parametrize("cible", ["onglet", "sessions"])
def test_t_emi_05_ecart_apparu_apres_le_pdf_vu_par_le_controle(tmp_path, monkeypatch, cible):
    """T-EMI-05 (étape `controle`, § 8.6) — la mention de TVA de l'onglet, ou le « Total HT » d'une ligne
    `Sessions` du N°, altérés après la production du PDF : l'étape `controle` les voit
    (`ControleNonConforme`, échec journalisé à l'étape `controle`), facture non conforme, code 2, aucun
    PDF à côté du classeur, registre jamais « émise ».

    Constat de revue : retirer de `_controle` le contrôle de l'onglet, ou celui du MASTER, laissait la
    banque verte (T-EMI-05 trouvait la mention altérée dès la relecture de l'étape `classeur`)."""
    p, _ = scenario(tmp_path, valides=(ABC,))

    def alterer():
        if cible == "onglet":
            wb = load_workbook(classeur_abc(p))
            wb[ONGLET_ABC]["C85"] = "TVA : mention altérée (fictive)"
            wb.save(classeur_abc(p))
            return
        wb = load_workbook(p.master)
        ws = wb["Sessions"]
        entetes = [c.value for c in ws[1]]
        col_n, col_total = entetes.index("N°_Facture") + 1, entetes.index("Total HT") + 1
        rang = next(r for r in range(2, ws.max_row + 1) if ws.cell(row=r, column=col_n).value == N_ABC)
        ws.cell(row=rang, column=col_total).value = 999
        wb.save(p.master)

    _convertisseur_qui_altere(monkeypatch, alterer)

    rapport = emettre(p)

    assert cite(rapport.non_conformes, ABC, N_ABC), rapport
    assert rapport.code_retour == 2
    assert _pdfs_de_l_ecole(p, "ABC") == []
    assert [l["Statut"] for l in factures_du_numero(p, N_ABC)] == ["en émission"]
    evenements = [e for e in evenements_ecritures(p, "emission") if e["n_facture"] == N_ABC]
    assert any(e["etape"] == "controle" and e["statut"] == "échec" for e in evenements), evenements


def test_t_emi_15_abandon_range_le_pdf_en_attente(tmp_path, monkeypatch):
    """T-EMI-15 — ABC arrêtée au contrôle (PDF produit trop petit) : un PDF en attente existe ; l'abandon le
    range dans `abandonnees/`, à côté de la pièce.

    Constat de revue : le test d'abandon part d'un arrêt à l'étape `pdf`, sans PDF en attente : son
    assertion « PDF en attente absent » passait à vide."""
    faux_convertisseur(monkeypatch, contenu=b"%PDF-1.4\n%%EOF\n")
    p, _ = scenario(tmp_path, valides=(ABC,))
    emettre(p)
    en_attente = chemins.pdf_en_attente(p, N_ABC)
    assert en_attente.exists()  # garde
    contenu = en_attente.read_bytes()

    emi().abandonner(p, N_ABC, raison=RAISON, confirme=True)

    assert not en_attente.exists()
    assert (chemins.dossier_abandonnees(p) / f"{N_ABC}.pdf").read_bytes() == contenu


def test_t_emi_15b_abandon_interrompu_puis_relance(tmp_path, monkeypatch):
    """T-EMI-15b — l'abandon s'arrête après l'enregistrement du MASTER (ligne `Factures` « abandonnée »),
    avant le rangement de la pièce : relancé avec la même raison, il aboutit (pièce dans `abandonnees/`,
    une seule ligne « abandonnée », un seul événement `abandon`).

    Constat de revue : la relance levait `RegistreInvalide` (« facture abandonnée »), `emettre` disait le
    MASTER incohérent et conseillait `--abandonner` : état circulaire, sans issue hors du déplacement de la
    pièce à la main."""
    p = _emission_arretee_au_pdf(tmp_path, monkeypatch)
    source = chemins.piece_emission(p, N_ABC)
    vrai_replace = os.replace

    def replace_interrompu(origine, destination, *args, **kwargs):
        if _meme_chemin(origine, source):
            raise Arret("arrêt simulé avant le rangement de la pièce")
        return vrai_replace(origine, destination, *args, **kwargs)

    with monkeypatch.context() as m:
        m.setattr(os, "replace", replace_interrompu)
        with pytest.raises(Arret):
            emi().abandonner(p, N_ABC, raison=RAISON, confirme=True)
    assert [l["Statut"] for l in factures_du_numero(p, N_ABC)] == ["abandonnée"] and source.exists()  # garde

    emi().abandonner(p, N_ABC, raison=RAISON, confirme=True)

    assert not source.exists() and (chemins.dossier_abandonnees(p) / f"{N_ABC}.json").exists()
    assert [l["Statut"] for l in factures_du_numero(p, N_ABC)] == ["abandonnée"]
    assert len(evenements_ecritures(p, "abandon")) == 1


def test_t_emi_15c_abandon_apres_une_finalisation_interrompue(tmp_path, monkeypatch):
    """T-EMI-15c — la finalisation s'arrête après le dépôt du PDF dans `<ECOLE>/`, avant le registre
    « émise » : la facture est encore « en émission ». L'abandon est refusé (relancer `emettre` la
    finalise), ou il range aussi ce PDF dans `abandonnees/` : jamais un PDF d'apparence valide ne reste à
    côté du classeur sous un numéro abandonné.

    Constat de revue : seul le PDF en attente était rangé ; revalidé, le brouillon recevait un second PDF
    (numéro suivant) pour les mêmes séances, avec le risque d'envoyer les deux."""
    faux_convertisseur(monkeypatch)
    p, _ = scenario(tmp_path, valides=(ABC,))
    vrai_modifier = registre.modifier_ligne

    def modifier_interrompu(*args, **champs):
        if champs.get("statut") == registre.EMISE:
            raise Arret("arrêt simulé avant le registre « émise »")
        return vrai_modifier(*args, **champs)

    with monkeypatch.context() as m:
        m.setattr(registre, "modifier_ligne", modifier_interrompu)
        with pytest.raises(Arret):
            emettre(p)
    final = pdf_final(p, "ABC", ONGLET_ABC)
    assert final.exists() and etat(p, ABC).statut == "en émission"  # garde
    contenu = final.read_bytes()

    try:
        emi().abandonner(p, N_ABC, raison=RAISON, confirme=True)
    except (ValueError, RuntimeError):
        assert evenements_ecritures(p, "abandon") == []
        assert final.read_bytes() == contenu
        assert [l["Statut"] for l in factures_du_numero(p, N_ABC)] == ["en émission"]
    else:
        assert not final.exists(), "un PDF d'apparence valide reste à côté du classeur sous un numéro abandonné"
        assert (chemins.dossier_abandonnees(p) / f"{N_ABC}.pdf").read_bytes() == contenu


@pytest.mark.parametrize("doublon", ["sessions", "factures"])
def test_t_emi_17b_sans_recontrole_seances_deja_facturees(tmp_path, monkeypatch, doublon):
    """T-EMI-17b — Lecture retenue (le § 8.5 ne cite que `fraicheur_master` sans recontrôle de
    l'agenda) : après la validation de ABC, ses séances entrent dans `Sessions` sous R_ABC050 (facture
    faite à la main), ou une ligne `Factures` hors outil couvre décembre 2026 pour ABC. L'anti-doublon et
    la période déjà facturée ne dépendent que du MASTER et des lignes du brouillon : `emettre` sans
    recontrôle doit les rejouer et bloquer ABC (motif qui cite R_ABC050), comme le recontrôle complet, sans
    pièce ni numéro consommé.

    Constat de revue : R_ABC051 était émise, et les mêmes séances facturées deux fois."""
    faux_convertisseur(monkeypatch)
    p, prep = scenario(tmp_path, valides=(ABC,), factures=[] if doublon == "factures" else None)
    if doublon == "sessions":
        _ajouter_lignes(p.master, "Sessions",
                        emi().lignes_sessions(brouillon(prep, ABC), "R_ABC050", date_log=date(2026, 12, 21)))
    else:
        _ajouter_lignes(p.master, "Factures", [{
            "N° facture": "R_ABC050", "École": "ABC", "Période": "Déc 2026", "Date d'émission": date(2026, 12, 21),
            "Total HT": 111.06, "Statut": "émise",
        }])

    rapport = emettre(p, recontrole=False)

    assert "R_ABC050" in texte_de(rapport.bloquees, ABC), rapport
    assert pieces_du_dossier(p) == [] and _prochain(p) == "R_ABC051"
    assert not classeur_abc(p).exists()


def test_t_emi_18b_a_envoyer_signale_une_facture_incoherente(tmp_path, monkeypatch):
    """T-EMI-18b — ABC émise, puis son PDF final retouché (« incohérente » pour `etat_du_mois`) :
    `a_envoyer.txt` le signale, ou ne donne plus le chemin du PDF ; il ne la présente jamais comme une
    facture ordinaire à envoyer (constat de revue)."""
    faux_convertisseur(monkeypatch)
    p, _ = scenario(tmp_path, valides=(ABC,))
    emettre(p)
    final = pdf_final(p, "ABC", ONGLET_ABC)
    final.write_bytes(final.read_bytes() + b"% retouche a la main\n")
    assert etat(p, ABC).statut == "incohérente"  # garde

    texte = Path(emi().ecrire_a_envoyer(p, MOIS)).read_text(encoding="utf-8")

    assert re.search(r"(?i)incoh[ée]rente", texte) or f"{ONGLET_ABC}.pdf" not in texte, texte


def test_t_fmt_28_total_de_ligne_altere_avant_la_reprise(tmp_path, monkeypatch):
    """T-FMT-28 (émission) — émission arrêtée à l'étape `pdf`, puis le total de la première ligne de séance
    (Q20, formule `=O20*M20`) remplacé à la main par une valeur : la reprise n'émet pas ABC (LibreOffice,
    qui recalcule, imprimerait un total faux) ; aucun PDF à côté du classeur, registre jamais « émise »
    (constat de revue)."""
    p = _emission_arretee_au_pdf(tmp_path, monkeypatch)
    wb = load_workbook(classeur_abc(p))
    assert wb[ONGLET_ABC]["Q20"].value == "=O20*M20"  # garde
    wb[ONGLET_ABC]["Q20"] = 9999
    wb.save(classeur_abc(p))
    faux_convertisseur(monkeypatch)

    rapport = emettre(p)

    non_aboutie(rapport, ABC, N_ABC)
    assert _pdfs_de_l_ecole(p, "ABC") == []
    assert [l["Statut"] for l in factures_du_numero(p, N_ABC)] == ["en émission"]


@pytest.mark.parametrize("recontrole", [True, False], ids=["recontrole", "sans-recontrole"])
def test_t_emi_30_deux_emissions_qui_se_chevauchent(tmp_path, monkeypatch, recontrole):
    """T-EMI-30 — deux `facturation emettre` qui se chevauchent (deux terminaux, ou deux postes par Drive) :
    B lit ses candidates et fait son recontrôle, puis A émet ABC en entier avant que B ne prenne le verrou.
    Sous le verrou, la sonde `numero` relit les pièces sur le disque (§ 8.6) : B ne donne pas un second
    numéro au même brouillon. Une seule pièce (R_ABC001), aucune ligne `Sessions` pour R_ABC002, un seul
    onglet.

    Constat de revue : B émettait ABC une seconde fois sous R_ABC002 (3 lignes `Sessions` en double)."""
    faux_convertisseur(monkeypatch)
    p, _ = scenario(tmp_path, valides=(ABC,))
    original = master.ecriture_master
    lancee: list[bool] = []
    rapports_a: list = []

    def ecriture_apres_l_execution_a(chemin, **options):
        if not lancee:
            lancee.append(True)
            rapports_a.append(emettre(p))  # exécution A, entière, entre la lecture de B et son verrou
        return original(chemin, **options)

    patcher_partout(monkeypatch, master, "ecriture_master", ecriture_apres_l_execution_a)

    rapport_b = emettre(p, recontrole=recontrole)

    assert rapports_a and cite(rapports_a[0].emises, ABC, N_ABC)  # garde : A a émis ABC pendant B
    assert "R_ABC002" not in rapport_b.emises, rapport_b
    assert pieces_du_dossier(p) == ["R_ABC001.json"]
    assert sessions_du_numero(p, "R_ABC002") == [] and len(sessions_du_numero(p, N_ABC)) == 3
    assert onglets(classeur_abc(p)) == [ONGLET_ABC]


def test_t_emi_31_iban_change_entre_la_piece_et_l_onglet(tmp_path, monkeypatch):
    """T-EMI-31 — arrêt juste après la réservation du numéro, puis IBAN changé au MASTER avant la reprise.
    La facture est commencée, donc jamais recontrôlée : la reprise écrit l'onglet avec le nouvel IBAN, que
    `verifier_onglet` (comparé au MASTER courant) accepte ; seul le contrôle contre le brouillon validé
    l'arrête. ABC n'est pas émise (écart IBAN journalisé), aucun PDF à côté du classeur.

    Constat de revue : `_ecarts_brouillon` remplacé par `return []` laissait la banque verte, et la facture
    partait avec un IBAN différent de celui validé."""
    faux_convertisseur(monkeypatch)
    p, _ = scenario(tmp_path, valides=(ABC,))
    with monkeypatch.context() as m:
        _arreter(m, p, "numero", "apres")
        with pytest.raises(Arret):
            emettre(p)
    assert pieces_du_dossier(p) == ["R_ABC001.json"] and not classeur_abc(p).exists()  # garde
    aide.changer_info(p.master, "ROSARI", "IBAN", "FR76 9999 9999 9999 9999 9999 999")

    rapport = emettre(p)

    non_aboutie(rapport, ABC, N_ABC)
    assert not cite(rapport.emises, ABC, N_ABC)
    assert _pdfs_de_l_ecole(p, "ABC") == []
    evenements = [e for e in evenements_ecritures(p, "emission") if e["n_facture"] == N_ABC]
    assert re.search(r"(?i)iban", json.dumps([e.get("detail") for e in evenements], ensure_ascii=False)), evenements


def test_t_emi_32_pdf_final_different_jamais_remplace(tmp_path, monkeypatch):
    """T-EMI-32 (§ 8.6, finalisation) — émission arrêtée à l'étape `pdf`, puis un autre PDF posé à la main
    sous le nom du PDF final (`ABC/R_ABC001 Déc 2026.pdf`) : la reprise bloque ABC (« un PDF final
    différent existe déjà »), le fichier posé reste intact octet pour octet, pas de pièce finale, registre
    « en émission ».

    Constat de revue : ce refus, neutralisé, laissait la banque verte ; `os.replace` aurait écrasé le
    fichier en silence."""
    p = _emission_arretee_au_pdf(tmp_path, monkeypatch)
    final = pdf_final(p, "ABC", ONGLET_ABC)
    final.write_bytes(pdf_fictif("facture faite à la main (fictive)"))
    contenu = final.read_bytes()
    faux_convertisseur(monkeypatch)

    rapport = emettre(p)

    assert re.search(r"(?i)PDF final différent", non_aboutie(rapport, ABC, N_ABC)), rapport
    assert final.read_bytes() == contenu
    assert not chemins.piece_finale(p, N_ABC).exists()
    assert [l["Statut"] for l in factures_du_numero(p, N_ABC)] == ["en émission"]


def test_t_emi_33_commande_master_abime_message_sans_trace(tmp_path, monkeypatch, capsys):
    """T-EMI-33 (§ 1.6) — MASTER remplacé par un fichier qui n'est pas un classeur : `facturation emettre
    --dry-run` rend 1, avec un message en français qui dit le MASTER illisible, sans trace Python.

    Constat de revue : `zipfile.BadZipFile` remontait de `numeros_connus` (via `plan_emission`)."""
    faux_convertisseur(monkeypatch)
    p, _ = scenario(tmp_path, valides=(ABC,))
    p.master.write_bytes(b"pas un classeur")

    code, sortie, erreur = _cli(["emettre", "--mois", MOIS, "--fichier", str(_fichier_agenda(tmp_path)), "--dry-run",
                                 "--oui", "--profil", str(p.chemin)], capsys)

    texte = sortie + erreur
    assert code == 1, texte
    assert re.search(r"(?is)MASTER.*illisible|illisible.*MASTER", texte), texte
    assert "Traceback" not in texte
