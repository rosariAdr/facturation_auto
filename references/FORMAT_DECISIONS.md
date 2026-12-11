# Sorties JSON et fichier de décisions (F-61)

Architecture hybride (ADR040) : **le code calcule, le LLM fait la jonction**. Le LLM (Claude d'abord, tout modèle ensuite) lit les questions du moteur et répond par un fichier de décisions. Il choisit **uniquement parmi des lignes existantes du MASTER**. Il n'écrit jamais un montant, un taux, des heures ni un numéro de facture. Une décision de confiance ≥ 0,90 s'applique seule ; en dessous, elle est rendue « à demander à Adrian ».

Toutes les données de cette page sont fictives.

## 1. Version du format

| Élément | Valeur |
|---|---|
| `version_format` des sorties `--json` | `1` (`facturation.sorties_json.VERSION_FORMAT`) |
| `version_format` du fichier de décisions | `1` (`facturation.fichier_decisions.VERSION_FORMAT`) |
| Seuil de confiance | `0.90` (`fichier_decisions.SEUIL_CONFIANCE`), atteint à 0,90 compris |

Un changement incompatible augmente la version. Un fichier d'une autre version est refusé en entier. Un champ ajouté à une sortie ne change pas la version : le lecteur ignore les champs qu'il ne connaît pas.

## 2. Sorties `--json` des commandes de lecture

Sans `--json`, l'affichage ne change pas. Avec `--json`, la commande écrit un seul objet JSON (UTF-8) sur la sortie standard. Elle écrit les mêmes fichiers et rend le même code qu'en mode texte.

Enveloppe commune :

| Champ | Contenu |
|---|---|
| `version_format` | `1` |
| `commande` | `preparer`, `apercu`, `classer`, `registre`, `signalements`, `decisions`, `brouillons`, `taux` |
| `entite` | entité du profil |
| `code` | code de retour de la commande (0, 3, 4, 1…) |
| `erreur` | seulement en cas d'erreur : le message, écrit aussi sur la sortie d'erreur |

Conventions : dates et horodatages en ISO 8601, montants en texte décimal (`"111.06"`), heures et taux en nombres. Toute adresse est masquée (`<adresse masquée>`).

| Commande | Champs propres |
|---|---|
| `preparer --json`, `apercu --json` | `mois`, `prepare_le`, `dossier`, `a_faire` (lignes de « À FAIRE »), `brouillons` (identifiant, `numero_court`, école, statut, état de validation, période, contrat, bon de commande, échéance, numéro probable, totaux, empreinte, blocages, avertissements, `lignes`), `a_classer`, `deja_facturees`, `exclues`, `ecoles_sans_regle`, `ecoles_non_preparees`, `deja_emises` |
| `classer --json` | les **questions du moteur** (§ 3) ; aucune question posée, rien n'est écrit |
| `registre --json` | `vue: "tableau"`, `aujourd_hui`, `filtres`, `factures` (une par ligne, avec `cle`, `entite`, `empreinte` de la ligne Notion (§ 10), `statut`, `retard_jours`, `anomalies`), `echues`, `anomalies` ; avec `--trous` : `vue: "trous"`, `trous`, `registre_vide` ; avec `--notion` : `vue: "notion"` (§ 10) |
| `signalements --json` | `ouverts`, `tous`, `signalements` (état, suite, commentaire, description, puis les champs du signalement) |
| `brouillons --json` | brouillons de mail des factures, ou relances (§ 7) |
| `taux --json` | taux de l'onglet `Tarifs` du MASTER (§ 9) |

## 3. Questions du moteur (`facturation classer --json`)

```json
{
  "version_format": 1,
  "commande": "classer",
  "entite": "ROSARI",
  "code": 0,
  "mois": "2026-12",
  "preparation": "2026-12-20T16:00:00+01:00",
  "seuil_confiance": 0.9,
  "natures": ["classer", "exclure", "inclure", "bon_commande"],
  "creneaux": [
    {
      "cle_seance": "inconnu-1@2026-12-11T13:00+0100",
      "numero_court": "S4",
      "date": "2026-12-11",
      "debut": "2026-12-11T13:00:00+01:00",
      "fin": "2026-12-11T14:00:00+01:00",
      "duree_h": 1.0,
      "intitule": "Réunion pédagogique",
      "description": "",
      "raison": "non reconnue",
      "hors_du_mois": false,
      "candidats": ["tarif:ABC|Statistiques|M1", "tarif:ECO|Économie|L3"]
    }
  ],
  "deja_decides": [],
  "factures": [
    {"identifiant": "ABC-2026-12", "numero_court": "F1", "ecole": "ABC", "statut": "prêt",
     "contrat": null, "bon_commande": null, "blocages": [], "avertissements": []}
  ],
  "lignes": {
    "tarif:ABC|Statistiques|M1": {"onglet": "Tarifs", "ecole": "ABC", "module": "Statistiques",
                                   "promotion": "M1", "cle_tarif": "ABC|Statistiques|M1", "mode_heures": "agenda"},
    "correspondance:exact|Économie L3": {"onglet": "Correspondances", "ecole": "ECO", "module": "Économie",
                                          "promotion": "L3", "cle_tarif": "ECO|Économie|L3",
                                          "mode_heures": "agenda", "regle": "Économie L3", "type_cle": "exact"}
  }
}
```

- `cle_seance` (`<uid>@<début>`) est la clé stable d'un créneau. Le numéro court (`S4`) change d'une préparation à l'autre : il sert à l'affichage, jamais de cible.
- **Clé stable d'une ligne du MASTER** :
  - `tarif:<CODE>|<module>|<classe>` désigne une ligne de `Tarifs` au taux lisible ;
  - `correspondance:<type>|<clé>` désigne une ligne valide de `Correspondances`.

  Ce sont les lignes que propose `facturation classer`, avec les mêmes filtres. La clé reste la même tant que la ligne ne change pas dans le MASTER.
- `candidats` d'un créneau : d'abord les règles proches de `Correspondances` (au plus 5), puis toutes les lignes de `Tarifs`. `lignes` liste toutes les lignes que le fichier de décisions peut désigner.
- Décidé : les lignes candidates ne montrent pas le taux, dont le LLM n'a pas besoin pour choisir.
- `deja_decides` liste les créneaux déjà classés ou exclus depuis la préparation. Ils ne sont pas reproposés.

## 4. Fichier de décisions

```json
{
  "version_format": 1,
  "mois": "2026-12",
  "entite": "ROSARI",
  "preparation": "2026-12-20T16:00:00+01:00",
  "decisions": [
    {
      "nature": "classer",
      "cible": "inconnu-1@2026-12-11T13:00+0100",
      "ligne": "tarif:ABC|Statistiques|M1",
      "confiance": 0.95,
      "source": {"piece": "agenda", "page": 1, "raisonnement": "réunion de l'équipe du module de statistiques"},
      "modele": "modele-fictif-1"
    },
    {
      "nature": "exclure",
      "cible": "inconnu-2@2026-12-18T15:00+0100",
      "raison": "jury non facturé (convention fictive)",
      "confiance": 0.92,
      "source": "convention fictive, article 3",
      "modele": "modele-fictif-1"
    },
    {
      "nature": "bon_commande",
      "cible": "ABC-2026-12",
      "bon_commande": "BC-FICTIF-0001",
      "confiance": 0.6,
      "source": {"piece": "bon_de_commande_fictif.pdf", "page": 1},
      "modele": "modele-fictif-1",
      "commentaire": "référence peu lisible"
    }
  ]
}
```

Champs de la racine : `version_format` et `mois` sont obligatoires. `entite` est facultatif ; s'il est donné, ce doit être l'entité du profil. `preparation` est facultatif ; s'il est donné, ce doit être l'horodatage de la préparation courante, sinon les questions sont périmées. `non_rejouables` est écrit par l'export et ignoré à la relecture.

Champs d'une décision :

| Champ | Obligatoire | Contenu |
|---|---|---|
| `nature` | oui | `classer`, `exclure`, `inclure`, `bon_commande` |
| `cible` | oui | `cle_seance` ; identifiant de brouillon pour `bon_commande` et pour `inclure` d'une facture |
| `ligne` | `classer` seulement | clé d'une ligne du MASTER (§ 3) |
| `raison` | `exclure` seulement | pourquoi la séance n'est pas facturée |
| `bon_commande` | `bon_commande` seulement | référence lue sur la pièce |
| `confiance` | oui | nombre de 0 à 1 |
| `source` | oui | texte court, ou `{"piece", "page", "raisonnement"}` avec au moins `piece` ou `raisonnement` |
| `modele` | oui | modèle qui a décidé |
| `commentaire` | non | texte libre |

Tout autre champ est refusé.

### Ce que le moteur refuse

**Le fichier entier** est refusé (code 1, rien n'est écrit, tous les motifs sont listés) quand :
- la version de format est inconnue ;
- le JSON n'a pas la forme attendue, ou porte un champ non admis ;
- une **clé de montant, de taux, de prix, de total, d'heures ou de numéro de facture** apparaît, à n'importe quelle profondeur, y compris dans `source` : `montant`, `taux`, `prix`, `total_ht`, `n_facture`, `numéro`, `heures`… ;
- un « € » figure dans une raison, une référence ou un commentaire ;
- une confiance est absente ou hors de [0, 1] ;
- une source ou un modèle manque ;
- le mois, l'entité ou la préparation ne sont pas ceux de la préparation courante.

**Une décision** est refusée quand :
- sa **ligne est absente du MASTER** ;
- sa cible est absente de la préparation ;
- sa cible est déjà visée par une autre décision du fichier ;
- les contrôles de `facturation corriger` la refusent : séance déjà facturée, déjà classée ou exclue, hors période, décision sans effet…

Une seule décision refusée suffit : rien n'est appliqué. Le fichier est à corriger, puis à relancer.

**À demander à Adrian** : une décision valide de confiance < 0,90 n'est jamais appliquée, même avec `--oui`. La commande la liste et rend le code 4. Une décision revient toujours à Adrian, quelle que soit la confiance (10/12/2026) : `inclure` qui vise une facture (levée du blocage « période déjà facturée hors outil »). Un `bon_commande` suit le seuil : la référence est vérifiée dans les mails avant d'être proposée, et appliquée seule à 0,90 ou plus (décision d'Adrian du 10/12/2026, 20 h 18).

## 5. Appliquer : `facturation decisions appliquer`

```bash
facturation classer --mois 2026-12 --json > questions.json                    # questions pour le LLM
facturation decisions appliquer decisions.json --dry-run                       # aperçu, rien n'est écrit
facturation decisions appliquer decisions.json                                 # aperçu, puis « oui »
facturation decisions appliquer decisions.json --oui --json                    # pilote : sans question, rapport JSON
facturation preparer --mois 2026-12                                            # aperçus à jour
```

| Code | Sens |
|---|---|
| 0 | tout est appliqué (ou applicable, avec `--dry-run`) |
| 4 | des décisions sont à demander à Adrian ; les autres sont appliquées (sauf `--dry-run`) |
| 1 | fichier ou décision refusés, réponse autre que « oui », ou erreur : rien n'est écrit |
| 2 | erreur d'usage, par exemple `--json` sans `--dry-run` ni `--oui` |

Le rapport `--json` contient `action`, `fichier`, `mois`, `dry_run`, `seuil_confiance`, `a_appliquer`, `a_demander`, `refusees` (avec `motif`), `appliquees` (ids) et, en cas de refus du fichier, `motifs`.

La commande n'écrit **rien dans le MASTER** ni dans un classeur d'école. Chaque décision appliquée devient un événement `decision` du journal du mois (`_sorties/<AAAA-MM>/journal.jsonl`). Ses `valeurs` sont tirées de la ligne choisie, comme pour `facturation classer`. Il porte aussi ces champs facultatifs (`journal.FACULTATIFS`) :

```json
{"v": 1, "type": "decision", "mois": "2026-12", "id": "5beb3b6b2a19", "nature": "classer",
 "cible": "inconnu-1@2026-12-11T13:00+0100",
 "valeurs": {"ecole": "ABC", "module": "Statistiques", "promotion": "M1", "cle_tarif": "ABC|Statistiques|M1",
             "mode_heures": "agenda", "valeur": ""},
 "commentaire": "", "source": {"piece": "agenda", "page": 1}, "confiance": 0.95,
 "modele": "modele-fictif-1", "ligne": "tarif:ABC|Statistiques|M1"}
```

Les décisions saisies par Adrian (`classer`, `corriger`) et les journaux d'avant F-61 n'ont pas ces champs. Ils restent lisibles tels quels, et la version `v` du journal ne change pas.

Une décision s'annule comme les autres : `facturation corriger --mois 2026-12 --annuler <id>`.

Décidé : `decisions appliquer` ne garde pas de règle dans `Correspondances` (`garder_regle`). Une règle reste à garder par `facturation classer`, avec la confirmation d'Adrian.

## 6. Rejouer un mois : `facturation decisions journal`

```bash
facturation decisions journal --mois 2026-12 > rejeu.json
facturation decisions appliquer rejeu.json --oui      # sur une copie préparée sur les mêmes données
```

L'export suit le format du fichier de décisions (§ 4). Il reprend les décisions actives du mois, sans les décisions annulées. Une décision saisie par Adrian y vaut `modele: "humain"` et `confiance: 1`. Sa ligne est retrouvée parmi les lignes candidates de mêmes valeurs, `Tarifs` d'abord. Une décision dont aucune ligne ne porte plus les valeurs est listée dans `non_rejouables`, et la commande rend 1. Appliqué à une copie préparée sur le même agenda et le même MASTER, l'export redonne les mêmes brouillons, avec les mêmes empreintes (test T-FDL-05).

## 7. Brouillons de mail : `facturation brouillons` (F-32, F-66)

Le moteur ne parle pas à Gmail (ADR040). Il **prépare** les brouillons ; le LLM (Claude, avec le connecteur Gmail) les crée dans la boîte de l'utilisateur, **en brouillon seulement** (ADR037) : rien n'est jamais envoyé. La commande n'écrit rien dans le MASTER ; elle écrit le même document que `--json` dans `_sorties/<AAAA-MM>/brouillons.json` (factures) ou `_sorties/<AAAA-MM>/relances.json` (relances).

```bash
facturation brouillons --mois 2026-12 --json        # un brouillon par facture émise pas encore envoyée
facturation brouillons --relances --json            # relances des factures échues depuis 30 ou 45 jours
```

**Factures** (sans `--relances`) : une entrée par facture émise du mois (pièce d'émission finale) qui n'est pas encore notée envoyée au registre `Factures` (date d'envoi, date de paiement, statut « envoyée », « payée » ou « abandonnée »). `--mois` vaut par défaut le mois que traiterait `emettre`.

**Relances** (`--relances`) : une entrée par facture du registre envoyée (date d'envoi), non payée, non abandonnée, dont l'échéance est dépassée d'au moins **30 jours (niveau 1)** ou **45 jours (niveau 2)** au jour de la commande. Tout le registre est examiné. Décidé : `--mois` (défaut : le mois du jour) ne choisit que le dossier de `relances.json` ; une relance part toujours par mail au contact de l'école, quel que soit le canal de dépôt de la facture.

Champs propres, après l'enveloppe (§ 2) :

| Champ | Contenu |
|---|---|
| `vue` | `factures` ou `relances` |
| `mois` | mois traité (dossier du fichier) |
| `aujourd_hui` | date du jour, qui fixe le retard des relances |
| `envoye` | toujours `false` |
| `message` | « Rien n'a été envoyé : ces brouillons sont à créer dans Gmail (brouillons seulement), puis à relire et envoyer vous-même. » |
| `fichier` | chemin du fichier écrit |
| `brouillons` | une entrée par brouillon (ci-dessous) |

Chaque entrée de `brouillons` :

| Champ | Contenu |
|---|---|
| `type` | `facture` ou `relance` |
| `n_facture`, `ecole`, `ecole_label` | N°, code et libellé de l'école (onglet `Écoles`) |
| `statut` | `pret` : à créer dans Gmail ; `bloque` : ne pas créer, voir `raison` ; `pas_de_mail` : la facture se dépose ailleurs, voir `raison` |
| `raison` | blocage (adresse absente ou illisible, PDF disparu ou changé depuis l'émission, règles illisibles), ou consigne « pas de mail : déposer sur <canal> » |
| `destinataires` | adresses de la colonne « Email contact » de l'onglet `Écoles` (ADR037 D6), séparées au MASTER par « ; » ou « , » ; vide sauf si `statut` vaut `pret`. **Aucune adresse n'est inventée ni complétée** |
| `objet`, `corps` | texte du mail, tiré du gabarit (ci-dessous) |
| `pieces_jointes` | chemin du PDF émis, à joindre ; vide si le PDF n'est pas retrouvé (relance : avertissement) |
| `canal` | « Canal d'envoi » de la règle de l'école (`Règles_facturation`), tel qu'écrit ; vide ou « mail », « email », « e-mail », « courriel » = par mail (Décidé : vide vaut mail, avec un avertissement) |
| `pieces_demandees` | « Pièces jointes » de la règle (ex. `PDF + récapitulatif`) : ce que l'école demande, à joindre à la main au-delà du PDF |
| `montant`, `echeance`, `periode` | total HT (texte décimal), échéance (ISO), période (« décembre 2026 », ou la période du registre pour une relance) |
| `niveau`, `jours_retard` | relance seulement : 1 ou 2, jours écoulés depuis l'échéance ; `null` pour une facture |
| `avertissements` | points à vérifier qui ne bloquent pas |

Le LLM ne crée un brouillon que pour une entrée `pret`, avec exactement ces destinataires, cet objet, ce corps et ces pièces jointes ; il n'en change ni le montant ni l'échéance (ADR040).

**Gabarits.** Le profil (hors dépôt) peut porter une section facultative :

```toml
[mails]
objet_facture = "Facture {numero} — {mois}"
corps_facture = "Bonjour,\n\nVeuillez trouver ci-joint la facture {numero}…"
objet_relance = "Relance {niveau} — facture {numero}"
corps_relance = "Bonjour,\n\nLa facture {numero}, échue le {echeance} ({jours_retard} jours)…"
```

Variables : `{numero}`, `{ecole}` (libellé), `{mois}`, `{montant}` (« 1 234,56 € »), `{echeance}` (JJ/MM/AAAA) ; pour les relances, en plus `{niveau}` et `{jours_retard}`. Une autre variable, ou une accolade mal fermée, rend le profil invalide au chargement (écrire `{{` et `}}` pour une accolade). Sans gabarit au profil, des textes neutres par défaut servent (`facturation.brouillons.GABARITS_DEFAUT`, un par niveau de relance).

Codes : 0 si chaque brouillon est `pret` ou `pas_de_mail` ; 3 si l'un est `bloque` ; 1 en cas d'erreur (profil, MASTER ou registre illisible : on ne saurait pas quelles factures sont déjà envoyées).

## 8. Rejeu des mois passés : `facturation rejouer` (F-64)

```bash
facturation rejouer figer --mois 2026-11 [--remplacer] [--json]
facturation rejouer --mois 2026-11 [--decisions decisions.json] [--fichier agenda.ics] [--garder-copie] [--json]
```

Attendus et rapports vivent à côté des données, hors du dépôt : `<racine>/<ENTITE>/_recette/attendus/<AAAA-MM>.json` et `<racine>/<ENTITE>/_recette/rapports/<AAAA-MM>_<AAAAMMJJ-HHMMSS>.json`. Aucun IBAN, BIC ni SIRET n'y figure ; les chaînes passent par le masquage des sorties `--json`.

**Attendus** (`format` 1) : `entite`, `mois`, `fige_le`, `version_outil`, `ignorees` (N° abandonnés ou restés « en émission », avec leur statut) et `factures`, une entrée par facture émise du mois :

| Champ | Contenu |
|---|---|
| `n_facture`, `ecole` | N° (forme de comparaison du registre) et code de l'école |
| `identifiant` | identifiant du brouillon émis (pièce d'émission), ou `null` pour une facture d'avant l'outil |
| `contrat`, `bon_commande` | n° de contrat (registre, sinon pièce) et bon de commande (pièce), ou `null` |
| `periode`, `date_emission`, `echeance` | période du registre, dates ISO |
| `total_ht` | texte décimal au centime (registre, sinon somme de `Sessions`, sinon pièce) |
| `sources` | `Factures`, `Sessions`, `pièce d'émission` : d'où viennent les valeurs |
| `seances` | `date`, `debut`, `fin` (HH:MM ou `null`), `heures` (facturées), `taux`, `montant`, `libelle`, `promotion`, `intitule` |
| `non_rejouable` | facultatif : `séances hors du mois` quand toutes les séances de la facture sont hors du mois, sinon `null` ; absent des attendus figés avant ce champ, qui restent lus tels quels (le rejeu reclasse alors d'après les dates) |

Les factures du mois sont celles du registre dont la période désigne le mois, celles des pièces d'émission du mois et les N° de `Sessions` absents du registre dont la période (sinon toutes les dates de séance) désigne le mois.

**Rapport** (`format` 1, et sortie `--json` dans l'enveloppe du § 2 avec `action`) : `mois`, `rejoue_le`, `attendus`, `fige_le`, `identique`, `nb_ecarts`, `nb_infos`, `seances_reconnues` et `seances_rejouables` (le compteur du mois, affiché aussi par le résumé : « Séances reconnues : x / y »), `factures` (par N° : `brouillon`, `numero_probable`, `total_attendu`, `total_rejoue`, `seances_attendues` (celles du mois seulement), `seances_rejouees`, `seances_hors_du_mois`, `seances_reconnues`, `rejouable`, `motif_non_rejouable`, `statut` « identique », « écarts », « sans brouillon » ou « non rejouable »), `bons_repris` (N° → référence reprise de la facture émise), `ecarts`, `retraits_dans_la_copie`, `decisions` (fichier, nombre appliqué, décisions à demander), `copie`, `avertissements`, `valide_ou_emis` (toujours `false`).

Chaque écart : `nature`, `gravite` (`écart`, qui fait rendre 5, ou `info`), `detail`, `n_facture`, `ecole`, `brouillon`, `attendu`, `obtenu`, `cause_probable`. Natures : `séance manquante`, `séance en trop`, `séance non reconnue` (restée dans la file à classer), `heures`, `taux`, `total`, `numéro`, `échéance`, `contrat`, `bon de commande`, `blocage`, `école sans brouillon`, `brouillon sans facture` ; en `info` seulement : `libellé`, `créneau à classer` (créneau du mois sans facture attendue), `numéro` quand la série a avancé depuis par des factures postérieures ou que le brouillon est bloqué, et les limites du rejeu ci-dessous.

**Limites du rejeu** (correctif du 11/12/2026, après le premier rejeu sur les vraies données) : ce ne sont pas des défauts de facturation, donc des `info`, jamais des écarts.

| Nature | Quand | Effet |
|---|---|---|
| `bon de commande repris` | la copie n'a aucune décision `bon_commande` active pour le brouillon et la facture émise appariée porte une référence | le rejeu ajoute à la copie seulement une décision `bon_commande` au format d'un fichier de décisions (§ 1 : source « facture émise <N°> », `modele` « rejeu », confiance 1), par le chemin de `decisions appliquer --oui`, puis relance la préparation. Une référence fournie par `--decisions` (ou gardée au journal du mois) prime : différente de la facture émise, elle reste un écart `bon de commande` |
| `non rejouable` | toutes les séances de la facture sont hors du mois rejoué : hors du mois civil et hors des périodes des lignes de l'école (`Règles_facturation`) | facture non comparée, `statut` « non rejouable » ; ses séances ne comptent pas dans le compteur |
| `séance hors du mois` | une partie seulement des séances est hors du mois | seules les séances du mois sont comparées ; le total attendu devient la somme de leurs montants (une `info` `total` si un montant manque) |
| `école hors du lot ou reportée` | `Statut lot` autre que `Lot 1` dans `Règles_facturation` au moment du rejeu (ligne du contrat de la facture, sinon toutes les lignes de l'école) | facture faite hors outil, non comparée, `statut` « non rejouable » |
| `journée découpée autrement` | un jour donné, la facture émise et l'agenda n'ont pas le même nombre de créneaux (une ligne « journée » face à deux créneaux, ou l'inverse), mais le même total d'heures au même taux | ce jour est comparé en bloc ; ses séances ne donnent ni « séance en trop » ni « heures » |
| `facturée à la main` | N° listé dans `<racine>/<ENTITE>/_recette/a_la_main.txt` (un N° par ligne, texte après `#` = motif ; hors dépôt) ou passé par `facturation rejouer --a-la-main N°` (répétable) : facture classée à la main à chaque fois, par décision d'Adrian (ex. : un jury facturé à part) | facture non comparée, `statut` « non rejouable » |
| `bon de commande non figé` | le brouillon est bloqué faute de bon de commande, et la facture émise n'en porte aucun dans les attendus (facture faite hors outil, rien à reprendre) | blocage non compté ; pour le comparer, fournir une décision `bon_commande` par `--decisions` |

Critère de recette sur les vraies données : **toutes les séances des factures rejouables sont reconnues** (`seances_reconnues` = `seances_rejouables`), et aucun écart. Une séance est reconnue quand la préparation de la copie la range dans un brouillon (même date et même début). Une facture pluri-mensuelle n'est rattachée à aucun mois : ses séances hors du mois ne comptent pas.

| Code | Sens |
|---|---|
| 0 | identique aux factures émises (`rejouer`), ou attendus figés (`figer`) |
| 5 | au moins un écart de gravité `écart` |
| 6 | aucun attendu figé pour ce mois |
| 1 | erreur ou refus : attendus déjà figés sans `--remplacer`, aucune facture émise, copie, préparation ou fichier de décisions impossibles ; rien n'est écrit dans la vraie racine |
| 2 | erreur d'usage |

Décidé (F-64) : sans `--decisions`, les décisions déjà prises pour le mois restent dans la copie ; avec `--decisions`, le fichier les remplace (son champ `preparation` est ignoré, la préparation de la copie étant neuve). Dans la copie, le MASTER est réenregistré en valeurs ; sauvegardes, PDF, verrous, `_recette/` et `agenda.secret` ne sont pas copiés.

## 9. Taux du MASTER : `facturation taux` (F-67)

Une seule source pour les taux : l'onglet `Tarifs` du MASTER (ADR040). Un récapitulatif qui a besoin d'un taux (suivi du chiffre d'affaires, pré-facturation) lit l'export ci-dessous au lieu de garder sa propre copie. Un taux se change une seule fois, dans le MASTER ; l'export suit au rafraîchissement suivant.

```bash
facturation taux                     # affiche les taux, rien n'est écrit
facturation taux --json              # même contenu, en JSON sur la sortie standard
facturation taux --exporter          # écrit <racine>/<ENTITE>/_sorties/taux/taux.json
```

La commande lit le MASTER en lecture seule et n'y écrit jamais. `--exporter` écrit le même document que `--json`, de façon atomique (l'ancien fichier reste intact sur erreur), refuse une racine placée dans un dépôt git, et la tâche planifiée du poste le rafraîchit à chaque déclenchement (`references/TACHES_PLANIFIEES.md`). Sur Google Drive, le fichier est à `<racine>/<ENTITE>/_sorties/taux/taux.json`.

Champs propres, après l'enveloppe (§ 2) :

| Champ | Contenu |
|---|---|
| `format` | `1` (`facturation.rates.EXPORT_FORMAT`) |
| `exporte_le` | horodatage ISO de la lecture |
| `version_outil` | version du paquet |
| `source` | « onglet Tarifs du MASTER (seule source des taux, ADR040) » |
| `master` | `fichier` (nom), `empreinte_sha256` (des octets du MASTER lu), `modifie_le` |
| `unite`, `base` | `heure`, `HT` : tous les taux sont des taux horaires hors taxes |
| `mention_tva` | ligne `Info` / `TVA` de l'émetteur (onglet `Coordonnées`), ou `null` |
| `nb_taux`, `nb_illisibles` | nombre de lignes, et de taux vides ou illisibles |
| `fichier` | chemin de `taux.json` avec `--exporter`, sinon `null` |
| `taux` | une entrée par ligne de `Tarifs` (ci-dessous) |
| `avertissements` | taux illisibles, coordonnée de l'émetteur retirée |

Chaque entrée de `taux` : `ecole` (code), `ecole_libelle` (onglet `Écoles`), `module`, `classe`, `cle_tarif` (`ÉCOLE|Module|Classe`, comme `Correspondances`), `taux_ht` (nombre, ou `null` si la cellule est vide, illisible, nulle ou négative : jamais deviné), `unite`, `base`, `taux_saisi` (la cellule telle qu'écrite, « 60 €/h »), `reference_contrat` (`Réf. contrat`, ou `null`), `notes`, `ligne_master` (ligne Excel), `erreur`.

```json
{"ecole": "ABC", "ecole_libelle": "ÉCOLE FICTIVE A", "module": "Statistiques", "classe": "M1",
 "cle_tarif": "ABC|Statistiques|M1", "taux_ht": 12.34, "unite": "heure", "base": "HT", "taux_saisi": "12.34",
 "reference_contrat": "CTR-FICTIF-01", "notes": null, "ligne_master": 2, "erreur": null}
```

**Aucune coordonnée de l'émetteur** : ni SIRET, ni IBAN, ni BIC. Un texte de `Tarifs` (note, référence) qui en contient une est remplacé par « <coordonnée de l'émetteur retirée> », avec un avertissement ; les adresses et les IBAN passent en plus par le masquage du § 2. `Tarifs` n'a pas de colonne de dates : aucune période de validité n'est exportée.

| Code | Sens |
|---|---|
| 0 | chaque taux se lit |
| 3 | au moins un taux vide ou illisible (exporté à `null`) : à corriger dans le MASTER |
| 1 | MASTER introuvable, ouvert ou illisible, onglet `Tarifs` absent, vide ou ignoré, MASTER modifié pendant la lecture, racine dans un dépôt git : rien n'est écrit, l'export précédent reste |

## 10. Registre recopié dans Notion : `facturation registre --notion` (F-68)

Le moteur ne parle pas à Notion (ADR040). Il sort, pour chaque ligne de l'onglet `Factures`, exactement les propriétés de la base Notion « Registre des factures » ; Claude les recopie avec son connecteur (skill pilote, « Recopier le registre dans Notion »). Le MASTER fait foi ; la base n'en est qu'une copie, jamais saisie à la main.

```bash
facturation registre --notion        # sortie JSON ; ne se combine ni avec --trous ni avec un filtre (code 2)
```

Champs propres : `vue: "notion"`, `aujourd_hui`, `base` (« Registre des factures »), `cle` (« N° facture »), `colonnes` (les onze propriétés, dans l'ordre de la base), `statuts` (vocabulaire de la base), `lignes`. Chaque ligne :

| Champ | Contenu |
|---|---|
| `cle` | N° de la facture sous sa forme de comparaison (`registre.cle_numero` : majuscules, sans espaces ni tiret bas avant le rang) ; clé stable de la ligne Notion |
| `empreinte` | sha256 des propriétés, `Recopié le` exclu : elle ne change que si une valeur recopiée change |
| `proprietes` | `N° facture` (= `cle`), `Entité`, `École` (code), `Mois facturé` (`AAAA-MM` si la période désigne un mois, sinon la période telle qu'écrite), `Date d'émission`, `Échéance`, `Montant TTC` (nombre au centime), `Statut`, `Date d'envoi`, `Date de paiement` (dates ISO ou `null`), `Recopié le` (jour de la sortie) |

`Statut` : `émise`, `envoyée`, `payée`, `échue`, `abandonnée` ou `en émission`, calculé comme le statut affiché par `facturation registre` ; « à compléter » (ni date d'émission ni statut), absent de la base, sort « émise ». `Montant TTC` vaut le `Total HT` : les factures sont émises en franchise de TVA (art. 293 B du CGI), à revoir si la franchise cesse.

Codes : 0, ou 1 si le MASTER ou le registre est illisible (`erreur`). Rien n'est écrit.

