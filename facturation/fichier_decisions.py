"""fichier_decisions.py — Questions du moteur et fichier de décisions d'un LLM (F-61, ADR040).

Architecture hybride : le code calcule ; un LLM (Claude d'abord, tout modèle ensuite) fait la
jonction en choisissant **parmi des lignes existantes du MASTER**. Il n'écrit jamais un montant, un
taux, des heures ni un numéro de facture. Format complet et exemples fictifs :
`references/FORMAT_DECISIONS.md`.

Questions (`questions`) : la file à classer de la préparation courante, chaque créneau avec sa clé
de séance (`cle_seance`) et les clés des lignes candidates du MASTER (`candidats`) :
- `tarif:<CODE>|<module>|<classe>` : une ligne de `Tarifs` au taux lisible ;
- `correspondance:<type>|<clé>` : une ligne de `Correspondances` valide (même filtre que
  `facturation classer` : clé tarif de la même école, au taux lisible, mode et valeur acceptés).
La clé est stable tant que la ligne du MASTER ne change pas.

Fichier de décisions (`lire_document`, `examiner`, `appliquer`) : `version_format`, `mois`,
`decisions`, et facultatifs `entite` et `preparation` (horodatage de la préparation des questions).
Chaque décision porte `nature` (`classer`, `exclure`, `inclure`, `bon_commande`), `cible`
(`cle_seance`, ou identifiant de brouillon pour `bon_commande` et `inclure` d'une facture),
`confiance` (0 à 1), `source` (pièce et page, ou raisonnement court), `modele`, et selon la nature
`ligne` (classer), `raison` (exclure) ou `bon_commande` ; `commentaire` est facultatif.

Refus (Décidé, F-61) :
- **le fichier entier** (`FichierRefuse`, rien n'est écrit) : version de format inconnue, JSON qui
  n'a pas la forme attendue, champ inconnu, clé de montant, taux, prix, total, heures ou numéro de
  facture (où qu'elle soit), confiance absente ou hors de [0, 1], source ou modèle absents, mois,
  entité ou préparation qui ne sont pas ceux de la préparation courante ;
- **une décision** (`Examen.refusees`) : ligne absente du MASTER, cible absente de la préparation,
  même cible deux fois dans le fichier, ou tout refus de `decisions.controler_decision` ; une seule
  décision refusée suffit pour que rien ne soit appliqué (le fichier est à corriger, puis à relancer).
Une décision valide de confiance < `SEUIL_CONFIANCE` n'est jamais appliquée : elle est rendue « à
demander à Adrian » (`Examen.a_demander`). Une nature lui revient toujours, quelle que soit la
confiance (décision d'Adrian du 10/12/2026) : `inclure` qui vise une facture (levée du blocage
« période déjà facturée hors outil »). Un `bon_commande` suit le seuil : la référence est vérifiée
dans les mails avant d'être proposée (décision du 10/12/2026, 20 h 18).

Rejeu (`exporter`) : les décisions actives du journal du mois, au format du fichier de décisions ;
appliquées à une copie préparée sur les mêmes données, elles redonnent le même mois. Une décision
saisie par Adrian y vaut `modele` « humain », `confiance` 1.
"""

from __future__ import annotations

import json
import math
import re
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

from facturation import chemins
from facturation import decisions as D

if TYPE_CHECKING:
    from facturation.config import Profil
    from facturation.master import Master
    from facturation.preparation import Preparation

VERSION_FORMAT = 1
SEUIL_CONFIANCE = 0.90
PREFIXE_TARIF = "tarif:"
PREFIXE_CORRESPONDANCE = "correspondance:"
NATURES_FICHIER = (D.CLASSER, D.EXCLURE, D.INCLURE, D.BON_COMMANDE)
MODELE_HUMAIN = "humain"

# `non_rejouables` : écrit par `exporter`, ignoré à la relecture.
_CHAMPS_FICHIER = frozenset({"version_format", "mois", "entite", "preparation", "decisions", "non_rejouables"})
_CHAMPS_COMMUNS = frozenset({"nature", "cible", "confiance", "source", "modele", "commentaire"})
_CHAMPS_PROPRES = {D.CLASSER: {"ligne"}, D.EXCLURE: {"raison"}, D.INCLURE: set(), D.BON_COMMANDE: {"bon_commande"}}
_CHAMPS_SOURCE = frozenset({"piece", "page", "raisonnement"})
# Clés refusées partout : un LLM ne porte jamais de montant, de taux, d'heures ni de numéro de facture.
_MOTS_INTERDITS = ("montant", "taux", "prix", "total", "numero", "facture", "tarif", "heure", "valeur", "quantite",
                   "amount", "price", "rate", "hour", "invoice", "number", "somme", "euro")
_JETONS_INTERDITS = frozenset({"ht", "ttc", "tva", "n", "no", "num", "qty", "eur"})
_COLONNES_VALEURS = ("ecole", "module", "promotion", "cle_tarif", "mode_heures", "valeur")


class FichierRefuse(ValueError):
    """Fichier de décisions refusé en entier ; rien n'est écrit. `motifs` : un motif par défaut."""

    def __init__(self, motifs: list[str]):
        self.motifs = list(motifs)
        super().__init__("Fichier de décisions refusé, rien n'est écrit : " + " ; ".join(self.motifs))


class ApplicationInterrompue(RuntimeError):
    """Une écriture a échoué en cours d'application : `appliquees` sont au journal, pas les suivantes."""

    def __init__(self, appliquees: list[D.Decision], cause: BaseException):
        self.appliquees = appliquees
        super().__init__(f"{cause} ({len(appliquees)} décision(s) déjà appliquée(s), les suivantes ne le sont pas)")


# ──────────────────────────────────────────────────────────────────────
# Lignes candidates du MASTER
# ──────────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Candidat:
    """Une ligne existante du MASTER qu'une décision `classer` peut désigner par sa clé."""

    cle: str
    onglet: str                  # « Tarifs » ou « Correspondances »
    ecole: str
    module: str
    promotion: str
    cle_tarif: str
    mode_heures: str
    valeur: float | None
    regle: str = ""              # Correspondances : « Clé » de la règle
    type_cle: str = ""           # Correspondances : « Type de clé »

    def valeurs(self) -> dict[str, str]:
        """Valeurs de la décision `classer` (texte), comme les écrit `facturation classer`."""
        from facturation.commandes.classer import _valeur_texte

        return {"ecole": self.ecole, "module": self.module, "promotion": self.promotion, "cle_tarif": self.cle_tarif,
                "mode_heures": self.mode_heures, "valeur": _valeur_texte(self.valeur)}

    def en_json(self) -> dict[str, Any]:
        donnees: dict[str, Any] = {"onglet": self.onglet, "ecole": self.ecole, "module": self.module,
                                   "promotion": self.promotion, "cle_tarif": self.cle_tarif,
                                   "mode_heures": self.mode_heures}
        if self.valeur is not None:
            donnees["valeur"] = self.valeur
        if self.onglet == "Correspondances":
            donnees |= {"regle": self.regle, "type_cle": self.type_cle}
        return donnees


def _forme_cle(texte: Any) -> str:
    return unicodedata.normalize("NFC", "" if texte is None else str(texte)).strip()


def candidats(lu: "Master") -> dict[str, Candidat]:
    """Toutes les lignes du MASTER qu'une décision `classer` peut désigner, par clé stable.

    Mêmes filtres que `facturation classer` : une ligne de Tarifs au taux lisible (une fois par
    clé) ; une ligne de Correspondances dont l'école, la clé tarif (même école, taux lisible), le
    mode et la valeur seraient acceptés. Une clé déjà vue garde sa première ligne.
    """
    from facturation.commandes.classer import _mode_et_valeur, _taux_de, _texte, propositions_tarifs
    from facturation.sessions import code_ecole

    resultat: dict[str, Candidat] = {}
    for p in propositions_tarifs(lu):
        cle = _forme_cle(PREFIXE_TARIF + p.cle_tarif)
        resultat.setdefault(cle, Candidat(cle, "Tarifs", p.ecole, p.module, p.promotion, p.cle_tarif, p.mode_heures,
                                          p.valeur))
    for ligne in lu.correspondances:
        regle, type_cle = _texte(ligne.get("Clé")), D.forme_regle(ligne.get("Type de clé"))
        mode_valeur = _mode_et_valeur(ligne)
        cle_tarif = _texte(ligne.get("Clé tarif"))
        try:
            ecole = code_ecole(ligne.get("École"), lu.ecoles) or ""
        except ValueError:
            continue
        if not regle or mode_valeur is None or not ecole or _taux_de(cle_tarif, ecole, lu) is None:
            continue
        cle = _forme_cle(f"{PREFIXE_CORRESPONDANCE}{type_cle}|{regle}")
        resultat.setdefault(cle, Candidat(cle, "Correspondances", ecole, _texte(ligne.get("Module")),
                                          _texte(ligne.get("Promotion")), cle_tarif, mode_valeur[0], mode_valeur[1],
                                          regle, type_cle))
    return resultat


def _proches(seance, tous: Mapping[str, Candidat]) -> list[str]:
    """Clés des règles de Correspondances proches du créneau (comme `facturation classer`), puis des Tarifs."""
    from facturation.commandes.classer import PROCHES_MAX, SEUIL_PROXIMITE, _proximite

    notees = []
    for rang, c in enumerate(tous.values()):
        if c.onglet == "Correspondances":
            score = _proximite(seance, c.regle)
            if score >= SEUIL_PROXIMITE:
                notees.append((-score, rang, c.cle))
    proches = [cle for _, _, cle in sorted(notees)[:PROCHES_MAX]]
    return proches + [c.cle for c in tous.values() if c.onglet == "Tarifs"]


# ──────────────────────────────────────────────────────────────────────
# Questions du moteur
# ──────────────────────────────────────────────────────────────────────


def questions(preparation: "Preparation", lu: "Master", actives: list[D.Decision]) -> dict[str, Any]:
    """Questions du moteur pour la préparation courante (sans l'enveloppe `version_format`).

    `creneaux` : la file à classer, moins les créneaux déjà décidés depuis la préparation (listés
    dans `deja_decides`) ; `lignes` : toutes les lignes candidates, par clé ; `factures` : les
    brouillons, leurs blocages et leur bon de commande (cibles de `bon_commande` et `inclure`).
    """
    from facturation import preparation as prp
    from facturation.fichiers import masquer_secrets

    tous = candidats(lu)
    courts = {cle: court for court, cle in prp.numeros_courts(preparation).items()}
    decidees = {d.cible: d for d in actives if d.nature in (D.CLASSER, D.EXCLURE)}
    debut_mois, fin_mois = chemins.mois_valide(preparation.mois)
    creneaux, deja = [], []
    for a in preparation.a_classer:
        s = a.seance
        cle = chemins.cle_seance(s)
        if cle in decidees:
            d = decidees[cle]
            deja.append({"cle_seance": cle, "decision": d.id, "nature": d.nature})
            continue
        creneaux.append({
            "cle_seance": cle, "numero_court": courts.get(cle, ""), "date": s.date.isoformat(),
            "debut": s.debut.isoformat(), "fin": s.fin.isoformat(), "duree_h": s.duree_h,
            "intitule": masquer_secrets(s.intitule), "description": masquer_secrets(s.description or ""),
            "raison": a.raison, "hors_du_mois": not debut_mois <= s.date <= fin_mois,
            "candidats": _proches(s, tous),
        })
    factures = [{
        "identifiant": b.identifiant, "numero_court": courts.get(b.identifiant, ""), "ecole": b.ecole,
        "statut": b.statut, "contrat": b.contrat, "bon_commande": b.bon_commande,
        "blocages": list(b.blocages), "avertissements": list(b.avertissements),
    } for b in preparation.brouillons]
    return {
        "mois": preparation.mois, "preparation": preparation.prepare_le.isoformat(),
        "seuil_confiance": SEUIL_CONFIANCE, "natures": list(NATURES_FICHIER),
        "creneaux": creneaux, "deja_decides": deja, "factures": factures,
        "lignes": {cle: c.en_json() for cle, c in tous.items()},
    }


# ──────────────────────────────────────────────────────────────────────
# Lecture et contrôle de forme du fichier de décisions
# ──────────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class DecisionFichier:
    """Une décision du fichier, contrôlée dans sa forme (pas encore contre la préparation)."""

    rang: int                    # 1, 2… dans l'ordre du fichier
    nature: str
    cible: str
    confiance: float
    source: Any                  # texte, ou {piece, page, raisonnement}
    modele: str
    ligne: str = ""
    raison: str = ""
    bon_commande: str = ""
    commentaire: str = ""


@dataclass(frozen=True)
class Document:
    mois: str
    entite: str | None
    preparation: str | None
    decisions: tuple[DecisionFichier, ...]


def _sans_accents(texte: str) -> str:
    decompose = unicodedata.normalize("NFD", texte.casefold())
    return "".join(c for c in decompose if not unicodedata.combining(c))


def cle_interdite(cle: Any) -> bool:
    """Vrai pour une clé de montant, taux, prix, total, heures ou numéro de facture (accents, casse et
    séparateurs ignorés) : `montant_ht`, `Taux`, `prix`, `n_facture`, `numéro`, `total_ttc`…"""
    texte = _sans_accents(str(cle))
    if any(mot in texte for mot in _MOTS_INTERDITS):
        return True
    return any(jeton in _JETONS_INTERDITS for jeton in re.split(r"[^a-z0-9]+", texte) if jeton)


def _cles_interdites(valeur: Any, chemin: str) -> list[str]:
    """Chemins des clés interdites, à toute profondeur."""
    trouvees: list[str] = []
    if isinstance(valeur, dict):
        for cle, contenu in valeur.items():
            ici = f"{chemin}.{cle}" if chemin else str(cle)
            if cle_interdite(cle):
                trouvees.append(ici)
            trouvees += _cles_interdites(contenu, ici)
    elif isinstance(valeur, list):
        for i, contenu in enumerate(valeur):
            trouvees += _cles_interdites(contenu, f"{chemin}[{i}]")
    return trouvees


def _texte_requis(d: Mapping[str, Any], champ: str, ou: str, motifs: list[str]) -> str:
    valeur = d.get(champ)
    if not isinstance(valeur, str) or not valeur.strip():
        motifs.append(f"{ou} : « {champ} » absent ou vide (texte attendu)")
        return ""
    if "€" in valeur:
        motifs.append(f"{ou} : « {champ} » porte un montant (« € ») : un LLM n'écrit jamais de montant")
    return valeur.strip()


def _source(valeur: Any, ou: str, motifs: list[str]) -> Any:
    if isinstance(valeur, str) and valeur.strip():
        return valeur.strip()
    if isinstance(valeur, dict):
        inconnus = sorted(set(valeur) - _CHAMPS_SOURCE)
        if inconnus:
            motifs.append(f"{ou} : champ(s) inconnu(s) dans « source » : {', '.join(map(str, inconnus))} "
                          f"(attendu : {', '.join(sorted(_CHAMPS_SOURCE))})")
        page = valeur.get("page")
        if page is not None and (isinstance(page, bool) or not isinstance(page, (int, str))):
            motifs.append(f"{ou} : « source.page » doit être un entier ou un texte")
        if not any(isinstance(valeur.get(c), str) and valeur.get(c).strip() for c in ("piece", "raisonnement")):
            motifs.append(f"{ou} : « source » sans « piece » ni « raisonnement »")
        return {c: valeur[c] for c in ("piece", "page", "raisonnement") if valeur.get(c) not in (None, "")}
    motifs.append(f"{ou} : « source » absente (pièce et page, ou raisonnement court)")
    return None


def _confiance(valeur: Any, ou: str, motifs: list[str]) -> float:
    if isinstance(valeur, bool) or not isinstance(valeur, (int, float)) or not math.isfinite(valeur):
        motifs.append(f"{ou} : « confiance » absente ou qui n'est pas un nombre (0 à 1 attendu)")
        return 0.0
    if not 0 <= valeur <= 1:
        motifs.append(f"{ou} : « confiance » {valeur} hors de [0, 1]")
    return float(valeur)


def _decision_fichier(rang: int, d: Any, motifs: list[str]) -> DecisionFichier | None:
    ou = f"décision {rang}"
    if not isinstance(d, dict):
        motifs.append(f"{ou} : un objet JSON est attendu")
        return None
    nature = d.get("nature")
    if nature not in NATURES_FICHIER:
        motifs.append(f"{ou} : nature « {nature} » inconnue (attendu : {', '.join(NATURES_FICHIER)})")
        return None
    inconnus = sorted(set(d) - _CHAMPS_COMMUNS - _CHAMPS_PROPRES[nature])
    if inconnus:
        motifs.append(f"{ou} ({nature}) : champ(s) non admis : {', '.join(map(str, inconnus))}")
    propres = {champ: _texte_requis(d, champ, ou, motifs) for champ in sorted(_CHAMPS_PROPRES[nature])}
    commentaire = d.get("commentaire", "")
    if not isinstance(commentaire, str):
        motifs.append(f"{ou} : « commentaire » doit être un texte")
        commentaire = ""
    elif "€" in commentaire:
        motifs.append(f"{ou} : « commentaire » porte un montant (« € ») : un LLM n'écrit jamais de montant")
    return DecisionFichier(
        rang=rang, nature=nature, cible=_texte_requis(d, "cible", ou, motifs),
        confiance=_confiance(d.get("confiance"), ou, motifs), source=_source(d.get("source"), ou, motifs),
        modele=_texte_requis(d, "modele", ou, motifs), commentaire=commentaire.strip(), **propres,
    )


def lire_document(donnees: Any) -> Document:
    """Contrôle la forme d'un fichier de décisions (déjà lu en JSON).

    Raises:
        FichierRefuse: tous les défauts de forme trouvés, d'un coup (voir le docstring du module).
    """
    if not isinstance(donnees, dict):
        raise FichierRefuse(["un objet JSON est attendu à la racine du fichier"])
    version = donnees.get("version_format")
    if isinstance(version, bool) or version != VERSION_FORMAT:
        raise FichierRefuse([f"version de format {version!r} inconnue (attendu {VERSION_FORMAT})"])
    motifs = [f"clé interdite « {chemin} » : un LLM n'écrit jamais de montant, de taux, d'heures ni de numéro de "
              "facture ; il choisit une ligne existante du MASTER" for chemin in _cles_interdites(donnees, "")]
    inconnus = sorted(set(donnees) - _CHAMPS_FICHIER)
    if inconnus:
        motifs.append(f"champ(s) inconnu(s) à la racine : {', '.join(map(str, inconnus))}")
    mois = donnees.get("mois")
    try:
        chemins.mois_valide(str(mois))
    except ValueError:
        motifs.append(f"« mois » {mois!r} invalide (AAAA-MM attendu)")
    for champ in ("entite", "preparation"):
        if donnees.get(champ) is not None and not isinstance(donnees.get(champ), str):
            motifs.append(f"« {champ} » doit être un texte")
    liste = donnees.get("decisions")
    if not isinstance(liste, list):
        motifs.append("« decisions » absent (liste attendue)")
        liste = []
    lues = [_decision_fichier(rang, d, motifs) for rang, d in enumerate(liste, start=1)]
    if motifs:
        raise FichierRefuse(motifs)
    return Document(mois=str(mois), entite=donnees.get("entite"), preparation=donnees.get("preparation"),
                    decisions=tuple(d for d in lues if d is not None))


def lire_fichier(chemin: Path) -> Document:
    """`lire_document` sur un fichier JSON (UTF-8, BOM toléré).

    Raises:
        FichierRefuse: fichier illisible, JSON invalide, ou défaut de forme.
    """
    try:
        donnees = json.loads(Path(chemin).read_text(encoding="utf-8-sig"))
    except OSError as exc:
        raise FichierRefuse([f"impossible de lire {chemin} : {exc.strerror or exc}"]) from exc
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise FichierRefuse([f"{chemin} n'est pas un JSON lisible ({exc})"]) from exc
    return lire_document(donnees)


# ──────────────────────────────────────────────────────────────────────
# Examen contre la préparation, puis application
# ──────────────────────────────────────────────────────────────────────


@dataclass
class Examen:
    """Résultat de l'examen : rien n'est écrit tant qu'`appliquer` n'est pas appelé."""

    a_appliquer: list[tuple[DecisionFichier, D.Decision]] = field(default_factory=list)
    a_demander: list[tuple[DecisionFichier, D.Decision]] = field(default_factory=list)
    refusees: list[tuple[DecisionFichier, str]] = field(default_factory=list)


def _valeurs(d: DecisionFichier, tous: Mapping[str, Candidat]) -> dict[str, str]:
    if d.nature == D.CLASSER:
        candidat = tous.get(_forme_cle(d.ligne))
        if candidat is None:
            raise ValueError(
                f"ligne « {d.ligne} » absente du MASTER (ni Tarifs ni Correspondances, ou ligne refusée par les "
                "contrôles de `facturation classer`) : choisissez une clé parmi « lignes » des questions"
            )
        return candidat.valeurs()
    if d.nature == D.EXCLURE:
        return {"raison": d.raison}
    if d.nature == D.BON_COMMANDE:
        return {"bon_commande": d.bon_commande}
    return {}


def examiner(profil: "Profil", document: Document, preparation: "Preparation", lu: "Master", *,
             maintenant: datetime, poste: str) -> Examen:
    """Examine chaque décision contre la préparation courante et le MASTER, sans rien écrire.

    Raises:
        FichierRefuse: mois, entité ou préparation du fichier qui ne sont pas ceux de la préparation.
    """
    motifs = []
    if document.mois != preparation.mois:
        motifs.append(f"décisions du mois {document.mois}, alors que la préparation est celle de {preparation.mois}")
    if document.entite is not None and document.entite != profil.entite:
        motifs.append(f"entité « {document.entite} », alors que le profil est celui de « {profil.entite} » (ADR001)")
    if document.preparation is not None and document.preparation != preparation.prepare_le.isoformat():
        motifs.append(f"questions de la préparation du {document.preparation}, alors que la préparation courante est "
                      f"celle du {preparation.prepare_le.isoformat()} : relancez `facturation classer --mois "
                      f"{preparation.mois} --json`, puis refaites les décisions")
    if motifs:
        raise FichierRefuse(motifs)
    tous = candidats(lu)
    factures = {b.identifiant for b in preparation.brouillons}
    examen = Examen()
    vues: set[str] = set()
    for d in document.decisions:
        if d.cible in vues:
            examen.refusees.append((d, f"cible « {d.cible} » déjà visée par une autre décision du fichier"))
            continue
        vues.add(d.cible)
        try:
            valeurs = _valeurs(d, tous)
            decision = D.nouvelle_decision(d.nature, d.cible, valeurs, mois=preparation.mois, maintenant=maintenant,
                                           poste=poste)
            decision = replace(decision, commentaire=d.commentaire, source=d.source, confiance=d.confiance,
                               modele=d.modele, ligne=_forme_cle(d.ligne))
            D.controler_decision(profil, decision, preparation=preparation)
        except ValueError as exc:
            examen.refusees.append((d, str(exc)))
            continue
        autonome = d.confiance >= SEUIL_CONFIANCE and not toujours_a_adrian(d, factures)
        (examen.a_appliquer if autonome else examen.a_demander).append((d, decision))
    return examen


def toujours_a_adrian(d: "DecisionFichier", factures: set[str]) -> bool:
    """Vrai pour une décision qu'Adrian tranche toujours lui-même, quelle que soit la confiance
    (10/12/2026) : `inclure` qui vise une facture (`factures` : identifiants des brouillons de la
    préparation). Un bon de commande suit le seuil comme le reste : Claude le vérifie dans les
    mails et l'applique seul s'il est confirmé (décision d'Adrian du 10/12/2026, 20 h 18)."""
    return d.nature == D.INCLURE and d.cible in factures


def appliquer(profil: "Profil", examen: Examen, preparation: "Preparation") -> list[D.Decision]:
    """Enregistre les décisions `a_appliquer` (jamais `a_demander`) au journal du mois, une à une.

    Refuse d'écrire quoi que ce soit s'il reste une décision refusée.

    Raises:
        ValueError: l'examen porte une décision refusée ; rien n'est écrit.
        ApplicationInterrompue: une écriture a échoué ; les décisions d'avant sont au journal.
    """
    if examen.refusees:
        raise ValueError(f"{len(examen.refusees)} décision(s) refusée(s) : rien n'est appliqué")
    appliquees: list[D.Decision] = []
    for _, decision in examen.a_appliquer:
        try:
            D.enregistrer_decision(profil, decision, preparation=preparation)
        except Exception as exc:  # noqa: BLE001 — dire ce qui est déjà écrit, puis relever
            raise ApplicationInterrompue(appliquees, exc) from exc
        appliquees.append(decision)
    return appliquees


# ──────────────────────────────────────────────────────────────────────
# Rejeu : le journal du mois au format du fichier de décisions
# ──────────────────────────────────────────────────────────────────────


def _ligne_de(d: D.Decision, tous: Mapping[str, Candidat]) -> str | None:
    """Clé de la ligne d'une décision `classer` : la sienne si elle existe encore, sinon la première
    ligne candidate aux mêmes valeurs (une ligne de Tarifs d'abord) ; None si aucune."""
    if d.ligne and _forme_cle(d.ligne) in tous and tous[_forme_cle(d.ligne)].valeurs() == _sept(d.valeurs):
        return _forme_cle(d.ligne)
    voulues = _sept(d.valeurs)
    return next((c.cle for c in tous.values() if c.valeurs() == voulues), None)


def _sept(valeurs: Mapping[str, str]) -> dict[str, str]:
    """Les valeurs d'une décision `classer`, ramenées à la forme de `Candidat.valeurs`."""
    forme = {k: str(valeurs.get(k, "") or "").strip() for k in _COLONNES_VALEURS}
    forme["mode_heures"] = forme["mode_heures"] or "agenda"
    return forme


def exporter(profil: "Profil", mois: str, lu: "Master") -> dict[str, Any]:
    """Décisions actives du journal du mois au format du fichier de décisions (sans l'enveloppe
    `version_format`), plus `non_rejouables` : celles dont la ligne n'existe plus dans le MASTER."""
    tous = candidats(lu)
    decisions, non_rejouables = [], []
    for d in D.decisions_actives(profil, mois):
        if d.nature not in NATURES_FICHIER:
            continue
        sortie: dict[str, Any] = {
            "nature": d.nature, "cible": d.cible,
            "confiance": d.confiance if d.confiance is not None else 1.0,
            "source": d.source or {"raisonnement": f"décision {d.id} saisie par Adrian le {d.horodatage:%d/%m/%Y}"},
            "modele": d.modele or MODELE_HUMAIN,
        }
        if d.commentaire:
            sortie["commentaire"] = d.commentaire
        if d.nature == D.CLASSER:
            ligne = _ligne_de(d, tous)
            if ligne is None:
                non_rejouables.append({"decision": d.id, "cible": d.cible,
                                       "motif": "aucune ligne du MASTER ne porte plus ses valeurs"})
                continue
            sortie["ligne"] = ligne
        elif d.nature == D.EXCLURE:
            sortie["raison"] = d.valeurs.get("raison", "")
        elif d.nature == D.BON_COMMANDE:
            sortie["bon_commande"] = d.valeurs.get("bon_commande", "")
        decisions.append(sortie)
    return {"mois": mois, "entite": profil.entite, "decisions": decisions, "non_rejouables": non_rejouables}
