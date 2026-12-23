# Phase 1 — Qualification historique, convergence EMA200 et intégration

**Date :** 21 décembre 2026 ; horodatages UTC.  
**Verdict :** qualification empirique et replay PASS ; intégration live programmée en attente ; gate 1 non clôturé. Phase 2 non ouverte.

## 1. Horodatage historique : modèle documenté et données versionnées

Le compte observé est MetaQuotes-Demo, XAUUSD. Les deux probes précédents ont confirmé un décalage courant +2 h. Les 7 000 barres par timeframe de la capture de clôture sont restées immuables et leurs SHA-256 ont été revérifiés avant qualification.

L'hypothèse de conversion est UTC+3 avant le week-end du 25 octobre 2026, UTC+2 ensuite. Les horaires bruts passent de 01:00 à 00:00 à la réouverture le 26 octobre, puis reviennent à 01:00 le 2 novembre ; cela concorde avec un changement européen de l'horloge serveur et une réouverture quotidienne à 18:00 heure de New York. Le fournisseur démo ferme ordinairement une heure avant les futures de référence ; le 26–30 octobre, la fermeture observée est à 17:00 New York au lieu de 16:00. Les trois clôtures anticipées observées (7 septembre, 26 et 27 novembre) sont modélisées explicitement, pas comblées par des barres artificielles.

Le témoignage technique public MQL5 [sur les spécifications temporelles MetaQuotes](https://www.mql5.com/en/forum/476823) rapporte précisément un comportement saisonnier européen pour XAUUSD sur le serveur démo. Le [fil récent concernant les timestamps XAUUSD](https://www.mql5.com/en/forum/522888) le recoupe. Les [horaires des futures Gold CME](https://www.cmegroup.com/markets/metals/precious/gold/specs) et [horaires fériés CME](https://www.cmegroup.com/trading-hours) constituent une référence indépendante du marché sous-jacent, **pas un calendrier contractuel du CFD**. Ces sources ne fournissent pas une attestation officielle de cet historique de MetaQuotes-Demo. Le modèle est empirique et reproduisible, non une preuve absolue de tous les timestamps historiques.

Comparaison à la grille de session reconstituée (les horaires de clôture démo spécifiques sont observés dans le brut ; ce test n'est donc pas une validation indépendante à lui seul) :

| Hypothèse | M15 manquantes | M15 extras |
|---|---:|---:|
| +2 h constant | 155 | 156 |
| +3 h constant | 164 | 164 |
| DST US | 20 | 20 |
| DST européen | 0 | 0 |

Lot séparé : `data/replay/phase1_qualification_20261221T213228799640Z/`, du 1er septembre 09:00 au 21 décembre 21:00 exclu.

| Test | Résultat |
|---|---:|
| H1 | 1 751 |
| M15 | 6 999 |
| Trous hors interruptions documentées | 0 |
| Extras | 0 |
| Heures OHLC/volume concordantes | 1 751 |
| Heures partiellement cotées (jours fériés) | 3 |
| Anomalies agrégation H1/M15 | 0 |

Le lot est identifié comme candidat replay empirique. Les trois heures partielles ne doivent pas être interprétées comme quatre quarts effectivement négociables. L'heure incomplète du début du fichier brut est exclue. Les CSV et leurs empreintes figurent dans `report.json`.

### Anciennes lignes Supabase : dry-run uniquement

Comparaison de la sauvegarde de production avec ce lot sur le périmètre des anciennes lignes, sans écriture :

| Timeframe | Avant décembre | Timestamps communs | OHLC divergentes | Extras | Manquantes |
|---|---:|---:|---:|---:|---:|
| H1 | 668 | 615 | 314 | 53 | 0 |
| M15 | 1 455 | 1 324 | 284 | 131 | 92 |

L'ancienne période reste archivée/non qualifiée dans la source active ; le lot local constitue une alternative distincte, plus cohérente. La confirmation officielle du broker manque toujours. Ne pas écraser de nouveau la base active sur la seule base d'une hypothèse déduite des sessions.

## 2. Convergence EMA200

Critère fixé à l'unité de cotation mesurée (tick size XAUUSD = 0,01), sans référence aux résultats de trading. Sur les 200 dernières clôtures de chaque timeframe, calcul causal de l'EMA200 via la fonction de production, avec initialisations séparées comparées à l'EMA calculée sur tout le préfixe disponible. Aucune bougie future utilisée.

| Profondeur | Erreur maximale H1 | Erreur maximale M15 | Sous un tick (les deux) |
|---:|---:|---:|---|
| 250 | 21,818241 | 5,456552 | NON |
| 500 | 1,357221 | 0,697224 | NON |
| 750 | 0,101142 | 0,040516 | NON |
| 1 000 | 0,004459 | 0,005517 | OUI |
| 1 250 | 0,000675 | 0,000338 | OUI |
| 1 500 | 0,000035 | 0,000042 | OUI |

Conclusion empirique : 1 000 barres sont suffisantes sur les 200 observations contrôlées ; 1 250 apportent une marge d'initialisation. Le runner actif extrait encore 250 barres H1 et M15. **Il ne bénéficie pas automatiquement de cette convergence.** L'amélioration nécessite une source d'amorçage de qualité approuvée et une intégration conservant les fenêtres structurelles des stratégies (ne pas étendre aveuglément tous les détecteurs). Aucun paramètre de stratégie, indicateur ou risque de production n'a été changé.

## 3. Collecte multi-cycles et résilience

Script `ops/phase1_qualification.py` : collecte via le vrai `MarketDataProcess`, normalisation, validations, persistance SQLAlchemy et relecture dans une nouvelle SQLite isolée. Seules les cotations sont rejouées chronologiquement ; aucun AI/Telegram, aucun ordre.

| Cycle simulé UTC (données brutes MT5 réelles enregistrées) | Durée locale |
|---|---:|
| 17:00:05 H1/M15 | 0,217 s |
| 17:15:05 H1/M15 | 0,218 s |
| 18:00:05 H1/M15 | 0,178 s |

Les fenêtres de décision passent, et la répétition après redémarrage conserve exactement 614 lignes. Une panne réelle d'ouverture d'une SQLite isolée a déclenché les retries puis le refus. La même URL a ensuite été restaurée et la collecte a réussi (283 lignes récupérées), sans affecter la première base. Un essai séparé du vrai pilote PostgreSQL psycopg vers un port local fermé a propagé la panne de connexion après les retries bornés (9,32 s). Ceci valide les chemins de refus et de récupération en isolation ; ce n'est **pas** un incident Supabase réseau survenu en production.

Suite isolée : 277/277 tests PASS (8,97 s), dont deux tests du calendrier historique. Ruff PASS sur application, tests et scripts ; mypy PASS (127 fichiers).

### Vérification en direct en attente

Le marché était fermé à l'exécution de ces contrôles. Les logs du runner montrent le refus de cotations obsolètes pendant le rollover. Le script `ops/phase1_live_monitor.py` a été lancé dans la session Windows, en arrière-plan (PID 10944 au lancement). Son rapport initial a été vérifié : `WAITING_FOR_BOUNDARY`.

Cycles programmés le **22 décembre 2026 à 00:00, 00:15 et 01:00 UTC** (01:00, 01:15 et 02:00 à Casablanca). À chaque clôture, récupération du broker démo, tick frais, double collecte H1/M15, validation des bougies en SQLite isolée, répétition idempotente et SLA. Aucun signal worker ou ordre ; aucune écriture Supabase. Les résultats réels sont enregistrés dans `data/replay/phase1_live_monitor_20261222/report.json`. Le script n'altère ni la veille ni les réglages Windows ; MT5 et le PC doivent rester disponibles. Il s'arrête après le dernier cycle et ne lance jamais la phase 2.

## 4. Décision

| Point | État |
|---|---|
| Normalisation historique | PASS empirique sur un lot séparé ; attestation du broker non disponible |
| Convergence EMA200 | PASS sur le lot candidat ; runner actif à 250, intégration warm-up à réaliser |
| Rejeu de plusieurs cycles | PASS |
| Panne de connexion locale et reprise | PASS |
| Cycles live réels et SLA | En attente du moniteur |

Le gate reste ouvert. Aucun signal ni performance historique n'a été modifié pendant cette qualification complémentaire. Les validations empirique et automatisée ne doivent pas être présentées comme une réception de production complète.

## 5. Réception anticipée du moniteur — 2026-12-21 21:38:18 UTC

Lecture effective du rapport `data/replay/phase1_live_monitor_20261222/report.json` : **WAITING_FOR_BOUNDARY**. Le premier cycle est initialisé mais ne contient aucune tentative. Les trois clôtures sont encore futures à l'heure de cette lecture. Les résultats ne sont donc ni un PASS ni un FAIL. Les fichiers locaux sont accessibles ; le PID Windows annoncé au lancement n'est pas observable depuis l'environnement de commandes isolé, donc l'activité du processus n'est pas confirmée par cette lecture seule. Les deux journaux stdout/stderr sont vides ; aucun incident ne peut être déduit de leur silence.

| Clôture UTC (22/12/2026) | Échéance SLA UTC | Tentatives constatées | Résultat |
|---|---|---:|---|
| 00:00 | 00:03 | 0 | En attente |
| 00:15 | 00:18 | 0 | En attente |
| 01:00 | 01:03 | 0 | En attente |

Le paramètre effectif `market_data_decision_window_seconds` est de 180 s. Le moniteur exige une fin de tentative strictement antérieure à l'échéance, un compte démo connecté, un tick frais, des fenêtres H1/M15 valides et une collecte répétée idempotente. Aucune latence live n'est encore mesurée. Le rapport précise `production_writes=false` et `signal_worker=false`. Une réussite éventuelle attestera la collecte MT5 en SQLite isolée, pas le pipeline complet en production.

Les empreintes SHA-256 des deux CSV de qualification ont été revérifiées et concordent avec leur manifeste. Le lot empirique de 1 751 H1 et 6 999 M15 reste distinct ; absence d'attestation indépendante de l'horloge historique du broker. Sur 200 observations, l'erreur EMA200 maximale pour 1 000 bougies reste de 0,004459 H1 et 0,005517 M15 (sous le tick de 0,01) ; à 250 bougies, 21,818241 et 5,456552. Le code du runner, lignes 309–310, lit toujours 250 bougies par timeframe. L'amorçage qualifié demeure non intégré.

**Verdict : gate 1 non validé.** Attendre les trois résultats réels, vérifier le SLA et l'idempotence, puis résoudre la qualification temporelle indépendante et l'intégration de l'amorçage. Phase 2 non engagée. Aucun ordre, signal ni résultat historique modifié par ce contrôle. Les horaires UTC du moniteur sont la référence ; ne pas dépendre de la conversion locale donnée dans une note précédente.


## 6. Réception finale du moniteur — 22 décembre 2026 (UTC)

Lecture du rapport réel `data/replay/phase1_live_monitor_20261222/report.json` : **LIVE_CYCLES_FAILED**. Début 21/12 à 21:33:45 UTC ; fin 22/12 à 06:19:30 UTC. SLA configuré : 180 s (valeur par défaut du code ; aucune surcharge correspondante dans `.env`).

| Clôture UTC | Échéance SLA UTC | Tentatives | Statut |
|---|---|---:|---|
| 00:00 | 00:03 | 0 | FAIL |
| 00:15 | 00:18 | 0 | FAIL |
| 01:00 | 01:03 | 0 | FAIL |

Bilan : 0/3 cycles réussis, aucune tentative MT5 enregistrée, aucune latence ni idempotence live mesurée. La SQLite du moniteur a été ouverte en lecture seule : 0 ligne dans `market_candles`. Le code n'entre dans la boucle de tentative que si l'heure UTC courante précède l'échéance ; ce résultat est compatible avec un réveil/reprise tardive du processus, mais ne démontre pas une mise en veille du PC ni une panne MT5. La cause du retard n'est pas établie. `production_writes=false` et `signal_worker=false` dans le rapport.

Les deux empreintes SHA-256 des CSV de qualification correspondent de nouveau au manifeste : 1 751 H1 et 6 999 M15, 0 quart manquant ou extra selon le calendrier empirique, 0 anomalie d'agrégation et 3 heures fériées partielles. La preuve indépendante du calendrier historique du broker manque toujours. Le replay isolé est PASS selon son rapport, mais ne remplace pas une collecte réelle dans les fenêtres SLA.

EMA200 : le manifeste confirme, pour 200 observations, des erreurs maximales H1/M15 de 21,818241/5,456552 à 250 bougies contre 0,004459/0,005517 à 1 000 et 0,000675/0,000338 à 1 250 (seuil 0,01). Le runner lit toujours 250 bougies (lignes 309-310) : l'amorçage de production n'est pas intégré. Ces résultats de convergence restent empiriques sur le lot contrôlé.

**Verdict actualisé : GATE 1 BLOQUÉ — phase 1 non terminée.** Relancer trois cycles MT5 démo en session disponible, dans un nouveau répertoire, et démontrer collecte, fraîcheur, idempotence et SLA ; intégrer et tester l'amorçage EMA200 sans modifier les fenêtres de stratégie ; qualifier indépendamment les timestamps historiques du broker ou maintenir explicitement la période non qualifiée hors validation. Ne pas ouvrir la phase 2. Cette réception n'a modifié que ce document ; aucun ordre, signal, résultat historique ou fichier de preuve modifié.


## 7. Reprise des trois actions de clôture — 22 décembre 2026, 13:38 UTC

### Cycles live : relance réelle, résultat encore non disponible

Précontrôle direct de l'API MT5 Python : `initialize=False`, code `-10003` (IPC indisponible / initialisation, [documentation officielle MQL5](https://www.mql5.com/en/docs/python_metatrader5/mt5lasterror_py)). Impossible de confirmer une session démo connectée lors de ce contrôle ; le bureau Windows n'a pas pu être inspecté depuis l'environnement d'exécution. Le moniteur a été enrichi avec l'échéance, l'heure d'observation, la distinction fenêtre manquée/échec après tentative et le code IPC MT5. Chaque début de tentative est enregistré avant l'appel MT5.

Un nouveau processus a été lancé (PID retourné au lancement : 22652) ; fichier créé et relu : `data/replay/phase1_live_monitor_retry_20261222T133646Z/report.json`. Statut observé **WAITING_FOR_BOUNDARY**, SLA 180 secondes, écritures production et signal worker désactivés. Le PID n'est pas observable depuis un nouveau processus de commandes isolé ; la persistance du moniteur ne peut donc pas encore être garantie.

| Clôture UTC | Échéance UTC | État au contrôle |
|---|---|---|
| 13:45 | 13:48 | En attente |
| 14:00 | 14:03 | En attente |
| 14:15 | 14:18 | En attente |

Pour obtenir une preuve, garder MT5 démo connecté, la session Windows disponible, et le PC éveillé. Si le nouveau rapport échoue ou reste sans tentative, relancer le script depuis le PowerShell de la même session que MT5, avec un **nouveau** dossier et trois futures clôtures UTC. Ne pas relancer le bot/composant signal en guise de test. Aucun passage en phase 2.

### EMA200 : intégration logicielle et qualification des entrées

Le runner XAUUSD demande désormais 1 250 bougies H1 et M15 indépendamment des 250 bougies de structure. Il refuse une profondeur insuffisante, des timestamps non UTC, une fenêtre historique antérieure à la limite de qualification, des données invalides/périmées et des snapshots divergents. La série de clôtures étendue est transmise explicitement aux deux moteurs d'analyse et au pipeline ; seule l'EMA200 utilise l'amorçage, les autres indicateurs et fenêtres structurelles demeurent inchangés. Le mécanisme échoue de manière fermée si `BOT_MARKET_DATA_EMA200_QUALIFIED_SINCE_UTC` n'est pas renseigné avec une limite approuvée. Le fichier `.env` actif ne contient pas cette configuration et n'a pas été modifié. L'exemple de configuration est documenté, **le lot empirique n'a pas été promu en production**, et aucun service n'a été redémarré. Au prochain démarrage du code corrigé, la génération de nouveaux signaux XAUUSD est donc bloquée jusqu'à la disponibilité d'une profondeur qualifiée ; les signaux historiques restent intacts.

Tests isolés sans `.env` de production : **282/282 PASS** (12,82 s). Ruff PASS sur app/tests/moniteur ; mypy PASS sur 127 fichiers. Régressions supplémentaires : stabilité des fenêtres et des autres indicateurs, transmission EMA200 dans les deux analyses, refus des entrées non qualifiées, incohérentes ou futures, et blocage du runner lorsque la qualification manque.

### Historique UTC : vérification reproductible et limitation explicite

Recalcul depuis les captures brutes protégées : SHA-256 bruts et CSV concordants, 1 751 H1 et 6 999 M15 ; aucune anomalie agrégée, aucun trou/extra selon le calendrier empirique, trois heures fériées partielles, mêmes résultats que le manifeste. Sur les 200 observations, erreurs maximales EMA200 à 1 250 : H1 0,0006748797604814172, M15 0,0003377714051566727 ; seuil 0,01. Les échanges publics [XAUUSD](https://www.mql5.com/en/forum/522888) et [horloge serveur](https://www.mql5.com/en/forum/515646) corroborent la difficulté de la règle saisonnière mais n'établissent pas une certification officielle du calendrier historique de ce CFD. La fenêtre empirique ancienne demeure exclue de la production ; aucune correction supplémentaire de Supabase. Le contrôle de profondeur ne doit pas être contourné par une date artificielle. L'attestation ou une source de données UTC indépendante reste nécessaire avant de renseigner la limite approuvée.

**Verdict : intégration logicielle warm-up PASS aux tests isolés, qualification UTC externe et disponibilité/proof SLA live encore bloquées. Gate 1 non validé.** Aucun ordre exécuté, aucune modification des signaux ni performances historiques, aucun déploiement ni redémarrage du bot.
