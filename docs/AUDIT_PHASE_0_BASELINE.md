# Phase 0 — Audit approfondi et référentiel de départ

**Date :** 21 décembre 2026 — lecture Supabase à 16:31:56 UTC  
**Projet :** AI Forex & Gold Trading Bot / Bot Trading  
**Référence de travail :** [FEUILLE_DE_ROUTE_AUDIT_AMELIORATION.md](FEUILLE_DE_ROUTE_AUDIT_AMELIORATION.md)  
**Décision technique du gate :** PASS — diagnostic et baseline établis.  
**Validation humaine :** à recueillir avant ouverture de la phase 1.  
**Portée :** audit, lectures SQL, tests isolés et build. Aucun correctif applicatif, changement de configuration de trading, ordre MT5 ou écriture Supabase.

## 1. Synthèse exécutive

Le logiciel possède un découpage pertinent et les contrôles automatisés existants réussissent. La conformité du processus global est néanmoins invalidée par plusieurs erreurs de contrat, de cycle de vie et de mesure, dont certaines sont reproduites indépendamment des tests existants. Un signal peut rester validé sans réponse AI après une exception interceptée, un double consensus peut compter deux réponses du même modèle, une simulation peut expirer avant son échéance et une sortie partielle MT5 peut être interprétée comme clôture complète. Le schéma PostgreSQL correspond au modèle ORM en noms de tables/colonnes et en révision de migration, mais ne garantit pas tous les invariants du domaine.

**État de préparation :** audit technique validable ; fiabilité quantitative et aptitude à l'usage réel non démontrées. Aucun résultat broker clôturé n'est disponible dans Supabase. Les métriques simulées ne doivent pas être interprétées comme performances réelles. Les phases ultérieures traiteront les anomalies selon leurs dépendances, sans modifier les seuils afin d'améliorer artificiellement les statistiques.

## 2. Référentiel reproductible

| Champ | Valeur |
|---|---|
| Branche | `main` |
| Commit | `d7aa07bde92313f808f468ef28949d5f59ccbff6` |
| État | Worktree non propre ; 26 fichiers modifiés (dont `.env.example` également indexé), 4 fichiers non suivis avant ce rapport |
| Diff non indexé | 818 insertions, 149 suppressions sur 26 fichiers |
| Diff indexé | `.env.example`, 12 insertions |
| Empreinte source | `fa1b82903719cf72022cbfe4938e29c8ff3e99183d3e57aaf629195778487209` |
| Périmètre empreinte | 263 fichiers de `app`, `tests`, `migrations`, `ops`, sources et assets du dashboard et manifestes de configuration publics ; chemins triés, SHA-256 par fichier, hash agrégé ; exclusion de `.env`, caches, `.next`, données et secrets |
| Python / Node / npm | 3.14.4 / 24.19.0 / 11.18.0 |
| Migration locale et Supabase | `i2d3e4f5a6b7` (head des deux côtés) |

Les modifications existantes concernent notamment stratégie, AI, Risk/TP, simulation, MT5, news et dashboard ; elles sont incluses dans l'audit et n'ont pas été écrasées. Les anciens rapports de 220/230 tests sont des références historiques, pas la baseline actuelle. La spécification présente également un périmètre Forex plus large alors que la configuration et les tests actuels restreignent le bot à XAUUSD. Le document `ARCHITECTURE.md` décrit par endroits un projet planifié avant implémentation : utiliser le wiring réel plutôt que supposer que toutes les briques prévues sont opérationnelles.

### Versions installées

| Dépendance | Version | Dépendance | Version |
|---|---|---|---|
| FastAPI | 0.162.6 | SQLAlchemy | 2.1.8 |
| psycopg | 3.3.9 | MetaTrader5 | 5.0.6231 |
| pandas | 2.3.3 | numpy | 2.5.4 |
| pydantic-settings | 2.16.3 | Alembic | 1.20.1 |
| pytest | 8.4.2 | Ruff | 0.17.5 |
| mypy | 1.20.2 | Next.js | 15.5.29 |
| python-telegram-bot | 21.11.1 | openai | 1.109.1 |

### Configuration effective (non secrète)

| Domaine | Valeur observée |
|---|---|
| Environnement, mapping | development ; `XAUUSD=XAUUSD` ; décalage broker automatique (`None`) |
| Collecte | 200 bougies configurées, polling 1 s, âge maximal tick 120 s ; évaluation lit jusqu'à 250 bougies par timeframe |
| Stratégies | EMA_PULLBACK 2.0.0 et BREAKOUT_RETEST 1.0.0 activées ; LIQUIDITY_SWEEP_MSS 1.0.0 désactivée ; arbitrage MULTI_STRATEGY 1.0.0 ; trend_pullback 1.0.0 historique |
| Filtres | ADX H1 ≥ 20 ; SL ≥ 1,2 ATR ; RR minimum 2 ; BE à TP2 |
| Risque | 0,5 % par signal, maximum individuel 1 %, 2 positions simultanées, drawdown journalier 2 % ; expiration 45 minutes |
| AI | NVIDIA obligatoire double analyse ; simple modèle, déterministe seul et shadow désactivés ; fallback Gemini activé |
| Modèle A | `nvidia/nemotron-3-nano-omni-30b-a3b-reasoning` |
| Modèle B | `nvidia/nemotron-3-ultra-550b-a55b` |
| Timeout / retries AI | 90 s / 2 retries configurés ; pas de preuve de deadline globale unique |
| News | défaut configuré CLEAR ; chemin exécuté emploie CalendarSyncManager et peut substituer UNAVAILABLE/BLACKOUT |
| Simulation | capital notionnel 100 000 USD, fraction 0,5 % ; 1 R = 500 USD de simulation |
| Exécution automatique | false ; invariant de configuration et test statique de non-utilisation des appels MT5 de trading |

Les valeurs ci-dessus sont une photographie du poste, pas un historique de chaque ancien signal. Aucune valeur de jeton, d'URL de connexion authentifiée ou d'identité privée n'est conservée.

## 3. Cartographie fonctionnelle et traçabilité des exigences

```mermaid
flowchart TD
    MT5[MT5] --> COL[runner et scheduler]
    COL --> DB[Supabase]
    DB --> TA[Analyse et stratégies]
    TA --> R[Prévalidation risque]
    R --> AI[Consensus AI]
    AI --> SG[Signal et livraison]
    SG --> TG[Telegram]
    TG --> MAN[Confirmation manuelle]
    MAN --> PERF[Performance ACTUAL]
    SG --> SIM[Performance SIMULATED]
    PERF --> API[FastAPI et dashboard]
    SIM --> API
    DB --> MCP[MCP lecture seule]
```

| Exigence | Module / contrat constaté | Tests existants représentatifs | Conclusion d'audit |
|---|---|---|---|
| MT5 et bougies clôturées | `market_data`: connector, mapper, collector, validator, repository, runner, scheduler | `test_market_data`, `test_market_data_runner`, `test_market_data_scheduler` | Adaptateur et collecte présents ; fraîcheur, offset, couverture, réessais et isolation à fiabiliser |
| Indicateurs et structure H1/M15 | `analysis`: indicators, market_structure, multi_timeframe, ta_engine, SMC, SR | `test_analysis`, `test_ta_engine`, `test_smc_detector`, `test_pullback` | Calculs disponibles et swings confirmés ; calculs redondants et preuve causale complète à compléter |
| Stratégies et confluence | `strategies`: EMA, breakout, sweep, multi-strategy ; `sessions` | `test_three_strategies`, `test_multi_strategy_engine`, `test_confluence_engine`, `test_sessions` | Deux stratégies actives ; chronologie breakout/retest et score non calibrés |
| Actualités macro | `news`: provider, calendar, fundamental_analyzer, risk_manager | `test_economic_news` | Blackout dynamique présent ; actuals manquants possibles, sentiment incomplet ; calendrier USD seulement |
| Contrat du trade | `pipeline/deterministic`, `risk/take_profit_engine` | `test_deterministic_pipeline`, `test_audit_improvements`, `test_performance_optimization` | Prévalidation présente, TP final et allocations divergent du simulateur |
| Risque | `risk`: risk_engine, position_sizing, state_tracker, validators | `test_risk`, `test_risk_state_tracker` | Decimal, lots et limites ; cooldown/drawdown et risque pondéré à corriger |
| Double AI et fallback | `ai`: schemas, orchestrator, provider, consensus, persistence, fallback | `test_ai`, `test_consensus`, `test_fallback_manager` | refus sur désaccord/panne testé ; doublon modèle et validations insuffisantes reproduits |
| Publication | `pipeline/signal_worker`, `signals`, `telegram` | `test_signal_worker`, `test_lifecycle`, `test_signal_lifecycle_repository`, `test_telegram`, `test_telegram_upgrade` | Idempotence/autorisation/retry présents ; statut validé avant AI et événements simulés ambigus |
| Exécution manuelle | `telegram/runner`, lifecycle, `performance/mt5_sync` | `test_paper_trading`, `test_security_execution_invariants`, `test_performance` | Aucun ordre automatique ; rapprochement broker insuffisant, deux exécutions sans ticket |
| Simulation et résultats | `performance/simulation`, `outcome_engine`, metrics | `test_performance`, `test_performance_optimization`, `test_audit_improvements` | Défauts P0 d'expiration, allocation, intrabar et clôture détectés |
| Base de données | `database/models`, repositories, session ; Alembic | `test_database`, `test_database_security` | 23 tables métier alignées ; politiques et contraintes à éprouver par rôle et scénario |
| Backtest et apprentissage | `backtesting`, `learning` | `test_backtesting`, `test_strategy_evaluator`, `test_learning`, `test_loss_learning_engine`, `test_optimization` | Moteurs présents mais simulation de production divergente ; aucune preuve de run/dataset persisté |
| API et dashboard | `main`, `api/dashboard`, Next.js BFF/client | `test_dashboard_api`, build Next.js | API protégée par token ; fallback zéro, source ALL et identité visiteur à auditer |
| Monitoring et exploitation | `monitoring`, logs, health/readiness, scripts `ops` | `test_health`, `test_monitoring`, `test_monitoring_phase8`, `test_logging_redaction` | Instrumentation présente ; vérifier export des métriques multi-processus et corrélation |
| Contrats MCP | `mcp_server/server`, facade | `test_mcp` | Huit outils de lecture déclarés ; audit d'autorisation et déploiement réel à valider |

Les tests référencés sont les fichiers de la suite existante, non la preuve que tous les scénarios de la colonne sont couverts. Dans le runner, la collecte H1/M15, la simulation, le rapprochement broker et les rapports sont séquentiels ; des appels lents peuvent bloquer les tâches suivantes. Le statut VALIDATED est persisté avant orchestration AI et un `except Exception` dans `evaluate_signals` peut absorber l'échec puis laisser `session_scope` committer.

## 4. Validation technique de la baseline

Les tests Python ont été exécutés dans une copie temporaire de `app`, `tests`, `migrations` et des manifestes, sans copier `.env` ni utiliser les identifiants de production. Le dossier de logs a été isolé. Les probes ci-dessous utilisent des fixtures en mémoire et ne se connectent à aucun courtier, fournisseur AI ou canal Telegram. Le build Next.js utilise une URL backend locale non opérationnelle (port 9) et un jeton d'audit factice en variables du processus ; il produit des fichiers générés `.next`, sans changement de source.

| Commande/contrôle | Résultat | Limite |
|---|---|---|
| `python -m pytest -q -p no:cacheprovider` | 242/242, 7,72 s, code 0 | Fakes et tests locaux ; ne prouve pas la qualité quantitative |
| `python -m ruff check --no-cache app tests migrations` | PASS, code 0 | Qualité statique |
| `python -m mypy` sur `app` | PASS, 126 fichiers sources, code 0 | Typage statique |
| `npm.cmd run build` dans dashboard | PASS, Next.js 15.5.29, code 0 | Compilation/types ; pas une recette UX connectée à l'API |
| `python -m alembic heads` | `i2d3e4f5a6b7` | Lecture, aucune migration appliquée |
| Comparaison Supabase/ORM | 23/23 tables métier, zéro différence de noms de colonnes | Types de familles et contraintes principaux inspectés ; pas une preuve des droits par utilisateur |

### Probes ciblées des anomalies P0

| ID | Scénario synthétique (sans service réel) | Attendu | Observé |
|---|---|---|---|
| A01 | BUY 100, SL 90, validité 45 min ; une bougie dont le high = 99, low = 98 | PENDING/attente | `EXPIRED` |
| A02 | Plan BUY 100, SL 90, ATR 5 ; TP1=110, TP2=120, TP3 absent | Répartition complète sur les cibles disponibles ou plan explicitement différent | 40/35/25 % et trade `OPEN` après TP2 |
| A05 | Historique broker fictif : entrée 1,0 lot ; sortie 0,4 lot, sans clôture du reliquat | Pas de trade totalement clôturé | `get_closed_trades` retourne 1 trade dit clôturé |
| A06 | `consecutive_losses=3`, `cooldown_active=False`, autres paramètres valides | Politique de réactivation explicitement satisfaite ou blocage justifié | Rejet `maximum consecutive loss limit reached` malgré fin du cooldown ; règle de reprise à spécifier |
| A07 | Fixture de worker, AI lève RuntimeError après prévalidation, exception interceptée puis commit comme le runner | Aucun signal VALIDATED sans consensus | Signal `VALIDATED`, BUY ; 0 analyse persistée |
| A08a | Deux réponses BUY/VALIDATE, deuxième SL/TP divergents, confiance 0, confirmations tendance/structure false | Rejet ou traitement explicite des critères du contrat | `CANDIDATE` |
| A08b | Deux réponses de même provider **et même model ID** | Refus en politique double indépendante | `CANDIDATE` |

Les probes sont exécutées à partir du code présent et des helpers des tests, sans écrire de nouveau code applicatif. A01/A02/A05/A07/A08 ont un comportement de reproduction directement incompatible avec le contrat cible. A06 démontre le blocage, mais la politique de réactivation souhaitée doit être précisément fixée avant correction. Les paramètres numériques ci-dessus sont synthétiques, non des propositions de trade.

## 5. Audit Supabase (lecture seule)

Projet identifié par le connecteur : **Bot Trading**, actif/healthy lors de la découverte. La lecture de catalogue et des agrégats SELECT a fonctionné. Ne pas en déduire que le client PostgreSQL depuis le processus Windows fonctionne : un précédent test local a échoué avec `getaddrinfo failed`. La consultation présente ne relance ni connexion MT5 ni service réel ; elle utilise les données persistées et les logs. L'accès direct au compte MT5 et la vérification indépendante des deals broker restent à réaliser sur compte démo dans les phases prévues.

### Structure, contraintes et droits

- 23 tables ORM + `alembic_version` = 24 tables publiques ; noms de tables/colonnes identiques à l'ORM. Types UUID, JSONB, `TIMESTAMP WITH TIME ZONE`, `NUMERIC(24,10)` pour les montants et prix, `NUMERIC(8,6)` pour fractions/allocations ; cohérence de ces familles et précisions avec les modèles consultés. Les 24 tables possèdent une PK ; les FK principales correspondent aux liens ORM inspectés.
- Unicités constatées : candles `(symbol_id,timeframe,open_time)`, signals `idempotency_key`, risk `signal_id`, performance `(signal_id,source)` et `broker_ticket`, executions `broker_ticket`, exits `(performance_trade_id,target)`, notification `event_key`. Ces contraintes protègent les doublons mais le couple signal/source impose un modèle simplifié qui ne représente pas nécessairement toutes les exécutions ou versions de simulation.
- Aucun CHECK recensé dans les contraintes du schéma `public` (hors contrôles applicatifs). Invariants de direction, statuts, prix, fractions d'allocation et source doivent être caractérisés avant de décider des contraintes à ajouter.
- RLS activée sur 24/24 tables ; `FORCE RLS` non activé (pas nécessairement une anomalie). Aucun grant direct anon/PUBLIC recensé ; authenticated dispose de SELECT sur 19 tables, service_role de droits étendus ; aucune vue publique remontée par la requête. Les politiques `signals_authenticated_read` et `performance_trades_authenticated_read` ont `qual=true` : les utilisateurs authentifiés peuvent lire tous les enregistrements de ces tables selon cette politique. Vérifier le périmètre attendu, notamment si données de comptes multiples.
- `user_executions`/`trade_outcomes` filtrent `actor_id` via `request.jwt.claim.sub` ; compatibilité identité Telegram/JWT et droits d'accès à tester par rôles. `notification_deliveries` réservé au service_role selon les politiques consultées. Le test RLS existant vérifie le texte des migrations, pas un rôle réellement connecté. Ne pas généraliser la lecture privilégiée du connecteur en preuve d'isolation des utilisateurs.
- Quatre symboles actifs stockés (XAUUSD, EURUSD, GBPUSD, USDJPY) malgré mapping runtime XAUUSD seul ; distinguer actifs historiques et univers effectif. Deux enregistrements de stratégie actifs (`MULTI_STRATEGY` et `trend_pullback`, v1.0.0) ; versions des composants sélectionnés et paramètres précis par signal insuffisamment persistés pour reproduction historique complète.

### Baseline quantitative observée

| Indicateur | Valeur |
|---|---:|
| Signaux | 204 |
| REJECTED / SENT / VALIDATED / ACCEPTED / EXECUTION_CONFIRMED | 71 / 83 / 43 / 5 / 2 |
| Période des signaux (UTC) | 12/11/2026 21:29:41 – 21/12/2026 15:30:00 |
| Signaux sans risk_assessment | 0 |
| Signaux non rejetés sans analyse AI associée | 96 |
| Signaux VALIDATED/SENT/ACCEPTED après expiration | 131 |
| User executions sans ticket | 2 |
| Trade outcomes ACTUAL clôturés | 0 |
| Trades ACTUAL | 2 OPEN |
| Simulations | 61 CLOSED, 64 EXPIRED, 6 OPEN |
| Simulations avec sortie TP3 alors que le signal n'a pas TP3 | 14 |
| Bougies invalides OHLC/volume (conditions SQL contrôlées) | 0 |
| Doublons bougies (clé métier) | 0 |

Les chiffres complémentaires relevés lors de la création de la feuille de route, sur le même projet le 21 décembre, sont : 5 756 bougies (XAUUSD H1 1 020, M15 2 243) ; écarts H1 10, maximum 2 j 2 h, M15 9, maximum 11 j 15 h 45 min ; 103 analyses AI, 6 `ai_model_runs`, 397 notifications, 29 événements économiques et 0 run de backtest / dataset. Les écarts temporels incluent les fermetures normales ; leur qualification reste le travail de phase 1. Les comptages de la présente requête confirment les anomalies majeures de la baseline précédente.

| Source | Outcome clôturé | Nombre | R enregistré | PnL enregistré |
|---|---|---:|---:|---:|
| SIMULATED | LOSS | 31 | -31 | -15 500 |
| SIMULATED | PARTIAL_WIN | 16 | +7,1 | +3 550 |
| SIMULATED | WIN | 14 | +25,9 | +12 950 |
| SIMULATED | Total CLOSED | 61 | +2,0 | +1 000 |
| ACTUAL | CLOSED | 0 | N/A | N/A |

Simulation : résultats positifs 30/61 = 49,18 % ; expectancy brute enregistrée +0,0328 R ; profit factor brut en R 33/31 ≈ 1,06. Ces données sont contaminées par les défauts de simulation et ne démontrent aucune rentabilité. PnL simulé lu à l'instantané, non argent du compte. Agrégats par stratégie de la feuille de route : EMA_PULLBACK 11 clôturés/+8,9R, BREAKOUT_RETEST 12/+3,6R, LIQUIDITY_SWEEP_MSS 19/-2,7R, MULTI_STRATEGY 19/-7,8R ; ne pas comparer ces groupes comme expériences contrôlées. Aucune donnée de clôture ACTUAL n'autorise l'attribution des pertes réelles à une stratégie à ce stade.

## 6. Traçabilité de quatre scénarios du processus

Les UUID ci-dessous sont des identifiants internes de signaux, non des identités de personnes. Aucun payload Telegram ou identifiant de chat n'est extrait. Tous les horaires sont UTC.

### 6.1 Signal envoyé — `a074b65e-2cac-4f20-9421-f5d01b8509ce`

| Étape | Preuve persistée |
|---|---|
| Bougie H1 éligible la plus récente | ouverture 21/12 14:00 ; clôture 15:00 |
| Bougie M15 éligible la plus récente | ouverture 15:15 ; clôture 15:30 |
| Génération | 15:30:00.098970, BREAKOUT_RETEST, SELL |
| Plan enregistré | entrée [3617,85 ; 3618], SL 3638,13418, TP1 3597,56582, TP2 3577,28164, TP3 absent |
| Risque | APPROVED, 0,24 lot, fraction 0,005, `assessed_at` 15:30:00.098970 |
| Analyste A | NVIDIA Nemotron nano, VALIDATE SELL, confiance 0,85 |
| Analyste de secours | Gemini 3.1 flash lite, VALIDATE SELL, confiance 0,85 |
| Livraison NEW_SIGNAL | Deux enregistrements SENT à 15:31:19.500839 et 15:31:22.224712, environ 79,4 et 82,1 s après génération |
| Simulation | OPEN, entrée simulée à 15:30, R = 0, pas de clôture |
| Notification TRADE_LIVE | Deux enregistrements SENT autour de 15:45:13 |
| Exécution broker | 0 `user_executions` pour ce signal |
| Fin de validité | 16:15:00.098970 ; statut signal toujours SENT à 16:31:56 |

Le chemin market data → risque → deux analyses → Telegram → simulation est démontré par les liens SQL. Les bougies éligibles ont été retrouvées dans la base, mais le snapshot exact d'origine n'est pas persisté en totalité : association temporelle n'est pas preuve du calcul. Les timestamps de création des analyses sont ceux de génération, non des horodatages indépendants de fin de réponse ; aucune preuve d'un contrôle final des conditions pendant les 79–82 secondes précédant l'envoi. Les événements TRADE_LIVE sont des événements de suivi de signal/simulation et ne démontrent pas qu'une position broker existe. Deux livraisons peuvent correspondre à deux destinataires, pas un doublon démontré.

### 6.2 Rejet risque — `21bf6016-e9fb-4a61-9aba-738336e8650a`

17/12 21:00:14, stratégie BREAKOUT_RETEST ; risque REJECTED, motif `maximum daily risk budget exceeded`, 0 analyse AI, 0 livraison NEW_SIGNAL réussie. Cas favorable de prévalidation qui interrompt correctement la suite. Vérifier la sémantique du budget réservé en phase 4, indépendamment du fait que le rejet a été correctement propagé.

### 6.3 Rejet AI — `33474ded-56cb-474c-9779-9fae42d567d8`

21/12 15:15:00, BREAKOUT_RETEST ; risque APPROVED ; analyste A NVIDIA nano VALIDATE SELL, analyste B NVIDIA ultra ERROR (panne technique), statut final REJECTED, 0 livraison NEW_SIGNAL réussie. Cas favorable de refus lorsque l'analyse obligatoire manque. La preuve démontre le statut et le nombre de réponses, sans prétendre connaître la cause réseau exacte.

### 6.4 Non-déclenchement technique

Le journal `logs/bot.log` contient notamment le 21/12 à 14:00:11 et 16:30:12 des évaluations `NO_TRADE`, motif `no strategy triggered a valid setup in the current regime`. Les NO_TRADE n'ont pas tous un enregistrement de signal dédié, ce qui empêche un funnel durable exhaustif. Le fichier contient 112 lignes présentant des marqueurs explicites de fixtures/pannes simulées : ne pas l'utiliser comme source de comptage exhaustif des signaux. Les tests isolés de cette phase n'y déposent pas leur log. La preuve technique de NO_TRADE est également couverte par `test_worker_returns_no_trade_when_trends_conflict`.

## 7. Registre de qualification et plan de traitement

**Démontré :** comportement reproduit, donnée mesurée ou contrat directement constaté dans le code. **À quantifier :** défaut potentiel ou impact non chiffré, nécessitant un scénario supplémentaire ; absence de preuve financière ne signifie pas absence de défaut.

| ID | Priorité | État après phase 0 | Preuve et conséquence | Phase |
|---|---|---|---|---|
| A01 | P0 | Reproduit | Expiration prématurée ; biais de taux d'entrée | 2 |
| A02 | P0 | Reproduit + données | 25 % sans cible, 14 TP3 simulés absents du signal ; incohérence de rendement | 2/4 |
| A03 | P0 | Démontré par code, impact à quantifier | Floor de la date du signal à la bougie d'entrée ; extrema antérieurs à la décision possibles ; `now` de simulation ignoré | 2 |
| A04 | P0 | Données + code | Deux exécutions sans ticket ; `_match_execution` direction/date et symbole XAUUSD ; match incorrect possible | 3 |
| A05 | P0 | Reproduit | Un deal partiel est retourné comme trade clôturé ; risque et PnL erronés | 3 |
| A06 | P0 | Cooldown reproduit ; drawdown démontré par code | Max(perte réalisée, flottante), blocage de série de pertes après expiration cooldown ; RR du dernier TP non pondéré | 4 |
| A07 | P0 | Reproduit | `VALIDATED` sans AI après exception interceptée et commit ; pas de revalidation systématique prix/risque après AI | 5 |
| A08 | P0 | Reproduit + données | Accord même modèle, niveaux divergents et confirmations fausses acceptés ; 96 non rejetés sans preuve AI, causes historiques indéterminées | 5 |
| A09 | P1 | Mesuré, cause à qualifier | Trou M15 11 j 15 h 45 min ; timestamp broker estimé et tick toléré 120 s ; qualité du backtest à garantir | 1 |
| A10 | P1 | Code constaté | Displacement et retest recherchés dans fenêtres indépendantes ; causalité de leur ordre non imposée explicitement | 6 |
| A11 | P1 | Code constaté | Score de confluence évalué avant plan final des TP ; score non calibré statistiquement | 6 |
| A12 | P1 | Code constaté | Backtest mono TP et simulation multi TP ; annualisation et drawdown de strategy_evaluator à vérifier | 7 |
| A13 | P1 | Données + code | 131 états expirés non résolus ; TRADE_LIVE sans exécution ; défaut d'étiquetage et de journalisation des évaluations | 3/5/8 |
| A14 | P1 | Données | 0 backtest/dataset persisté ; ne démontre pas leur absence hors base | 7/10 |
| A15 | P1 | Code constaté | Dashboard `fetchJSON` retourne des valeurs de repli à zéro après erreurs ; source ALL peut mélanger plusieurs sources | 8 |
| A16 | P1 | Catalogue constaté ; risque à qualifier | RLS authenticated à `qual=true` sur signals et performance_trades, aucun CHECK métier recensé, identité acteur à vérifier | 8 |
| A17 | P1 | Code + trace | Timestamp AI/risque identique à generated_at ; 79–82 s avant livraison ; absence de preuve de fraîcheur au moment de diffusion | 5 |
| A18 | P1 | Code + données | Couverture calendrier limitée et absence de valeurs actual ; 0 news_impact_analysis à la baseline | 6 |

La priorité P0 désigne un obstacle à la confiance ou à la sécurité des signaux, pas une preuve de perte financière réalisée. Les corrections seront effectuées en respectant les phases prévues, en commençant par la qualité des données. Ne pas corriger les articles du registre dans cette phase.

## 8. Gate 0 et réception de la phase

| Critère du gate 0 | Preuve | Verdict |
|---|---|---|
| Référence et état du dépôt identifiés | Branche, commit, diff, empreinte, versions et configuration non secrète | PASS |
| Périmètre cartographié | Matrice exigences/modules/tests et état des contrats | PASS |
| Traçabilité réelle et rejet | Signal, risque, AI, notifications, simulation, deux rejets et NO_TRADE documentés | PASS avec limites explicites |
| Comparaison schéma/code/migrations | Révision identique, tables/colonnes, types principaux, PK/FK, unicités, RLS/grants inspectés | PASS diagnostic ; validation d'accès réelle différée |
| Baseline et anomalies classées | Lectures Supabase, chiffre par source et variantes, preuves reproductibles | PASS |
| Outils de qualité | pytest 242/242, Ruff, mypy, build OK | PASS |
| Limites MT5/production | Pas de deal broker clôturé vérifié ; accès direct poste non certifié, tests réels prévus en phase 1/3/9 | PASS diagnostic ; test d'intégration non acquis |

**Décision : PASS technique de la phase 0.** La validation concerne la réalisation du diagnostic, pas la conformité fonctionnelle de tout le bot ou sa rentabilité. Les P0 restent ouverts et les résultats ACTUAL restent indéterminés. L'ouverture de la phase 1 est conditionnée à l'acceptation du présent diagnostic ; aucune tâche de phase 1 n'est engagée.

**Retour arrière :** aucune modification fonctionnelle à annuler ; seuls ce rapport et le suivi documentaire de la feuille de route sont ajoutés/modifiés. Les tests ont généré des fichiers temporaires hors workspace de production et le build a régénéré les artefacts Next.js. Les changements de source préexistants restent en place. Aucune donnée Supabase modifiée.

### Références des preuves

- [Feuille de route](FEUILLE_DE_ROUTE_AUDIT_AMELIORATION.md), [spécification](TECHNICAL_SPECIFICATION.md), [architecture](../ARCHITECTURE.md).
- Requêtes Supabase SELECT agrégées du référentiel de la feuille de route ; catalogues `information_schema.columns`, `pg_constraint`, `pg_class`, `pg_policies`, `information_schema.role_table_grants` ; jointures `signals`, `risk_assessments`, `signal_analyses`, `notification_deliveries`, `performance_trades`, `market_candles`, `user_executions` sur les trois UUID ci-dessus. Reproductibilité : filtrer `signals.id` sur chaque UUID, puis contrôler les tables enfants par signal_id et les bougies clôturées avant generated_at.
- [Runner](../app/market_data/runner.py), [session](../app/database/session.py), [pipeline](../app/pipeline/deterministic.py), [worker](../app/pipeline/signal_worker.py), [consensus](../app/ai/consensus_engine.py), [plan TP](../app/risk/take_profit_engine.py), [risque](../app/risk/risk_engine.py), [state tracker](../app/risk/state_tracker.py), [simulation](../app/performance/simulation.py), [outcome engine](../app/performance/outcome_engine.py), [MT5](../app/market_data/mt5_connector.py), [réconciliation](../app/performance/mt5_sync.py).
