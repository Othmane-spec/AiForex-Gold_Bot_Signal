# Phase 1 — Collecte MT5 et qualité des données

**Projet :** AI Forex & Gold Trading Bot  
**Date :** 21 décembre 2026  
**Prérequis :** phase 0 acceptée explicitement par le propriétaire.  
**Référence :** [rapport phase 0](AUDIT_PHASE_0_BASELINE.md), [feuille de route](FEUILLE_DE_ROUTE_AUDIT_AMELIORATION.md).  
**Gate 1 : BLOQUÉ — correctifs et tests automatisés validés, intégration MT5 démo non acquise.**

> Mise à jour : [Reprise des tests MT5 démo](AUDIT_PHASE_1_INTEGRATION_MT5.md) — connexion et acquisition réelle validées ; le gate reste bloqué par la réconciliation historique et la qualification du jeu de données. 273 tests PASS. Les constats IPC ci-dessous décrivent la première tentative.

## 1. Périmètre et objectifs

Le travail porte sur la qualité des observations de marché avant leur transmission aux stratégies. Il n'a pas pour objet de corriger l'AI Consensus, le risque, les sorties de trades ou le moteur de simulation. Les paramètres des stratégies, le risque, les seuils de rentabilité et les données historiques n'ont pas été modifiés. Aucune requête d'écriture Supabase ni ordre MT5 n'a été exécuté. Les changements antérieurs de l'utilisateur ont été préservés. Le bot n'a pas été redémarré pour déployer ces modifications.

## 2. Contrat de collecte et décision

Configuration effective lue sans afficher de secrets : mapping XAUUSD → XAUUSD ; package MT5 installé ; chemin terminal configuré existant ; offset broker automatique (`None`) ; collecte de 200 bougies de référence avec fenêtre calendaire x2,5 ; décision à partir de 250 bougies par timeframe au plus ; âge maximal du tick 120 s (configuration existante).

Contrat introduit ou renforcé :

- UTC obligatoire, timestamp aligné sur H1/M15 ; une bougie n'est complète que si son ouverture + durée est ≤ instant de collecte, même si un drapeau externe affirme le contraire.
- OHLC finis et strictement positifs, bornes correctes, spread fini non négatif, volume entier non négatif ; unicité, ordre chronologique et continuité contrôlés. Pas de réordonnancement silencieux d'une séquence invalide.
- La fraîcheur de collecte ne bénéficie plus d'une exemption de week-end : un historique ancien ne peut pas être assimilé à des données actuelles. Les interruptions nocturnes et de week-end restent des **candidats** de fermeture, pas une preuve du calendrier broker. Les exceptions codées en dur pour trois dates de novembre ont été supprimées.
- À la lecture des données effectivement utilisées par la stratégie, revalidation des 200–250 bougies, des deux dernières ouvertures attendues et des OHLC agrégés pour chaque heure H1/M15 entièrement commune. Aucun remplissage artificiel des trous, même en présence de données voisines. Les volumes H1/M15 sont audités séparément, sans présumer que les conventions broker sont identiques.
- Tick UTC fini, bid/ask positifs et ordonnés, pas de tick futur, âge maximum configuré de 120 s. Contrôle avant traitement puis juste avant transmission au worker. Les notifications de cycle de vie réutilisent le validateur de ticks.
- SLA de décision `BOT_MARKET_DATA_DECISION_WINDOW_SECONDS=180` (reprend la fenêtre de réessai de trois minutes préexistante, maintenant configurable). Aucune nouvelle décision si la fenêtre M15 a expiré ; vérification après collecte/refresh/news et avant le worker. Ce SLA ne certifie pas le délai de diffusion Telegram post-AI, prévu au gate 5.
- Tentatives différées de collecte à 20 s pendant la fenêtre autorisée, relance après échec de transaction de lecture, abandon avec journal explicite après SLA ; récupération au prochain créneau. La collecte mesure `trading_job_duration_seconds{job="collect_h1"|"collect_m15"}`. La métrique d'âge existante est conservée.
- La simulation et la synchronisation des clôtures restent avant la décision (préserver les entrées du Risk Management et la chronologie de simulation). Leur durée est journalisée et mesurée ; reports et notifications sont reportés après la tentative de décision lorsque les bougies attendues sont disponibles. La vérification SLA empêche un retard silencieux de devenir un signal tardif. Cette organisation reste synchrone ; elle ne garantit pas une disponibilité indépendante des tâches secondaires.
- Adaptateur MT5 en mode strict dans le runner : un offset inconnu n'est plus silencieusement traité comme UTC et une erreur de conversion des timestamps provoque une erreur explicite. La détection automatique par ticks reste une hypothèse à vérifier au broker, surtout lors du rollover/DST et pour l'historique. L'option manuelle existante nécessite un offset effectivement vérifié ; ne pas deviner sa valeur.
- Les insertions PostgreSQL concurrentes en conflit préservent les bougies déjà stockées (`ON CONFLICT DO NOTHING`). Les corrections éventuelles d'historique doivent être faites dans un lot versionné et validé, jamais par écrasement automatique.

## 3. Mesures Supabase — lecture seule

Dernier inventaire XAUUSD : 2026-12-21 16:49:01.799567 UTC. Les premiers totaux globaux observés (2 142 H1, 3 615 M15) incluent EURUSD, GBPUSD et USDJPY historiques ; ne pas utiliser ce total pour mesurer la profondeur de XAUUSD.

| Indicateur XAUUSD | H1 | M15 |
|---|---:|---:|
| Bougies | 1 020 | 2 245 |
| Première ouverture UTC | 22/10 03:00 | 06/11 17:15 |
| Dernière ouverture UTC | 21/12 15:00 | 21/12 16:30 |
| OHLC/volume/spread invalides ou non complètes | 0 | 0 |
| Doublons | 0 | 0 |
| Timestamps mal alignés | 0 | 0 |
| Bougies dont la clôture est future au snapshot | 0 | 0 |

La comparaison H1 avec quatre M15 de la même heure donne **552 heures comparables, 27 écarts OHLC (4,89 %) et 30 écarts de volume (5,43 %)** sur XAUUSD. La dernière divergence OHLC est le 16/12 à 20:00 UTC. Dans les heures globalement comparables sur les dernières 62 heures calendaires de l'échantillon, aucun écart OHLC n'a été détecté. Cela ne certifie ni les heures partiellement couvertes ni les données brutes du terminal.

### Lacunes de couverture

- M15 : 9 intervalles anormaux au sens calendaire (y compris fermetures candidates). Du 27/11 21:30 au 09/12 13:15 UTC, écart de **11 jours 15 h 45** : exclure toute fenêtre traversant ce trou des tests/replays jusqu'à reconstitution et qualification. Ce n'est pas un simple week-end.
- M15 : du samedi 12/12 02:45 au dimanche 13/12 23:00, écart 1 j 20 h 15 ; horaire atypique à confronter aux données brutes et au calendrier. Ne pas qualifier arbitrairement de fermeture normale.
- M15 : 26/11 21:15–23:00 et 09–10/12 21:45–23:00 : candidats rollover ; confirmation broker requise. Les autres interruptions vendredi–dimanche sont candidates week-end.
- H1 : 19 lacunes calendaires sur l'ensemble des symboles (dont plusieurs mêmes week-ends sur EURUSD/GBPUSD/USDJPY) ; ne pas additionner ces lacunes à celles de XAUUSD. Les intervalles XAUUSD ne suffisent pas à reconstituer l'historique M15 manquant.

### EMA200 : profondeur et sensibilité réelle

L'implémentation `app/analysis/indicators.py` utilise `ewm(span=200, adjust=False, min_periods=200)`. Deux cents bougies suffisent à produire une première valeur, pas à prouver la convergence. Comparaison indicative calculée avec la même récurrence sur les derniers N closes XAUUSD en base, non qualifiés comme jeu de replay :

| Timeframe | N=200 | N=250 (actuel) | N=500 |
|---|---:|---:|---:|
| H1 | 3692,9837 | 3691,5712 | 3682,5856 |
| M15 | 3656,7422 | 3658,3757 | 3657,7181 |

Écart H1 entre 250 et 500 : environ 8,99 unités de prix. Écart M15 : environ 0,66. La stabilité n'est pas démontrée, particulièrement H1. Ce constat ne justifie pas de choisir immédiatement une fenêtre plus longue pour améliorer les résultats : contrôler avec une série propre et une tolérance liée au tick size avant toute adoption. Aucune modification de période EMA/stratégie durant cette phase.

## 4. Passage au terminal MT5 : obstacle constaté

Tentative de lecture seule via l'API Python, sans identifiants affichés, sans login forcé et sans envoi d'ordre : `MetaTrader5.initialize(..., timeout=5000)` a retourné `False`, erreur `(-10003, "IPC initialize failed, Pipe server didn't answer in 60 sec")`. Le compte démo et ses caractéristiques n'ont donc pas été vérifiés. L'échec d'IPC n'est pas une preuve de mauvaise configuration du broker ni de panne Supabase. N'ont pas été certifiés : point/tick size/tick value/contract size, volume step, devise profit, séances et changements saisonniers, dérive de l'horloge réelle, latences réelles du terminal, réconciliation des 27 écarts et preuve d'un historique brut MT5 normalisé UTC.

Le connecteur contient par ailleurs un ajustement de `tick_value` XAU pour le calcul du risque. Sa justification en devise du compte doit être vérifiée sur la fiche broker puis traitée au gate Risk Management, sans correction spéculative ici. Les résultats du terminal brut doivent rester distincts des valeurs dérivées du connecteur.

## 5. Tests de régression

Exécution dans une copie isolée de `app`, `tests`, `migrations`, `pyproject.toml` et configuration publique, sans `.env` réel ; sorties de logs isolées. Aucun démarrage du runner connecté aux APIs, aucune écriture dans Supabase.

| Suite | Baseline 0 | Phase 1 |
|---|---:|---:|
| pytest | 242/242 | 268/268 |
| Ruff | PASS | PASS |
| mypy app | 126 fichiers | 127 fichiers, PASS |

Vérifications ajoutées : NaN/infini, prix/spread/volume invalides, bougie future déclarée complète, désalignement UTC, tick futur/stale/croisé/non fini, week-end stale, trou/ordre invalides, incohérence H1/M15, profondeur insuffisante, restart hors SLA, échec de lecture DB et arrêt de réessai, absence d'offset strict et échec de conversion MT5. Le test de collecte sur SQLite rejoue le lot après redémarrage et vérifie l'absence de doublons ; le test de retard H1 vérifie la relance avant décision. L'intégration de panne Supabase réelle et du `ON CONFLICT` PostgreSQL concurrent n'a pas été exécutée sur la base de production : couverture simulée/SQLite et revue SQL uniquement.

Commandes dans l'environnement isolé : `python -m pytest -q`, `ruff check app tests migrations`, `mypy app`. Aucun test ne prouve le fonctionnement de l'ensemble du pipeline avec un compte démo réel tant que l'IPC reste inaccessible.

## 6. Préparation du jeu historique (non publié, non qualifié)

Procédure de constitution du futur lot, à poursuivre dans cette phase dès rétablissement MT5 :

1. Confirmer compte démo, mapping exact et propriétés brutes XAUUSD ; noter version MT5, type de compte, convention UTC, calendrier/session et offset observé par période stable (ne pas appliquer un offset actuel à un intervalle historique traversant le DST sans preuve).
2. Lire H1/M15 depuis MT5 par périodes bornées, conserver les timestamps bruts et UTC, OHLC, tick_volume, spread, drapeau clôturé. Conserver les exports dans un nouveau répertoire horodaté `data/replay/phase1_<UTC>/` sans écraser une source existante. Exclure secrets et numéros de compte du manifeste.
3. Exporter la référence Supabase en lecture seule dans un fichier séparé : sélectionner `c.timeframe,c.open_time,c.open,c.high,c.low,c.close,c.tick_volume,c.spread,c.is_complete` depuis `market_candles c JOIN symbols s ON s.id=c.symbol_id WHERE s.canonical_name='XAUUSD'`, avec bornes UTC fixées et tri par `timeframe,open_time`. Noter date de snapshot, bornes, compte par timeframe et SHA-256 des fichiers. Ce n'est pas une source brute MT5.
4. Comparer les deux sources sur au moins une session active, une reprise de marché et les heures divergentes recensées. Dédupliquer uniquement dans le lot dérivé ; ne pas masquer une divergence de valeur. Documenter chaque fermeture confirmée ; enregistrer les anomalies dans `excluded_intervals.csv` (timeframe, début UTC, fin UTC, motif, preuve). Les fenêtres traversant une lacune inexpliquée ou une incohérence H1/M15 ne sont pas éligibles au replay. Ne pas extrapoler des OHLC manquants depuis H1.
5. Mesurer la convergence EMA200 sur des fenêtres de profondeur croissante dans les segments propres ; geler le seuil de stabilité avant validation. Mesurer âge tick, retard dernière bougie, durée de collecte et de décision au cours de plusieurs clôtures ; démontrer les cas de retard, panne et redémarrage avec compte démo, sans ordre.

SQL de contrôle de correspondance (lecture seule) :

```sql
WITH x AS (
  SELECT c.* FROM market_candles c JOIN symbols s ON s.id=c.symbol_id
  WHERE s.canonical_name='XAUUSD' AND c.is_complete
), m AS (
  SELECT date_trunc('hour', open_time) AS hr, count(*) AS n,
     (array_agg(open ORDER BY open_time))[1] AS o,
     max(high) AS hi, min(low) AS lo,
     (array_agg(close ORDER BY open_time DESC))[1] AS c,
     sum(tick_volume) AS v
  FROM x WHERE timeframe='M15' GROUP BY 1
)
SELECT hr, m.o, m.hi, m.lo, m.c, m.v,
       h.open, h.high, h.low, h.close, h.tick_volume
FROM m JOIN x h ON h.timeframe='H1' AND h.open_time=m.hr
WHERE m.n=4 AND (m.o<>h.open OR m.hi<>h.high OR m.lo<>h.low
  OR m.c<>h.close OR m.v<>h.tick_volume)
ORDER BY hr;
```

## 7. Gate 1 — décision

| Exigence | État |
|---|---|
| Validation des bougies, ticks, doublons, UTC et fermeture | PASS tests ; zéro anomalie de structure dans inventaire XAUUSD |
| Vérification production de non-utilisation d'une bougie ouverte | PASS fixtures et contrôle avant worker ; observation démo non acquise |
| SLA, données stale, retry et redémarrage | PASS tests ; latence réelle non acquise |
| Correspondance H1/M15 | PASS contrôle logiciel ; 27 divergences historiques à qualifier |
| Trous inexpliqués et jeu historique versionné | BLOQUÉ : procédure définie, export brut/qualification non exécutés |
| Mapping, unités, tick size/value, fuseau, calendrier, DST | BLOQUÉ : IPC MT5 en échec |
| Stabilité de l'EMA200 sur lot propre | BLOQUÉ : sensibilité mesurée, convergence non certifiée |
| Intégration démo et rapprochement brut/Supabase | BLOQUÉ |

**Verdict : BLOQUÉ.** Les correctifs techniques sont prêts et les 268 tests passent, mais les critères de sortie de phase 1 ne sont pas tous satisfaits. Ne pas ouvrir la phase 2. L'utilisateur doit ouvrir le terminal MT5 sur un compte démo connecté et accessible à Python ; ensuite refaire le probe lecture seule, la qualification des données et l'exécution des tests d'intégration. Les hypothèses de calendrier, SLA, fenêtre et offset ne sont pas une certification broker.

**Rollback :** restaurer uniquement les changements de phase 1 (fichiers du module `app/market_data`, ajout de `decision_quality.py`, attribut de configuration et tests concernés) en préservant les modifications antérieures de la phase 0 ; aucune migration ou écriture de données à annuler. Ne jamais lancer `git reset --hard` sur le workspace déjà modifié.
