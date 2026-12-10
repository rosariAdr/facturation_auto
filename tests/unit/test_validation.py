"""Validation des brouillons (F-17, PROC00 étape 4 ; banque de tests : T-VAL-01 à T-VAL-04, T-VAL-06,
T-VAL-07 et leurs cas limites, T-VAL-08 pour le verrou ; le mode interactif T-VAL-05, la commande
T-VAL-09 et la part « émission » de T-VAL-07 sont dans `tests/integration/test_emission.py`).

Tests d'acceptation écrits avant l'implémentation : chaque test importe `facturation.validation`
lui-même (`aide_emission.val()`), pour que l'absence du module fasse échouer les tests sans bloquer
la collecte des autres. Données fictives (`tests.aide_preparation`, `tests.aide_emission`) ; l'agenda
est un contenu .ics fictif, injecté ou rendu par un téléchargement remplacé : aucun accès réseau.

Contrat (contrats des vagues 3 à 5, § 1 et 8.2, avec les § 15 à 17, qui priment) :
- `DECISIONS = ("oui", "non", "corriger")` ; `ValidationRefusee(ValueError)` ;
- `valider(profil, mois, identifiant, *, decision, empreinte_saisie=None, commentaire="",
  accepter_a_classer=False, maintenant=None) -> Validation`, tout sous `verrou_ecriture` ; il relit
  `preparation.json` : la validation porte sur le brouillon courant ;
- refus : brouillon absent, bloqué (le message liste les blocages), en émission ou émis ; pour `oui`,
  empreinte absente ou qui n'est pas un préfixe d'au moins 8 caractères de l'empreinte courante
  (« l'aperçu validé n'est pas celui-ci : relisez-le »), ou créneaux à classer dans la période sans
  `accepter_a_classer` ; pour `corriger`, commentaire vide ;
- enregistrement : événement `validation` au journal du mois ; aucun numéro attribué, rien d'écrit
  dans le MASTER ; une empreinte changée ensuite rend la validation périmée (« à revalider ») ;
- T-VAL-07 : le statut n'est jamais repris de `preparation.json` ; la validation recalcule les
  blocages à partir des entrées (MASTER, agenda, décisions) et compare l'empreinte recalculée à
  celle du fichier ;
- `validations(profil, mois) -> dict[str, Validation]` ; `reste_a_valider(profil, mois) -> Reste`,
  dont `en_attente` compte les factures à valider, à revalider, à corriger et bloquées (Q-H1).

Lectures retenues (validées par Adrian le 28/11/2026) :
- le refus d'un brouillon bloqué, en émission ou émis vaut pour toute décision (premier point des
  refus du § 8.2, sans « pour oui ») ;
- `Validation.horodatage` est l'instant `maintenant` reçu, et `Validation.empreinte` l'empreinte
  complète du brouillon, même quand la saisie n'en donne que le préfixe ;
- `a_classer_acceptes` compte les créneaux à classer de la période du brouillon ;
- le recalcul de T-VAL-07 lit l'agenda par `agenda.telecharger_ics` (remplacé ici) : `valider` n'a pas
  de paramètre `contenu_ics` dans le contrat ;
- un verrou d'un autre poste refuse la validation (`MasterVerrouille`, ou `ValidationRefusee` qui le
  reprend), en nommant le poste, sans rien enregistrer.
"""

from __future__ import annotations

import re
from dataclasses import fields, replace
from decimal import Decimal

import pytest

from facturation import chemins, fichiers, journal, master
from facturation.heures import arrondi_centime
from tests import aide_preparation as aide
from tests.aide_emission import (
    ABC,
    ECO,
    MAINTENANT,
    MOIS,
    SEANCES_EMISSION,
    agenda_fictif,
    arborescence,
    contenu_emission,
    ecrire_verrou_autre_poste,
    installer,
    montant,
    pcf_restaure,  # noqa: F401  (fixture)
    preparer_mois,
    prp,
    val,
)
from tests.aide_preparation import SeanceFictive, brouillon, ecrire_piece, ics, regle, standard, tarif

pytestmark = [pytest.mark.unit, pytest.mark.usefixtures("pcf_restaure")]


def _installer(tmp_path, monkeypatch, contenu: bytes | None = None, **surcharges):
    """MASTER fictif, agenda remplacé par le même contenu, préparation du mois ; rend (profil, préparation)."""
    contenu = contenu if contenu is not None else contenu_emission()
    p = installer(tmp_path, **surcharges)
    agenda_fictif(monkeypatch, contenu)
    return p, preparer_mois(p, contenu)


def _valider(p, identifiant: str, *, decision: str = "oui", empreinte: str | None = None, **options):
    return val().valider(p, MOIS, identifiant, decision=decision, empreinte_saisie=empreinte,
                         maintenant=options.pop("maintenant", MAINTENANT), **options)


def _validations_du_journal(p) -> list[dict]:
    return journal.lire_evenements(chemins.journal_mois(p, MOIS), types=["validation"])


def _etats(p) -> dict[str, str]:
    return prp().etats_de_validation(p, prp().lire_preparation(p, MOIS))


# ──────────────────────────────────────────────────────────────────────
# Constantes et types
# ──────────────────────────────────────────────────────────────────────


def test_t_val_01_constantes_et_types():
    """T-VAL-01 (socle) — `DECISIONS`, `ValidationRefusee` (une `ValueError`), et les champs de
    `Validation` et de `Reste` du contrat."""
    v = val()
    assert v.DECISIONS == ("oui", "non", "corriger")
    assert issubclass(v.ValidationRefusee, ValueError)
    assert [f.name for f in fields(v.Validation)] == [
        "mois", "identifiant", "empreinte", "decision", "commentaire", "horodatage", "poste", "a_classer_acceptes",
    ]
    assert [f.name for f in fields(v.Reste)] == [
        "a_valider", "a_revalider", "a_corriger", "bloquees", "refusees", "a_classer",
    ]
    reste = v.Reste(a_valider=("A",), a_revalider=("B", "C"), a_corriger=("D",), bloquees=("E",),
                    refusees=("F", "G"), a_classer=4)
    assert reste.en_attente == 5, "à valider + à revalider + à corriger + bloquées (Q-H1), sans les refusées"


# ──────────────────────────────────────────────────────────────────────
# T-VAL-01 — empreinte
# ──────────────────────────────────────────────────────────────────────


def test_t_val_01_oui_avec_un_prefixe_de_huit_caracteres(tmp_path, monkeypatch):
    """T-VAL-01 — `oui` avec les 8 premiers caractères de l'empreinte : validation rendue et journalisée
    (empreinte complète), aucun numéro attribué, rien d'écrit dans le MASTER ni sous `emissions/`."""
    p, prep = _installer(tmp_path, monkeypatch)
    abc = brouillon(prep, ABC)
    empreinte_master = fichiers.empreinte_fichier(p.master)
    numeros_avant = prp().charger_entrees(p, MOIS, contenu_ics=contenu_emission()).numeros

    resultat = _valider(p, ABC, empreinte=abc.empreinte[:8])

    assert isinstance(resultat, val().Validation)
    assert (resultat.mois, resultat.identifiant, resultat.decision) == (MOIS, ABC, "oui")
    assert resultat.empreinte == abc.empreinte, "la validation porte sur l'empreinte complète du brouillon"
    assert resultat.horodatage == MAINTENANT
    assert resultat.poste == master.poste_courant()
    assert resultat.a_classer_acceptes == 0
    evenements = _validations_du_journal(p)
    assert len(evenements) == 1
    assert (evenements[0]["identifiant"], evenements[0]["empreinte"], evenements[0]["decision"]) == (
        ABC, abc.empreinte, "oui")
    assert val().validations(p, MOIS)[ABC].empreinte == abc.empreinte
    assert _etats(p)[ABC] == "validée"
    assert fichiers.empreinte_fichier(p.master) == empreinte_master, "aucune écriture dans le MASTER"
    assert not chemins.dossier_emissions(p).exists(), "aucune pièce : aucun numéro attribué à la validation"
    assert prp().charger_entrees(p, MOIS, contenu_ics=contenu_emission()).numeros == numeros_avant
    assert not p.master.with_suffix(".verrou").exists(), "le verrou est retiré après la validation"


def test_t_val_01_empreinte_complete_acceptee(tmp_path, monkeypatch):
    """T-VAL-01 (cas limite) — l'empreinte complète (64 caractères) est un préfixe valable."""
    p, prep = _installer(tmp_path, monkeypatch)
    empreinte = brouillon(prep, ECO).empreinte
    assert _valider(p, ECO, empreinte=empreinte).empreinte == empreinte


@pytest.mark.parametrize(
    "saisie",
    ["absente", "vide", "7 caractères", "fausse", "milieu"],
)
def test_t_val_01_mauvaise_empreinte_refusee(tmp_path, monkeypatch, saisie):
    """T-VAL-01 — `oui` sans empreinte, avec un préfixe de moins de 8 caractères (même juste), avec 8
    caractères faux, ou avec un morceau pris au milieu de l'empreinte : `ValidationRefusee`, rien
    d'enregistré ; une empreinte fausse dit « relisez »."""
    p, prep = _installer(tmp_path, monkeypatch)
    empreinte = brouillon(prep, ABC).empreinte
    fausse = "".join("0" if c != "0" else "1" for c in empreinte[:8])
    valeur = {"absente": None, "vide": "", "7 caractères": empreinte[:7], "fausse": fausse,
              "milieu": empreinte[1:10]}[saisie]

    with pytest.raises(val().ValidationRefusee) as refus:
        _valider(p, ABC, empreinte=valeur)

    if saisie in ("fausse", "milieu"):
        assert "relisez" in str(refus.value).casefold(), str(refus.value)
    else:
        assert "empreinte" in str(refus.value).casefold(), str(refus.value)
    assert _validations_du_journal(p) == []
    assert _etats(p)[ABC] == "à valider"


def test_t_val_01_decision_inconnue_refusee(tmp_path, monkeypatch):
    """T-VAL-01 (cas limite) — une décision hors de `DECISIONS` est refusée (`ValueError` qui la cite),
    rien d'enregistré."""
    p, prep = _installer(tmp_path, monkeypatch)
    with pytest.raises(ValueError) as refus:
        _valider(p, ABC, decision="peut-être", empreinte=brouillon(prep, ABC).empreinte[:8])
    assert "peut-être" in str(refus.value)
    assert _validations_du_journal(p) == []


# ──────────────────────────────────────────────────────────────────────
# T-VAL-02 — brouillon bloqué, absent, engagé
# ──────────────────────────────────────────────────────────────────────


def _tarifs_sans_abc():
    return [tarif("ECO", "Économie", "L3", "45 €/h")]


@pytest.mark.parametrize("decision", ["oui", "non", "corriger"])
def test_t_val_02_brouillon_bloque_refuse_avec_ses_blocages(tmp_path, monkeypatch, decision):
    """T-VAL-02 — brouillon bloqué (taux absent de `Tarifs`) : `ValidationRefusee` dont le message liste
    le blocage ; rien d'enregistré ; l'autre brouillon reste validable."""
    p, prep = _installer(tmp_path, monkeypatch, tarifs=_tarifs_sans_abc())
    abc = brouillon(prep, ABC)
    assert abc.statut == "bloqué" and any("taux introuvable" in b for b in abc.blocages)  # garde

    with pytest.raises(val().ValidationRefusee) as refus:
        _valider(p, ABC, decision=decision, empreinte=abc.empreinte[:8], commentaire="Commentaire fictif")

    assert "taux introuvable" in str(refus.value), str(refus.value)
    assert _validations_du_journal(p) == []
    assert _valider(p, ECO, empreinte=brouillon(prep, ECO).empreinte[:8]).decision == "oui"


def test_t_val_02_brouillon_absent_refuse(tmp_path, monkeypatch):
    """T-VAL-02 (cas limite) — identifiant inconnu de la préparation, ou mois jamais préparé :
    `ValidationRefusee`, rien d'enregistré."""
    p, _ = _installer(tmp_path, monkeypatch)
    with pytest.raises(val().ValidationRefusee) as refus:
        _valider(p, "XYZ-2026-12", empreinte="0" * 8)
    assert "XYZ-2026-12" in str(refus.value)
    with pytest.raises(val().ValidationRefusee):
        val().valider(p, "2026-11", "ABC-2026-11", decision="oui", empreinte_saisie="0" * 8, maintenant=MAINTENANT)
    assert _validations_du_journal(p) == []
    assert journal.lire_evenements(chemins.journal_mois(p, "2026-11"), types=["validation"]) == []


@pytest.mark.parametrize(("finale", "mot"), [(False, "émission"), (True, "émis")])
@pytest.mark.parametrize("decision", ["oui", "non"])
def test_t_val_02_brouillon_en_emission_ou_emis_refuse(tmp_path, monkeypatch, finale, mot, decision):
    """T-VAL-02 (refus du § 8.2) — un brouillon dont la pièce d'émission existe (« en émission », ou
    émis avec sa pièce finale) n'est plus validable : `ValidationRefusee` qui le dit."""
    p, prep = _installer(tmp_path, monkeypatch)
    abc = brouillon(prep, ABC)
    ecrire_piece(p, "R_ABC001", identifiant=ABC, empreinte=abc.empreinte, brouillon_=abc, finale=finale)

    with pytest.raises(val().ValidationRefusee) as refus:
        _valider(p, ABC, decision=decision, empreinte=abc.empreinte[:8])

    assert mot in str(refus.value), str(refus.value)
    assert _validations_du_journal(p) == []


def test_t_val_02_preparation_d_une_autre_entite_refusee(tmp_path, monkeypatch):
    """T-VAL-02 (§ 1.1) — une préparation ROSARI copiée sous KAUR est refusée par un profil KAUR
    (`ValueError` qui nomme l'entité), sans rien enregistrer."""
    p, _ = _installer(tmp_path, monkeypatch)
    kaur = aide.profil(tmp_path, p.racine, "KAUR")
    aide.master_standard(p.racine, "KAUR")
    source = chemins.dossier_mois(p, MOIS) / "preparation.json"
    cible = chemins.dossier_mois(kaur, MOIS) / "preparation.json"
    cible.parent.mkdir(parents=True)
    cible.write_bytes(source.read_bytes())

    with pytest.raises(ValueError) as refus:
        val().valider(kaur, MOIS, ABC, decision="oui", empreinte_saisie="0" * 8, maintenant=MAINTENANT)
    assert "ROSARI" in str(refus.value), str(refus.value)
    assert journal.lire_evenements(chemins.journal_mois(kaur, MOIS), types=["validation"]) == []


# ──────────────────────────────────────────────────────────────────────
# T-VAL-03 — créneaux à classer
# ──────────────────────────────────────────────────────────────────────


def test_t_val_03_creneaux_a_classer(tmp_path, monkeypatch):
    """T-VAL-03 — un créneau à classer dans la période (11/12) : `oui` refusé sans
    `accepter_a_classer` (le message renvoie à l'option), accepté avec, et le nombre de créneaux
    acceptés est noté ; `non` n'a pas besoin de l'accord (Q-D1)."""
    contenu = ics([*SEANCES_EMISSION, standard("inconnu-1")])
    p, prep = _installer(tmp_path, monkeypatch, contenu)
    assert len(prep.a_classer) == 1  # garde
    abc = brouillon(prep, ABC)

    with pytest.raises(val().ValidationRefusee) as refus:
        _valider(p, ABC, empreinte=abc.empreinte[:8])
    message = str(refus.value).casefold()
    assert "classer" in message and "accepter" in message, str(refus.value)
    assert _validations_du_journal(p) == []

    accord = _valider(p, ABC, empreinte=abc.empreinte[:8], accepter_a_classer=True)
    assert accord.decision == "oui" and accord.a_classer_acceptes == 1
    assert _valider(p, ECO, decision="non").decision == "non"
    assert [e["identifiant"] for e in _validations_du_journal(p)] == [ABC, ECO]


# ──────────────────────────────────────────────────────────────────────
# T-VAL-04 — validation périmée ; non, corriger
# ──────────────────────────────────────────────────────────────────────


def _agenda_change() -> bytes:
    """La séance du 10/12 déplacée au 11/12 : le brouillon ABC change d'empreinte, ECO non."""
    deplacee = SeanceFictive("abc-2", "2026-12-11", "09:00", "12:00", "Statistiques M1", "#ABC-M1-STATS")
    return ics([deplacee if s.uid == "abc-2" else s for s in SEANCES_EMISSION])


def test_t_val_04_empreinte_changee_validation_perimee(tmp_path, monkeypatch):
    """T-VAL-04 — ABC validée, puis l'agenda change et la préparation est relancée : la validation est
    périmée (« à revalider ») ; ECO, refusée, redevient « à valider » quand son contenu change (Q-E1)."""
    p, prep = _installer(tmp_path, monkeypatch)
    _valider(p, ABC, empreinte=brouillon(prep, ABC).empreinte[:8])
    _valider(p, ECO, decision="non")
    reste = val().reste_a_valider(p, MOIS)
    assert reste.refusees == (ECO,) and reste.a_valider == () and reste.en_attente == 0

    remplacees = {
        "abc-2": SeanceFictive("abc-2", "2026-12-11", "09:00", "12:00", "Statistiques M1", "#ABC-M1-STATS"),
        "eco-2": SeanceFictive("eco-2", "2026-12-29", "14:00", "17:00", "Économie L3"),
    }
    contenu = ics([remplacees.get(s.uid, s) for s in SEANCES_EMISSION])
    agenda_fictif(monkeypatch, contenu)
    nouvelle = preparer_mois(p, contenu)
    assert brouillon(nouvelle, ABC).empreinte != brouillon(prep, ABC).empreinte  # garde

    reste = val().reste_a_valider(p, MOIS)
    assert reste.a_revalider == (ABC,)
    assert reste.a_valider == (ECO,) and reste.refusees == ()
    assert reste.en_attente == 2
    assert _etats(p) == {ABC: "à revalider", ECO: "à valider"}
    assert val().validations(p, MOIS)[ABC].empreinte == brouillon(prep, ABC).empreinte, "la validation n'est pas réécrite"


@pytest.mark.parametrize("commentaire", ["", "   "])
def test_t_val_04_corriger_exige_un_commentaire(tmp_path, monkeypatch, commentaire):
    """T-VAL-04 (refus du § 8.2) — `corriger` sans commentaire (vide ou blanc) : `ValidationRefusee`."""
    p, _ = _installer(tmp_path, monkeypatch)
    with pytest.raises(val().ValidationRefusee) as refus:
        _valider(p, ABC, decision="corriger", commentaire=commentaire)
    assert "commentaire" in str(refus.value).casefold()
    assert _validations_du_journal(p) == []


def test_t_val_04_non_et_corriger_enregistres(tmp_path, monkeypatch):
    """T-VAL-04 — `non` s'enregistre sans empreinte saisie, `corriger` avec son commentaire : états
    « refusée » et « à corriger » ; l'empreinte enregistrée est celle du brouillon courant."""
    p, prep = _installer(tmp_path, monkeypatch)
    refus = _valider(p, ABC, decision="non")
    correction = _valider(p, ECO, decision="corriger", commentaire="Libellé à reprendre (fictif)")

    assert refus.empreinte == brouillon(prep, ABC).empreinte
    assert (correction.decision, correction.commentaire) == ("corriger", "Libellé à reprendre (fictif)")
    assert _etats(p) == {ABC: "refusée", ECO: "à corriger"}
    reste = val().reste_a_valider(p, MOIS)
    assert (reste.refusees, reste.a_corriger, reste.en_attente) == ((ABC,), (ECO,), 1)


def test_t_val_04_reste_compte_les_bloquees_et_les_creneaux(tmp_path, monkeypatch):
    """T-VAL-04 / Q-H1 — `reste_a_valider` : un brouillon bloqué compte dans `en_attente`, et
    `a_classer` donne le nombre de créneaux à classer du mois."""
    contenu = ics([*SEANCES_EMISSION, standard("inconnu-1")])
    p, prep = _installer(tmp_path, monkeypatch, contenu, tarifs=_tarifs_sans_abc())
    reste = val().reste_a_valider(p, MOIS)
    assert (reste.bloquees, reste.a_valider, reste.a_classer, reste.en_attente) == ((ABC,), (ECO,), 1, 2)

    _valider(p, ECO, empreinte=brouillon(prep, ECO).empreinte[:8], accepter_a_classer=True)
    reste = val().reste_a_valider(p, MOIS)
    assert (reste.bloquees, reste.a_valider, reste.en_attente) == ((ABC,), (), 1)


# ──────────────────────────────────────────────────────────────────────
# T-VAL-06 — préparation relancée entre l'aperçu et la réponse
# ──────────────────────────────────────────────────────────────────────


def test_t_val_06_preparation_relancee_entre_apercu_et_reponse(tmp_path, monkeypatch):
    """T-VAL-06 — l'empreinte lue dans l'aperçu, puis la préparation relancée sur un agenda changé :
    la validation est refusée (« relisez »), rien d'enregistré ; l'empreinte du nouvel aperçu passe."""
    p, prep = _installer(tmp_path, monkeypatch)
    lue = brouillon(prep, ABC).empreinte[:8]
    agenda_fictif(monkeypatch, _agenda_change())
    nouvelle = preparer_mois(p, _agenda_change())

    with pytest.raises(val().ValidationRefusee) as refus:
        _valider(p, ABC, empreinte=lue)
    assert "relisez" in str(refus.value).casefold()
    assert _validations_du_journal(p) == []
    assert _valider(p, ABC, empreinte=brouillon(nouvelle, ABC).empreinte[:8]).decision == "oui"


def test_t_val_06_preparation_relancee_a_l_identique(tmp_path, monkeypatch):
    """T-VAL-06 (cas limite) — préparation relancée sans changement : même empreinte, la validation de
    l'aperçu lu passe (elle porte sur une empreinte, pas sur une préparation)."""
    p, prep = _installer(tmp_path, monkeypatch)
    lue = brouillon(prep, ABC).empreinte[:8]
    preparer_mois(p)
    assert _valider(p, ABC, empreinte=lue).decision == "oui"


# ──────────────────────────────────────────────────────────────────────
# T-VAL-07 — statut jamais repris de preparation.json
# ──────────────────────────────────────────────────────────────────────


def _chemin_preparation(p):
    return chemins.dossier_mois(p, MOIS) / "preparation.json"


def _retoucher_brouillon(p, identifiant: str, **valeurs) -> None:
    """Modifie à la main le brouillon dans `preparation.json` (champs JSON remplacés tels quels)."""
    chemin = _chemin_preparation(p)
    donnees = fichiers.lire_json(chemin)
    for b in donnees["brouillons"]:
        if b["identifiant"] == identifiant:
            b.update(valeurs)
            break
    else:
        raise AssertionError(f"{identifiant} absent de preparation.json")
    fichiers.ecrire_json_atomique(chemin, donnees)


def _regles_bc_abc():
    return [regle("ABC", **{"Bon de commande requis": "oui", "Délai de paiement": "45 jours fin de mois"}),
            regle("ECO"), regle("FUT", "Plus tard")]


def test_t_val_07_blocage_retire_a_la_main_ne_rend_pas_validable(tmp_path, monkeypatch):
    """T-VAL-07 — ABC bloqué (bon de commande requis, sans décision). Son blocage retiré à la main de
    `preparation.json` et un statut « prêt » écrit à la main (l'empreinte, qui ne couvre pas les
    blocages, reste juste) : la validation recalcule les blocages à partir des entrées et refuse."""
    p, prep = _installer(tmp_path, monkeypatch, regles=_regles_bc_abc())
    abc = brouillon(prep, ABC)
    assert abc.statut == "bloqué" and re.search(r"(?i)bon de commande", " ".join(abc.blocages))  # garde
    _retoucher_brouillon(p, ABC, blocages=[], statut="prêt")
    relu = brouillon(prp().lire_preparation(p, MOIS), ABC)
    assert relu.statut == "prêt" and relu.empreinte == abc.empreinte  # la retouche passe la relecture

    with pytest.raises(val().ValidationRefusee) as refus:
        _valider(p, ABC, empreinte=abc.empreinte[:8])

    assert re.search(r"(?i)bon de commande", str(refus.value)), str(refus.value)
    assert _validations_du_journal(p) == []


def test_t_val_07_contenu_et_empreinte_retouches_ensemble(tmp_path, monkeypatch):
    """T-VAL-07 — taux de ABC passé de 12,34 à 23,45 dans `preparation.json`, empreinte recalculée pour que
    le fichier se relise : l'empreinte recalculée à partir du MASTER (taux 12,34) diffère, la validation
    est refusée et renvoie à `facturation preparer`."""
    p, prep = _installer(tmp_path, monkeypatch)
    abc = brouillon(prep, ABC)
    lignes = tuple(replace(l, taux=23.45, montant=montant(l.heures, 23.45)) for l in abc.lignes)
    faux = replace(abc, lignes=lignes, total_ht=arrondi_centime(sum((l.montant for l in lignes), Decimal(0))))
    faux = replace(faux, empreinte=prp().empreinte_brouillon(faux))
    retouchee = replace(prep, brouillons=tuple(faux if b.identifiant == ABC else b for b in prep.brouillons))
    donnees = fichiers.en_json(retouchee)
    for d, b in zip(donnees["brouillons"], retouchee.brouillons):
        d["statut"] = b.statut
    fichiers.ecrire_json_atomique(_chemin_preparation(p), donnees)
    relu = brouillon(prp().lire_preparation(p, MOIS), ABC)
    assert {l.taux for l in relu.lignes} == {23.45} and relu.empreinte == faux.empreinte  # garde

    with pytest.raises(val().ValidationRefusee) as refus:
        _valider(p, ABC, empreinte=faux.empreinte[:8])

    assert re.search(r"(?i)prépar|preparer", str(refus.value)), str(refus.value)
    assert _validations_du_journal(p) == []


# ──────────────────────────────────────────────────────────────────────
# Verrou d'entité
# ──────────────────────────────────────────────────────────────────────


def test_t_val_08_verrou_d_un_autre_poste(tmp_path, monkeypatch):
    """T-VAL-08 (§ 1.5) — `valider` écrit sous `verrou_ecriture` : avec le verrou d'un autre poste, refus qui
    nomme ce poste, et rien n'est enregistré ni modifié sous la racine."""
    p, prep = _installer(tmp_path, monkeypatch)
    verrou = ecrire_verrou_autre_poste(p)
    avant = arborescence(p.racine)

    with pytest.raises((master.MasterVerrouille, val().ValidationRefusee)) as refus:
        _valider(p, ABC, empreinte=brouillon(prep, ABC).empreinte[:8])

    assert "AUTRE-POSTE-FICTIF" in str(refus.value), str(refus.value)

    assert arborescence(p.racine) == avant
    assert _validations_du_journal(p) == []
    assert verrou.exists(), "le verrou de l'autre poste reste en place"
