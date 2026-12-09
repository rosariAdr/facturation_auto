# FORMAT — Gabarit canonique et invariants de mise en forme

**Dernière mise à jour** : 2026-12-03

> Source unique du format : `facturation/assets/PCF_facture_standard.xlsx > MODELE` (ou `PCF_facture_<ENTITE>.xlsx` si l'entité a son propre gabarit) + `facturation/pcf_format.py`. Toute spec visuelle écrite ailleurs est obsolète. Faire évoluer le format = modifier le gabarit **et** adapter le module, jamais l'un sans l'autre.
>
> Le contenu légal exigé sur chaque facture est décidé par l'ADR030 ; ce fichier dit où il se place. Une zone marquée « prévu » n'est pas encore dans le gabarit.

---

## Principe

Le gabarit porte **la mise en forme uniquement** : bandeau, encadrés, bordures, largeurs, hauteurs, formules, mentions fixes. Il ne contient **aucune donnée personnelle** : ni nom, ni adresse, ni SIRET, ni IBAN. Ces valeurs sont injectées depuis `MASTER.Coordonnées` par `apply_emetteur`, `apply_destinataire`, `apply_metadata` et `apply_rib`.

Conséquence : le gabarit peut être versionné et partagé sans rien exposer, et changer de RIB ne demande pas de régénérer le gabarit.

---

## Plan du gabarit standard (onglet `MODELE`)

| Zone | Cellules | Rempli par |
|---|---|---|
| Bandeau titre | `B2:S3` | `apply_metadata` (titre + date d'émission) |
| Encadré émetteur | `C7:E11` | `apply_emetteur` (5 lignes) |
| Encadré destinataire | `M7:P10` | `apply_destinataire` (4 lignes) |
| N° de commande | `C14` seule, sans fusion : « N° de commande : <réf> » (F-27) | `apply_metadata(ref_bon_commande=…)` |
| N° de contrat | `C15` + `D15:H15` | `apply_metadata(ref_contrat=…)` ; ligne vide sans contrat |
| N° SIRET | `C16` + `D16` | `apply_metadata` |
| N° de facture | `C17` + `D17` | `apply_metadata` |
| En-tête du tableau | ligne 19, 75 pt, renvoyé à la ligne (F-27) | gabarit (fixe) |
| Lignes de cours | lignes 20-79 (60) | `place_sessions` |
| Total HT | ligne 80 | gabarit : `=SUM(Q20:R79)` ; libellé écrit par `apply_mentions` |
| Net à payer, TVA, déclaration d'activité | lignes 83-86 | `apply_mentions` (voir « Mentions et totaux ») |
| RIB | `D88` / `D89` | `apply_rib` |
| Échéance et mentions de paiement | lignes 91-94 | `apply_mentions` (voir « Mentions et totaux ») |

### Colonnes du tableau de cours

| Colonne | Fusion | Contenu |
|---|---|---|
| C | C:D | ÉCOLE (fusionnée verticalement sur les lignes utilisées) |
| E | E:F | Promotion |
| G | G:J | Libellé de cours / groupe |
| K | K:L | Jour : la date, et l'horaire du créneau en dessous s'il est donné (F-27) — masquable via `place_sessions(masquer_jour=True)`. L'horaire vient de la clé facultative `horaire` d'une séance de la spec, que la préparation remplit depuis l'agenda (« 09:00–12:00 », à l'heure du fuseau du profil, Europe/Paris par défaut ; en regroupement « jour », un créneau par ligne ; aucun quand la colonne est masquée) (F-27b) |
| M | M:N | Nb heures |
| O | O:P | Taux horaire HT, « 60,00 € » |
| Q | Q:R | Total — formule `=O{row}*M{row}`, « 210,00 € » |

---

## Mentions et totaux (ADR030, F-24)

Depuis F-24, les textes du bas de facture sont écrits par le module (`apply_mentions`, appelée après `place_sessions`) : les anciens textes du gabarit sont remplacés à chaque génération. Les cellules suivent le décalage des lignes au-delà de 60 séances.

| Élément | Cellule | Contenu |
|---|---|---|
| Nom de l'émetteur | `C7` | Donnée du MASTER : nom suivi de « EI » ; sans cette mention, l'écriture est refusée |
| Nom du client | `M7` | Donnée du MASTER : dénomination juridique de la société qui paie |
| N° de contrat | `C15` + `D15:H15` | « N° de contrat : » et la valeur de la spec (`ref_contrat`) ; ligne vide sans contrat |
| N° de commande | `C14` | « N° de commande : » et la valeur de la spec (`ref_bon_commande`), dans la seule cellule (F-27) ; ligne vide sans bon de commande |
| Total | `O80` + `Q80` | « Total HT » ; montant au format « 1 234,00 € » (F-27) |
| Montant dû | `C83` + `E83` | « Net à payer : » et une formule vers le total (décalée au-delà de 60 séances), au format « 1 234,00 € » |
| Ancienne astérisque | `C84` | Vidée ; la ligne garde ses 18 pt |
| Mention de TVA | `C85:R85` | « TVA non applicable, article 293 B du Code général des impôts. » (fusion sur la largeur du tableau pour ne pas couper la phrase en 15 pt ; citation du CGI admise jusqu'au 30/06/2028) |
| Déclaration d'activité | `C86` | Texte de `Coordonnées` / `Info` / `NDA`, recopié tel quel, sans fusion ; sans cette ligne, l'écriture est refusée |
| Échéance | `C91` | « Échéance : JJ/MM/AAAA » : la date de la spec (`echeance`), sinon date d'émission + 30 jours |
| Escompte | `C92` | « Pas d'escompte en cas de paiement anticipé. » |
| Pénalités | `C93:R93` | « Pénalités de retard : trois fois le taux d'intérêt légal, exigibles dès le lendemain de l'échéance, sans rappel préalable. » |
| Frais de recouvrement | `C94:R94` | « Indemnité forfaitaire pour frais de recouvrement en cas de retard de paiement : 40 €. » |

La zone d'impression va de `B1` à la ligne 95 (plus le décalage) : la ligne sous l'indemnité y est comprise, comme sur les factures envoyées, pour imprimer le trait du bas du cadre de page (F-27 ; 94 avant). Chaque ligne de mention garde la hauteur des factures envoyées (lignes 84 à 95 : 18, 18, 14,25, 28, 28, 28, 14,25, 22, 18, 30, 14,25 et 14,25 pt), rehaussée si son texte en 15 pt la dépasse : 20,75 pt pour une mention sur une ligne, 39,5 pt pour les pénalités, sur deux. L'IBAN (`D88`) réduit sa police pour tenir dans sa fusion `D88:G88`. Pas de ligne « TVA : 0 € » (ADR030). Une échéance antérieure à la date d'émission est refusée.

**Une seule écriture de l'euro (F-27, ADR037 D2)** : taux, totaux de ligne, Total HT et net à payer s'écrivent « 60,00 € », le symbole après le nombre comme dans la mention de l'indemnité (« 40 € ») ; le format comptable du gabarit (« € 60,00 ») n'est plus imprimé.

---

## Longueur de la facture

- La **facture pilote tient sur une page** (ADR030) : jusqu'à 20 séances environ, jours affichés ou masqués, la facture est ajustée à une page A4 portrait (`apply_print_setup`), réduite au besoin jusqu'à l'échelle de 0,44 (`ECHELLE_MIN`), celle des factures de F-18.
- Au-delà, l'impression se fait à cette échelle fixe de 0,44 (la facture, un peu plus étroite que la page, est centrée : ajustée en largeur, à 0,6 environ, elle prendrait une page de plus) et le module pose des **sauts de page manuels** entre deux lignes de cours : le nombre de pages vaut le nombre de sauts plus un (vérifié de 1 à 120 séances). L'en-tête du tableau se répète en haut de chaque page ; les fusions école, promotion et libellé sont coupées au saut, avec leur texte et leurs bordures repris.
- Le bloc du bas (de « Total HT » à l'indemnité) n'est jamais coupé, et la dernière page garde au moins 3 lignes de cours au-dessus du total : de 21 à 25 séances environ (et vers 55), le bloc part donc sur une nouvelle page, en laissant un blanc sur la précédente.
- Quand une école l'accepte, le regroupement « une ligne par jour et par cours » (règle `Regroupement` de `Règles_facturation`) réduit la longueur en gardant les dates visibles.
- La règle pour les factures de plus d'une page sera décidée après le pilote.

---

## Invariants

- **Ne jamais utiliser `delete_rows()`** : casse les plages fusionnées en dessous (RIB, mentions). Pour retirer une ligne inutilisée : `row_dimensions[r].hidden = True` et vider le contenu.
- `insert_rows()` uniquement pour étendre au-delà de 60 sessions, avec démerge préalable.
- La formule TOTAL reste `=SUM(Q20:R79)` quelles que soient les lignes masquées (une ligne masquée vide compte pour 0).
- Hauteur des lignes de cours : 46.5 pt, `wrap_text` activé (les libellés de bon de commande sont longs ; la date et l'horaire d'un créneau tiennent sur deux lignes).
- Toute ligne portant du texte en 18 pt doit avoir `row_dimensions[r].height = None` (hauteur automatique) : le gabarit hérite de hauteurs de 14.25 pt qui tronquent.

---

## Pièges connus (vérifiés)

**La fusion `M7:P8` avale la première ligne d'adresse.** Le nom du destinataire occupe deux lignes dans le gabarit. Écrire naïvement les lignes d'adresse en `M7`, `M8`, `M9`, `M10` fait tomber la rue dans une `MergedCell`, où l'écriture est ignorée **sans erreur** : la facture part sans son adresse postale. `apply_destinataire` démerge donc la zone et refusionne une plage par ligne.

**Les bordures sont assignables sur une `MergedCell`, pas les valeurs.** Pour encadrer une zone fusionnée, il faut parcourir toutes ses cellules : ne styler que la cellule d'ancrage laisse le cadre droit manquant. C'est ce que fait `_frame_box`.

**Le gabarit porte des bordures résiduelles au milieu des encadrés**, héritées de l'époque où les zones faisaient 3 lignes. `_frame_box` les nettoie à chaque génération : cadre extérieur seul, aucun trait horizontal interne.

**Sans `apply_print_setup`, l'export PDF coupe les colonnes Taux et Total** sur une seconde page : 18 colonnes ne tiennent pas en portrait par défaut. La fonction force portrait, et l'ajustement à une page (une facture courte) ou l'échelle fixe de 0,44 (au-delà).

**Corrigé par F-18 : les formats de nombre se perdaient au-delà de la 7e ligne de séances** (T-FMT-07). `place_sessions` recopie les formats de la ligne 20 sur toutes les lignes de cours, lignes insérées comprises.

**Corrigé par F-18 : textes coupés.** La colonne C passe à une largeur de 29 pour que les libellés de `C14` à `C17` tiennent en entier (F-18 réduisait aussi les colonnes A et B à 4 pour garder l'échelle ; depuis F-27, elles gardent la largeur du gabarit). Une dénomination longue du client passe à la ligne en `M7`, avec une hauteur de ligne ajustée. Quand la colonne Jour est masquée, sa largeur revient au libellé.

**Corrigé par F-18 : au-delà de 60 séances, tout le bas de facture suit le décalage.** Les fusions et hauteurs de ligne sous le tableau sont replacées après l'insertion ; `apply_rib`, `post_mortem` et `verifier_facture` travaillent aux lignes décalées.

**Corrigé par F-18, revu par F-27 : gabarit.** Le cadre de page interrompu (lignes 27 à 79) et le bandeau qui débordait de la zone d'impression `A1:R94` produisaient des traits parasites : F-18 retirait ce cadre et refusionnait le bandeau en `B2:R3`. Depuis F-27, le cadre est retracé en entier et le bandeau garde le `B2:S3` du gabarit (paragraphe suivant). Le papier est fixé en A4 (LibreOffice prenait Letter par défaut).

**F-27 : gabarit fidèle aux factures envoyées (ADR037 D1, D2).** Adrian a repris le cadre de page et le bandeau sur ses factures du 25/11/2026, que le module reproduit désormais :

- zone d'impression `B1:S95` (plus le décalage), marges de 0,25 pouce à gauche et à droite, 0,5 en haut et en bas, page centrée horizontalement ;
- cadre de page en trait moyen à gauche de B et à droite de S, du bandeau (ligne 2) à l'indemnité (ligne 94, plus le décalage), fermé en haut et en bas : `_tracer_cadre_de_page` le retrace en entier, lignes insérées comprises ;
- bandeau `B2:S3` du gabarit, gardé tel quel ;
- largeurs de colonnes des factures envoyées, portées par le gabarit lui-même : B 6,3 · D 7,0 · F 4,7 · I 4,7 · J 8,6 · P 10,1 · S 5,6 (les autres sont inchangées) ; le module élargit toujours C à 29 (F-18), car 19,57 coupait « N° de Facture : » ;
- en-tête du tableau (ligne 19) à 75 pt, renvoyé à la ligne ;
- mentions de TVA, pénalités et indemnité fusionnées sur `C:R` ; hauteurs de ligne du bas reprises des factures envoyées (voir « Mentions et totaux ») ;
- « N° de commande : <réf> » dans la seule cellule `C14`, sans fusion `D14:H14` ;
- l'horaire de chaque créneau sous sa date, dans la colonne Jour ;
- l'euro écrit d'une seule façon, après le nombre.

**Polices et lisibilité.** Toute police posée par le module est nommée Calibri (sans nom, LibreOffice prenait une police à empattements). Les mentions du bas de facture sont en 15 pt, soit environ 6,6 pt une fois imprimées à l'échelle d'une page ; la déclaration d'activité n'est fusionnée sur `C:R`, pour passer à la ligne, que si elle dépasse la largeur imprimée.

---

## API du module

Toutes les fonctions qui touchent une facture exigent l'entité en argument nommé (`entite=…`) : il n'y a pas d'entité par défaut.

| Fonction | Rôle |
|---|---|
| `valider_entite(entite)` | Contrôle le format d'un code d'entité |
| `gabarit_pour(entite)` | Gabarit à utiliser : propre à l'entité s'il existe, sinon standard |
| `set_data_root(chemin)` / `get_data_root()` | Racine des données métier |
| `get_emetteur(*, entite)` | Émetteur, lu depuis `MASTER.Coordonnées` |
| `get_destinataire(code_ecole, *, entite)` | Destinataire depuis `MASTER.Coordonnées`, ou `None` |
| `champs_destinataire_manquants(dest)` | Colonnes obligatoires vides pour un destinataire |
| `clone_template(dst_wb, sheet_name, *, entite)` | Clone `MODELE` dans un classeur cible |
| `apply_emetteur(ws, *, entite)` | Encadré émetteur |
| `apply_destinataire(ws, dest, *, entite)` | Encadré destinataire (`None` = encadré vide) |
| `apply_metadata(ws, n_facture, date_emission, *, entite, ref_bon_commande=None, ref_contrat=None)` | Titre, bon de commande, n° de contrat, SIRET, n° de facture |
| `place_sessions(ws, ecole_name, groups, *, entite, masquer_jour=False)` | Lignes de cours groupées par (promotion, libellé) ; une séance vaut (date, heures, taux) ou (date, heures, taux, horaire), l'horaire (ex. « 14:00–16:15 ») imprimé sous la date (F-27) |
| `apply_mentions(ws, *, entite, date_emission, echeance=None)` | Total HT, net à payer, TVA, déclaration d'activité, échéance, escompte, pénalités, indemnité de 40 € (ADR030) |
| `apply_rib(ws, *, entite)` | IBAN (réduit pour tenir dans sa fusion) + BIC |
| `apply_print_setup(ws, *, entite)` | A4 portrait ; une page jusqu'à 20 séances environ, sinon échelle fixe de 0,44 avec sauts manuels ; en-tête répété ; zone d'impression `B1:S95`, marges, cadre de page (F-27) |
| `post_mortem(ws, *, entite)` | Dictionnaire des cellules clés, dont échéance, NDA, contrat, n° de commande (`bon_commande` : texte entier de `C14`, depuis F-27 ; la clé `bon_commande_libelle` a disparu) et textes fixes du bas ; valeurs `None` pour le bas si la formule du total est introuvable |
| `verifier_facture(ws, *, entite, n_facture, date_emission, dest, ecole_name, groups, echeance=None, ref_contrat=None, ref_bon_commande=None)` | Liste des écarts entre la facture relue et les valeurs attendues ; la comparaison porte sur la valeur complète, mais le message montre le SIRET, l'IBAN et le BIC masqués en partie (F-26c, ADR037 D6) |
| `calculer_echeance(date_emission, echeance=None)` | Échéance donnée, sinon émission + 30 jours ; refuse une échéance antérieure |
| `emetteur_porte_ei(nom)` | Le nom de l'émetteur porte-t-il « EI » ou « Entrepreneur individuel » ? |
| `get_nda(*, entite)` | Texte de `Coordonnées` / `Info` / `NDA` ; erreur s'il manque |

Ordre d'appel : `clone_template` → `apply_emetteur` → `apply_destinataire` → `apply_metadata` → `place_sessions` → `apply_mentions` → `apply_rib` → `apply_print_setup` → `post_mortem` / `verifier_facture`.

### Clonage du gabarit

`clone_template` recopie la feuille `MODELE` à l'identique : valeurs, styles complets
(police, remplissage, bordure, alignement, protection, format de nombre, préfixe texte),
largeurs et hauteurs, lignes et colonnes masquées ou groupées, fusions, mise en page,
marges, options d'impression, en-têtes et pieds de page, protection de la feuille,
affichage, volets figés, zone et titres d'impression. La sélection d'onglet n'est pas
reprise, pour qu'Excel ne groupe pas la facture avec l'onglet actif de l'école.

Ce que le clonage ne sait pas recopier arrête la génération avec un message explicite :
mise en forme conditionnelle, validations de données, images et graphiques, tableaux
structurés, commentaires et liens, styles nommés autres que « Normal ». Une fusion qui
échoue, ou qu'openpyxl ignore (plages qui se chevauchent), est signalée de la même façon.
Ajouter l'un de ces éléments au gabarit suppose d'étendre `_lire_plan_gabarit`.

Le gabarit n'est lu sur le disque qu'une fois par processus, puis relu s'il change. La
fidélité est vérifiée par T-FMT-08 (en mémoire) et T-REC-01 (après enregistrement).

---

## Reconstruire le gabarit

Rarement nécessaire. Le gabarit dérive d'une facture réelle servant de référence visuelle :

```bash
python scripts/build_template.py --source "<classeur de référence>.xlsx" --onglet "<onglet de référence>"
```

Le script étend la zone de cours à 60 lignes, trace les encadrés, vide toutes les données et neutralise les coordonnées avant d'écrire `facturation/assets/PCF_facture_standard.xlsx`.

---

## Autres entités (KAUR…)

Depuis la v0.2 (ADR015), toute entité utilise le gabarit standard `PCF_facture_standard.xlsx` : seules les informations de l'émetteur changent, et elles viennent de son MASTER. Si une entité veut une mise en page différente, on dépose `facturation/assets/PCF_facture_<ENTITE>.xlsx` (construit depuis une facture de référence avec `build_template.py`) et, si les cellules bougent, on déclare son plan dans `LAYOUTS` du module. Le gabarit propre est alors prioritaire.
