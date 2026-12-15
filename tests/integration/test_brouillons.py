"""Brouillons de mail des factures émises et relances de paiement (F-32, F-66).

Données fictives seulement : le jeu d'émission de `tests.aide_emission` (ABC et ECO, décembre 2026,
émises le 31/12/2026 avec un convertisseur PDF fictif), et des registres `Factures` fictifs datés à
partir du jour du test pour les relances. Aucune adresse réelle : domaines `.example`.

Critères vérifiés :
- un brouillon par facture émise du mois : destinataire lu dans `Écoles`, objet, corps, PDF émis ;
- une facture notée envoyée au registre n'a pas de brouillon (garde cassée une fois, voir la PR) ;
- destinataire absent : brouillon bloqué avec la raison, aucune adresse inventée, code 3 ;
- canal « plateforme » : « pas de mail : déposer sur … », sans destinataire ;
- gabarits du profil (`[mails]`) et variables inconnues refusées au chargement du profil ;
- relances à 30 jours (niveau 1) et 45 jours (niveau 2), rien avant 30 jours, rien pour une facture
  payée ou jamais envoyée ;
- `--json` valide (version_format 1), `brouillons.json` écrit, MASTER inchangé, « Rien n'a été envoyé ».
"""

from __future__ import annotations

import hashlib
import io
import json
import sys
from datetime import date, datetime, timedelta

import pytest
from openpyxl import load_workbook

from facturation import brouillons, chemins, config
from tests import aide_preparation as aide
from tests.aide_emission import (  # noqa: F401  (pcf_restaure : fixture)
    MOIS, N_ABC, N_ECO, ONGLET_ABC, emettre, faux_convertisseur, pcf_restaure, scenario,
)
from tests.aide_preparation import regle

pytestmark = [pytest.mark.integration, pytest.mark.usefixtures("pcf_restaure")]

EMAIL_ABC = "compta@ecole-a.example"
EMAIL_ECO = "factures@ecole-b.example"


def _ecoles(email_abc: str | None = EMAIL_ABC, email_eco: str | None = EMAIL_ECO) -> list[dict]:
    lignes = aide.ecoles_standard()
    lignes[0] = {**lignes[0], "Email contact": email_abc}
    lignes[1] = {**lignes[1], "Email contact": email_eco}
    return lignes


def _regles(canal_abc: str = "Mail", canal_eco: str = "Mail") -> list[dict]:
    return [regle("ABC", **{"Délai de paiement": "45 jours fin de mois", "Canal d'envoi": canal_abc,
                            "Pièces jointes": "PDF"}),
            regle("ECO", **{"Canal d'envoi": canal_eco}), regle("FUT", "Plus tard")]


def _emis(tmp_path, monkeypatch, **surcharges):
    """MASTER fictif, ABC et ECO validées puis émises ; rend le profil."""
    faux_convertisseur(monkeypatch)
    surcharges.setdefault("ecoles", _ecoles())
    surcharges.setdefault("regles", _regles())
    p, _ = scenario(tmp_path, **surcharges)
    emettre(p)
    return p


def _sha(chemin) -> str:
    return hashlib.sha256(chemin.read_bytes()).hexdigest()


def _noter_envoi(p, n_facture: str, jour: date) -> None:
    """Date d'envoi saisie dans le registre fictif (comme Adrian dans Excel, ADR031)."""
    wb = load_workbook(p.master)
    ws = wb["Factures"]
    entetes = [c.value for c in ws[1]]
    for ligne in ws.iter_rows(min_row=2):
        if str(ligne[entetes.index("N° facture")].value).upper() == n_facture:
            ligne[entetes.index("Date d'envoi")].value = datetime(jour.year, jour.month, jour.day)
            ligne[entetes.index("Statut")].value = "envoyée"
    wb.save(p.master)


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


def _par_numero(liste) -> dict:
    return {b.n_facture: b for b in liste}


# ──────────────────────────────────────────────────────────────────────
# Brouillons de facture (F-32)
# ──────────────────────────────────────────────────────────────────────


def test_un_brouillon_par_facture_emise(tmp_path, monkeypatch, commande):
    p = _emis(tmp_path, monkeypatch)
    avant = _sha(p.master)

    code, sortie, _ = commande(p, "brouillons", "--mois", MOIS)

    assert code == 0, sortie
    liste = _par_numero(brouillons.brouillons_factures(p, MOIS))
    assert set(liste) == {N_ABC, N_ECO}
    abc = liste[N_ABC]
    assert abc.statut == brouillons.PRET and abc.destinataires == (EMAIL_ABC,)
    assert abc.objet == f"Facture {N_ABC} — décembre 2026"
    assert N_ABC in abc.corps and "décembre 2026" in abc.corps
    # F-79 : ni montant ni échéance dans le mail d'envoi (le PDF joint les porte).
    assert "111,06" not in abc.corps and "28/02/2027" not in abc.corps and "€" not in abc.corps
    assert "montant" not in abc.corps and "régler" not in abc.corps
    assert abc.pieces_jointes and abc.pieces_jointes[0].endswith(f"{ONGLET_ABC}.pdf")
    assert abc.pieces_demandees == "PDF"
    for attendu in (N_ABC, N_ECO, EMAIL_ABC, "PRÊT", "Rien n'a été envoyé"):
        assert attendu in sortie, sortie
    assert _sha(p.master) == avant, "la commande n'écrit rien dans le MASTER"
    assert (chemins.dossier_mois(p, MOIS) / "brouillons.json").is_file()


def test_facture_deja_envoyee_exclue(tmp_path, monkeypatch):
    p = _emis(tmp_path, monkeypatch)
    _noter_envoi(p, N_ECO, date(2027, 1, 2))

    liste = _par_numero(brouillons.brouillons_factures(p, MOIS))

    assert N_ABC in liste, "la garde ne passe pas à vide : l'autre facture reste"
    assert N_ECO not in liste, "une facture notée envoyée au registre n'a plus de brouillon"


def test_destinataire_manquant_bloque(tmp_path, monkeypatch, commande):
    p = _emis(tmp_path, monkeypatch, ecoles=_ecoles(email_abc=None))

    code, sortie, _ = commande(p, "brouillons", "--mois", MOIS)

    assert code == 3, sortie
    abc = _par_numero(brouillons.brouillons_factures(p, MOIS))[N_ABC]
    assert abc.statut == brouillons.BLOQUE and abc.destinataires == ()
    assert "Email contact" in abc.raison and "ABC" in abc.raison
    assert "BLOQUÉ" in sortie
    assert "@" not in "".join(abc.destinataires)


def test_adresse_illisible_bloquee_sans_correction(tmp_path, monkeypatch):
    p = _emis(tmp_path, monkeypatch, ecoles=_ecoles(email_abc="compta chez ecole-a"))

    abc = _par_numero(brouillons.brouillons_factures(p, MOIS))[N_ABC]

    assert abc.statut == brouillons.BLOQUE and "illisible" in abc.raison and abc.destinataires == ()


def test_canal_plateforme_sans_destinataire(tmp_path, monkeypatch):
    p = _emis(tmp_path, monkeypatch, regles=_regles(canal_eco="Plateforme fictive de l'école"))

    eco = _par_numero(brouillons.brouillons_factures(p, MOIS))[N_ECO]

    assert eco.statut == brouillons.PAS_DE_MAIL
    assert eco.destinataires == ()
    assert eco.raison == "pas de mail : déposer sur Plateforme fictive de l'école"
    assert eco.pieces_jointes, "le PDF à déposer est donné"


def test_plusieurs_adresses(tmp_path, monkeypatch):
    p = _emis(tmp_path, monkeypatch, ecoles=_ecoles(email_abc=f"{EMAIL_ABC} ; direction@ecole-a.example"))

    abc = _par_numero(brouillons.brouillons_factures(p, MOIS))[N_ABC]

    assert abc.destinataires == (EMAIL_ABC, "direction@ecole-a.example")


def test_gabarits_du_profil(tmp_path, monkeypatch):
    p = _emis(tmp_path, monkeypatch)
    with p.chemin.open("a", encoding="utf-8") as f:
        f.write('\n[mails]\nobjet_facture = "Fact. {numero} / {ecole}"\ncorps_facture = "Total {montant}, le {echeance}."\n')
    q = config.charger(p.chemin)

    abc = _par_numero(brouillons.brouillons_factures(q, MOIS))[N_ABC]

    assert abc.objet == f"Fact. {N_ABC} / ÉCOLE FICTIVE A"
    assert abc.corps == "Total 111,06 €, le 28/02/2027."


def test_gabarit_a_variable_inconnue_refuse(tmp_path):
    p = aide.installer(tmp_path)
    with p.chemin.open("a", encoding="utf-8") as f:
        f.write('\n[mails]\nobjet_facture = "Facture {numero} {iban}"\n')

    with pytest.raises(config.ProfilInvalide) as exc:
        config.charger(p.chemin)

    assert "{iban}" in str(exc.value) and "objet_facture" in str(exc.value)


def test_json_valide_et_rien_envoye(tmp_path, monkeypatch, commande):
    p = _emis(tmp_path, monkeypatch, regles=_regles(canal_eco="Portail fournisseur"))
    avant = _sha(p.master)

    code, sortie, _ = commande(p, "brouillons", "--mois", MOIS, "--json")

    doc = json.loads(sortie)
    assert code == 0 and doc["code"] == 0
    assert doc["version_format"] == 1 and doc["commande"] == "brouillons" and doc["entite"] == p.entite
    assert doc["vue"] == "factures" and doc["mois"] == MOIS and doc["envoye"] is False
    assert "Rien n'a été envoyé" in doc["message"]
    par_n = {b["n_facture"]: b for b in doc["brouillons"]}
    assert par_n[N_ABC]["destinataires"] == [EMAIL_ABC] and par_n[N_ABC]["montant"] == "111.06"
    assert par_n[N_ABC]["echeance"] == "2027-02-28" and par_n[N_ABC]["statut"] == "pret"
    assert par_n[N_ECO]["statut"] == "pas_de_mail" and par_n[N_ECO]["destinataires"] == []
    fichier = json.loads((chemins.dossier_mois(p, MOIS) / "brouillons.json").read_text(encoding="utf-8"))
    assert fichier == doc
    assert _sha(p.master) == avant


# ──────────────────────────────────────────────────────────────────────
# Relances (F-66)
# ──────────────────────────────────────────────────────────────────────


def _ligne(n: str, *, echeance: date, envoi: date | None, paiement: date | None = None, statut: str = "envoyée",
           total: float = 100.0) -> dict:
    emission = echeance - timedelta(days=30)
    return {"N° facture": n, "École": n[2:5], "Période": "Septembre 2026",
            "Date d'émission": datetime(emission.year, emission.month, emission.day),
            "Échéance": datetime(echeance.year, echeance.month, echeance.day),
            "Total HT": total,
            "Date d'envoi": datetime(envoi.year, envoi.month, envoi.day) if envoi else None,
            "Date de paiement": datetime(paiement.year, paiement.month, paiement.day) if paiement else None,
            "Statut": statut}


def _profil_relances(tmp_path, aujourd_hui: date, **surcharges):
    j = lambda n: aujourd_hui - timedelta(days=n)  # noqa: E731
    factures = [
        _ligne("R_ABC001", echeance=j(29), envoi=j(59)),                     # 29 j : pas encore
        _ligne("R_ABC002", echeance=j(30), envoi=j(60), total=111.06),       # 30 j : niveau 1
        _ligne("R_ECO001", echeance=j(45), envoi=j(75), total=270),          # 45 j : niveau 2
        _ligne("R_ECO002", echeance=j(90), envoi=j(120), paiement=j(10), statut="payée"),
        _ligne("R_ABC003", echeance=j(60), envoi=None, statut="émise"),      # jamais envoyée
    ]
    surcharges.setdefault("ecoles", _ecoles())
    return aide.installer(tmp_path, factures=factures, **surcharges)


def test_relances_30_et_45_jours(tmp_path):
    aujourd_hui = date(2027, 3, 15)
    p = _profil_relances(tmp_path, aujourd_hui)

    liste = brouillons.relances(p, aujourd_hui=aujourd_hui)

    par_n = _par_numero(liste)
    assert set(par_n) == {"R_ABC002", "R_ECO001"}, [b.n_facture for b in liste]
    assert par_n["R_ABC002"].niveau == 1 and par_n["R_ABC002"].jours_retard == 30
    assert par_n["R_ECO001"].niveau == 2 and par_n["R_ECO001"].jours_retard == 45
    # L'attente d'origine (« Seconde relance ») avait tort : l'outil ne note pas les relances envoyées, il ne peut
    # donc pas écrire à l'école qu'une première est partie.
    assert "45 jours de retard" in par_n["R_ECO001"].objet and par_n["R_ECO001"].objet != par_n["R_ABC002"].objet
    assert "seconde" not in par_n["R_ECO001"].objet.lower()
    assert "première relance" not in par_n["R_ECO001"].corps
    assert par_n["R_ABC002"].destinataires == (EMAIL_ABC,)
    assert "Septembre 2026" in par_n["R_ABC002"].corps
    # F-79 : une relance cite l'échéance, jamais le montant.
    for relance in par_n.values():
        assert "€" not in relance.corps and "montant" not in relance.corps
        assert relance.echeance.strftime("%d/%m/%Y") in relance.corps
    assert [b.n_facture for b in liste] == ["R_ECO001", "R_ABC002"], "les plus en retard d'abord"


def test_relances_commande_json(tmp_path, commande):
    aujourd_hui = date.today()
    p = _profil_relances(tmp_path, aujourd_hui, ecoles=_ecoles(email_eco=None))
    avant = _sha(p.master)

    code, sortie, _ = commande(p, "brouillons", "--relances", "--json")

    doc = json.loads(sortie)
    assert code == 3 and doc["vue"] == "relances" and doc["envoye"] is False
    par_n = {b["n_facture"]: b for b in doc["brouillons"]}
    assert set(par_n) == {"R_ABC002", "R_ECO001"}
    assert par_n["R_ECO001"]["statut"] == "bloque" and par_n["R_ECO001"]["destinataires"] == []
    assert par_n["R_ABC002"]["niveau"] == 1 and par_n["R_ABC002"]["type"] == "relance"
    mois = f"{aujourd_hui.year}-{aujourd_hui.month:02d}"
    assert (chemins.dossier_mois(p, mois) / "relances.json").is_file()
    assert _sha(p.master) == avant


def test_profile_template_links_are_kept(tmp_path, monkeypatch, commande):
    """Un lien écrit par l'utilisateur dans son gabarit reste entier dans `--json` et `brouillons.json` :
    c'est le texte du mail à créer, pas un message de l'outil à masquer."""
    p = _emis(tmp_path, monkeypatch)
    lien = "https://exemple.example/mon-dossier?ref=facture"
    with p.chemin.open("a", encoding="utf-8") as f:
        f.write(f'\n[mails]\ncorps_facture = "Facture {{numero}} : {lien}"\n')

    code, sortie, _ = commande(p, "brouillons", "--mois", MOIS, "--json")

    assert code == 0, sortie
    ecrit = json.loads((chemins.dossier_mois(p, MOIS) / "brouillons.json").read_text("utf-8"))
    for doc in (json.loads(sortie), ecrit):
        assert doc["brouillons"] and all(lien in b["corps"] for b in doc["brouillons"])


def test_data_root_in_repository_refused(tmp_path, monkeypatch, commande):
    p = _emis(tmp_path, monkeypatch)
    (p.racine / ".git").mkdir()
    code, _, erreur = commande(p, "brouillons", "--mois", MOIS)
    assert code == 1 and "dépôt" in erreur
    assert not (chemins.dossier_mois(p, MOIS) / "brouillons.json").exists()


# ──────────────────────────────────────────────────────────────────────
# Logique pure
# ──────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("canal, attendu", [("", True), ("Mail", True), ("e-mail", True), ("Courriel", True),
                                            ("Plateforme de l'école", False), ("courrier", False)])
def test_canal_est_mail(canal, attendu):
    assert brouillons.canal_est_mail(canal) is attendu


def test_niveau_relance():
    assert [brouillons.niveau_relance(j) for j in (0, 29, 30, 44, 45, 200)] == [None, None, 1, 1, 2, 2]


def test_adresses():
    assert brouillons.adresses("a@b.example; c@d.example, a@b.example") == (["a@b.example", "c@d.example"], [])
    assert brouillons.adresses("pas une adresse") == ([], ["pas", "une", "adresse"])
    assert brouillons.adresses(None) == ([], [])
