# Changelog

Format : [Keep a Changelog](https://keepachangelog.com/fr/1.1.0/). Versions : `0.x` tant que la v2 n'est pas en service.

## [Unreleased]

### Ajouté (vague 5 du lot 1)
- F-17 : validation et émission des factures, avec reprise (`facturation/validation.py`, `emission.py`, `pdf.py`). `facturation valider` relit chaque facture à valider (aperçu complet, différences, état) et enregistre « oui », « non » ou « corriger » sur l'empreinte de l'aperçu affiché ; réponse en mot entier, sans défaut ni « tout valider » ; une facture bloquée est montrée sans être proposée ; en une ligne : `--facture F<n> --oui --empreinte XXXXXXXX`. `facturation emettre` montre où en est le mois et le plan, demande « oui », puis émet chaque facture validée en sept étapes (numéro, onglet du classeur de l'école, lignes `Sessions` et ligne `Factures` du MASTER, suivi `Cours` encore à la main, PDF par LibreOffice, contrôle après écriture, finalisation) ; chaque étape est sondée sur le disque, et une émission arrêtée reprend là où elle s'était arrêtée sans rien refaire ni doubler. Recontrôle avant tout numéro (agenda relu, MASTER frais, empreinte de la validation, fidélité du MASTER et du classeur) : une facture qui a changé ou qui perdrait quelque chose est bloquée sans consommer de numéro ; un numéro n'est jamais réutilisé. `emettre --abandonner N° --raison` (ligne `Factures` « abandonnée » avec la raison, numéro jamais réutilisé, pièce et PDF rangés dans `_sorties/emissions/abandonnees/`) et `--refaire-onglet N°` ; `facturation etat` ; `--dry-run` n'écrit rien. À la fin : `_sorties/<AAAA-MM>/a_envoyer.txt` et « Rien n'a été envoyé ». Le contrôle relit aussi la formule du total de chaque ligne de séance et la valeur sous la dernière séance. Rendu PDF dans un profil LibreOffice isolé, pour que deux rendus simultanés ne se gênent plus.
- `facturation valider --fichier AGENDA.ics` : la validation, qui recalcule chaque facture à partir de l'agenda, peut lire un agenda local comme `preparer`, `audit` et `emettre`, au lieu de le télécharger (poste sans adresse iCal, recette sur une copie, données fictives).
- F-17b : suivi de l'onglet `Cours` à l'émission (`facturation/cours.py`, étape `cours` de `facturation emettre`). Pour chaque cours de la facture, la ligne de `Cours` de même école, module et promotion (casse et espaces ignorés) reçoit les heures facturées (+), les heures à facturer (−, jamais sous 0) et le N° dans « N° Facture liée » (à la suite, après une virgule) ; `Heures dispensées` et `Statut` ne changent pas ; calcul exact en décimal ; le N° présent sert de sonde, donc une reprise ne compte rien deux fois. Ligne introuvable ou en double, cellule à formule ou en texte, N° d'une facture abandonnée encore inscrit : rien n'est écrit pour la facture (jamais à moitié), l'avertissement « à mettre à jour à la main » est montré à la fin de l'émission (code 3), et la facture est émise quand même. Le plan et `facturation etat` annoncent l'étape ; l'abandon d'une facture déjà inscrite rappelle de retirer son N° de `Cours` à la main.
- F-23 : signalement d'une séance modifiée après émission, sans avoir (`facturation/apres_emission.py`). `facturation recontroler [--mois | --du --au] [--fichier]` relit l'agenda (du 1er du mois M−2 à la fin du mois M+1 par défaut) et compare chaque séance facturée à sa pièce d'émission : supprimée, déplacée dans ou hors de la période, durée modifiée, reclassée, ou ajoutée dans une période déjà facturée, avec l'écart d'heures et de montant ; une facture sans pièce (historique) est rapprochée par `Sessions`, source annoncée. Pour une facture pas encore envoyée : « ne pas envoyer en l'état ». Rien n'est écrit dans le MASTER ni dans les classeurs : seulement `_sorties/signalements.jsonl` (ajout seul) et `signalements.txt`. `facturation signalements [--tous]` liste les signalements ouverts, `signalements traiter ID --suite "avoir à faire" | "refaite avant envoi" | "sans suite"` note la suite donnée ; un signalement dont l'agenda est revenu à l'état facturé disparaît. Code 3 tant qu'un signalement reste ouvert. L'avoir lui-même reste à faire (second temps de F-23).
- F-20 : préparation planifiée et notifications Windows (`facturation/planification.py`, `notification.py`, commande `facturation tache`). Une tâche du Planificateur de Windows, à l'heure du profil et à l'ouverture de session, lance `facturation tache executer`, qui décide seule : préparer le mois le 20 (ou au premier démarrage qui suit, si le PC était éteint), préparer une école à cycle seule 5 jours avant sa date limite, rappeler le 25 puis chaque jour du 28 à la fin du mois tant qu'une facture reste à valider ; au plus une notification par jour, sans montant ni nom d'école ; jamais de validation ni d'émission. Chaque exécution est notée au journal de la tâche, à côté du profil, même en cas d'échec (agenda indisponible, profil invalide). `tache installer` et `tache desinstaller` montrent ce qui change puis demandent « oui » ; `tache etat` ; `tache executer --simuler --date JJ/MM/AAAA` montre les actions d'un jour sans rien faire. Le jour de préparation par défaut passe de 25 à 20 (ADR027) ; un profil qui fixe encore 25 reste valide, et `profil verifier` le signale, comme une tâche absente ou qui pointe vers un interpréteur introuvable.

### Ajouté (vague 4 du lot 1)
- F-16a : préparation multi-écoles des brouillons (`facturation/preparation.py`, `facturation/decisions.py` en lecture) : un brouillon par école du lot, ou par contrat ; séances tenues et à venir, heures, taux et total exacts (arrondi une seule fois) ; blocages cumulés, une facture bloquée ne retenant pas les autres ; créneaux non reconnus jamais facturés ; séances déjà dans `Sessions` écartées ; brouillons déjà émis jamais régénérés ; différences depuis la préparation précédente. Commandes `facturation preparer [--mois] [--ecoles] [--fichier]` et `facturation apercu [--facture] [--ouvrir]` ; tout s'écrit sous `_sorties/<AAAA-MM>/` (brouillons, aperçus en texte, file à classer, journal du mois), rien dans le MASTER. Une séance qui recoupe, à d'autres heures, une ligne de `Sessions` du même jour est signalée « possible doublon », sans être exclue.
- F-19 : audit agenda ↔ facturé (`facturation/audit.py`) : séances tenues non facturées, lignes de `Sessions` absentes de l'agenda, doublons, écarts d'heures, créneaux tenus non reconnus, écart de volume des écoles à bon de commande, « même jour, autres heures ». Commande `facturation audit [--mois | --du --au] [--ecoles] [--fichier]`, du 1er du mois M−3 à hier par défaut ; rapport `.txt` et `.csv` sous `_sorties/audits/`, rien écrit dans le MASTER ; code 3 s'il y a un écart, ou une ligne de `Sessions` illisible ou sans date.
- F-25 : registre des factures, onglet `Factures` du MASTER (`facturation/registre.py`) : statut affiché (« échue » et « à compléter » calculés, jamais écrits), retard, anomalies rapprochées de `Sessions`, numéros manquants sans raison (ADR029). Commande `facturation registre [--ecole] [--mois] [--echues] [--trous]`, factures échues en tête, et ses actions `initialiser [--reprendre-historique]`, `envoyee`, `payee`, `note`, `manquant`, qui montrent l'avant et l'après puis demandent « oui » (ou `--oui`) ; écriture avec sauvegarde, verrou, contrôle de fidélité et relecture, événement au journal des écritures. Statuts « en émission » et « abandonnée », « abandonnée » réservé à une facture en émission sans date d'envoi ni de paiement ou à un numéro manquant.
- F-16b : classement ponctuel et règles gardées (`facturation/decisions.py`, commandes `facturation classer` et `facturation corriger`) : créneau de la file classé vers une ligne existante de `Correspondances` ou de `Tarifs` (jamais un taux ni une école saisis librement), exclusion avec raison, réintégration, bon de commande, annulation ; décisions écrites au journal du mois et appliquées au lancement suivant de `preparer` ; règle gardée écrite dans `Correspondances` avec sauvegarde, verrou et contrôle de fidélité, au choix d'Adrian (ADR028). Une valeur commençant par « = » est écrite en texte, jamais en formule.

### Ajouté (vague 3 du lot 1)
- P-0a : la facture décrite par une spec passe dans le paquet (`facturation/facture.py`) : aperçu, refus, écriture d'un onglet (`ecrire_onglet`) et contrôle (`verifier_onglet`) par un seul chemin de code ; `scripts/nouvelle_facture.py` n'en est plus que l'enveloppe, au comportement inchangé.
- P-0b : socle du lot 1. `facturation/fichiers.py` (écritures atomiques, journaux JSON Lines, empreintes, adresses masquées), `chemins.py` (mois, noms d'onglet Janv… Déc, arborescence `_sorties/`, racine refusée dans un dépôt, jugée sur son vrai chemin), `sessions.py` (lecture typée de `Sessions` : heures « 9h », « 9h30 », école par code ou libellé, numéros abandonnés ignorés), `journal.py` (schéma figé des journaux, état de validation, pièces d'émission) ; `master.py` lit les onglets de suivi sans bloquer, donne les rangs Excel, pose le verrou seul, refuse un classeur d'école ouvert et dit ce qu'un enregistrement perdrait (`fidelite_aller_retour`) ; `heures.py` lit un taux en texte (« 60 €/h »), la `Réf. contrat` et une école désignée par son libellé, et calcule des montants exacts ; `regles.py` accepte une ligne par contrat, à n° distincts sans tenir compte de la casse (Q-B1) ; un journal se lit avec ou sans BOM, un classeur est mis sur disque avant de remplacer l'original ; `profil verifier` signale les onglets de suivi illisibles et les pertes d'un enregistrement, et un MASTER refusé par l'outil en ERREUR ; sous-commandes réparties dans `facturation/commandes/`. Dépendance `Pillow`, pour que les images (logo) d'un classeur survivent à l'enregistrement. Choix retenus : une ligne de `Sessions` à une seule heure compte comme « même jour sans heure » ; le statut « abandonnee » sans accent est reconnu ; la fin illisible d'un journal (écriture interrompue) est coupée, avec un avertissement, avant l'ajout suivant ; une sauvegarde n'apparaît sous son nom qu'une fois complète ; un mois en chiffres non ASCII est refusé ; `arrondi_centime` refuse un `float`.

### Corrigé (contrôles de la facture)
- Aperçu de `nouvelle_facture.py` : montants, taux et heures calculés en décimal, total HT arrondi une seule fois au centime (comme le `=SUM` du gabarit). Refus avant toute écriture, dès `--dry-run`, avec la ligne, la séance et la valeur : ligne sans séance, sans promotion ou sans libellé, heures ou taux absents, en texte, non finis, heures ≤ 0 ou taux < 0 (un taux à 0 reste admis), `masquer_jour` non booléen, date mal formée, titre d'onglet vide, de plus de 31 caractères ou porteur d'un caractère interdit par Excel. Spec en UTF-8 avec BOM acceptée, en UTF-16 ou en ANSI refusée avec la demande de l'enregistrer en UTF-8. Classeur ouvert à l'enregistrement, spec introuvable ou illisible : `[ERREUR]` qui nomme le fichier, code 1, sans trace Python. Choix retenus : taux à 0 admis, heures ≤ 0 et taux < 0 refusés, spec UTF-16 ou ANSI refusée, règles du titre d'onglet.

### Ajouté (vague 2 du lot 1)
- F-12 : classement des créneaux de l'agenda (`facturation/classement.py`) : code d'événement `#ÉCOLE-PROMO-MODULE`, puis intitulé exact, puis plus long préfixe ; sinon file à classer (« non reconnue », « ambiguë », « code inconnu »), jamais facturée par défaut ; ligne de Correspondances à garder au choix d'Adrian (ADR028).
- F-13 : heures facturables (`facturation/heures.py`) : agenda, coefficient ou forfait ; lecture du taux d'une ligne de Tarifs sans jamais l'inventer.
- F-14 : règles de facturation par école (`facturation/regles.py`) : rythme, période à facturer (mois ou cycle), échéance selon le délai de paiement, écoles d'un lot, blocages (bon de commande requis).

### Ajouté (vague 1 du lot 1)
- F-10 : lecture de l'agenda des cours par son adresse iCal (`facturation/agenda.py`) : récurrences, exceptions, occurrences déplacées, événements annulés et journées entières exclus, durée exacte au changement d'heure ; commande `facturation agenda lire --mois AAAA-MM [--fichier]` ; l'adresse n'apparaît jamais dans un message. Dépendances : `icalendar`, `recurring-ical-events`.
- F-11 : lecture contrôlée du MASTER (onglets et colonnes nommés dans l'erreur) et écriture sûre (`facturation/master.py`) : sauvegarde horodatée avant écriture, verrou par poste (refus si Excel ou LibreOffice a le classeur ouvert, ou si une autre instance écrit), verrou retiré même en cas d'erreur.
- F-15 : numérotation (`facturation/numerotation.py`) : numéro suivant, numéros manquants, codes école (3 lettres pour une nouvelle école), lecture des numéros du MASTER.

### Modifié
- `profil verifier` lit `agenda.secret` avec ou sans BOM et signale en ERREUR une adresse mal formée ou un fichier illisible.
- Choix marqués « proposé — à valider » validés par Adrian le 28/11/2026 : marqueurs retirés de la documentation, du code et des tests (commentaires et docstrings seulement, comportement inchangé) ; décisions consignées dans `references/ADR.md` (ADR034 état d'exécution et émission, ADR035 tâche quotidienne et notifications, ADR036 valeurs métier du lot 1). Deux points restent ouverts : la date d'émission des écoles à cycle (le 1er du mois suivant, donc après leur date limite d'envoi, Q-A2) et la mention de TVA imprimée depuis une constante de `pcf_format` au lieu de la ligne `TVA` de l'onglet `Info` du MASTER (bascule vers l'article 261-4-4° a du CGI après l'attestation 3511-SD).

### Corrigé (F-18, fiabilisation du gabarit)
- Formats de nombre sur toutes les lignes de cours ; facture d'une page jusqu'à 18 séances, sauts de page maîtrisés au-delà, bloc du bas jamais coupé ; bas de facture juste au-delà de 60 séances ; libellés et dénomination du client entiers ; traits parasites et bandeau corrigés ; mentions lisibles en Calibri ; contrôle après écriture étendu aux textes fixes et à la formule du net à payer.

### Corrigé (clonage du gabarit)
- Clonage du gabarit complet : protection des cellules, préfixe texte, lignes et colonnes masquées ou groupées (largeur reprise sur chaque colonne d'un groupe), mise en page, marges, options d'impression, en-têtes et pieds de page, protection de la feuille, affichage, volets figés, zone et titres d'impression sont désormais repris. La sélection d'onglet ne l'est pas, pour qu'Excel ne groupe pas la facture avec l'onglet actif de l'école. Fidélité vérifiée cellule par cellule et propriété par propriété, en mémoire (T-FMT-08) et après enregistrement (T-REC-01).
- Une fusion du gabarit qui échoue, ou qu'openpyxl ignore sans erreur, arrête la génération avec un message qui nomme la plage, au lieu d'être passée sous silence. Ce que le clonage ne sait pas recopier (mise en forme conditionnelle, validations, images, tableaux, commentaires, styles nommés autres que « Normal ») provoque aussi une erreur explicite.
- Le gabarit n'est lu sur le disque qu'une fois par processus tant qu'il ne change pas : les factures suivantes d'un même lancement sont clonées 3 à 5 fois plus vite que la première.
- openpyxl épinglé en 3.1.x : la voie rapide du clonage repose sur une structure interne, dont le contrat est vérifié par T-CLO-01. Si elle change malgré tout, la copie repasse d'elle-même par la voie publique, plus lente mais exacte (T-CLO-04).
- Tests : clonage du gabarit (T-CLO-01 à 11) et recette d'une facture complète relue depuis le disque (T-REC-01 à 03, marqueur `recette`).

### Ajouté (F-24, mentions légales de l'ADR030)
- Bas de facture écrit par le module (`apply_mentions`) : « Total HT », « Net à payer », mention 293 B, déclaration d'activité lue dans `Info / NDA`, échéance datée (émission + 30 jours par défaut), « Pas d'escompte », pénalités exigibles dès le lendemain de l'échéance, indemnité forfaitaire de 40 €.
- Ligne « N° de contrat » (`ref_contrat`) et champ `echeance` dans la spec de `nouvelle_facture.py` ; aperçu complété.
- Refus d'écrire, dès l'aperçu, si le NDA manque ou si l'émetteur ne porte pas « EI » ; mêmes contrôles en ERREUR dans `profil verifier`.
- Contrôle après écriture étendu à l'échéance, au NDA et au contrat.

### Corrigé (F-24)
- Au-delà de 60 séances, le net à payer pointait vers une mauvaise cellule et la fin de facture sortait de la zone d'impression.

### Corrigé (fusionné sur `dev` le 21/11/2026)
- `nouvelle_facture.py` refuse d'écraser une facture existante (onglet ou numéro déjà présent).
- Entité exigée partout ; préfixe ou dossier d'une autre entité refusés.
- Facture bloquée si le destinataire n'a pas d'adresse.
- Contrôle après écriture vérifié : sortie en erreur en cas d'écart.
- Aperçu : émetteur et libellé complet affichés.
- `check_coherence.py` signale des heures facturées au-delà des heures dispensées.
- Profil : une adresse iCal collée dans le profil est refusée, sans être recopiée.
- Scripts et tests : le paquet de ce dépôt est toujours celui importé.

### Modifié
- CI déclenchée sur `dev` et les branches `feat/fix/chore`, avec Python 3.11 ; `AGENTS.md` ajouté.

### Documentation (23/11/2026, cadrage)
- `references/ADR.md` : toutes les décisions dans le dépôt (ADR012–024 rapatriés de Notion, ADR025–033 ajoutés, statuts à jour).
- Nouveaux : `references/ROADMAP.md`, `references/GLOSSAIRE.md`, `references/RECETTE_DOC.md`.
- Réécrits : `PROC00_pcf.md` (aujourd'hui / cible du lot 1), `MASTER_SCHEMA.md` (v2), `FORMAT.md` (mentions de l'ADR030), `ONBOARDING.md` (MASTER v2, plus de `CONTEXT.md`), `README.md` (ce qui est disponible, prévu ou à l'état d'idée ; où vit quoi ; exemple Python corrigé), `SKILL.md` (aiguillage).
- `AGENTS.md` §7 : où vit quoi, liste des documents de référence, durée de la porte sur le PC d'Adrian.
- 02/12/2026 : `references/PLAN_ATTAQUE.md` (ordre, dépendances, fichiers possédés et effort des fonctionnalités restantes des lots 1 à 4, décisions D1 à D12 attendues d'Adrian) ; état du `README.md` mis à jour.
- 02/12/2026 : ADR037, directives d'Adrian (cadre de page repris, libellés, tranches, colonne « Dossier », messages, masquage, calendrier, Gmail accepté). `ROADMAP.md` : critères de F-13b, F-26 à F-29 acceptés, nouveau ticket F-26c, questions tranchées retirées. `PLAN_ATTAQUE.md` : décisions rendues, vagues 1 à 4.
- 03/12/2026 : `AGENTS.md` §7, process de revue décidé par Adrian : revue courte par PR (seuls les vrais défauts bloquent), revue renforcée pour les montants, la numérotation et l'écriture dans le MASTER ou un classeur, revue complète du lot au gate de release.
- 03/12/2026 : nouveau ticket F-27b (horaires dans la facture), découpé de F-27 : le gabarit imprime l'horaire, sa transmission depuis l'agenda touche `preparation.py` et `facture.py`. `PLAN_ATTAQUE.md` : vague 3 = F-13b ‖ F-27b, puis F-26c.
- 03/12/2026 : ADR038, facture d'une école rangée dans le classeur d'un autre dossier (décision d'Adrian pendant F-28) ; critère de F-28 mis à jour dans `ROADMAP.md`.
- 03/12/2026 : ADR039, tranches horaires : couverture d'une tranche, séance entamée en file à classer (décision d'Adrian pendant F-13b).
- 10/12/2026 : `references/REVUE_LOT1.md`, revue complète du lot 1 (gate de release) : 31 constats vérifiés (2 bloquants, 9 avant le premier mois réel, 20 plus tard), reprise des 29 points du journal, lots de correctifs R1 à R7 et questions pour Adrian.

### Retiré
- Données réelles des documents de référence et de l'exemple par bon de commande, renommé `examples/factures_par_bon_de_commande.py` (données fictives, comportement inchangé). Restent à traiter : `examples/spec_exemple.json`, les tests et deux docstrings, liés entre eux (ticket à part).

### Corrigé (F-26b, diagnostic avant lancement et messages)
- `profil verifier` signale, sans rien écrire : en erreur, une racine de données placée dans un dépôt git (que les autres commandes refusent) ; en attention, le fichier de verrou d'Excel ou de LibreOffice à côté du MASTER ou d'un classeur d'école, avec son nom et sa date, un onglet `Règles_facturation` vide ou absent (aucune facture ne sera préparée) ou `Correspondances` vide ou absent (chaque séance sera à classer à la main), et une école à cycle du lot sans `Date limite d'envoi`. Il ne dit plus « sans coordonnées » ni « incomplète » une école `Plus tard` ou `Hors facturation`, même quand sa ligne de règle est illisible.
- Le refus d'un classeur ou d'un MASTER ouvert donne la date du fichier de verrou.
- `registre --trous` dit que le registre est vide quand le MASTER porte déjà des N° (`Sessions`), propose la reprise de l'historique, liste toujours les numéros manquants et rend 3 ; `registre` signale « à compléter » une facture sans date d'émission ou sans échéance.
- `tache etat` répond en français quand la tâche n'est pas installée (la réponse du Planificateur suit la langue de Windows).
- L'émission avertit, sans bloquer, quand une ligne de `Cours` porte plus d'heures facturées que dispensées (D6b : l'outil ne tient pas « Heures dispensées »).
- L'aperçu de la facture (`facture.apercu`) n'a plus de virgule doublée ni pendante dans les adresses, ni celui d'un brouillon bloqué dans l'aperçu du mois (`preparation.py`, repris après la fusion de F-26).

### Corrigé (F-26, séances non reconnues : alertes justes)
- `recontroler` : une ligne facturée sans pièce dont la séance est dans l'agenda, même jour, mêmes heures, mais non reconnue, est « non reconnue » (nouvelle nature, écarts nuls), plus « supprimée » ; une séance vraiment retirée reste « supprimée ».
- `audit` : une telle ligne n'est plus « facturée absente de l'agenda » ; elle rejoint la « tenue non reconnue » de son créneau, sous l'école de la ligne.
- `preparer` : une école dont la période contient des créneaux à classer n'est plus « sans séance » (section « Écoles sans séance reconnue ») ; la file à classer compte les créneaux du mois, comme l'avertissement, et range à part ceux qu'ajoute la période d'une école à cycle ; le N° probable de l'aperçu est calculé sur les mêmes sources que le plan d'émission (journal des écritures, onglets des classeurs de l'école), et reste inconnu, avec un avertissement, quand elles ne se lisent pas ; comme dans le plan, un brouillon bloqué n'a pas de N° probable et n'en retient aucun.

### Corrigé (F-28, dossiers d'école et registre repris)
- Le classeur d'une école est retrouvé même quand son dossier ne porte pas son code : nouvelle colonne facultative « Dossier » de l'onglet `Écoles` du MASTER (`references/MASTER_SCHEMA.md`, ADR037) ; le classeur s'y nomme `<ENTITE>_<CODE>.xlsx` ou `<ENTITE>_<Dossier>.xlsx`. Un « Dossier » qui sortirait du dossier de l'entité, ou deux dossiers pour une même école, sont refusés. Le PDF et le fichier annoncé par l'aperçu vont à côté du classeur retenu, et la numérotation lit ses onglets.
- Quand le classeur de l'école n'existe pas et qu'un seul classeur d'un autre dossier de l'entité porte déjà un N° de sa série, la facture y entre, à la suite de la série, avec une alerte non bloquante dans l'aperçu et à l'émission : ce qui a été trouvé, ce qui est fait, ce qu'il faut trancher (colonne « Dossier », ou onglet à déplacer) ; décision d'Adrian du 03/12/2026 (ADR038). Plusieurs classeurs portent la série : refus, l'outil ne choisit pas. Aucun second classeur n'est créé. Une émission reprise dont le classeur a changé depuis la réservation du N° est bloquée.
- `registre envoyee` et `registre payee` prennent plusieurs N°, pour marquer d'un coup les factures d'un registre repris : une même date, un aperçu par facture, une seule question, une seule écriture ; un refus sur l'un des N° n'écrit rien.

### Modifié (F-27, gabarit fidèle aux factures envoyées)
- La facture reprend les retouches d'Adrian du 25/11/2026 (ADR037, D1 et D2) : zone d'impression de B1 à S95 (plus le décalage), marges de 0,25 et 0,5 pouce, page centrée ; cadre de page B:S sur toute la hauteur (F-18 le retirait) ; bandeau `B2:S3` du gabarit ; mentions de TVA, pénalités et indemnité sur la largeur du tableau ; hauteurs du bas des factures envoyées, rehaussées si une mention en 15 pt les dépasse ; en-tête du tableau à 75 pt ; IBAN réduit pour tenir dans sa cellule ; « N° de commande : <réf> » dans la seule cellule C14 ; euro écrit d'une seule façon, après le nombre.
- Largeurs de colonnes d'Adrian (B, D, F, I, J, P, S) écrites dans le gabarit `PCF_facture_standard.xlsx` ; C reste élargie à 29 par le module (F-18).
- `place_sessions` et `verifier_facture` acceptent un horaire facultatif par séance, imprimé sous la date ; sa transmission depuis l'agenda est F-27b.
- Pagination : une page tant que la facture tient à l'échelle 0,44 (celle de F-18) ou plus, environ 20 séances ; au-delà, échelle fixe de 0,44 avec sauts manuels, la facture un peu plus étroite que la page.
- Relevé (`post_mortem`) : la clé `bon_commande` porte le texte entier de C14 ; `bon_commande_libelle` disparaît. Un onglet écrit avant F-27 et relu par le contrôle après écriture sera signalé sur cette clé.

### Ajouté (F-13b, tranches horaires)
- Nouveau mode d'heures `tranches` dans la colonne « Mode heures » de `Correspondances` (ADR037, D3) : chaque tranche que la séance couvre compte pour sa valeur, quelle que soit la durée d'agenda ; une séance qui en couvre deux en compte deux. Une séance couvre une tranche si elle commence au plus tard au début de la tranche et finit au plus tôt à sa fin (ADR039, décision d'Adrian du 03/12/2026).
- La grille de l'école se lit dans une nouvelle colonne facultative « Tranches » de `Règles_facturation` du MASTER de l'utilisateur, sans valeur par défaut, forme `09:00-11:00=2 ; 11:15-13:15=2` (`references/MASTER_SCHEMA.md`). Une cellule illisible, une tranche à l'envers, à zéro heure ou qui en chevauche une autre est refusée à la lecture des règles, en nommant l'école et le contrat.
- Une séance qui ne couvre aucune tranche (plus courte qu'une tranche, hors tranche, décalée) va dans la file à classer, raison « hors tranche », jamais à zéro heure ; une séance qui entame une tranche sans la couvrir aussi, raison « tranche entamée » : l'outil ne découpe jamais une séance (ADR039) ; de même une séance qui ne finit pas le jour où elle commence, raison « au-delà de minuit » (Décidé (validé par délégation d'Adrian le 10/12/2026) :) ; de même, avec sa raison, une séance d'une école sans grille ou dont les contrats portent des grilles différentes.
- `classer` reçoit les lignes de `Règles_facturation` et l'onglet `Écoles` ; la préparation, l'audit et le recontrôle les lui passent. Les modes agenda, coefficient et forfait ne changent pas.

### Ajouté (F-27b, horaires dans la facture)
- Une facture préparée puis émise porte, dans la colonne Jour, l'horaire de chaque créneau sous sa date (« 03/12/2026 » puis « 09:00–12:00 »), à l'heure du fuseau du profil (`fuseau` de la section `[agenda]`, Europe/Paris par défaut), lu dans l'agenda (ADR037, D2). L'aperçu que l'on valide le montre après la date, dans le tableau des séances. En regroupement « jour », la ligne d'un jour porte les horaires de ses créneaux, un par ligne. Aucun horaire quand la colonne Jour est masquée. La facture pilote, 17 séances avec horaires, tient sur une page.
- Spec : chaque séance accepte une clé facultative `horaire`, un texte non vide (refusé sinon, avec la ligne, la séance et la valeur). Une spec sans horaire s'affiche, s'écrit et se contrôle comme avant.
- L'horaire se déduit du début et de la fin de chaque séance, déjà dans l'empreinte du brouillon : un créneau déplacé, même à durée égale, demande une nouvelle validation. Un brouillon préparé avant F-27b garde son empreinte et s'émet sans horaire, comme il a été validé, y compris à la reprise d'une émission commencée ; recontrôlé sur l'agenda, il est à revalider, et la nouvelle préparation le dit (« horaires des créneaux : absents → imprimés sous la date »). Une facture émise avant F-27b n'est pas annoncée « séances modifiées depuis l'émission » pour autant.

### Modifié (F-26c, coordonnées masquées à l'écran)
- L'IBAN, le BIC et le SIRET ne s'affichent ni ne se journalisent plus en entier (ADR037, D6) : aperçu de chaque facture, à la console (`preparer`, `apercu`, `emettre`) et dans `apercus/<identifiant>.txt` et `apercu.txt` ; écarts du contrôle après écriture (`verifier_facture`) et de l'écart avec le brouillon validé, dans le plan, l'état et le journal d'émission ; relevé imprimé par `facture.generer`. Exemple fictif : `FR39 **** **** **** **** ***4 321`.
- Règle : les premiers et derniers caractères restent visibles, 4 au plus de chaque côté ; les espaces restent en place, le reste devient « * ». Décidé (validé par délégation d'Adrian le 10/12/2026) : Jamais plus d'un quart de la valeur de chaque côté, pour qu'un BIC de 8 caractères ne reste pas entier : BIC 2 + 2 (`FI****PP`), SIRET 3 + 3, IBAN 4 + 4.
- Filet : tout journal et tout message déjà masqué (`masquer_secrets`) masque aussi un IBAN repéré dans le texte, avec ou sans espaces, s'il a une clé de contrôle juste. Le BIC et le SIRET ne se repèrent pas dans un texte libre sans fausses alertes : ils sont masqués là où l'outil les met dans un message.
- Inchangés : le classeur, le PDF, le MASTER, les brouillons, leurs empreintes (un brouillon déjà validé s'émet), le registre, et le contrôle après écriture, qui compare toujours la valeur complète.

### Modifié (process allégé, à l'essai le 09/12/2026, en vigueur depuis le 10/12/2026)
- `AGENTS.md` §7 : lots de 2 ou 3 tickets par session, tests ciblés sur le critère, garde cassée une fois pour la seule garde principale, banque complète une fois avant le push, revue renforcée par un seul relecteur, Notion et 💡 une fois par vague, recette sur copie en fin de lot. Essayé sur F-29, puis rendu permanent par Adrian le 10/12/2026.
- CI : une PR ou une branche de travail ne rejoue la banque que sous Windows et Python 3.12 ; un push sur `main` ou `dev` garde les quatre configurations.

### Modifié (décisions mineures déléguées, 10/12/2026)
- `AGENTS.md` §0 : l'agent tranche seul tout choix réversible et sans effet métier, noté « Décidé » dans la PR ; seules les décisions majeures (argent, données réelles, ce qu'un tiers reçoit, action irréversible, règle non négociable, périmètre visible, `main` et tags) restent à Adrian, en une liste par vague. Git : l'agent gère jusqu'à `dev`, comme décidé par Adrian le 28/11/2026.
- Les choix techniques encore marqués « à valider » sont validés par délégation : masquage IBAN 4 + 4, SIRET 3 + 3, BIC 2 + 2 (F-26c) ; refus quand plusieurs classeurs portent la série (F-28, ADR038) ; séance à cheval sur minuit dans la file à classer, syntaxe de la colonne « Tranches » et mode `tranches` (F-13b, ADR039) ; N° réservé pour un autre classeur (MASTER_SCHEMA) ; contrôle de fidélité réutilisé et test de temps dans la porte (F-29) ; choix de gabarit de F-27 et F-27b.

### Modifié (F-29, temps de traitement de l'émission, et correctifs du lot)
- `emettre` charge en entier un gros classeur d'école quatre fois par facture au lieu de neuf (compté par le test sur un classeur fictif de 16 onglets de 1 000 lignes sur 26 colonnes, cellules mises en forme et vides) : le contrôle de fidélité du recontrôle vaut pour l'écriture tant que le sha256 du classeur n'a pas changé ; la sonde de l'étape `classeur` et l'écriture partagent un chargement ; le classeur relu après l'écriture sert à la copie à un onglet du PDF et aux écarts de l'onglet du contrôle, tant que le fichier garde le sha256 de la relecture. Un fichier qui a changé entre-temps est rechargé et recontrôlé, comme avant. Aucune garde retirée ; le classeur, le MASTER et le PDF produits sont les mêmes (comparés avant et après, à date fixée). Mesure relative hors porte, une facture dans ce classeur, PDF par LibreOffice : médiane de trois émissions 81,7 s avant, 53,0 s après, sur un poste qui n'était pas tout à fait calme.
- Journal des écritures : chaque événement final d'une étape d'`emettre` porte sa durée en millisecondes (`duree_ms`) ; le recontrôle a son événement (`etape` « recontrole », sans N°), et la sonde du classeur sa durée (`sonde_ms`).
- `pdf.exporter_onglet_pdf` accepte le classeur déjà chargé par l'appelant (`charge`), réduit à l'onglet sans second chargement.
- Un « Dossier » de l'onglet `Écoles` qui vaut `_sorties` ou `sauvegardes` (dossiers techniques de l'entité) est refusé, avec un message qui nomme l'école, au lieu d'y ranger ses factures.
- Données d'exemple : le taux de `examples/spec_exemple.json`, de la docstring de `facturation/facture.py` et de trois fichiers de tests, qui coïncidait avec un vrai taux, devient 12,34 €/h, manifestement fictif (reste de l'entrée « Retiré » plus haut).
- Documentation : l'horaire des créneaux s'écrit à l'heure du fuseau du profil (Europe/Paris par défaut), et non « heure de Paris » (CHANGELOG de F-27b, `references/FORMAT.md`).

### Ajouté (F-35, page de suivi, volet F-65)
- `facturation suivi [--mois AAAA-MM] [--ouvrir] [--fichier AGENDA.ics]` écrit une page HTML autonome sous `_sorties/suivi/` (factures émises, payées, échues ; heures faites et pas encore facturées ; anomalies et créneaux non reconnus ; CA par école ; heures facturées contre volume contractuel de `Cours`, sans alerte), lue dans le MASTER et l'agenda sans rien écrire ; jetons du design system dans `facturation/jetons.py` ; export d'une ligne par facture pour la future synchronisation Notion (F-68).

### Documentation (ADR040, 10/12/2026)
- ADR040 : le LLM fait la jonction, le code calcule (amende ADR012) ; appli .exe abandonnée (ADR020 remplacé, ADR032 en partie), tests Playwright recentrés sur la page de suivi et le bout en bout ; `AGENTS.md` §7 ; `ROADMAP.md` : lot 2 renommé « Jonction LLM », F-30 abandonné, F-33 recentré, nouvelles fonctionnalités F-43, F-53, F-54 et F-60 à F-68.
- `references/ADR_NA.md` : les décisions entièrement remplacées (NA_ADR008, 009, 017, 020, 022, 024) sortent de `ADR.md`, avec leur numéro d'origine et un renvoi vers celle qui les remplace ; `ADR.md` ne garde que les décisions en vigueur.

## [0.2.0.dev0] — lot 0, socle (en cours)

### Ajouté
- Paquet Python installable `facturation-auto` (`pyproject.toml`) et commande `facturation`.
- Profil par utilisateur en TOML hors dépôt (`facturation/config.py`) : entité, agenda, racine de données, lancement (25 du mois par défaut), moteur PDF ; validation champ par champ.
- `facturation profil init`, `facturation profil chemin`, `facturation profil verifier` (contrôles de l'installation, sans écriture).
- `facturation profil agenda` : enregistre l'adresse iCal secrète dans `agenda.secret`, à côté du profil, saisie sans affichage (ADR019).
- Heure de lancement par défaut : 16 h le 25 du mois (Q6).
- Banque de tests pytest sur données fictives : format (T-FMT-01 à 08), profil (T-CFG-01…), scripts et vérification (T-CLI-01/02, T-COH-01, T-VER-01/02, T-CFG-02/03).
- Intégration continue GitHub Actions (Windows et Ubuntu).
- `examples/profil_exemple.toml`, `CHANGELOG.md`.

### Modifié
- Clonage du gabarit plus rapide : chacun des ~60 styles distincts n'est posé qu'une fois au lieu de l'être pour chacune des ~26 800 cellules stylées. Écriture d'une facture : 5,4 s → 1,3 s sur la machine de référence.
- `pcf_format.py` déplacé dans le paquet `facturation/` ; entités non limitées à ROSARI/KAUR ; gabarit standard commun `PCF_facture_standard.xlsx` (ADR015), gabarit propre à une entité prioritaire s'il existe.
- Scripts `nouvelle_facture.py` et `check_coherence.py` : option `--profil`, racine résolue depuis le profil.

### Retiré
- `scripts/test_pcf_format.py`, remplacé par `tests/regression/test_format.py`.
- `requirements.txt`, remplacé par `pyproject.toml`.

### Connu
- T-FMT-07 (xfail strict) : formats perdus après la 7e séance, mentions légales en page 2 — correction prévue en F-18 (lot 1).

## [0.1.0] — 24/09/2026

Import de la v1 : module de format, CLI spec JSON, contrôles du MASTER, gabarit ROSARI, protocole PCF, ADR001 à ADR011.
