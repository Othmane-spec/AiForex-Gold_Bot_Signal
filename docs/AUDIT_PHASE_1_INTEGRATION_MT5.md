# Phase 1 — Reprise de la validation sur MT5 démo

**Date :** 21 décembre 2026 ; heures de mesure en UTC.  
**Référence :** [audit initial de phase 1](AUDIT_PHASE_1_MARKET_DATA.md).  
**Verdict :** intégration directe MT5 et fenêtre brute validées ; gate global **BLOQUÉ** tant que les données historiques actives ne sont pas reconciliées et qualifiées. Phase 2 non commencée.

## 1. Tests effectués sur le poste Windows

L'environnement isolé reproduit l'erreur IPC -10003 car les processus MT5 du bureau ne sont pas visibles depuis celui-ci. Le diagnostic `ops/phase1_mt5_probe.py`, lancé dans un nouveau terminal PowerShell de VS Code sur la session de l'utilisateur, a résolu cette limitation. Il ne place aucun ordre, ne modifie aucun paramètre de trading, ne redémarre pas le bot et lit Supabase dans une transaction PostgreSQL `READ ONLY`. Aucun identifiant de compte ni secret n'est enregistré.

| Vérification | Résultat observé |
|---|---|
| Initialisation IPC | PASS, 0,002 s à 16:55 UTC ; 0,004 s au second essai |
| Terminal connecté et compte démo | PASS |
| Mapping | XAUUSD → XAUUSD |
| Point / tick size | 0,01 / 0,01 |
| Tick value profit / perte | 1 USD / 1 USD sur le contrat observé |
| Taille de contrat | 100 |
| Volumes min, max, step | 0,01 ; 100 ; 0,01 |
| Devise compte / profit | USD / USD |
| Offset brut MT5 observé | +7 200 secondes (UTC+2), 4 échantillons cohérents par probe |
| Âge corrigé des ticks | 0,274–1,414 s au premier essai ; échantillons progressifs |
| Export hors base | 7 000 lignes H1 + 7 000 lignes M15 par probe |
| Latence téléchargement brut | H1 5,6598 s à froid, 0,0014 s à chaud ; M15 0,0004–0,0014 s |

L'offset observé est celui de la session actuelle ; il ne certifie ni les changements saisonniers du broker ni l'horloge de référence de tout l'historique. Aucune valeur n'a été imposée à `.env`. Le tick value réel est compatible, sur ce compte USD, avec `contract_size × tick_size` ; la logique de conversion multi-devise reste au gate Risk Management.

### Trois probes effectifs

| Capture (UTC) | Résultat |
|---|---|
| 16:55:17 | Tick et lecture H1/M15 PASS ; validator rejetait l'écart nocturne du 7 décembre (H1 20:00→23:00). |
| 16:59:45 | Connexion et offset observé PASS ; connecteur strict bloque l'inférence si la cotation ne progresse pas suffisamment dans la courte fenêtre. Ce refus est attendu et ne doit pas être contourné. |
| 17:00:34 | **PASS** connecteur strict : tick validé à la première tentative, 250 bougies H1 clôturées (dernière 16:00), 250 M15 clôturées (dernière 16:45), `validate_decision_frames` PASS. |

Le troisième probe a eu lieu 34 s après la clôture attendue ; les bougies attendues étaient disponibles bien avant la limite de 180 s. Il n'est pas un test d'un cycle intégral AI/Telegram et ne garantit pas la latence de tous les créneaux.

## 2. Découvertes de qualité et correctifs

Les données brutes de décembre présentent des interruptions répétées à 21:00–23:00 UTC du lundi au jeudi, et un week-end du vendredi 21:00 au dimanche 23:00. H1 passe donc de l'ouverture 20:00 à 23:00, M15 de 20:45 à 23:00. L'ancien contrôle rejetait cette véritable fermeture. Le validateur accepte désormais précisément ce rollover XAUUSD observé, sans autoriser des trous arbitraires de trois heures. Les autres horaires et jours fériés restent à qualifier.

La normalisation automatique exige désormais une progression observable des ticks au premier démarrage strict ; un changement d'offset déduit contre le cache précédemment établi déclenche un refus explicite. Cette protection limite, mais ne certifie pas intégralement, l'inférence UTC, notamment au changement d'heure. Les tentatives restent bornées.

Les comparaisons brutes avec les valeurs persistées montrent des alignements historiques mixtes : le meilleur rapprochement des quatre prix OHLC est à un décalage apparent de 0 h sur une grande partie d'octobre et du début novembre, 2 h sur la majorité des dates après le 12 novembre, et 1 h le 18 décembre (22 H1 et 88 M15 concordantes sous cette hypothèse, contre zéro sous +2 h). Ces chiffres sont des preuves de rapprochement, pas un calendrier DST indépendant. Ils sont compatibles avec des erreurs anciennes de normalisation, sans démontrer le mécanisme exact de chaque anomalie.

Le repository compare maintenant les OHLC, volumes et complétude des bougies déjà stockées au lot broker : toute divergence, ou bougie extra dans l'intervalle d'une collecte validée, déclenche une erreur sans écrasement. Le runner n'utilise plus une fenêtre stockée après l'échec de sa vérification broker, vérifie H1 avant décision même après redémarrage et exige la dernière bougie clôturée attendue. Ces protections peuvent suspendre la génération de signaux tant que la base contient des bougies conflictuelles. Aucun déploiement par redémarrage n'a été effectué.

## 3. Comparaison réelle Supabase

Export de référence 16:55 UTC : 1 020 H1 et 2 245 M15. Même en appliquant uniquement l'offset live +2 h :

| Timeframe | Timestamps communs | OHLC divergents | Timestamps absents du brut à +2 h |
|---|---:|---:|---:|
| H1, référence entière | 940 | 335 | 80 |
| M15, référence entière | 2 042 | 393 | 203 |
| H1, 250 dernières | 230 | 22 | 20 |
| M15, 250 dernières | 234 | 84 | 16 |

La dernière ligne de chaque fenêtre peut sembler valide et les deux timeframes peuvent être cohérents entre eux tout en étant décalés ensemble. Le blocage par comparaison avec le broker est donc indispensable. Sous l'hypothèse +2 h, 673 barres M15 brutes se trouvent à l'intérieur de la lacune historique 27/11–09/12 : elle est récupérable dans une source séparée, mais ne pas la remplir aveuglément dans la table historique.

Contrôle indépendant via le plugin Supabase à 17:01:53 UTC : 1 021 H1 et 2 246 M15, zéro doublon ; dernières ouvertures 16:00 et 16:45. Les nouvelles bougies ont été enregistrées par l'activité existante de la base, pas par ce probe en lecture seule.

## 4. Jeu de données versionné et qualification

Tous les exports sont conservés dans `data/replay/phase1_<UTC>/` (ignoré par Git pour éviter de publier ou d'ajouter involontairement l'historique brut). Chaque capture est un dossier distinct, les CSV et leurs empreintes SHA-256 figurent dans `manifest.json`. Premier lot : `data/replay/phase1_20261221T165517017384Z/` ; dernier probe : `data/replay/phase1_20261221T170034720971Z/`.

Le premier lot contient un sous-ensemble candidat normalisé du 1er décembre à la capture, hypothèse UTC+2 explicite : `candidate_utc_december_H1.csv`, `candidate_utc_december_M15.csv`, `candidate_manifest.json`, `excluded_intervals.csv`. Les fichiers bruts et le snapshot Supabase sont inchangés. Les données avant le 1er décembre et la référence Supabase mixte sont exclues de cette qualification tant que leur offset et leurs divergences ne sont pas résolus. Le lot n'est pas déclaré certifié pour les replays historiques ; la convention UTC de cette période doit être confirmée indépendamment.

| Sous-ensemble candidat | Résultat |
|---|---:|
| H1 clôturées | 324 |
| M15 clôturées | 1 299 |
| Heures complètes comparables | 324 |
| Divergences OHLC / volume | 0 / 0 |
| Contrôles structure, gaps observés et fenêtre de décision | PASS |

EMA200 sur ce lot candidat, sans modification de la stratégie : H1 200→3696,52973 ; 250→3683,27326 ; 324→3683,14414. M15 200→3657,81561 ; 250→3655,53931 ; 500→3657,43977 ; 750→3657,54492 ; 1 000→3657,54237. L'EMA H1 reste sensible à la profondeur ; la convergence H1 sur un historique saisonnier certifié est nécessaire. L'écart M15 750/1 000 est faible (0,00255) mais l'écart 250/1 000 n'est pas négligeable. Ne pas optimiser les fenêtres sur les résultats de trading et ne pas élever la validation de ce seul candidat en garantie de stabilité.

## 5. Tests et prochain gate

Tests de régression supplémentaires : rollover observé H1/M15 et refus d'un trou prolongé ; refus d'un changement d'offset non vérifié ; rejet de données stockées conflictuelles ou absentes du lot broker ; refus de décision après échec de collecte. La suite complète exécutée en copie isolée donne **273/273 tests réussis** (8,21 s), Ruff PASS et mypy PASS (127 fichiers). Le probe réel s'exécute avec `& '.\.venv\Scripts\python.exe' -m ops.phase1_mt5_probe` depuis le dossier du projet, dans la session Windows du terminal démo.

| Gate | Statut |
|---|---|
| Connexion MT5 démo, mapping/unités, tick size/value | PASS réel |
| Offset courant, fraîcheur, dernières bougies clôturées | PASS réel dans les probes ; DST historique non certifié |
| Cohérence H1/M15 du lot brut récent | PASS |
| Protection contre historique incohérent | PASS tests ; blocage attendu de l'ancien historique |
| Historique brut exporté et versionné | PASS export, qualification partielle |
| Concordance des données actives Supabase avec MT5 | FAIL — divergences et barres supplémentaires |
| Stabilisation EMA H1 et sessions saisonnières validées | BLOQUÉ |
| Panne Supabase réelle et mesure sur plusieurs cycles | Non démontrées (tests isolés seulement) |

**Gate 1 : BLOQUÉ.** La connexion n'est plus le problème. Il faut désormais réconcilier l'historique XAUUSD : préserver un snapshot complet et ses hashes, identifier les périodes d'offset vérifiées, construire une source versionnée séparée, effectuer un dry-run de diff, valider les fenêtres et la profondeur EMA sur ce lot, puis faire approuver toute modification de la source active. Ne pas modifier les signaux, trades et performances historiques ; ne pas appliquer une correction d'horodatage globale arbitraire. Toute réécriture de `market_candles` en production exige un accord explicite et un plan de rollback. Aucun changement Supabase, aucune phase 2 engagée.

## Suite autorisée : réconciliation

Le rapport de réception [AUDIT_PHASE_1_RECONCILIATION.md](AUDIT_PHASE_1_RECONCILIATION.md) remplace le statut de réconciliation ci-dessus : décembre corrigé et contrôlé, gate global toujours bloqué.
