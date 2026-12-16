"""Tests de F-80 : traduction des blocages et retour des clics de l'interface de validation."""

from __future__ import annotations

import pytest

from facturation import interface

pytestmark = pytest.mark.unit

# Un message par type, de la forme qu'écrit le moteur (preparation.py, regles.py), données fictives.
MESSAGES = {
    "destinataire_absent": "destinataire absent : ajoutez la ligne « Destinataire » / ABC de l'onglet Coordonnées",
    "destinataire_incomplet": "destinataire ABC incomplet : colonne « Adresse L2 » vide dans l'onglet Coordonnées",
    "emetteur_illisible": "coordonnées de l'émetteur incomplètes (onglet Coordonnées) : ligne en double",
    "emetteur_absent": "émetteur absent : ajoutez la ligne « Émetteur » de l'entité dans l'onglet Coordonnées",
    "emetteur_sans_ei": "le nom de l'émetteur « NOM FICTIF » ne porte pas la mention « EI »",
    "emetteur_incomplet": "émetteur incomplet : colonne « Adresse L1 » vide dans l'onglet Coordonnées",
    "info_vide": "SIRET vide : renseignez la colonne « Adresse L1 » de la ligne Info / SIRET de l'onglet Coordonnées",
    "nda_absent": "n° de déclaration d'activité (NDA) absent : ajoutez la ligne Info / NDA de l'onglet Coordonnées",
    "bon_commande_absent": "École ABC : bon de commande requis et absent. La facture est préparée, mais…",
    "contrat_sans_numero": "École ABC : une facture par contrat demandée, mais aucun « N° de contrat ».",
    "ref_contrat_absente": "référence de contrat absente (Tarifs, colonne « Réf. contrat », clé « ABC|M|M1 »)",
    "contrat_sans_regle": "« Réf. contrat » « C-1 » (Tarifs, clé « ABC|M|M1 ») sans ligne dans Règles_facturation : …",
    "contrat_different": "« Réf. contrat » « C-1 » (clé « ABC|M|M1 ») de l'onglet Tarifs différente du « N° de contrat » "
                         "« C-2 » de l'école ABC",
    "plusieurs_lignes_contrat": "école ABC : plusieurs lignes de contrat dans Règles_facturation (C-1, C-2)",
    "plusieurs_contrats": "plusieurs contrats (C-1, C-2) : renseignez « N° de contrat »",
    "heures_non_calculables": "heures non calculables : mode inconnu (onglet Correspondances)",
    "taux_introuvable": "taux introuvable pour la clé « ABC|M|M1 » (onglet Tarifs) : ne jamais inventer un taux",
    "tarif_autre_ecole": "clé tarif « ECO|M|L3 » : ligne de Tarifs de l'école ECO, alors que la séance…",
    "periode_deja_emise": "période déjà émise sous un autre identifiant : la pièce R_ABC001 (ABC-2026-12) couvre…",
    "echeance_incalculable": "échéance impossible à calculer (Règles_facturation, colonne « Délai de paiement ») : x",
    "periode_deja_facturee": "période déjà facturée hors outil : la facture R_ABC001 (onglet Factures, ligne 2) …",
    "doublon_agenda": "doublon d'agenda : deux séances identiques le lundi 7 décembre de 09:00 à 11:00",
    "numerotation": "série R_ABC illisible (numérotation, ADR029)",
}


def test_chaque_type_de_la_table_a_son_message():
    assert set(MESSAGES) == {t.type for t in interface.TRADUCTIONS}


@pytest.mark.parametrize("type_, message", sorted(MESSAGES.items()))
def test_traduction_par_type(type_, message):
    t = interface.traduire(message)
    assert t["type"] == type_
    assert t["texte"] == message and t["cause"] != interface.NON_TRADUITE and t["pour_lever"]


def test_blocage_inconnu_garde_son_texte_sans_rien_deviner():
    t = interface.traduire("un blocage que la table ne connaît pas")
    assert t == {"texte": "un blocage que la table ne connaît pas", "type": "", "cause": "non traduite",
                 "pour_lever": ""}
