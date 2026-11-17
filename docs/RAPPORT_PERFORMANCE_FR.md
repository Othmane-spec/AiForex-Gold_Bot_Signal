# Rapport de suivi des performances XAUUSD

## Audit initial

Au moment de l'audit Supabase :

- 72 signaux étaient enregistrés.
- 1 exécution manuelle était enregistrée.
- 0 résultat clôturé (`trade_outcomes`) était enregistré.
- Les données de marché disponibles comprenaient des bougies M15 et H1.

Le dashboard ne pouvait donc pas afficher un win rate réel. Une clôture directe dans MT5 ne crée pas automatiquement un résultat Supabase.

## Implémentation

Le schéma ajoute :

- les niveaux `TP1`, `TP2`, `TP3`, la session, la stratégie et les métadonnées de performance sur les signaux ;
- `performance_trades`, avec une source explicite `ACTUAL` ou `SIMULATED` ;
- `trade_exits`, pour conserver les sorties partielles et leurs allocations ;
- une migration Alembic `c3a9d8e7f6b5`.

Le moteur `app/performance/outcome_engine.py` :

- attend d'abord que l'entrée soit touchée ;
- applique TP1/TP2/TP3 avec les allocations 40 % / 35 % / 25 % ;
- détecte le SL ;
- respecte l'ordre chronologique des bougies ;
- marque `AMBIGUOUS` une bougie qui touche à la fois SL et TP ;
- produit `WIN`, `LOSS`, `BREAK_EVEN`, `PARTIAL_WIN`, `OPEN` ou `EXPIRED`.

Les statistiques de `app/performance/metrics.py` excluent `OPEN`, `EXPIRED` et `CANCELLED` des trades complétés. Le win rate compte les trades complétés avec un PnL positif, y compris les `PARTIAL_WIN`.

Le flux Telegram manuel crée maintenant un enregistrement `ACTUAL` ouvert puis le clôture avec le résultat saisi. Aucun PnL n'est inventé lorsqu'il n'existe pas de volume, prix d'exécution ou résultat MT5 fiable.

La synchronisation MT5 lit maintenant les deals clôturés, les regroupe par position, additionne profit/commission/swap et rapproche uniquement les positions XAUUSD avec un signal envoyé et une exécution Telegram unique. Le trade est alors clôturé automatiquement dans l'historique avec son PnL broker et son R basé sur le mouvement de prix.

## Validation

- Migration Supabase appliquée : `c3a9d8e7f6b5 (head)`.
- Tests Python : **161 réussis**.
- Tests du moteur de performance : **3 réussis**.
- Build dashboard Next.js : **réussi**.

## Limites importantes

- Les trades MT5 sans rapprochement unique avec un signal Telegram restent exclus des statistiques du bot.
- Les anciennes lignes `signals` ne possèdent pas rétroactivement les niveaux TP détaillés qui n'étaient pas stockés avant la migration.
- Le dashboard actuel expose les nouveaux KPI de profit factor et drawdown, mais les vues avancées par stratégie/session, le tableau complet avec filtres et les graphiques TP détaillés nécessitent encore leur écran/API dédié.
- Une prise de TP1 seule laisse le trade `OPEN` jusqu'à la clôture finale ; le résultat final MT5 est utilisé pour le win/loss et le PnL.

En conséquence, aucune conclusion de rentabilité historique ne doit être tirée tant que des résultats clôturés vérifiés ne sont pas enregistrés.
