# Rapport d'audit technique et fonctionnel

## Verdict

**Le bot est techniquement prêt pour une validation contrôlée, mais le démarrage des signaux reste bloqué tant qu'un statut d'actualités fiable n'est pas fourni.**

## Résultats vérifiés

- **154/154 tests automatisés réussis**.
- Couverture globale : **73 %**.
- Aucun appel automatisé à `order_send` détecté.
- Le calcul des TP1/TP2/TP3 et leur formatage Telegram sont implémentés.
- Le schéma IA, la réutilisation du moteur de base de données, la gestion des gaps de marché et la détection des pullbacks disposent de tests de régression.
- Supabase/PostgreSQL : connexion réelle validée avec `SELECT 1` et schéma public accessible.
- MT5 : connexion réelle validée et symbole XAUUSD sélectionné ; aucun ordre n'a été envoyé.

## Points bloquants

### 1. Le périmètre XAUUSD uniquement n'était pas garanti

Ce point a été corrigé : la configuration rejette maintenant tout mapping autre que XAUUSD, tout en conservant les suffixes broker.

Références : [config.py:149](../app/config.py#L149), [runner.py:142](../app/market_data/runner.py#L142).

### 2. Le filtrage des actualités est fail-closed, mais aucun calendrier automatique n'est intégré

Le statut n'est plus forcé à `CLEAR`. Il est maintenant `UNAVAILABLE` par défaut et bloque les signaux tant qu'une source fiable ne fournit pas explicitement `CLEAR`. Aucun fournisseur automatique de calendrier économique n'est encore intégré.

Référence : [runner.py:208](../app/market_data/runner.py#L208).

### 3. Une erreur Telegram pouvait être signalée comme un succès

Ce point a été corrigé : le worker retourne maintenant `TELEGRAM_FAILED` si une notification configurée n'a pas été livrée.

Référence : [signal_worker.py:271](../app/pipeline/signal_worker.py#L271).

### 4. L'intégration MT5 a été renforcée et validée

Le connecteur réutilise maintenant la connexion, sélectionne explicitement le symbole et dispose de tests simulés. Une connexion réelle à XAUUSD a également été validée sans appel d'exécution.

Référence : [mt5_connector.py:46](../app/market_data/mt5_connector.py#L46).

### 5. La couverture des stratégies principales reste à augmenter

- EMA Pullback : **55 %**
- Breakout + Retest : **44 %**
- Liquidity Sweep + MSS : **40 %**
- Connecteur MT5 : **24 %**
- Bot Telegram : **20 %**

Des scénarios SELL supplémentaires ont été ajoutés, mais la couverture complète de scénarios historiques MT5 reste à effectuer.

## Problèmes de validation technique

- Ruff signale encore **225 violations** dans l'ensemble du dépôt.
- mypy exécuté avec Python 3.14 signale **20 erreurs de typage** dans 7 fichiers. L'exécution avec la configuration du projet Python 3.11 est également bloquée par l'interpréteur 3.11 absent de cette machine.
- Pytest signale **9 avertissements** de connexions SQLite non fermées. Cela concerne uniquement les tests locaux utilisant SQLite ; votre production utilise Supabase/PostgreSQL et ce comportement n'a pas été validé sur une instance Supabase réelle.
- Le dépôt contient des modifications non validées dans [session_engine.py](../app/sessions/session_engine.py), [multi_strategy_engine.py](../app/strategies/multi_strategy_engine.py) et [test_sessions.py](../tests/unit/test_sessions.py).

## Procédure de démarrage contrôlé

1. Vérifier la connexion Supabase et le terminal MT5.
2. Vérifier que le mapping est uniquement `XAUUSD=<symbole_broker>`.
3. Ne pas utiliser `BOT_NEWS_STATUS=CLEAR` sans validation manuelle d'un calendrier économique fiable. La valeur actuelle est `UNAVAILABLE`, donc les signaux sont volontairement bloqués.
4. Configurer Telegram et un identifiant autorisé.
5. Démarrer le worker :

   ```powershell
   .\.venv\Scripts\python.exe -m app.market_data.runner
   ```

6. Vérifier la réception Telegram et effectuer les opérations uniquement manuellement sur un compte démo.

## Conclusion

Le bot ne doit pas être considéré comme pleinement prêt pour produire des signaux tant qu'un filtre d'actualités réel n'est pas connecté. Les validations techniques Supabase, MT5 et les tests automatisés sont maintenant positives. Il faut encore :

1. intégrer un véritable fournisseur de calendrier économique ;
2. compléter les scénarios historiques et les tests d'intégration MT5 ;
3. corriger les violations Ruff et résoudre l'environnement mypy ;
4. valider ou isoler les modifications actuellement non commitées.
