"""interface.py — Interface de validation d'un mois (F-80).

Trois pièces, en lecture seule sur le MASTER, les classeurs et le journal :
- `donnees` : en un seul objet, ce que montre la page (bandeau, factures avec leurs blocages
  traduits, créneaux à classer, questions sous le seuil d'un fichier de décisions) ;
- `page_html` : la page autonome, données embarquées ; chaque clic y devient un document
  `clics/<mois>__<id>` de la base de l'Artifact (ou se copie pour le pilote, en secours) ;
- `clics_vers_decisions` : les clics relus → un fichier de décisions (`references/FORMAT_DECISIONS.md`
  § 4) et la liste des validations à faire, chacune avec l'empreinte vue par l'utilisateur.

Rien ici ne calcule ni n'écrit un montant, un taux, des heures ou un numéro : les chiffres affichés
sont ceux du moteur (`preparation.json`), et un clic ne porte qu'un choix. Procédure du pilote :
`references/INTERFACE_VALIDATION.md`.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from facturation import jetons, journal

if TYPE_CHECKING:
    from facturation.preparation import Preparation

NOM_PAGE = "interface.html"
NOM_SLUG = "interface_slug.txt"
NON_TRADUITE = "non traduite"
MODELE_HUMAIN = "humain"
AUCUN = "aucun"   # choix « aucun ne convient » d'un créneau

# ──────────────────────────────────────────────────────────────────────
# Traduction des blocages
# ──────────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Traduction:
    type: str
    motif: re.Pattern
    cause: str
    pour_lever: str


def _t(type_: str, motif: str, cause: str, pour_lever: str) -> Traduction:
    return Traduction(type_, re.compile(motif), cause, pour_lever)


# Un motif par message de blocage du moteur (preparation.py, regles.py) ; le premier qui reconnaît
# le texte l'emporte. Un message absent de la table garde son texte, cause « non traduite ».
TRADUCTIONS: tuple[Traduction, ...] = (
    _t("destinataire_absent", r"^destinataire absent",
       "L'école n'a pas de ligne Destinataire dans le MASTER.",
       "Ajouter la ligne Destinataire de l'école (nom, adresse) dans l'onglet Coordonnées."),
    _t("destinataire_incomplet", r"^destinataire \S+ incomplet",
       "L'adresse de l'école est incomplète dans le MASTER.",
       "Remplir les colonnes vides de la ligne Destinataire de l'école (onglet Coordonnées)."),
    _t("emetteur_illisible", r"^coordonnées de l'émetteur incomplètes",
       "Vos propres coordonnées ne se lisent pas dans le MASTER.",
       "Corriger la ligne Émetteur de l'onglet Coordonnées."),
    _t("emetteur_absent", r"^émetteur absent",
       "Vos propres coordonnées manquent dans le MASTER.",
       "Ajouter la ligne Émetteur de l'entité dans l'onglet Coordonnées."),
    _t("emetteur_sans_ei", r"^le nom de l'émetteur",
       "La mention « EI » obligatoire manque à côté de votre nom.",
       "Ajouter « EI » au nom de la ligne Émetteur (onglet Coordonnées)."),
    _t("emetteur_incomplet", r"^émetteur incomplet",
       "Une mention obligatoire de vos coordonnées est vide.",
       "Remplir les colonnes vides de la ligne Émetteur (onglet Coordonnées)."),
    _t("info_vide", r"vide : renseignez la colonne « Adresse L1 » de la ligne Info",
       "Une mention obligatoire de la facture est vide.",
       "Remplir la colonne « Adresse L1 » de la ligne Info citée (onglet Coordonnées)."),
    _t("nda_absent", r"^n° de déclaration d'activité \(NDA\) absent",
       "Le numéro de déclaration d'activité (NDA) manque.",
       "Ajouter la ligne Info / NDA dans l'onglet Coordonnées."),
    _t("bon_commande_absent", r"^École \S+ : bon de commande requis et absent",
       "L'école exige un bon de commande et sa référence n'est pas connue.",
       "Donner la référence du bon de commande reçu (`facturation corriger --bon-commande`)."),
    _t("contrat_sans_numero", r"^École \S+ : une facture par contrat demandée",
       "L'école est facturée par contrat, mais aucun n° de contrat n'est noté.",
       "Noter le « N° de contrat » de l'école dans l'onglet Règles_facturation."),
    _t("ref_contrat_absente", r"^référence de contrat absente",
       "Un tarif de l'école ne dit pas de quel contrat il relève.",
       "Remplir « Réf. contrat » de ce tarif dans l'onglet Tarifs."),
    _t("contrat_sans_regle", r"^« Réf\. contrat » « .*sans ligne dans Règles_facturation",
       "Un tarif cite un contrat que les règles de facturation ne connaissent pas.",
       "Ajouter la ligne de ce contrat dans l'onglet Règles_facturation."),
    _t("contrat_different", r"^« Réf\. contrat » .*différente du « N° de contrat »",
       "Le contrat des tarifs n'est pas celui des règles de facturation.",
       "Aligner « Réf. contrat » (Tarifs) et « N° de contrat » (Règles_facturation)."),
    _t("plusieurs_lignes_contrat", r"^école \S+ : plusieurs lignes de contrat",
       "L'école a plusieurs contrats sans « une facture par contrat ».",
       "Mettre « Une facture par contrat = oui » sur chaque ligne de l'école (Règles_facturation)."),
    _t("plusieurs_contrats", r"^plusieurs contrats \(",
       "Les séances du mois relèvent de plusieurs contrats.",
       "Renseigner « N° de contrat » ou « Une facture par contrat = oui » (Règles_facturation)."),
    _t("heures_non_calculables", r"^heures non calculables",
       "La durée facturable d'une séance ne se calcule pas.",
       "Corriger la règle de classement de la séance (Correspondances ou décision du mois)."),
    _t("taux_introuvable", r"^taux introuvable",
       "Aucun taux dans le MASTER pour ce cours.",
       "Ajouter le taux du contrat dans l'onglet Tarifs (jamais un taux deviné)."),
    _t("tarif_autre_ecole", r"^clé tarif « .* » : ligne de Tarifs de l'école",
       "Une séance est classée sur le tarif d'une autre école.",
       "Reclasser la séance sur un tarif de sa propre école."),
    _t("periode_deja_emise", r"^période déjà émise sous un autre identifiant",
       "Une facture de l'outil couvre déjà ce mois, et les règles ont changé depuis.",
       "Facturer à la main les séances restantes si elles sont dues."),
    _t("echeance_incalculable", r"^échéance impossible à calculer",
       "L'échéance de paiement ne se calcule pas.",
       "Corriger le « Délai de paiement » de l'école (Règles_facturation)."),
    _t("periode_deja_facturee", r"^période déjà facturée hors outil",
       "Une facture faite hors de l'outil couvre déjà ce mois.",
       "Si elle ne couvre pas ces séances, lever le blocage (`facturation corriger --inclure`)."),
    _t("doublon_agenda", r"^doublon d'agenda",
       "La même séance figure deux fois dans l'agenda.",
       "Supprimer l'une des deux dans l'agenda, puis relancer la préparation."),
    _t("numerotation", r"\(numérotation, ADR029\)$",
       "Le prochain numéro de facture ne se calcule pas.",
       "Corriger la série de numéros de l'école dans l'onglet Factures."),
)


def traduire(blocage: str) -> dict[str, str]:
    """Un blocage du moteur → `{texte, type, cause, pour_lever}` ; inconnu → cause « non traduite »."""
    for t in TRADUCTIONS:
        if t.motif.search(blocage):
            return {"texte": blocage, "type": t.type, "cause": t.cause, "pour_lever": t.pour_lever}
    return {"texte": blocage, "type": "", "cause": NON_TRADUITE, "pour_lever": ""}


# ──────────────────────────────────────────────────────────────────────
# Données de la page (lot 1)
# ──────────────────────────────────────────────────────────────────────


def _validable(statut: str, etat: str) -> bool:
    from facturation import preparation as prp

    return statut == prp.PRET and etat in (journal.A_VALIDER, journal.A_REVALIDER)


def _proposition(d, decision) -> dict[str, Any]:
    """Ce que propose une décision du fichier, sans heures ni taux (`valeur` et `mode_heures` retirés)."""
    proposition: dict[str, Any] = {k: getattr(d, k) for k in ("ligne", "raison", "bon_commande") if getattr(d, k)}
    if decision is not None and d.nature == "classer":
        v = decision.valeurs
        proposition["libelle"] = f"{v.get('ecole', '')} — {v.get('module', '')} / {v.get('promotion', '')}"
    return proposition


def donnees(preparation: "Preparation", *, etats: Mapping[str, str], questions_moteur: Mapping[str, Any],
            a_demander: Sequence[tuple[Any, Any]] = ()) -> dict[str, Any]:
    """Champs de `interface --json` (sans l'enveloppe) : bandeau, factures, créneaux, questions.

    `questions_moteur` : `fichier_decisions.questions(...)` (la file de `classer --json`) ;
    `a_demander` : `Examen.a_demander` d'un fichier de décisions du mois, vide sans fichier.
    """
    from facturation import sorties_json

    vue = sorties_json.preparation(preparation, etats=etats, taches=[], dossier="")
    factures = []
    for b in vue["brouillons"]:
        factures.append({
            "identifiant": b["identifiant"], "numero_court": b["numero_court"], "ecole": b["ecole"],
            "ecole_label": b["ecole_label"], "periode": b["periode"], "total_heures": b["total_heures"],
            "total_ht": b["total_ht"], "statut": b["statut"], "etat": b["etat"], "empreinte": b["empreinte"],
            "validable": _validable(b["statut"], b["etat"]), "bon_commande": b["bon_commande"],
            "blocages": [traduire(x) for x in b["blocages"]], "avertissements": b["avertissements"],
            "lignes": [{k: l[k] for k in ("cle_seance", "date", "debut", "fin", "intitule", "heures", "montant")}
                       for l in b["lignes"]],
        })
    lignes = questions_moteur.get("lignes", {})
    creneaux = [{
        "cle_seance": c["cle_seance"], "numero_court": c["numero_court"], "date": c["date"], "debut": c["debut"],
        "fin": c["fin"], "intitule": c["intitule"], "raison": c["raison"],
        "candidats": [{"cle": k, "libelle": f"{lignes[k]['ecole']} — {lignes[k]['module']} / {lignes[k]['promotion']}",
                       "onglet": lignes[k]["onglet"]} for k in c["candidats"] if k in lignes],
    } for c in questions_moteur.get("creneaux", [])]
    questions = [{
        "id": d.cible, "nature": d.nature, "cible": d.cible, "proposition": _proposition(d, decision),
        "confiance": d.confiance, "source": d.source, "modele": d.modele, "commentaire": d.commentaire,
    } for d, decision in a_demander]
    return {
        "mois": preparation.mois, "preparation": preparation.prepare_le.isoformat(),
        "bandeau": {
            "pretes": sum(f["validable"] for f in factures),
            "bloquees": sum(bool(f["blocages"]) for f in factures),
            "creneaux": len(creneaux), "questions": len(questions),
        },
        "factures": factures, "creneaux": creneaux, "questions": questions,
    }


# ──────────────────────────────────────────────────────────────────────
# Page (lot 2)
# ──────────────────────────────────────────────────────────────────────

_CSS = """
*{box-sizing:border-box;min-width:0}
body{margin:0;background:var(--couleur-papier);color:var(--couleur-encre);font:16px/1.5 var(--police-texte)}
main{max-width:1100px;margin:0 auto;padding:var(--espace-l) var(--espace-m)}
h1{font:400 40px/1.05 var(--police-titres);margin:0 0 var(--espace-s)}
h2{font:400 28px/1.1 var(--police-titres);margin:var(--espace-xl) 0 var(--espace-m)}
.meta{color:var(--couleur-attenue);font-size:14px;margin:0}
.bandeau{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:var(--espace-m);margin-top:var(--espace-l)}
.tuile{background:#fff;padding:var(--espace-m);border-radius:8px}
.tuile b{display:block;font:500 40px/1 var(--police-chiffres)}
.tuile.alerte b{color:var(--couleur-accent)}
.cartes{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,320px),1fr));gap:var(--espace-m)}
.carte{background:#fff;border-radius:8px;padding:var(--espace-m);display:flex;flex-direction:column;gap:var(--espace-s)}
.carte h3{margin:0;font-size:18px}
.chiffres{font-family:var(--police-chiffres);font-size:15px;display:flex;gap:var(--espace-m);flex-wrap:wrap}
.etat{font-size:14px;color:var(--couleur-attenue)}
.blocage{border-left:3px solid var(--couleur-accent);padding-left:var(--espace-s);font-size:14px}
.blocage p{margin:2px 0}
.blocage .lever{font-weight:600}
details{font-size:13px;color:var(--couleur-attenue)}
table{border-collapse:collapse;width:100%;font-size:13px}
td,th{text-align:left;padding:2px 4px;border-bottom:1px solid var(--couleur-papier)}
.choix{display:flex;flex-wrap:wrap;gap:var(--espace-s);margin-top:auto}
button{font:inherit;font-size:15px;min-height:44px;padding:0 var(--espace-m);border-radius:6px;cursor:pointer;
  border:1px solid var(--couleur-encre);background:#fff;color:var(--couleur-encre)}
button.principal{background:var(--couleur-encre);color:#fff}
button[aria-pressed=true]{background:var(--couleur-encre);color:#fff}
button[aria-pressed=true]::before{content:"✓ "}
button:disabled{opacity:.4;cursor:not-allowed}
button:focus-visible{outline:3px solid var(--couleur-accent);outline-offset:2px}
.fin{display:flex;flex-wrap:wrap;gap:var(--espace-m);align-items:center;margin:var(--espace-xl) 0}
#statut{font-size:14px;color:var(--couleur-attenue)}
textarea{width:100%;min-height:120px;font:13px var(--police-chiffres)}
.vide{color:var(--couleur-attenue)}
"""

# Script de la page : toutes les valeurs passent par textContent ; un clic ne porte qu'un choix.
_JS = r"""
{
const D = JSON.parse(document.getElementById('donnees').textContent);
const $ = (tag, props = {}, ...enfants) => {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k === 'texte') e.textContent = v; else if (k === 'classe') e.className = v; else e.setAttribute(k, v);
  }
  for (const c of enfants) if (c) e.append(c);
  return e;
};
const eur = v => v == null ? '—' : Number(v).toLocaleString('fr-FR', {style: 'currency', currency: 'EUR'});
const h = v => v == null ? '—' : String(v).replace('.', ',') + ' h';
const jour = s => new Date(s.slice(0, 10) + 'T12:00:00').toLocaleDateString('fr-FR', {weekday: 'short', day: 'numeric', month: 'short'});
const heure = s => s.slice(11, 16);
const choix = {};      // clé du clic → document du clic
const boutons = {};    // clé du clic → [boutons]
let db = null;
const statut = document.getElementById('statut');
const idDoc = (type, cible) => `clics/${D.mois}__${(type + '_' + cible).replace(/[^A-Za-z0-9_-]/g, '_')}`;

function marquer(cle) {
  for (const b of boutons[cle] || []) b.setAttribute('aria-pressed', String(choix[cle]?.choix === b.dataset.choix));
}
async function cliquer(type, cible, valeur, plus = {}) {
  const cle = type + ' ' + cible;
  const doc = {type, cible, choix: valeur, mois: D.mois, entite: D.entite, preparation: D.preparation,
               quand: new Date().toISOString(), ...plus};
  choix[cle] = doc; marquer(cle);
  if (!db) { statut.textContent = 'Choix gardé dans la page : utilisez « Copier pour le pilote ».'; return; }
  try { await db.doc(idDoc(type, cible)).set(doc); statut.textContent = 'Choix enregistré.'; }
  catch (e) { statut.textContent = 'Échec de l’enregistrement : ' + (e?.message || e) + ' — utilisez « Copier pour le pilote ».'; }
}
function bouton(type, cible, valeur, libelle, plus, desactive) {
  const b = $('button', {type: 'button', 'data-choix': valeur, 'aria-pressed': 'false', texte: libelle});
  if (desactive) b.disabled = true;
  b.addEventListener('click', () => cliquer(type, cible, valeur, plus));
  (boutons[type + ' ' + cible] ||= []).push(b);
  return b;
}
const vide = t => $('p', {classe: 'vide', texte: t});

// Bandeau
const B = D.bandeau;
document.getElementById('bandeau').append(...[
  ['Prêtes à valider', B.pretes, false], ['Bloquées', B.bloquees, B.bloquees > 0],
  ['Créneaux à classer', B.creneaux, B.creneaux > 0], ['Questions', B.questions, B.questions > 0],
].map(([t, n, a]) => $('div', {classe: 'tuile' + (a ? ' alerte' : '')}, $('b', {texte: String(n)}), $('span', {texte: t}))));

// Factures
const F = document.getElementById('factures');
if (!D.factures.length) F.append(vide('Aucune facture préparée ce mois-ci.'));
for (const f of D.factures) {
  const c = $('article', {classe: 'carte'},
    $('h3', {texte: f.ecole_label || f.ecole}),
    $('div', {classe: 'etat', texte: `${f.periode.libelle} · ${f.blocages.length ? '⊘ bloquée' : f.etat}`}),
    $('div', {classe: 'chiffres'}, $('span', {texte: h(f.total_heures)}), $('strong', {texte: eur(f.total_ht)})));
  for (const x of f.blocages) {
    const bl = $('div', {classe: 'blocage'}, $('p', {texte: '⊘ ' + (x.cause === 'non traduite' ? x.texte : x.cause)}));
    if (x.pour_lever) bl.append($('p', {classe: 'lever', texte: '→ ' + x.pour_lever}));
    if (x.cause !== 'non traduite') bl.append($('details', {}, $('summary', {texte: 'détail'}), $('p', {texte: x.texte})));
    c.append(bl);
  }
  if (f.lignes.length) {
    const t = $('table', {}, $('tr', {}, ...['Séance', 'Date', 'Heures', 'Montant'].map(x => $('th', {texte: x}))));
    for (const l of f.lignes) t.append($('tr', {}, $('td', {texte: l.intitule}),
      $('td', {texte: `${jour(l.date)} ${heure(l.debut)}–${heure(l.fin)}`}), $('td', {texte: h(l.heures)}), $('td', {texte: eur(l.montant)})));
    c.append($('details', {}, $('summary', {texte: `${f.lignes.length} séance(s)`}), t));
  }
  c.append($('div', {classe: 'choix'},
    bouton('facture', f.identifiant, 'valider', 'Valider', {empreinte: f.empreinte}, !f.validable)));
  F.append(c);
}

// Créneaux
const C = document.getElementById('creneaux');
if (!D.creneaux.length) C.append(vide('Aucun créneau à classer.'));
for (const s of D.creneaux) {
  const c = $('article', {classe: 'carte'},
    $('h3', {texte: s.intitule}),
    $('div', {classe: 'etat', texte: `${jour(s.date)} ${heure(s.debut)}–${heure(s.fin)} · ${s.raison}`}));
  const z = $('div', {classe: 'choix'});
  for (const k of s.candidats) z.append(bouton('creneau', s.cle_seance, k.cle, k.libelle));
  z.append(bouton('creneau', s.cle_seance, 'aucun', 'Aucun ne convient'));
  c.append(z); C.append(c);
}

// Questions
const Q = document.getElementById('questions');
if (!D.questions.length) Q.append(vide('Aucune question en attente.'));
const source = s => typeof s === 'string' ? s : [s.piece, s.page && 'p. ' + s.page, s.raisonnement].filter(Boolean).join(', ');
for (const q of D.questions) {
  const p = q.proposition;
  const quoi = {classer: `Classer sur ${p.libelle || p.ligne}`, exclure: `Ne pas facturer : ${p.raison}`,
                inclure: 'Lever le blocage « déjà facturée »', bon_commande: `Bon de commande ${p.bon_commande}`}[q.nature] || q.nature;
  const plus = {nature: q.nature, proposition: Object.fromEntries(['ligne', 'raison', 'bon_commande'].filter(k => p[k]).map(k => [k, p[k]]))};
  Q.append($('article', {classe: 'carte'},
    $('h3', {texte: quoi}),
    $('div', {classe: 'etat', texte: `${q.cible} · confiance ${String(q.confiance).replace('.', ',')}`}),
    $('p', {texte: 'Source : ' + source(q.source)}),
    $('div', {classe: 'choix'}, bouton('question', q.cible, 'oui', 'Oui', plus), bouton('question', q.cible, 'non', 'Non', plus))));
}

// Fin et secours
document.getElementById('fini').addEventListener('click', async () => {
  await cliquer('fini', 'fini', 'fini');
  statut.textContent = db ? 'C’est noté : dites « j’ai fini » au pilote.' : 'Copiez vos choix pour le pilote.';
});
document.getElementById('copier').addEventListener('click', async () => {
  const texte = JSON.stringify(Object.values(choix), null, 1);
  try { await navigator.clipboard.writeText(texte); statut.textContent = 'Copié : collez-le au pilote.'; }
  catch { const t = document.getElementById('secours'); t.hidden = false; t.value = texte; t.select(); statut.textContent = 'Copiez le texte ci-dessous.'; }
});

// Base de l'Artifact : relire les choix déjà faits pour cette préparation
const attente = setTimeout(() => { if (!db) statut.textContent = 'Base indisponible : choix à copier pour le pilote.'; }, 10000);
(window.claude ? claude.use('db') : Promise.resolve(null)).then(async d => {
  clearTimeout(attente); db = d;
  if (!d) { statut.textContent = 'Base indisponible : choix à copier pour le pilote.'; return; }
  statut.textContent = 'Prêt : chaque choix est enregistré.';
  try {
    const snap = await d.collection('clics').get();
    for (const s of snap.docs) {
      const v = s.data();
      if (v.mois === D.mois && v.preparation === D.preparation && v.type !== 'fini') { choix[v.type + ' ' + v.cible] = v; marquer(v.type + ' ' + v.cible); }
    }
  } catch (e) { statut.textContent = 'Choix précédents illisibles : ' + (e?.message || e); }
}).catch(() => { db = null; statut.textContent = 'Base indisponible : choix à copier pour le pilote.'; });
}
"""


def _echapper(texte: Any) -> str:
    return (str(texte).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;").replace("'", "&#39;"))


def page_html(document: Mapping[str, Any]) -> str:
    """La page autonome : `document` est la sortie de `interface --json` (enveloppe comprise, masquée)."""
    from facturation import chemins

    titre = f"Factures {chemins.libelle_periode(document['mois'])} — {document.get('entite') or ''}".strip(" —")
    embarque = json.dumps(document, ensure_ascii=False).replace("<", "\\u003c")
    return (
        '<!DOCTYPE html>\n<html lang="fr"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>{_echapper(titre)}</title>"
        '<meta name="claude:search" content="Page de validation des factures du mois : un bandeau compte les '
        "factures prêtes et bloquées, chaque facture a sa carte avec ses blocages expliqués et un bouton Valider, "
        'les créneaux à classer et les questions se tranchent en un clic.">'
        f"<style>\n{jetons.variables_css()}{_CSS}</style></head><body><main>"
        f"<header><h1>{_echapper(titre)}</h1>"
        f'<p class="meta">Préparation du {_echapper(document["preparation"][:16].replace("T", " à "))} — '
        "chiffres du moteur, rien n'est émis depuis cette page.</p>"
        '<section id="bandeau" class="bandeau" aria-label="Résumé"></section></header>'
        '<h2>Factures</h2><section id="factures" class="cartes"></section>'
        '<h2>Créneaux à classer</h2><section id="creneaux" class="cartes"></section>'
        '<h2>Questions</h2><section id="questions" class="cartes"></section>'
        '<div class="fin"><button type="button" id="fini" class="principal">J\'ai fini</button>'
        '<button type="button" id="copier">Copier pour le pilote</button>'
        '<span id="statut" role="status">Chargement…</span></div>'
        '<textarea id="secours" hidden aria-label="Choix à copier"></textarea>'
        f'</main><script type="application/json" id="donnees">{embarque}</script>'
        f"<script>{_JS}</script></body></html>\n"
    )


# ──────────────────────────────────────────────────────────────────────
# Retour des clics (lot 3)
# ──────────────────────────────────────────────────────────────────────


class ClicsRefuses(ValueError):
    """Fichier de clics illisible, ou clics d'une autre entité : rien n'est produit."""


def _source(quand: str) -> str:
    return f"clic de l'utilisateur dans l'interface, {quand}"


def clics_vers_decisions(clics: Iterable[Mapping[str, Any]], preparation: "Preparation",
                         entite: str) -> dict[str, Any]:
    """Clics relus de la base → fichier de décisions, validations à faire, et ce qui reste sans suite.

    - créneau rattaché à une ligne → décision `classer` ; « aucun ne convient » → sans suite ;
    - question « oui » → la décision proposée ; « non » → sans suite ;
    - facture « valider » → validation, seulement si l'empreinte du clic est celle du brouillon
      courant (sinon : périmée, la carte est à republier et l'utilisateur reclique).
    Confiance 1.0, modèle « humain », source « clic de l'utilisateur dans l'interface, <quand> ».
    Un clic d'un autre mois est ignoré ; un clic d'une autre entité refuse tout (ADR001).

    Raises:
        ClicsRefuses: un clic n'est pas un objet, ou vient d'une autre entité.
    """
    from facturation import chemins

    a_classer = {chemins.cle_seance(a.seance) for a in preparation.a_classer}
    brouillons = {b.identifiant: b for b in preparation.brouillons}
    decisions: dict[str, dict[str, Any]] = {}   # par cible : le clic le plus récent l'emporte
    validations, perimes, sans_suite = [], [], []
    fini = False
    clics = list(clics)
    for rang, c in enumerate(clics, start=1):
        if not isinstance(c, Mapping):
            raise ClicsRefuses(f"clic n° {rang} : un objet JSON est attendu")
    for rang, c in enumerate(sorted(clics, key=lambda c: str(c.get("quand") or "")), start=1):
        if c.get("entite") not in (None, entite):
            raise ClicsRefuses(f"clic n° {rang} : entité « {c.get('entite')} », alors que le profil est celui de "
                               f"« {entite} » (ADR001)")
        if c.get("mois") not in (None, preparation.mois):
            continue
        type_, cible, valeur, quand = c.get("type"), str(c.get("cible") or ""), c.get("choix"), str(c.get("quand") or "")
        commun = {"cible": cible, "confiance": 1.0, "source": _source(quand), "modele": MODELE_HUMAIN}
        if type_ == "fini":
            fini = True
        elif type_ == "facture" and valeur == "valider":
            b = brouillons.get(cible)
            if b is None or b.empreinte != c.get("empreinte"):
                perimes.append({"type": type_, "cible": cible, "raison": "facture absente ou changée depuis le clic"})
            else:
                validations.append({"identifiant": cible, "empreinte": b.empreinte,
                                    "commande": f"facturation valider --mois {preparation.mois} --facture {cible} "
                                                f"--oui --empreinte {b.empreinte}"})
        elif type_ == "creneau":
            if cible not in a_classer:
                perimes.append({"type": type_, "cible": cible, "raison": "créneau plus à classer"})
            elif valeur == AUCUN or not valeur:
                decisions.pop(cible, None)
                sans_suite.append({"type": type_, "cible": cible, "choix": AUCUN})
            else:
                decisions[cible] = {"nature": "classer", "ligne": str(valeur), **commun}
        elif type_ == "question":
            proposition = c.get("proposition") if isinstance(c.get("proposition"), Mapping) else {}
            if valeur == "oui" and c.get("nature"):
                decisions[cible] = {"nature": str(c["nature"]), **commun,
                                    **{k: str(proposition[k]) for k in ("ligne", "raison", "bon_commande")
                                       if proposition.get(k)}}
            else:
                decisions.pop(cible, None)
                sans_suite.append({"type": type_, "cible": cible, "choix": valeur})
        else:
            sans_suite.append({"type": type_, "cible": cible, "choix": valeur})
    fichier = None
    if decisions:
        fichier = {"version_format": 1, "mois": preparation.mois, "entite": entite,
                   "preparation": preparation.prepare_le.isoformat(), "decisions": list(decisions.values())}
    return {"fini": fini, "fichier_decisions": fichier, "validations": validations, "perimes": perimes,
            "sans_suite": sans_suite}
