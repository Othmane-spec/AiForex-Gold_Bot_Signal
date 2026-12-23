# Feuille de route principale — Audit et amélioration du bot AI Forex & Gold

**Version :** 1.0  
**Date de référence :** 21 décembre 2026  
**Périmètre :** XAUUSD, MetaTrader 5, Python/FastAPI, Supabase PostgreSQL, NVIDIA NIM, Telegram et dashboard Next.js.  
**Mode d'exécution :** signaux et confirmation manuelle ; exécution automatique interdite.  
**État :** plan initial ; aucun changement applicatif ni aucune migration ne sont réalisés par ce document.

## 1. Objectif et principes de travail

Construire un système dont les décisions sont reproductibles, les contrôles de risque vérifiables, les signaux cohérents et les résultats mesurables. Séparer trois questions : le logiciel fonctionne-t-il, les signaux respectent-ils les règles et la stratégie présente-t-elle une performance statistiquement démontrée ? Une réponse positive à la première ne suffit pas pour répondre aux deux autres.

### Règles obligatoires

- Auditer l'existant avant de corriger ; classer chaque anomalie comme démontrée, suspectée ou réfutée et conserver sa preuve.
- Travailler par lots indépendants, versionnés et réversibles. Préserver les modifications déjà présentes dans le workspace ainsi que les fonctionnalités éprouvées.
- Ne pas passer à une phase tant que ses dépendances et ses critères de sortie ne sont pas validés. Une phase bloquée reste ouverte ; documenter le blocage, sans le masquer par des valeurs de repli.
- Ne pas modifier une stratégie ou ses seuils pour obtenir un meilleur résultat sur la période ayant servi à la concevoir. Geler les paramètres, l'échantillon de validation et les critères avant l'évaluation.
- Appliquer le principe de refus en cas d'incertitude critique : données périmées, prix incohérents, consensus requis absent, risque indisponible ou états de compte non fiables.
- Séparer données de production, fixtures, simulations, compte démo et compte réel. Ne jamais transformer une simulation en performance réelle.
- Ne pas supprimer ou réécrire silencieusement l'historique. Versionner les résultats recalculés, préserver l'original et expliciter les différences.
- Effectuer les migrations et essais destructifs uniquement dans un environnement isolé après validation. Les consultations initiales Supabase sont exclusivement en lecture seule.
- Maintenir `ENABLE_AUTO_EXECUTION=false`. Aucune phase n'autorise la négociation automatique ni ne garantit une rentabilité future.

## 2. Architecture et contrats du processus cible

```mermaid
flowchart TD
    A[MT5 : bougies clôturées, ticks, compte] --> B[Ingestion, contrôle et stockage]
    B --> C[Analyse H1 et M15]
    C --> D[Stratégies et arbitration]
    D --> E[Plan de trade et prévalidation du risque]
    E --> F[Consensus AI]
    F --> G[Actualisation du marché et risque final]
    G --> H[Persistance du signal validé]
    H --> I[Telegram]
    H --> J[Simulation versionnée]
    I --> K[Exécution manuelle MT5]
    K --> L[Rapprochement broker]
    J --> M[Performance par source]
    L --> M
    M --> N[Dashboard et recherche supervisée]
```

| Interface | Contrat à garantir | Échec attendu |
|---|---|---|
| MT5 → collecte | Identifiant du symbole, UTC, bid/ask, timeframe, bougies complètes, spécifications broker | Refuser les données invalides ; alerte et nouvelle tentative bornée |
| Collecte → analyse | Série chronologique, unique, couverture et fraîcheur connues ; instant de décision explicite | `NO_TRADE` ou blocage technique tracé |
| Analyse → stratégies | Snapshot unique, version indicateurs, régime, structure, contexte news | Motifs de non-déclenchement enregistrés |
| Stratégie → risque et AI | Candidat déterministe immuable : direction, entrée, SL, cibles, allocations, durée, preuves | Rejet en cas de niveaux incohérents |
| AI → validation finale | Deux analyses indépendantes lorsque requises, décision normalisée, provenance et motif | Rejet ou panne technique distingués |
| Risque → signal | Snapshot du compte et du marché frais, risque monétaire, volume, coûts et limites vérifiés | Aucun signal exploitable sans approbation finale |
| Signal → Telegram | Message correspondant exactement au plan validé, clé d'idempotence | Livraison réessayable, échec observable |
| MT5 → performance | Position, deals, volumes, frais, timestamps, lien d'exécution vérifié | Rapprochement en attente si ambigu |
| Simulation → performance | Rejeu causal avec coûts, cible réelle, version et ambiguïtés | Résultat indéterminé si données insuffisantes |
| Performance → dashboard/apprentissage | Métriques par source, période, stratégie et version ; unités explicites | Afficher indisponibilité/échantillon insuffisant |

Le processus actuel calcule le risque avant le consensus AI et persiste un statut `VALIDATED` avant la confirmation AI. Le flux cible conserve la prévalidation économique, mais impose une validation finale au moment où le signal devient exploitable. Le modèle de données pourra utiliser un état intermédiaire explicite ou une transaction atomique équivalente, après conception et tests.

## 3. Référence de départ : observations vérifiées

### 3.1 Code et exécution

L'audit précédent du 21 décembre 2026 a obtenu **242 tests Python réussis sur 242**. Deux cas de simulation supplémentaires ont démontré une expiration prématurée et un reliquat de position sans cible avec un TP3 absent. Le workspace contenait déjà des changements non commités : la phase 0 identifiera le commit et l'état exact à prendre comme référence, sans les écraser.

Le contrôle en direct par le client PostgreSQL local échouait précédemment en DNS. Le connecteur Supabase de ChatGPT a permis de consulter le projet **Bot Trading** le 21 décembre 2026. Il ne valide pas, à lui seul, la connectivité du worker Python depuis le poste Windows.

### 3.2 Instantané Supabase (lectures agrégées, non modifiantes)

| Objet | Quantité observée | Interprétation |
|---|---:|---|
| Signaux | 204 | 71 REJECTED, 83 SENT, 43 VALIDATED, 5 ACCEPTED, 2 EXECUTION_CONFIRMED |
| Évaluations de risque | 204 | Aucun signal sans évaluation de risque ; vérifier le contenu et la temporalité |
| Analyses AI | 103 | 136 signaux sans analyse AI associée, dont 96 non rejetés |
| Exécutions manuelles | 2 | Aucun broker_ticket renseigné pour ces deux exécutions |
| Trades ACTUAL | 2 | Tous OPEN ; aucun résultat ACTUAL clôturé |
| Trade outcomes | 0 | Impossible de déterminer le win rate réel |
| Trades SIMULATED | 131 | 61 CLOSED, 64 EXPIRED, 6 OPEN |
| Sorties partielles | 106 | 14 simulations ont une sortie TP3 en l'absence de TP3 sur le signal |
| Bougies de marché | 5 756 | Dont 1 020 H1 et 2 243 M15 pour XAUUSD |
| Backtests enregistrés | 0 | Aucun run historique enregistré dans cette table |
| Datasets d'apprentissage | 0 | Aucun dataset enregistré dans cette table |
| Notifications | 397 | NEW_SIGNAL : 64 SENT et 2 FAILED ; ne pas assimiler les notifications à des trades broker |
| Version Alembic | i2d3e4f5a6b7 | À comparer aux révisions du dépôt |

Les 24 tables publiques listées avaient RLS activée. Cela ne prouve pas la correction des politiques, des droits et des vues. Les 131 signaux aux statuts VALIDATED, SENT ou ACCEPTED dont l'expiration était dépassée lors de la seconde requête constituent un chantier de cycle de vie. Un changement de statut historique doit préserver le motif et la réalité de l'exécution. Aucun trade simulé associé à un signal REJECTED n'a été trouvé au moment de la consultation.

### 3.3 Couverture marché et AI

| XAUUSD | Première ouverture UTC | Dernière ouverture UTC | Écarts supérieurs à l'intervalle |
|---|---|---|---:|
| H1 | 22/10/2026 03:00 | 21/12/2026 15:00 | 10, maximum 2 j 2 h |
| M15 | 06/11/2026 17:15 | 21/12/2026 16:00 | 9, maximum 11 j 15 h 45 min |

Les écarts incluent potentiellement les fermetures normales et doivent être qualifiés selon le calendrier du broker. Le long trou M15 doit être expliqué avant tout backtest couvrant cette période. Aucune bougie incomplète n'était persistée dans les séries consultées.

Pour les 83 signaux SENT : 48 sans analyse AI enregistrée, 22 avec une analyse, 13 avec au moins deux lignes d'analyse. Deux lignes ne garantissent pas deux modèles indépendants, valides et concordants. L'historique mélange potentiellement différentes politiques et versions ; vérifier la configuration effective à l'époque et ne pas conclure à un contournement systématique sur ces seuls comptages. Seulement 6 lignes `ai_model_runs` étaient présentes.

### 3.4 Performance enregistrée avant correction

Les chiffres suivants décrivent **les résultats simulés actuellement persistés**, susceptibles de contenir les défauts détectés ; ils ne constituent ni un backtest validé ni un rendement réel.

| Résultat simulé clôturé | Nombre | Somme R |
|---|---:|---:|
| LOSS | 31 | -31,0 |
| PARTIAL_WIN | 16 | +7,1 |
| WIN | 14 | +25,9 |
| Total | 61 | +2,0 |

Calculs bruts : part des résultats positifs 30/61 = 49,18 % ; expectancy +0,0328 R par trade clôturé ; profit factor brut en R = 33/31 ≈ 1,06 ; PnL simulé enregistré +1 000 (unité de simulation USD). Les 64 expirations et 6 trades ouverts ne sont pas inclus dans ces calculs. Le denominateur ne doit jamais être confondu avec tous les signaux émis.

| Stratégie renseignée | Clôturés simulés | R net enregistré |
|---|---:|---:|
| EMA_PULLBACK | 11 | +8,9 |
| BREAKOUT_RETEST | 12 | +3,6 |
| LIQUIDITY_SWEEP_MSS | 19 | -2,7 |
| MULTI_STRATEGY | 19 | -7,8 |

La catégorie MULTI_STRATEGY doit être distinguée des stratégies effectivement sélectionnées. Les échantillons sont faibles et les résultats ne justifient pas de modifier des paramètres ou de sélectionner une stratégie sur cette seule base.

## 4. Registre initial des anomalies et priorités

P0 = bloque la confiance dans les données, les signaux ou la protection du compte ; P1 = nécessaire avant validation quantitative ; P2 = optimisation après fiabilisation.

| ID | Priorité | Anomalie ou risque | État initial | Phase de traitement |
|---|---|---|---|---|
| A01 | P0 | Expiration de simulation avant échéance | Reproduit dans le code | 2 |
| A02 | P0 | TP3 fictif en simulation, répartition des sorties incohérente | Code + 14 cas Supabase | 2, 4 |
| A03 | P0 | Bougie contenant la génération utilisée sans ordre intrabar connu | Code ; impact à quantifier | 2 |
| A04 | P0 | Rapprochement MT5 par direction/période, sans ticket pour deux exécutions | Code + données | 3 |
| A05 | P0 | Sorties partielles MT5 traitées comme clôture potentielle | Risque démontré par lecture du code ; scénario à reproduire | 3 |
| A06 | P0 | Drawdown quotidien, cooldown et budget incohérents | Audit du code | 4 |
| A07 | P0 | Validation persistée avant consensus, absence possible de revalidation du prix | Audit du code | 5 |
| A08 | P0 | Consensus limité ; analyses anciennes incomplètes | Code + données ; causes historiques à établir | 5 |
| A09 | P1 | Couverture M15 discontinue ; UTC et fraîcheur à vérifier | Données + code | 1 |
| A10 | P1 | Breakout et retest non ordonnés explicitement | Code ; scénario à reproduire | 6 |
| A11 | P1 | Score de confluence non calibré, targets modifiées après scoring | Code | 6 |
| A12 | P1 | Backtest et simulation de production divergent | Code ; comparaison à réaliser | 7 |
| A13 | P1 | Stati d'expiration, notifications et métriques peu traçables | Code + données | 3, 5, 8 |
| A14 | P1 | Données d'apprentissage et runs non documentés dans Supabase | Données | 7, 10 |

Chaque ticket comprendra : preuve reproductible, comportement attendu, périmètre minimal, cas de régression, risque, lien vers le code, dépendances, résultat avant/après et stratégie de retour arrière.

## 5. Feuille de route et règles de passage

| Phase | Chantier | Dépendance | Priorité | État initial |
|---|---|---|---|---|
| 0 | Audit approfondi, référentiel et cartographie | — | P0 | VALIDEE - acceptation utilisateur 21/12/2026 |
| 1 | Collecte de marché, intégrité et données historiques | 0 | P0/P1 | BLOQUÉE - MT5 démo PASS, historique à réconcilier |
| 2 | Simulation causale et vérité des résultats | 1 | P0 | À faire |
| 3 | Exécutions manuelles, cycle de vie et rapprochement MT5 | 2 | P0 | À faire |
| 4 | Risk Management et contrat du plan de trade | 3 | P0 | À faire |
| 5 | AI Consensus, publication et atomicité | 4 | P0 | À faire |
| 6 | Analyse technique et stratégies XAUUSD | 5 | P1 | À faire |
| 7 | Backtesting reproductible et expérimentation | 6 | P1 | À faire |
| 8 | Dashboard, observabilité, sécurité et exploitation | 7 | P1 | À faire |
| 9 | Paper Trading et validation bout en bout | 8 | P0 | À faire |
| 10 | Amélioration supervisée et suivi continu | 9 | P2 | À faire |

Les observations et tests de caractérisation utiles à une phase ultérieure peuvent être recueillis en lecture seule dès la phase 0 ; les corrections restent soumises à leur ordre et aux gates. En phases 2 et 4, spécifier ensemble les invariants du plan de sorties avant de modifier le simulateur, puis finaliser l'intégration dans le Risk Engine en phase 4.

### Phase 0 — Audit approfondi et baseline

**Objectif :** identifier l'état réel du logiciel et établir des preuves comparables, avant modification.

**Tâches**

- [x] Identifier commit, diff existant, versions Python/Node, dépendances, configuration effective non secrète et versions de stratégies.
- [x] Cartographier `market_data`, `analysis`, `strategies`, `pipeline`, `ai`, `risk`, `news`, `sessions`, `signals`, `telegram`, `performance`, `database`, `backtesting`, `learning`, `monitoring`, API, dashboard et MCP.
- [x] Tracer un signal de bout en bout à partir d'un identifiant, des bougies à l'événement Telegram et au résultat. Tracer également un rejet technique, un rejet risque et un rejet AI.
- [x] Comparer spécification, modèle SQLAlchemy, migrations Alembic, schéma Supabase et composants réels. Contrôler PK, FK, unicité, types numériques, timestamps, contraintes et RLS.
- [x] Inventorier les anomalies, les preuves, la couverture de tests et les zones sans preuve. Comparer les états des anciens plans sans supposer que les cases cochées garantissent encore le comportement.
- [x] Capturer un inventaire des données (section 3), le manifeste de référence et les chiffres par période/source/stratégie ; distinguer les traces des tests et les journaux de production.

**Tests et validation :** suite existante, Ruff, mypy, build dashboard ; table de traçabilité exigences → module → test → état ; contrôles Supabase en lecture seule et reproduction ciblée des P0 en environnement isolé. Relever les échecs sans changer le code.

**Gate 0 :** versions et état du dépôt identifiés, périmètre complet cartographié, baseline enregistrée, toutes les anomalies classées et limites de l'accès MT5 documentées. Aucun correctif commencé tant que le diagnostic n'est pas accepté.

**Clôture technique (21/12/2026) :** [Rapport de phase 0](AUDIT_PHASE_0_BASELINE.md) — PASS diagnostic. Limites MT5 et absence de résultat broker clôturé documentées ; acceptation utilisateur recue le 21/12/2026.

### Phase 1 — Collecte MT5 et qualité des données

**Objectif :** garantir une source de marché exploitable au moment de chaque décision.

- [ ] Vérifier le mapping effectif XAUUSD et celui du broker, son tick size/value, les unités, les horaires, UTC et les changements saisonniers.
- [ ] Reconstituer les trous H1/M15 par session broker ; séparer vacances/rollover/week-end et interruption imprévue. Vérifier une profondeur suffisante pour EMA200 et la stabilité de son initialisation.
- [ ] Vérifier complétude, OHLC, volumes, timestamps, ordre, doublons, données non finies, bid/ask et cohérence des deux timeframes.
- [ ] Mesurer latence de collecte, fraîcheur, dérive horaire ; définir un SLA configuré et des seuils de blocage avant les essais.
- [ ] Tester l'idempotence et la récupération après panne, le retard de clôture, le redémarrage au milieu d'une bougie et la panne Supabase. Éviter qu'un traitement secondaire retarde silencieusement l'analyse.
- [ ] Préparer, sans écrasement, un historique MT5 en UTC pour les futurs replays, versionné et qualifié par périodes couvrables.

**Tests :** fixtures de données manquantes, bougies futures, doublons, ticker périmé, données non finies, fermeture marché, redémarrage, latence ; intégration sur compte démo ; scans SQL et comparaison échantillonnée aux données brutes MT5.

**Gate 1 :** zéro doublon et zéro bougie invalide utilisée, aucune décision sur bougie non clôturée, trous inexpliqués exclus du jeu de validation, correspondance H1/M15 et contrôles UTC démontrés, SLA et refus sur données périmées vérifiés. La quantité de données collectées n'est pas une preuve de leur qualité.

**Suivi 21/12/2026 :** [audit initial](AUDIT_PHASE_1_MARKET_DATA.md), [MT5 démo](AUDIT_PHASE_1_INTEGRATION_MT5.md), [réconciliation](AUDIT_PHASE_1_RECONCILIATION.md), [qualification complémentaire](AUDIT_PHASE_1_QUALIFICATION_COMPLEMENTAIRE.md). Décembre réconcilié et protégé ; lot séparé septembre–décembre 1 751 H1/6 999 M15 empiriquement cohérent ; convergence EMA200 démontrée à 1 000 bougies sur 200 observations, runner actif à 250 ; replay et panne locale PASS. Moniteur live en attente du 22/12. Gate BLOQUÉ (qualification broker indépendante, intégration warm-up et preuves live). Phase 2 non commencée.

**Clôture du 22/12/2026** — [Gate 1 validé sur le périmètre contrôlé](AUDIT_PHASE_1_CLOTURE_20261222.md). Historique réconcilié, EMA200 configurée, trois cycles démo réussis. Dernière clôture vérifiée à 17 h 15 UTC. À 17 h 36, la clôture de 17 h 30 manque et le contrôle de fraîcheur bloque la décision. Phase 2 non ouverte.

### Phase 2 - Simulation causale et vérité des performances

**Objectif :** produire un résultat reproductible qui correspond au plan de signal original.

- [ ] Spécifier le plan de trade : direction, prix et type d'entrée, expiration, SL, cibles présentes, allocation de chaque cible, règles BE et trailing, coûts, unités et version. Les allocations effectives sont positives et totalisent 100 % ; aucune cible absente ne reçoit d'allocation implicite.
- [ ] Distinguer `PENDING`, `OPEN`, `CLOSED`, `EXPIRED`, `AMBIGUOUS` et `DATA_UNAVAILABLE`. Attendre la véritable expiration et la couverture complète avant de conclure `EXPIRED`.
- [ ] Interdire l'utilisation de mouvements antérieurs à la génération ou à l'entrée ; utiliser tick/M1 si disponible pour résoudre l'ordre intrabar, sinon marquer ambigu ou appliquer une convention pessimiste explicite dans un scénario séparé.
- [ ] Corriger création de TP3 absent, gestion des reliquats et des sorties partielles ; appliquer le BE/trailing réellement annoncé. Modéliser bid/ask, commissions, slippage, swap selon disponibilité et distinguer les valeurs estimées des valeurs réelles.
- [ ] Préserver les résultats historiques ; rejouer dans un jeu isolé à partir d'un même lot de signaux et produire une comparaison versionnée avec la baseline (dont les 14 cas TP3).
- [ ] Éviter des commits internes qui cassent les transactions d'appel ; garantir idempotence et cohérence entre enregistrement du trade et sorties.

**Tests :** entrée non atteinte avant/après échéance, bougie d'entrée ambiguë, SL/TP simultanés, BUY/SELL, deux/trois cibles, BE après TP1/TP2, gap et slippage, sortie partielle, données interrompues, absence de TP3, recalcul identique sur deux runs.

**Gate 2 :** zéro expiration prématurée sur scénarios déterministes ; zéro TP fictif ; allocations exactes ; égalité du PnL/R total avec la somme des sorties et des coûts ; données insuffisantes jamais classées comme résultat certain. Rapport de comparaison historique versionné, sans remplacement irréversible des résultats d'origine.

**Suivi 22/12/2026** — [Audit et clôture technique phase 2](AUDIT_PHASE_2_SIMULATION_CAUSALE_20261222.md). Moteur causal-v2, contrat de simulation, conservation de la baseline, replay XAUUSD des 108 signaux et 14 TP3 non prévus, tests déterministes et contrôle transactionnel validés. Le scénario séparé compte 94 cas ambigus faute de granularité, 13 expirations et une clôture ; aucune performance historique réelle certifiée. Gate 2 technique PASS ; phase 3 en attente de validation humaine.

### Phase 3 - Exécution manuelle et rapprochement du broker

**Objectif :** obtenir une vérité des exécutions et des résultats réels indépendante des simulations.

- [ ] Formaliser états du signal, acceptation, expiration, confirmation d'exécution, clôture, annulation et leurs transitions. Un signal accepté n'est pas un ordre exécuté.
- [ ] Rapprocher les deux exécutions anciennes à partir d'un historique MT5 lu en démo/compte approprié, avec preuve de correspondance ; sinon statut `UNMATCHED`, jamais ticket inventé.
- [ ] Utiliser identité du compte et position_id/tickets/deals, symbole, direction, heures, volumes et prix ; empêcher le rapprochement automatique ambigu et le double comptage.
- [ ] Gérer explicitement sorties partielles, clôture totale, transactions en plusieurs deals, réouverture, historiques tronqués, commission d'entrée et de sortie, swap et frais ; calculer le R à partir du risque initial documenté.
- [ ] Corriger les anciens statuts après revue, à l'aide d'une migration ou d'un script auditable approuvé séparément. Différencier expiration du signal et fermeture du trade.
- [ ] Enregistrer les événements du cycle de vie de manière idempotente et transactionnelle ; distinguer messages des trades simulés et réellement exécutés.

**Tests :** match unique/multiple/absent, ticket dupliqué, sortie partielle puis totale, deux positions même direction, positions de plusieurs comptes, ordre des événements et callback répété, autorisation Telegram, récupération après interruption.

**Gate 3 :** 100 % des trades ACTUAL déclarés clôturés sont appuyés par un rapprochement vérifiable et des montants comparés au broker (écarts documentés selon précision des frais/devise). Zéro clôture prématurée ni duplication ; les cas inconnus restent explicitement non rapprochés. Au moins un scénario contrôlé sur compte démo est validé ou la phase est bloquée.

> **Suivi 22/12/2026 - Phase 2 validée par Othmane ; phase 3 implémentée.**
> [Audit et preuves de phase 3](AUDIT_PHASE_3_RAPPROCHEMENT_MT5_20261222.md).
> Contrat broker-v3, rapprochement par compte/position/deals, coûts, clôtures
> partielles, événements et dashboard explicite. 326 tests isolés PASS, Ruff,
> mypy et TypeScript PASS. Deux anciennes déclarations classées UNMATCHED dans
> la projection de lecture, historique Supabase inchangé. **Gate 3 BLOQUÉ** :
> export authentique et scénario contrôlé démo non disponibles ; correction
> historique persistée soumise à approbation distincte. Phase 4 non ouverte.

> **Complément MT5 22/12/2026 :** lecture directe du compte MetaQuotes-Demo,
> historique complet en vue Deals : une seule opération de balance datée
> du 14 décembre, aucun deal de trading, aucune position ouverte. Scénario
> négatif démo constaté ; les deux déclarations du 16 novembre restent
> UNMATCHED. Pas de scénario positif de rapprochement/clôture/frais.
> Gate 3 complet toujours bloqué ; aucun ordre envoyé, aucune écriture
> historique. Voir la preuve dans le rapport de phase 3.

### Phase 4 — Risk Management cohérent

**Objectif :** garantir que le risque annoncé, la taille de position et le plan de gestion correspondent au même trade.

- [ ] Utiliser le contrat de plan validé en phase 2 ; calculer le rendement brut pondéré des cibles, le rendement net sous hypothèses de coûts et les scénarios partiels. Distinguer RR du dernier objectif et RR du plan effectivement exécuté.
- [ ] Valider direction, entrée, prix positifs et finis, SL/TP ordonnés, précision/tick size, spread, distance minimale du broker, lot minimal/maximal/pas de lot et risque après arrondi. Comparer la valeur monétaire du tick à une estimation broker, dans la devise du compte.
- [ ] Représenter le drawdown journalier à partir d'une equity de référence et d'un traitement documenté des dépôts/retraits, PnL réalisé et flottant ; ne pas supposer qu'un chiffre simulé est un PnL réel.
- [ ] Distinguer budget réservé aux signaux et risque effectivement ouvert ; libérer/traiter les réservations selon règles définies ; examiner l'exposition cumulée au niveau du compte et les positions externes au bot.
- [ ] Formaliser la série de pertes et la réactivation après cooldown, y compris limites de journée et stratégie de remise à zéro validée.
- [ ] Vérifier marge disponible, informations broker fraîches, news blackout et décision si compte ou données indisponibles. Documenter les seuils au lieu de les ajuster pour améliorer les KPI.

**Tests :** cas limites sur chaque seuil, coûts, différentes devises, XAUUSD et symboles suffixés, risque au centime/arrondi du broker, perte flottante + réalisée, cooldown avant/après, positions externes, simultanéité de réservations, dépendances indisponibles.

**Gate 4 :** aucune approbation contournant une limite ; aucun risque réel calculé à partir de résultats SIMULATED ; tous les scénarios numériques comparés à des calculs indépendants et aux données de broker sur compte démo ; plan affiché égal au plan évalué. Toute règle nouvelle doit être explicite et versionnée.

> **Suivi 22/12/2026 - Phase 4 implémentée techniquement.**
> [Audit Risk Management](AUDIT_PHASE_4_RISK_MANAGEMENT_20261222.md).
> L'utilisateur déclare n'avoir passé aucun ordre sur le compte démo et
> souhaite la phase 4 ; Gate 3 positif différé sans modifier l'historique.
> Politique choisie : RR net pondéré >= 2,0. Le plan actuel à deux TP
> 40/60 plafonne à 1,98R brut : donc aucun plan à deux cibles ne passe
> ce contrôle. Pas de TP fictif, pas de changement de seuil ni d'activation.
> Risk-plan-v4, sizing, frais, réservations, démo plat et autres preuves
> comptables, 351 tests isolés PASS, Ruff/mypy/TypeScript PASS.
> **Gate 4 opérationnel BLOQUÉ** : incompatibilité des plans actuels,
> marge/perte broker authentiques et validation de concurrence non réalisées.
> Phase 5 non ouverte, aucune écriture historique.

### Phase 5 — AI Consensus et publication des signaux

**Objectif :** établir une décision auditable, strictement conforme à la politique AI et valide à l'instant de diffusion.

- [ ] Inventorier modes historiques (double, simple, shadow, déterministe), modèles, prompts, fallbacks, timeouts et erreurs ; expliquer les analyses manquantes observées dans Supabase sans reconstruire d'anciennes preuves fictives.
- [ ] Donner aux analystes le même snapshot immuable. Vérifier schéma, symboles, timeframe, direction, niveaux positifs, tendance/structure et confiance selon les critères définis avant évaluation. Comparer leurs propositions au candidat déterministe et définir les tolérances objectives par tick/ATR.
- [ ] Vérifier l'indépendance des analyses et l'identité du fallback : un même modèle ne doit pas compter deux fois. Distinguer rejet métier, conflit et panne technique ; préserver les réponses et motifs expurgés des secrets.
- [ ] Définir le modèle de transition CANDIDATE/AI_PENDING/VALIDATED ou équivalent atomique. Aucun signal visible en tant que validé avant le consensus obligatoire et le contrôle final du risque.
- [ ] Reprendre bid/ask, fraîcheur, compte, limites, news et validité des niveaux après AI ; refuser les signaux devenus obsolètes.
- [ ] Dissocier persistance validée et livraison réseau, envisager outbox transactionnelle ; réessayer les envois sans doublons, conserver statut par destinataire, vérifier expiration avant nouvelle tentative.
- [ ] Persister versions de stratégie, configuration, snapshot d'indicateurs et news, provenance AI, raisons de risque, latences, identifiant de corrélation. Les données sensibles restent côté serveur.

**Tests :** deux accords valides, refus, divergence de niveaux, modèle dupliqué, JSON invalide, timeout, fallback, modes explicitement autorisés, variation du spread pendant la réponse, exception après prévalidation, rollback, panne Telegram et replay du même signal.

**Gate 5 :** zéro signal SENT/VALIDATED sans toutes les validations exigées par sa configuration dans le nouveau flux ; 100 % des nouveaux signaux traçables jusqu'au snapshot et à la politique ; échec sécurisé lors d'une panne ; aucun doublon dans les scénarios de retry. Le bénéfice financier éventuel de l'AI sera mesuré en phase 7.

### Phase 6 — Analyse technique, stratégies XAUUSD et contexte fondamental

**Objectif :** rendre les règles explicites, causales et reproductibles sans optimisation prématurée.

| Stratégie ou module | Vérifications et améliorations prévues |
|---|---|
| EMA_PULLBACK | Tendance H1, impulsion puis retracement et reprise M15 ; définir le swing de référence, la qualité de confirmation, la distance au niveau, l'invalidation, le contexte session ; tester BUY/SELL et contre-tendance |
| BREAKOUT_RETEST | Identifier le niveau H1 avant cassure, dater la cassure, le retest puis la confirmation ; mesurer déplacement/volume et rejeter les faux breakouts ; tester retest antérieur à cassure |
| LIQUIDITY_SWEEP_MSS | Vérifier sweep puis MSS, swing confirmé, FVG éventuel, âge et invalidation des niveaux ; conserver son état de configuration tant que son activation n'a pas été justifiée par tests hors échantillon |
| Market Analysis | Un snapshot partagé, causal ; EMA/RSI/MACD/ADX/ATR/Bollinger, BOS/CHoCH, S/R, régime et volatilité indépendants lorsque pertinent ; vérifier valeurs manquantes et réchauffement des indicateurs |
| Confluence Engine | Documenter les contributions, dépendances et seuils ; supprimer les doubles comptages démontrés, calculer le score sur le plan final cohérent ; score ≠ probabilité de gain |
| Sessions et News | Valider horaires du broker, périodes de rollover, couverture du calendrier, statut indisponible, distinction actual/forecast, blackout et reprise ; vérifier les 29 événements et absence d'analyses d'impact enregistrées dans la baseline |

- [ ] Construire des exemples annotés et des contre-exemples à partir des données historiques qualifiées, sans utiliser les résultats futurs pour sélectionner un signal.
- [ ] Documenter critères d'entrée, de non-trade, d'invalidation, de stop et de cible par stratégie ; tracer les raisons des refus.
- [ ] Rendre l'arbitrage multi-stratégies déterministe et enregistrer la stratégie gagnante, son score, les candidats concurrents et les versions. Évaluer les configurations alternatives exclusivement en phase 7.

**Tests :** règles unitaires symétriques, séquences ordonnées, régression par cas historiques, tests d'invariance (ajouter des bougies futures ne change pas le signal passé), comparaison de snapshots, régime incompatible, news manquantes, conflits entre candidats.

**Gate 6 :** toutes les stratégies candidates ont une spécification testable, aucun lookahead démontré sur replays, raisons de refus traçables, cas limites couverts. La phase ne valide pas encore leur rentabilité.

### Phase 7 — Backtesting fidèle, expérience AI et validation quantitative

**Objectif :** comparer des versions sur un protocole reproductible et séparé des données d'optimisation.

- [ ] Réutiliser les règles du pipeline de production et le simulateur fiable ; même ordre des événements, prix, frais, cibles, sorties partielles, expiration, contraintes de portefeuille et calendrier historique disponible à l'instant de décision.
- [ ] Collecter davantage d'historique représentatif de plusieurs régimes/sessions et exclure les trous non résolus. Versionner dataset, paramètres, code, coûts et source, avec hash et période.
- [ ] Effectuer une séparation chronologique développement → validation → test final non utilisé ; walk-forward avec purge/période tampon adaptée à l'horizon des trades et aux features. Ne réutiliser le holdout final qu'en déclarant un nouveau holdout indépendant.
- [ ] Définir avant exécution le nombre de configurations, tailles d'échantillon requises, métrique principale (expectancy nette en R), contraintes drawdown/exposition et critères d'arrêt. Ne pas multiplier les ajustements jusqu'à trouver une courbe favorable.
- [ ] Comparer sur les mêmes candidats et prix : stratégie déterministe seule, double AI stricte (rejeu de réponses historisées contemporaines et comparables lorsque disponibles, sinon collecte prospective en shadow), variantes de règles préenregistrées. Ne pas laisser un modèle connaître les bougies futures. Comparer acceptation, rejets, coûts, latence, rendement net, drawdown et couverture AI.
- [ ] Évaluer par stratégie, direction, session, volatilité et régime ; inclure rejets/expirations/ambiguïtés, pertes consécutives, sensibilité au spread et slippage, intervalles d'incertitude et baselines naïves pertinentes. Les résultats doivent rester séparés par source/versions.
- [ ] Enregistrer les runs et leurs artefacts avec `backtest_runs` ou un mécanisme versionné équivalent ; ne pas modifier les résultats historiques originaux.

**Tests :** comparaison de replay production/simulation sur mêmes entrées, reproductibilité par empreinte, absence de fuite temporelle et de positions impossibles, vérification indépendante des métriques, scénarios de coûts dégradés et d'arrêt/reprise. Vérifier le drawdown depuis le capital initial et calculer Sharpe/Sortino sur séries de rendements de fréquence correctement définie, pas sur un nombre arbitraire de trades journaliers.

**Gate 7 :** protocole préenregistré, dataset qualifié, rapports reproductibles, aucun lookahead ni métrique invalide, taille d'échantillon suffisante selon le protocole et critères économiques/résilience évalués hors échantillon. Si les preuves sont insuffisantes ou défavorables, ne pas sélectionner la variante et ne pas déclarer de rentabilité ; poursuivre uniquement la collecte/la recherche dans cette phase.

### Phase 8 — Observabilité, dashboard, sécurité et exploitation

**Objectif :** rendre l'état du système observable et les statistiques non ambiguës.

- [ ] Séparer vues ACTUAL, compte démo, SIMULATED, périodes/version/stratégie ; éviter les agrégations qui comptent deux fois le même signal. Afficher absences de données, provenance, version de calcul et qualité de l'échantillon.
- [ ] Enregistrer un funnel par évaluation : données disponibles → stratégies → pré-risque → AI → risque final → signal → livraison → exécution → résultat ; inclure les NO_TRADE et motifs sans données sensibles.
- [ ] Exposer métriques de fraîcheur, santé des intégrations, erreurs, latence p50/p95, refus par étape, exceptions, taux de livraison et retard du rapprochement. Séparer les métriques du worker de celles de l'API lorsque les processus diffèrent ; vérifier que la collecte Prometheus couvre les deux.
- [ ] Vérifier santé, readiness, dépendances des services, logs structurés et corrélés, arrêt/reprise, retries, secret redaction et procédures de sauvegarde/restauration.
- [ ] Vérifier migrations, index et plans de requête, RLS/GRANT, vues, droits d'accès du dashboard, identité du visiteur et callbacks admin, endpoints MCP en lecture seule. Utiliser les advisors Supabase en lecture seule ; vérifier les docs officielles et changelog au moment de toute modification de Supabase.
- [ ] Tester migrations dans un DB isolé et documenter stratégie de rollback ; conserver les données sources et justifier chaque migration éventuelle.

**Tests :** contrat API/BFF/dashboard, droits par rôle, accès non autorisé, données manquantes, panne DB/Telegram/MT5, charge réaliste, latence et récupération, rapport SQL comparé à l'interface, restauration en environnement isolé.

**Gate 8 :** données affichées identiques aux agrégats de la source sélectionnée ; panne jamais présentée comme zéro résultat ; aucun accès non autorisé aux données et aucune fuite de secrets dans les scénarios testés ; métriques et alertes réellement observables. Procédures de reprise documentées.

### Phase 9 — Paper Trading et épreuve opérationnelle

**Objectif :** évaluer le fonctionnement du système complet sur compte démo selon la même configuration que celle évaluée en backtest.

- [ ] Geler code, modèles, stratégies, paramètres et critères de validation avant le début ; utiliser un compte démo identifié, sans ordre automatique.
- [ ] Tester au moins un cycle complet de chaque scénario critique (NO_TRADE, rejet AI/risque, approbation, livraison, acceptation, exécution manuelle démo si l'utilisateur le souhaite, clôture et rapprochement). Simuler pannes et redémarrages dans un environnement isolé.
- [ ] Collecter les événements prospectifs : temps de décision, prix au moment de publication et d'exécution, coûts, écarts, résultats réels du compte démo et simulations comparables. Examiner les différences, sans modifier les règles en cours de fenêtre.
- [ ] Planifier une fenêtre de plusieurs semaines et un minimum d'observations à déterminer avant le début d'après l'incertitude statistique visée ; une fenêtre calendaire sans suffisamment de trades ne suffit pas.
- [ ] Produire un rapport de réception : conformité fonctionnelle, risque, qualité des données, latence, fiabilité, résultats et limites, rapprochement broker, écarts avec le backtest et problèmes ouverts.

**Gate 9 :** aucun P0 ouvert, critères des phases précédentes maintenus, zéro signal invalide dans les contrôles prospectifs, concordance broker/données, métriques et taille d'échantillon conformes au protocole gelé. Les essais défavorables ou insuffisants restent en Paper Trading. Toute évolution vers un usage réel relève d'une décision humaine ultérieure et distincte, sans automatisation des ordres.

### Phase 10 — Apprentissage supervisé et amélioration continue

**Objectif :** apprendre à partir de données qualité sans modifier automatiquement les règles de production.

- [ ] Construire des datasets versionnés à partir des snapshots disponibles avant signal et des résultats fiables ; distinguer labels ACTUAL/démo/SIMULATED, états ambigus et signaux rejetés. Vérifier que les features de performance postérieures ne contaminent pas les entrées ML.
- [ ] Étudier les causes des pertes et la stabilité par régime, session, R, coûts, spread, versions et qualité de l'AI ; quantifier l'incertitude et les biais de sélection.
- [ ] Proposer des variantes et seuils à partir du seul développement, comparer en validation hors échantillon et en shadow mode ; enregistrer baseline, expérience et résultat dans le registre des modèles/datasets.
- [ ] Exiger une approbation humaine, un nouveau gate de validation et un plan de retour arrière avant promotion d'une variante. Mettre en place suivi de drift, version des modèles et critères d'abandon.

**Gate 10 :** dataset traçable et causal, expériences reproductibles, comparaison objective avec baseline, critères convenus satisfaits sur données indépendantes et en paper ; aucune promotion automatique. Reprendre les gates concernés pour chaque nouvelle version.

## 6. Protocole Supabase permanent

Utiliser le projet Supabase **Bot Trading** en lecture seule pour les audits. Ne pas collecter de jetons, identifiants personnels, payloads Telegram sensibles ni chaînes de connexion dans les rapports. Vérifier le schéma courant avant chaque requête. Comparer les versions Alembic ; conserver date UTC des lectures, filtre, source, version, nombre de lignes, requête et résultats agrégés. Les compteurs de `list_tables` peuvent être des estimations : privilégier les `count(*)` SQL exacts pour les métriques. L'accès via le connecteur ne prouve pas la disponibilité réseau du bot.

### Requêtes de référence (SELECT uniquement)

```sql
-- A. Inventaire des signaux, période et états
SELECT status, count(*) AS n, min(generated_at) AS debut,
       max(generated_at) AS fin
FROM public.signals GROUP BY status ORDER BY status;

-- B. Résultats par source, état et outcome
SELECT source, status, outcome, count(*) AS n,
       sum(realized_r) AS total_r, sum(realized_pnl) AS total_pnl
FROM public.performance_trades
GROUP BY source, status, outcome ORDER BY source, status, outcome;

-- C. Couverture des validations AI (lignes, pas analyses valides distinctes)
SELECT s.status, count(*) AS total,
       count(*) FILTER (WHERE a.n = 0) AS sans_analyse,
       count(*) FILTER (WHERE a.n >= 2) AS au_moins_deux
FROM public.signals s
CROSS JOIN LATERAL (
    SELECT count(*) AS n FROM public.signal_analyses x WHERE x.signal_id = s.id
) a GROUP BY s.status ORDER BY s.status;

-- D. TP3 simulé absent du signal original
SELECT count(DISTINCT p.id) AS anomalies
FROM public.performance_trades p
JOIN public.signals s ON s.id = p.signal_id
JOIN public.trade_exits e ON e.performance_trade_id = p.id
WHERE p.source = 'SIMULATED' AND s.take_profit_3 IS NULL AND e.target = 'TP3';

-- E. Exécutions non rapprochées
SELECT count(*) AS sans_ticket
FROM public.user_executions WHERE broker_ticket IS NULL;

-- F. Statuts en attente après échéance
SELECT status, count(*) FROM public.signals
WHERE expires_at < now() AND status IN ('VALIDATED','SENT','ACCEPTED')
GROUP BY status;

-- G. Couverture de l'historique par symbole et timeframe
SELECT s.canonical_name, c.timeframe, count(*) AS n,
       min(c.open_time) AS debut, max(c.open_time) AS fin,
       count(*) FILTER (WHERE NOT c.is_complete) AS incompletes
FROM public.market_candles c JOIN public.symbols s ON s.id = c.symbol_id
GROUP BY 1,2 ORDER BY 1,2;

-- H. Écarts de série XAUUSD : classifier les fermetures normales à part
WITH series AS (
    SELECT c.timeframe,c.open_time,
           c.open_time - lag(c.open_time) OVER
             (PARTITION BY c.symbol_id,c.timeframe ORDER BY c.open_time) AS delta
    FROM public.market_candles c JOIN public.symbols s ON s.id=c.symbol_id
    WHERE s.canonical_name='XAUUSD' AND c.timeframe IN ('M15','H1')
)
SELECT timeframe,count(*) AS ecarts,max(delta) AS ecart_max FROM series
WHERE delta > CASE WHEN timeframe='H1' THEN interval '1 hour'
                  ELSE interval '15 minutes' END GROUP BY timeframe;
```

Pour la sécurité, examiner `pg_policies`, `information_schema.role_table_grants`, index, contraintes et vues publiées, sans modifier les droits durant l'audit. Pour la performance, utiliser d'abord des plans de requête sans exécution lourde ; isoler les analyses coûteuses. Les tests d'écriture et de migration se font hors production, avec données synthétiques ou copie autorisée.

## 7. Tableau de bord des indicateurs (KPI et gates)

Pour chaque KPI, enregistrer source, période UTC, version, population et exclusions. Ne pas remplacer un indicateur non calculable par zéro ; afficher `N/A` et son motif. Comparer à la baseline réévaluée et à la version précédente sur périmètre identique.

| KPI | Définition | Baseline observée | Cible ou règle de validation |
|---|---|---|---|
| Bougies invalides utilisées | Nombre de bougies rejetables utilisées par une décision | À mesurer | 0 |
| Couverture de marché | Bougies valides / bougies attendues pendant les heures broker | Trous H1/M15 observés | 100 % des intervalles de validation requis, sinon exclusion explicite |
| Fraîcheur / latence | Âge tick et candle, p50/p95 des étapes | À mesurer | SLA gelé en phase 1 ; aucun signal publié hors limite |
| Signaux exploitables conformes | Signaux avec preuve du risque final et AI requis / exploitables | 204 risques, couverture AI historique partielle | 100 % des nouveaux signaux |
| Taux d'accord AI et couverture | Accords indépendants valides / candidats AI ; nombre analysés / éligibles | À recalculer par mode | 100 % de respect de politique ; taux d'accord observé, non optimisé |
| Signal dupliqué | Même clé métier, publication surnuméraire | À mesurer | 0 |
| Livraison NEW_SIGNAL | Livraisons SENT / tentatives de livraison finales ; compter aussi les signaux (distincts) | 64/66 enregistrements SENT, soit 96,97 % | SLA proposé ≥ 99 % en fenêtre normale, échecs visibles et retry avant expiration |
| Couverture rapprochement | Exécutions rapprochées / exécutions confirmées ; pertes de couverture explicites | 2 sans ticket | 100 % des nouveaux cas résolubles, aucun match douteux publié |
| TP fictif / incohérence allocation | Compte d'écarts au plan signé | 14 TP3 fictifs | 0 sur nouveau moteur et replays validés |
| Expiration prématurée | Expiration sans couverture suffisante ou avant échéance | Reproduite | 0 |
| Win rate | Trades clôturés avec PnL net positif / trades clôturés éligibles | SIM 49,18 %, ACTUAL N/A | Mesure indépendante ; aucun seuil choisi sur l'historique actuel |
| Expectancy nette | Somme des R nets / trades clôturés avec risque initial connu | SIM +0,0328 R brut enregistré, ACTUAL N/A | Critère hors échantillon défini avant expérience avec intervalle d'incertitude |
| Profit factor | Somme PnL positifs / valeur absolue des PnL négatifs ; N/A si absence de pertes | SIM ≈ 1,06 brut, ACTUAL N/A | Comparer net de coûts ; seuil préenregistré |
| Drawdown maximal | Plus grande chute du pic d'equity au creux, depuis equity initiale, même source | À recalculer | Respect des limites de risque et du protocole expérimental |
| Coûts et slippage | Frais, spread, écarts entre prix signal, exécution et sorties | À mesurer | Écarts expliqués et inclus dans les résultats nets |
| Taux d'ambiguïté / expiration | Résultats ambigus ou expirés / signaux simulés éligibles | 64 expirés, ambiguïté à réévaluer | Rendre visibles, ne pas améliorer artificiellement le dénominateur |
| Taux de rejet par étape | Rejets de chaque étape / observations entrées dans cette étape | À reconstruire | Funnel exhaustif ; diagnostic, pas objectif de maximisation |
| Régressions fonctionnelles | Échecs de tests critiques, incidents P0 ouverts | 242 tests historiques réussis | 0 échec critique, 0 P0 non résolu à la réception |

Le taux de gain seul n'est pas une mesure de qualité. La mesure principale à préenregistrer en phase 7 est l'expectancy nette en R, accompagnée du drawdown, de l'exposition, des coûts, de la taille d'échantillon et d'intervalles d'incertitude (par exemple bootstrap adapté aux dépendances temporelles). Calculer les R sur le risque initial vérifié ; si ce risque est inconnu, le R réel est indisponible. Les résultats de stratégies incompatibles avec un même portefeuille ne doivent pas être agrégés comme s'ils pouvaient être exécutés simultanément.

## 8. Stratégie de tests et suivi des changements

Les commandes suivantes sont prévues **pour les phases de diagnostic et de correction** ; elles ne sont pas lancées par la création du présent plan. Utiliser une configuration de test isolée pour ne pas joindre les services réels ou déposer les traces de fixtures dans `logs/bot.log`.

```powershell
# Depuis la racine du projet, avec configuration de test vérifiée
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m ruff check app tests migrations
.\.venv\Scripts\python.exe -m mypy app
# Dans dashboard, après installation reproductible des dépendances si nécessaire
npm.cmd run build
```

| Niveau | Couverture demandée |
|---|---|
| Unitaire | Indicateurs, stratégie, score, consensus, sizing, state tracker, lifecycle, sorties et métriques |
| Intégration | PostgreSQL isolé, migrations, contrats des repositories, API/BFF, fournisseurs AI simulés, MT5 adapter et Telegram mockés |
| Régression | Un scénario de reproduction pour chaque anomalie, puis cas limites complémentaires |
| Replay historique | Pipeline et simulateur comparés sur une chronologie sans information future avec snapshots figés |
| Bout en bout démo | MT5 → collecte → signal réel du bot → notification → confirmation manuelle → broker → dashboard |
| Résilience | Pannes réseau, timeout AI, coupure DB, interruption de processus, retries et données obsolètes |
| Sécurité | RLS, GRANT, identité, accès et permissions, tokens serveur, logs et absence d'exécution automatique |

Pour chaque ticket : reproduire le défaut avant changement, écrire le contrat attendu, modifier le minimum nécessaire, lancer les tests ciblés puis la suite, comparer aux mesures de référence, documenter les limites, revoir le diff et préparer un retour arrière. Un test passant ne doit pas masquer un échec en situation réelle.

## 9. Journal de validation et pilotage

Chaque phase possède une seule fiche de clôture, à conserver dans `docs` ou le système de suivi du projet. Ne pas cocher une tâche tant que sa preuve n'est pas disponible.

```markdown
Phase :
Statut : À faire / En cours / Bloquée / Validée
Date UTC :
Commit et configuration non secrète :
Tickets traités / non traités :
Données, période et versions utilisées :
Tests (commande, résultat, preuves) :
KPI avant / après sur même périmètre :
Scénarios MT5/Supabase/AI/Telegram vérifiés :
Anomalies résiduelles et limites :
Rollback :
Décision du gate : PASS / FAIL / BLOQUÉ
Motif et prochaine action :
Validation humaine :
```

**Décision du 21/12/2026 :** phase 0 acceptée ; phase 1 réconciliation décembre PASS et convergence EMA200 démontrée sur lot candidat. Gate BLOQUÉ : qualification historique officielle, intégration de la profondeur EMA200 au runner et résultats du moniteur live. Voir [qualification complémentaire](AUDIT_PHASE_1_QUALIFICATION_COMPLEMENTAIRE.md). Ne pas ouvrir la phase 2.

## 10. Références internes

- [Spécification technique](TECHNICAL_SPECIFICATION.md)
- [Architecture initiale](../ARCHITECTURE.md)
- [Plan d'amélioration antérieur](PLAN_AMELIORATION_PROJET.md)
- [Plan de correction antérieur](PLAN_CORRECTION_BOT_TRADING.md)
- [Rapport de suivi des performances](RAPPORT_PERFORMANCE_FR.md)
- [Sécurité de la base de données](DATABASE_SECURITY.md)
- [Exploitation et monitoring](OPERATIONS_AND_MONITORING.md)
- [Runbook](OPERATIONS_RUNBOOK.md)
- [Collecte et programmation](../app/market_data/runner.py), [analyse technique](../app/analysis/ta_engine.py), [stratégies](../app/strategies/multi_strategy_engine.py)
- [Pipeline déterministe](../app/pipeline/deterministic.py), [worker](../app/pipeline/signal_worker.py), [consensus](../app/ai/consensus_engine.py), [risque](../app/risk/risk_engine.py)
- [Plan de TP](../app/risk/take_profit_engine.py), [cycle de vie](../app/signals/lifecycle.py), [simulation](../app/performance/simulation.py), [moteur de résultats](../app/performance/outcome_engine.py), [sync MT5](../app/performance/mt5_sync.py)
- [Backtesting](../app/backtesting/engine.py), [métriques](../app/performance/metrics.py), [apprentissage](../app/learning/dataset_builder.py), [API dashboard](../app/api/dashboard.py)

Ce document sert de feuille de route principale pour les travaux futurs ; les anciens rapports demeurent des références historiques. Son contenu doit évoluer sur la base des preuves collectées et des décisions de validation de chaque phase.




**Mise à jour phase 4 (22/12/2026)** : [correction structurelle du RR net pondéré](AUDIT_PHASE_4_RR_STRUCTURE_20261222.md). Seuil 2,0 conservé ; régression 355/355 ; diagnostic causal 10/108 cas franchissant le seul filtre RR. Gate technique offline PASS ; qualification opérationnelle encore non certifiée (calculs authentiques MT5 et contention PostgreSQL isolée). Aucun ordre ni activation.
