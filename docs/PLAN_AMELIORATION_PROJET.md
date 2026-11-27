# Plan détaillé d'amélioration du bot de trading

**Objectif :** faire évoluer le bot vers une plateforme de signaux fiable,
mesurable, sécurisée et exploitable, sans confondre rapidité technique et
rentabilité financière.

**Périmètre actuel :** application Python/FastAPI, intégration MetaTrader 5,
PostgreSQL/Supabase, pipeline de signaux déterministe assisté par IA, Telegram,
suivi de performance et dashboard Next.js. La configuration ne prend actuellement
en charge que XAUUSD. L'exécution automatique des ordres doit rester désactivée.

Ce plan est priorisé à partir de l'état du code et des derniers résultats de
validation connus. Les estimations de durée sont indicatives : elles devront être
réévaluées après le découpage en tickets.

## 1. État de départ et critères de réussite

### État de départ connu

- **220 tests Python réussis**, Ruff réussi et build Next.js réussi lors des
  dernières validations disponibles.
- **13 erreurs mypy** restent à corriger, notamment dans les intégrations IA et
  MCP.
- Le contrôle de consensus IA du worker s'exécute seulement lorsqu'un
  orchestrateur est configuré. Or, sa création dépend actuellement de la
  configuration fournisseur. Si la validation IA est obligatoire, une
  configuration absente ne doit pas laisser passer le signal. Voir
  [`runner.py`](../app/market_data/runner.py) et
  [`signal_worker.py`](../app/pipeline/signal_worker.py).
- Le snapshot de risque mélange les sources de trades et ne consolide pas encore
  le drawdown quotidien réalisé et flottant dans une mesure unique. Voir
  [`state_tracker.py`](../app/risk/state_tracker.py).
- Le proxy dashboard limite les routes et protège l'appel au backend avec un
  token serveur, mais il faut aussi contrôler l'identité et les droits du visiteur.
  Voir [`route.ts`](../dashboard/app/api/dashboard/%5B...path%5D/route.ts).
- Certaines erreurs d'API du dashboard sont remplacées par des valeurs de
  repli : l'interface peut afficher des données vides ou nulles au lieu d'indiquer
  que le service est indisponible. Voir
  [`page.tsx`](../dashboard/app/page.tsx).
- Les tests de couverture RLS vérifient notamment le texte des migrations. Ils
  ne remplacent pas une validation des migrations et politiques sur PostgreSQL
  réel. Voir [`test_database_security.py`](../tests/unit/test_database_security.py).
- Le projet est conçu pour émettre et suivre des signaux manuels ; les résultats
  actuels ne permettent pas, à eux seuls, de conclure à la rentabilité d'une
  stratégie.

Les résultats de validation ci-dessus sont un **point de départ connu**, pas une
garantie que le workspace est toujours identique. Relancer les commandes de
validation avant chaque livraison.

### Définition de « performant »

Le projet sera considéré comme mieux préparé lorsqu'il pourra démontrer :

1. qu'un signal ne contourne ni la validation configurée ni les contrôles de
   risque ;
2. que les valeurs de risque reflètent les positions et transactions de la bonne
   source ;
3. que les pannes de données, de base, d'IA ou de notification sont détectées et
   présentées clairement ;
4. que les temps de réponse et retards du pipeline sont mesurés sous une charge
   représentative ;
5. que les résultats de stratégie ont été évalués sur des données séparées,
   avec coûts réalistes et sans fuite temporelle ;
6. que les migrations, droits et secrets sont validés dans un environnement de
   préproduction ;
7. que toute évolution conserve l'interdiction d'exécution automatique des
   ordres, sauf décision de produit distincte, revue et approbation explicite.

## 2. Ordre des priorités

| Priorité | Chantier | Résultat attendu |
|---|---|---|
| **P0 — Bloquant** | Validation IA, accès dashboard, calcul du risque, erreurs mypy | Aucun chemin critique silencieusement contourné ou trompeur |
| **P1 — Avant préproduction** | Tests PostgreSQL/MT5, CI complète, secrets et migrations | Déploiement reproductible et contrôles vérifiés sur les intégrations réelles |
| **P2 — Mesurer et améliorer** | Performance, supervision, UX, stratégie hors échantillon | SLO mesurables, interface explicite et qualité de signaux évaluée |
| **P3 — Après stabilisation** | Multi-actifs, montée en charge, optimisations avancées | Évolution fondée sur des besoins et mesures, sans complexité prématurée |

## 3. Plan d'exécution détaillé

### Phase 0 — Sécuriser les chemins critiques (P0)

**Objectif :** éliminer les situations où un signal peut continuer alors qu'un
contrôle obligatoire ou une donnée importante manque.

#### Travaux

- [ ] Formaliser dans la configuration si la validation IA est obligatoire ou
  facultative. Avec la configuration obligatoire, rejeter explicitement le signal
  si aucun orchestrateur n'est disponible.
- [ ] Ajouter des tests pour l'absence de clés fournisseurs, l'échec des deux
  fournisseurs, les réponses mal formées, les timeouts et les décisions
  contradictoires.
- [ ] Préserver une réponse opérationnelle claire pour chaque cause de rejet,
  sans transformer un échec en `NO_TRADE` indifférencié ou en succès apparent.
- [ ] Ajouter une authentification du visiteur au dashboard et vérifier les droits
  par utilisateur. Si l'accès est strictement privé, documenter et tester le
  contrôle réseau qui l'assure. Le token backend reste uniquement côté serveur.
- [ ] Ne transmettre au navigateur que les champs nécessaires ; maintenir la
  liste de routes autorisées et vérifier les paramètres de requête.
- [ ] Remplacer les fallbacks silencieux de l'interface par des états distincts :
  chargement, données disponibles, absence réelle de données, erreur et données
  périmées.
- [ ] Corriger les erreurs mypy et garder les contrôles stricts dans la CI.
- [ ] Vérifier que les fichiers d'environnement ne sont pas suivis par Git.
  Si un secret réellement utilisé a déjà été versionné, le révoquer/renouveler ;
  retirer le fichier de l'arbre courant ne révoque pas un secret déjà exposé.

#### Critères de sortie

- Tests démontrant que l'absence de validation IA requise ne peut pas produire
  ou notifier un signal candidat.
- Tests HTTP prouvant qu'un visiteur non authentifié ou non autorisé ne lit
  aucune donnée du dashboard.
- Une panne API est visible comme une panne, jamais comme une performance à zéro.
- `python -m mypy app` et les étapes Python de CI passent sans erreur.
- Aucun secret de test ou de production dans le dépôt, les logs ou les bundles
  navigateur.

### Phase 1 — Rendre le risque cohérent et vérifiable (P0/P1)

**Objectif :** garantir que les garde-fous utilisent des données financières
correctement qualifiées.

#### Travaux

- [ ] Définir les sources et états de transaction : signal émis, exécution
  confirmée, position ouverte, position clôturée, simulation et historique MT5.
  Ne pas les agréger sans règle métier explicite.
- [ ] Filtrer les calculs par source et compte. Une performance simulée ne doit
  pas modifier silencieusement le drawdown d'un compte réel ou démo.
- [ ] Définir le drawdown quotidien à partir d'une référence d'equity au début
  de journée et des variations réalisées et flottantes cohérentes. Spécifier le
  fuseau horaire et le traitement des dépôts/retraits.
- [ ] Calculer l'exposition ouverte à partir des positions réellement suivies et
  rapprochées avec MT5 ; distinguer ce calcul du nombre de signaux autorisés.
- [ ] Définir si le budget quotidien est réservé à la création du signal, à sa
  confirmation d'exécution, ou à l'ouverture de position. Libérer ou recalculer
  les réservations annulées/expirées.
- [ ] Vérifier avec les spécifications du broker les unités de tick, point,
  spread, commission, slippage, valeur de tick, devise du compte, volume minimum,
  incrément et volume maximum.
- [ ] Tester les cas de perte journalière, position partiellement clôturée,
  positions multiples, trade simulé, trade réel, PnL nul, equity invalide,
  déconnexion MT5 et transactions dupliquées.
- [ ] Rendre les opérations de rapprochement idempotentes : traiter deux fois le
  même deal ne doit pas doubler le PnL ou créer plusieurs trades.

#### Critères de sortie

- Chaque snapshot de risque expose la source et l'heure des données utilisées.
- Des tests comparent les calculs avec des valeurs attendues indépendamment
  calculées, y compris les spécifications broker.
- Une donnée de compte manquante, incohérente ou périmée provoque un rejet
  explicite ou un état non prêt ; elle ne devient pas un risque nul.
- Les scénarios réels et simulés sont couverts séparément.

### Phase 2 — Fermer les écarts de validation et d'intégration (P1)

**Objectif :** faire correspondre les tests à l'environnement réellement utilisé.

#### Travaux

- [ ] Définir une matrice unique de versions Python supportées et l'aligner entre
  `pyproject.toml`, CI, documentation et déploiement.
- [ ] Conserver en CI les tests, Ruff, mypy et le build dashboard ; ajouter des
  contrôles adaptés aux migrations et aux types de tests de sécurité.
- [ ] Exécuter les migrations sur une base PostgreSQL éphémère ou de
  préproduction, depuis une base vide puis depuis la version précédente.
- [ ] Vérifier RLS avec des sessions et acteurs distincts : lecture autorisée,
  isolation entre acteurs, accès refusé aux tables internes et privilèges
  `anon`/`PUBLIC` correctement retirés.
- [ ] Ajouter des tests d'intégration du proxy Next.js : allowlist, authentification,
  query string, timeout, réponse backend non-2xx et indisponibilité backend.
- [ ] Utiliser des adaptateurs simulés pour MT5 dans les tests unitaires, et
  réserver les tests contre un terminal/base réels à un environnement approuvé.
- [ ] Documenter les versions de schéma, la procédure de rollback et les étapes
  de migration/retour arrière.

#### Critères de sortie

- Toutes les étapes locales pertinentes passent également dans la CI.
- Migrations et politiques RLS validées sur PostgreSQL, et pas seulement par
  recherche textuelle.
- Échec d'une migration ou d'une intégration détecté avant la livraison.
- Aucun test de production n'exécute d'ordre financier.

### Phase 3 — Mesurer les performances avant optimisation (P2)

**Objectif :** améliorer la réactivité sans sacrifier la justesse ni ajouter des
optimisations non justifiées.

#### Mesures à instrumenter

- Latence p50/p95/p99 des routes dashboard et API, en séparant les endpoints
  locaux des appels externes.
- Durée de chaque étape du pipeline : collecte, validation de données,
  indicateurs, stratégie, risque, fournisseurs IA, persistance et notification.
- Âge du dernier tick et de la dernière bougie ; retard du scheduler et tâches
  manquées.
- Temps de requêtes SQL, connexions actives, attentes de pool, nombre de lignes
  lues et plans `EXPLAIN ANALYZE` des routes lentes.
- Taux d'erreur, timeouts, retries et indisponibilité pour MT5, PostgreSQL, IA
  et Telegram.
- Temps de chargement initial du dashboard et poids des ressources navigateur.

#### Travaux

- [ ] Créer un jeu de charge reproductible : nombre de signaux, historique,
  utilisateurs simultanés et fréquence de rafraîchissement.
- [ ] Capturer une baseline en local puis en préproduction ; fixer les objectifs
  p95/p99 après mesure, en tenant compte du broker et des fournisseurs externes.
- [ ] Examiner les requêtes lentes et plans SQL avant d'ajouter des index ou du
  cache. Vérifier la sélectivité et le coût de chaque index.
- [ ] Optimiser seulement les goulots observés : pagination, colonnes chargées,
  requêtes répétées, appels dashboard en parallèle ou calculs redondants.
- [ ] Ajouter des retries bornés avec backoff pour les erreurs transitoires ;
  ne pas répéter une opération financière ou non idempotente sans clé
  d'idempotence.
- [ ] Séparer les métriques internes de la latence des fournisseurs IA, qui ne
  peut pas être contrôlée par le bot.

#### Critères de sortie

- Baseline et objectifs de latence consignés, avec le matériel, le volume et
  l'environnement de test.
- Aucune régression de justesse, de sécurité ou de risque suite à une optimisation.
- Toute amélioration annoncée est comparée au même scénario de charge.

### Phase 4 — Valider la stratégie sans fuite de données (P1/P2)

**Objectif :** évaluer la logique de signal sur des données historiques
représentatives, sans prétendre qu'un backtest garantit des gains futurs.

#### Travaux

- [ ] Vérifier la qualité, le fuseau, les trous, doublons, bougies incomplètes et
  changements de spécifications des données historiques.
- [ ] Vérifier que les indicateurs, niveaux et décisions à l'instant `t`
  n'utilisent aucune donnée future, y compris lors des resamplings H1/M15.
- [ ] Inclure spread variable, commission, slippage, swaps, latence, exécutions
  manquées et ambiguïtés SL/TP selon les données disponibles.
- [ ] Séparer les données chronologiquement en entraînement, validation et test
  final hors échantillon ; effectuer du walk-forward. Ne pas régler les
  paramètres sur le jeu final.
- [ ] Comparer la stratégie à des baselines simples et à une version sans IA,
  pour mesurer la contribution propre de chaque couche.
- [ ] Rapporter au minimum le nombre de trades, expectancy, profit factor,
  drawdown maximum, Sharpe/Sortino si les hypothèses le permettent, frais,
  exposition et résultats par session/régime.
- [ ] Définir avant l'évaluation les seuils de passage, la taille minimale de
  l'échantillon et les critères de rejet. Inclure l'incertitude et les périodes
  défavorables.
- [ ] Enregistrer les versions de stratégie, paramètres, données et modèle IA
  afin que les résultats soient reproductibles.

#### Critères de sortie

- Backtest reproductible, coûts inclus et absence de fuite temporelle démontrée.
- Rapport hors échantillon avec périodes perdantes et limites clairement
  présentées.
- Aucune affirmation de rentabilité basée uniquement sur des résultats simulés
  ou sur une petite série de trades.

### Phase 5 — UX, supervision et préparation opérationnelle (P1/P2)

**Objectif :** rendre l'état réel du système immédiatement compréhensible et
préparer la reprise après incident.

#### Travaux

- [ ] Afficher dans le dashboard la fraîcheur des données, l'état MT5, l'état
  backend, la disponibilité IA, l'heure de mise à jour et l'état de chaque flux.
- [ ] Différencier explicitement `0`, « aucune donnée », « chargement »,
  « données anciennes » et « erreur ».
- [ ] Ajouter des filtres cohérents par date, symbole, stratégie et source
  (`ACTUAL`/`SIMULATED`) ; présenter séparément performances réelles et papier.
- [ ] Vérifier lisibilité mobile, navigation clavier, contrastes et messages
  d'erreur compréhensibles.
- [ ] Connecter `/metrics` à Prometheus/Grafana ou à la solution d'exploitation
  choisie ; créer des alertes utiles pour tick périmé, pipeline bloqué, erreurs
  répétées, DB indisponible et échecs Telegram.
- [ ] Définir et tester sauvegarde, restauration, rétention, rotation des secrets,
  procédure de reprise et responsable d'astreinte.
- [ ] Rédiger un runbook par incident fréquent : terminal arrêté, token manquant,
  migration échouée, fournisseur IA indisponible, base pleine ou données
  incohérentes.

#### Critères de sortie

- L'opérateur peut distinguer en quelques secondes un manque de signal d'une
  panne de collecte ou d'API.
- Les alertes ont un seuil, un responsable et une action documentée.
- Une restauration est testée, pas seulement décrite.

### Phase 6 — Élargir le périmètre et la charge uniquement sur preuve (P3)

**Objectif :** préparer une évolution maîtrisée au-delà de l'instrument actuel.

- [ ] Avant d'ajouter le Forex, remplacer la restriction XAUUSD par une
  configuration par instrument, validée selon le broker.
- [ ] Définir pour chaque symbole : sessions, fuseau, précision, tick/point,
  valeur de tick, devise de cotation/compte, coûts, volume minimal et limites
  d'exposition.
- [ ] Ajouter les symboles un par un, avec tests spécifiques et données
  historiques propres à chacun ; recalibrer le risque au niveau portefeuille.
- [ ] N'introduire file de messages, cache distribué ou services séparés que si
  les mesures démontrent une limite de l'architecture actuelle.
- [ ] Si le périmètre évolue vers l'exécution automatique, traiter cela comme un
  projet distinct avec revue de sécurité, conformité, risque, simulation et
  approbation explicite.

## 4. Indicateurs de suivi du projet

À suivre dans chaque version ou revue mensuelle :

| Indicateur | Cible de progression |
|---|---|
| Contrôles CI | Tests, Ruff, mypy et build dashboard tous verts |
| Chemins critiques IA | Aucune validation obligatoire contournable |
| Calculs de risque | Tests réels/simulés séparés et valeurs de référence indépendantes |
| Sécurité dashboard | Aucun accès non authentifié ou hors périmètre |
| Migrations | Upgrade testé sur PostgreSQL et procédure de reprise vérifiée |
| Performance | p95/p99 mesurés sous scénario documenté, sans régression inexpliquée |
| Données de marché | Fraîcheur et complétude contrôlées avant analyse |
| Backtests | Coûts inclus, chronologie respectée, test final non utilisé pour optimiser |
| UX opérationnelle | Panne, absence de données et donnée périmée visuellement distinctes |
| Rentabilité | Aucune conclusion sans échantillon hors échantillon et résultats vérifiés |

Les seuils numériques de latence, disponibilité et performance de stratégie
doivent être fixés après la baseline et avant les tests d'acceptation. Ne pas les
choisir après avoir vu les résultats.

## 5. Ordre de livraison proposé

1. **Lot A — P0 :** validation IA obligatoire, authentification dashboard,
   erreurs UX explicites et correction mypy.
2. **Lot B — P0/P1 :** source et état des transactions, drawdown et exposition,
   validation du dimensionnement avec données broker.
3. **Lot C — P1 :** tests PostgreSQL/RLS, intégration du proxy, matrice CI et
   migrations de préproduction.
4. **Lot D — P2 :** métriques et baseline de charge, corrections ciblées des
   goulots d'étranglement.
5. **Lot E — P1/P2 :** validation historique hors échantillon et rapport de
   performance reproductible.
6. **Lot F — P2 :** amélioration UX, alertes, sauvegarde/restauration et exercices
   de reprise.
7. **Lot G — P3 :** extension multi-instruments après validation du modèle de
   risque et du support broker.

Ne pas passer un lot en production parce que le code « fonctionne sur ma
machine » : ses critères de sortie, tests, revue et procédure de retour arrière
doivent être satisfaits.

## 6. Commandes de validation locales

Depuis la racine du dépôt sous PowerShell :

```powershell
python -m pytest
python -m ruff check app tests migrations
python -m mypy app
```

Pour le dashboard :

```powershell
Set-Location dashboard
npm run build
```

Exécuter les migrations uniquement sur une base locale jetable ou un
environnement de préproduction explicitement approuvé, jamais par inadvertance
sur la base de production.

## 7. Documents de référence

- [Spécification technique](TECHNICAL_SPECIFICATION.md)
- [Monitoring et opérations](OPERATIONS_AND_MONITORING.md)
- [Runbook opérationnel](OPERATIONS_RUNBOOK.md)
- [Sécurité de la base](DATABASE_SECURITY.md)
- [Rapport de performance](RAPPORT_PERFORMANCE_FR.md)
- [État d'implémentation](IMPLEMENTATION_STATUS.md)
