# Plan de correction et d’amélioration du bot de signaux

Ce plan transforme l’audit de la version `9d663f8` en tickets à implémenter. Il complète le [plan d’amélioration du projet](PLAN_AMELIORATION_PROJET.md). Le périmètre couvre la génération de signaux, leur validation, leur diffusion et la mesure de leurs résultats. L’exécution des ordres reste manuelle.

Lors de l’audit de référence, les 220 tests Python, Ruff et le build Next.js ont réussi. Mypy a signalé des erreurs dans les modules IA et MCP. Ces résultats servent de référence pour vérifier les régressions.

## État vérifié le 14 décembre 2026

- **Tâches 1 à 7 terminées côté code.** Les contrôles ont réussi avec 230 tests Python, Ruff, mypy et le build Next.js.
- **Vérification locale.** L’API, PostgreSQL et le dashboard répondent. Le proxy refuse un envoi de test sans jeton administrateur. Une requête authentifiée avec un corps invalide atteint la validation FastAPI sans modifier les préférences.
- **Démonstration MT5.** Le cycle XAUUSD du worker redémarré a chargé 13 événements économiques, persisté 4 résultats simulés et rendu `NO_TRADE` pour conflit entre les stratégies. Le test Telegram précédent a confirmé les envois aux deux chats configurés. Aucun nouveau signal exploitable n’a été émis pendant le cycle contrôlé.
- **Validation restante.** Observer un signal approuvé sur le compte démo, vérifier sa réception et enregistrer son résultat après une exécution manuelle. Les tests automatisés couvrent les principales transitions et les envois simulés. Cette validation opérationnelle ne mesure pas la rentabilité des stratégies.

### Vérification de l’absence de nouveaux signaux Telegram

- Un candidat BUY à 54/100 bloquait un candidat SELL à 83/100. L’arbitrage détecte désormais les conflits uniquement entre candidats qui atteignent le seuil de confluence.
- Le cycle suivant a révélé deux anciennes positions ouvertes dans la base alors que le compte démo MT5 indiquait zéro position. Le worker utilise désormais le compteur du compte MT5 connecté pour vérifier le plafond d’exposition. Le refus déjà enregistré reste dans l’historique.

## P0 — Fiabiliser les décisions et les statuts

### 1. Isoler le risque du compte des résultats simulés

- [x] Filtrer sur `source == "ACTUAL"` les requêtes qui calculent les positions ouvertes, le PnL journalier et les séries de pertes du compte. Le budget de signaux compte les statuts autres que `REJECTED`.
- [x] Calculer les indicateurs en `R` et convertir les simulations en USD d’après le capital et la fraction de risque configurés. Le dashboard recalcule les valeurs historiques de simulation à partir du `R` stocké.
- **Acceptation.** Ajouter un trade réel et un trade simulé pour le même signal. Faire varier le PnL et le statut du trade simulé doit laisser identiques l’exposition, le PnL du jour et la durée de pause du compte. Refaire le scénario avec une perte réelle pour vérifier que le blocage se déclenche bien.
- **Fichiers.** [Calcul du risque](../app/risk/state_tracker.py), [persistance de la simulation](../app/performance/simulation.py), [tests du risque](../tests/unit/test_risk_state_tracker.py).

### 2. Appliquer la politique IA et distinguer l’état de livraison

- [x] Rendre explicites les modes déterministe, IA à un modèle et IA à deux modèles. Le démarrage du worker exige une clé pour les modes IA.
- [x] Séparer validation et diffusion, conserver le résultat par chat et retenter les notifications échouées pendant la validité du signal. Le test de livraison partielle vérifie que le destinataire déjà servi ne reçoit pas de doublon.
- **Acceptation.** Couvrir l’absence de clé, la panne d’un modèle, le désaccord, le mode déterministe, Telegram désactivé, la livraison partielle puis la reprise. Une diffusion complète doit correspondre à des envois confirmés pour tous les chats configurés.
- **Fichiers.** [Configuration](../app/config.py), [démarrage du worker](../app/market_data/runner.py), [traitement du signal](../app/pipeline/signal_worker.py), [tests du worker](../tests/unit/test_signal_worker.py).

### 3. Distinguer un calendrier indisponible d’un calendrier sans événement

- [x] Conserver la dernière synchronisation réussie et la période couverte par le flux. Lors d’un échec, garder le cache et contrôler la fraîcheur et la couverture.
- [x] Propager `UNAVAILABLE` au contrôle du risque lorsque les données manquent. Une réponse vide valide reste exploitable pendant sa fenêtre de couverture.
- **Acceptation.** Tester le premier démarrage pendant une panne, une panne avec cache encore valide, un cache périmé et une réponse vide valide. Vérifier que le résultat affiché distingue les quatre cas.
- **Fichiers.** [Synchronisation](../app/news/calendar_sync.py), [filtre d’actualité](../app/news/risk_manager.py), [processus de collecte](../app/market_data/runner.py), [tests du calendrier](../tests/test_economic_news.py).

## P1 — Corriger les données utilisées pour le signal

### 4. Aligner H1 et M15 à la clôture de l’heure

- [x] Collecter H1 avant M15 et vérifier les deux dernières clôtures attendues. Retenter les bougies manquantes par intervalles de 20 secondes pendant une fenêtre de 3 minutes et conserver la clé d’idempotence.
- **Acceptation.** À 10 h 00 UTC, l’analyse utilise la H1 ouverte à 9 h 00 et la M15 ouverte à 9 h 45. Si la H1 de 9 h 00 arrive en retard, l’analyse attend sa disponibilité, puis s’exécute une seule fois.
- **Fichiers.** [Planificateur](../app/market_data/scheduler.py), [worker de collecte](../app/market_data/runner.py), [tests du planificateur](../tests/unit/test_market_data_scheduler.py).

### 5. Rendre le suivi Telegram et le spread propres à chaque instrument

- [x] Utiliser le symbole canonique dans les messages et récupérer sa cotation via le symbole du courtier. En l’absence d’une cotation fraîche, le suivi peut utiliser les bougies propres à l’instrument.
- [x] Exprimer la limite de spread et la tolérance d’activation en ticks par instrument et les convertir avec le pas de cotation MT5.
- **Acceptation.** Injecter simultanément des signaux XAUUSD et EURUSD avec des cotations distinctes. Chaque signal doit utiliser son propre cours, sa propre limite de spread et son propre libellé. Retirer la cotation EURUSD et vérifier que le traitement XAUUSD continue.
- **Fichiers.** [Configuration des instruments](../app/config.py), [collecte et spread](../app/market_data/runner.py), [notifications de suivi](../app/telegram/lifecycle_notifier.py).

## P2 — Fiabiliser la mesure et l’exploitation

### 6. Harmoniser le backtest et la simulation

- [x] Demander une entrée touchée dans la fenêtre du signal et identifier les bougies qui touchent simultanément le stop et l’objectif comme ambiguës. Ces cas sont exclus des métriques du backtest.
- [x] Rapporter séparément l’activation, les clôtures, les cas ambigus et le résultat net en `R`. Exporter coûts, paramètres et dates. La méthode `run_holdout` produit deux rapports chronologiques et garde les signaux d’entraînement hors de la période de validation.
- **Acceptation.** Sur les mêmes bougies synthétiques, une entrée jamais touchée ne produit aucun trade clôturé, un signal expiré n’est pas activé tardivement et une bougie qui touche plusieurs niveaux suit la règle d’ambiguïté retenue.
- **Fichiers.** [Moteur de backtest](../app/backtesting/engine.py), [moteur de simulation](../app/performance/outcome_engine.py), [tests du backtest](../tests/unit/test_backtesting.py).

### 7. Réserver les actions du dashboard aux administrateurs

- [x] Exiger un jeton administrateur distinct pour modifier les paramètres ou envoyer un test Telegram. Le proxy et FastAPI refusent ces actions aux lecteurs. Lire les paramètres ou l’aperçu ne crée aucune préférence en base.
- **Acceptation.** Un visiteur en lecture peut consulter les données, mais reçoit un refus sur les actions d’administration. Les mêmes actions réussissent pour un administrateur authentifié avec un expéditeur Telegram simulé.
- **Fichiers.** [Routes FastAPI](../app/api/dashboard.py), [proxy Next.js](../dashboard/app/api/notifications/%5B...path%5D/route.ts), [tests API](../tests/unit/test_dashboard_api.py).

### 8. Rétablir les contrôles et valider une session de démonstration

- [x] Envoi Telegram d’un signal XAUUSD approuvé en mode `DUAL_AI`. Le premier signal observé le 15 décembre à 01 h 02 UTC et celui du 17 décembre 2026 à 14 h 16 UTC ont chacun deux envois `NEW_SIGNAL` au statut `SENT`, avec un identifiant de message Telegram pour chaque destinataire.

- [x] Corriger les erreurs mypy des modules IA et MCP. Anthropic traite les blocs texte et remonte une erreur explicite si la réponse n’en contient aucun.
- [x] Secours Gemini enregistré dans la configuration locale. Un nouveau processus charge NVIDIA avec Gemini en secours, un délai de 90 secondes et deux analyses obligatoires. Le mode à un seul modèle est désactivé.
- [x] Vérification du dashboard démo le 17 décembre. La page renvoie HTTP 200 avec les signaux `REJECTED` et les trades `SIMULATED`. Le journal du dashboard expose un rejet pour prix périmés, des bougies H1/M15 manquantes et une erreur de résolution DNS lors de la collecte H1.
- [x] Bilan du 14 décembre 2026 à 18 h 41 UTC au contrôle du 17 décembre. Sur 22 signaux, 16 ont le statut `REJECTED`, 4 `SENT` et 2 `VALIDATED`. Le journal Telegram contient 10 envois `NEW_SIGNAL` avec identifiant de message pour 6 signaux distincts. La base contient 2 simulations clôturées et 3 expirées pour cette période. Les incidents observés comprennent les délais NVIDIA et les interruptions de collecte.
- [ ] Vérifier l’enregistrement du résultat d’une exécution manuelle en démo. Le 17 décembre, l’historique du compte MT5 démo contient zéro transaction d’achat ou de vente depuis le début de la période. Aucun des signaux de la période n’a d’exécution utilisateur ou de résultat manuel enregistré. Reprendre avec un ticket MT5 clôturé et le signal correspondant.
- **Acceptation.** Les contrôles de code réussissent et chaque scénario de démonstration laisse une trace consultable. La validation de fonctionnement et l’évaluation des stratégies sont documentées séparément.
- **Fichiers.** [CI](../.github/workflows/ci.yml), [fournisseurs IA](../app/ai/providers.py), [serveur MCP](../app/mcp_server/server.py).

## Ordre de réalisation

Commencer par les tickets 1 à 3, qui déterminent quand le bot publie un signal et ce que son statut signifie. Poursuivre avec les clôtures H1/M15 et le multi-symboles, puis harmoniser les résultats historiques. Traiter le ticket 7 avant de partager le dashboard avec des lecteurs et terminer par la démonstration de bout en bout.

Depuis la racine du dépôt, vérifier les modifications Python après chaque lot.

```powershell
python -m pytest
python -m ruff check app tests migrations
python -m mypy app
```

Avec les dépendances du dashboard installées, lancer sa compilation après toute modification du proxy, des types ou de l’interface.

```powershell
Set-Location dashboard
npm.cmd run build
```
