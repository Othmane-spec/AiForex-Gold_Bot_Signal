# Phase 1 — Réconciliation XAUUSD et contrôle de réception

**Date :** 21 décembre 2026 (heures UTC).  
**Autorisation :** sauvegarder puis rectifier les données XAUUSD, préserver les historiques de signaux et de performances.  
**Verdict :** correction ciblée décembre **COMMIT et vérifiée** ; gate global phase 1 **BLOQUÉ** par les critères restants. Phase 2 non engagée.

## 1. Périmètre et preuves

Le connecteur Supabase a confirmé le symbole canonique XAUUSD, l'absence de clé étrangère entrante et de déclencheur utilisateur sur `market_candles`. Le terminal MT5 démo, sur la session Windows, a fourni une nouvelle capture après la clôture du 21 décembre : dernier tick corrigé 20:59:59 UTC. L'offset courant +7 200 secondes avait été mesuré avec des cotations actives lors des probes de 16:55 et 17:00. Aucune divergence sur les bougies déjà clôturées entre la capture de 17:00 et la nouvelle capture.

La fenêtre retenue est le 1er décembre à 00:00 jusqu'au 21 décembre à 21:00 UTC exclu. La cohérence OHLC et volumes des quatre M15 par H1 ainsi que les interruptions récurrentes de session ont été vérifiées. UTC+2 sur cette fenêtre reste une hypothèse étayée par les probes et la cohérence des sessions, non une certification indépendante de la totalité des anciens changements d'heure.

Les 2 123 bougies antérieures au 1er décembre (668 H1, 1 455 M15), dont certains horodatages sont suspects, demeurent inchangées et exclues du dataset de validation. Ne pas utiliser ces données non qualifiées dans les replays. Aucun déplacement global de timestamps.

## 2. Sauvegarde et plan de restauration

Dossier local, ignoré par Git : `data/replay/phase1_reconcile_20261221T211001282496Z/`.

| Fichier | Rôle |
|---|---|
| `backup.json` | 3 279 lignes d'origine intégrales, identifiants inclus, valeurs décimales conservées |
| `raw_H1.json`, `raw_M15.json` | 7 000 observations brutes par timeframe |
| `candidate.json` | Dataset de décembre, 1 645 bougies clôturées |
| `plan.json` | Diff approuvé : mises à jour, insertions, retraits et limites |
| `manifest.json` | SHA-256 backup/candidat/plan et empreintes SQL de départ |
| `applied.json` | Rapport de transaction : compteurs, empreintes avant/après, vérifications |
| `rollback.sql` | Restauration d'urgence ciblée, préparée mais non exécutée |

SHA-256 de la sauvegarde : `0e47baf7096f8f1845d5421c96e1bed036d7469facb5729db1f306125e5a778c`.

Le script de restauration n'est pas à lancer automatiquement : il refuse si le snapshot XAUUSD a changé depuis la correction et exige de retrouver l'empreinte initiale avant COMMIT. Si des collectes sont intervenues, refaire un dry-run ciblé et préserver les nouvelles données. Le rollback n'a pas été répété contre la base active.

## 3. Résultats de la transaction

Exécution de `ops/phase1_reconcile.py prepare`, vérification des SHA-256 et du diff, puis `apply` depuis la session Windows. Verrouillage transactionnel de la table de bougies, vérification du snapshot original (confirmée séparément par le plugin), modifications par identifiant, contrôle de l'intégralité du candidat, vérification de toutes les lignes hors périmètre et des tables protégées avant COMMIT.

| Action | H1 | M15 | Total |
|---|---:|---:|---:|
| Conservées identiques dans le lot | 303 | 619 | 922 |
| Rectifiées en conservant leur ID | 24 | 110 | 134 |
| Ajoutées depuis MT5 | 2 | 587 | 589 |
| Retirées du lot actif car absentes du brut | 28 | 72 | 100 |
| Bougies clôturées après rapprochement | 329 | 1 316 | 1 645 |

Les 100 lignes retirées restent disponibles dans le backup. Aucune autre période ou symbole n'a été réécrit. Le plugin confirme **3 768** lignes XAUUSD après COMMIT contre 3 279 avant ; zéro doublon dans XAUUSD et zéro anomalie OHLC, complétude ou volume négatif dans la période décembre contrôlée. Les 329 heures H1 correspondent exactement aux quatre M15 en OHLC et volume. L'empreinte SQL après transaction `9ed521b89a5282c9e42bed7b928bdcd1` est identique à celle lue indépendamment via Supabase.

## 4. Historiques préservés

Les nombres et empreintes de toutes les lignes des onze tables protégées sont identiques avant/après et confirmés par une lecture indépendante Supabase. En particulier :

| Table | Lignes inchangées |
|---|---:|
| signals | 205 |
| signal_analyses | 105 |
| ai_model_runs | 8 |
| risk_assessments | 205 |
| performance_trades | 133 |
| trade_outcomes | 0 |
| trade_exits | 106 |
| user_executions | 2 |
| market_indicators | 0 |
| backtest_runs | 0 |
| learning_datasets | 0 |

Aucun signal recalculé, aucun résultat historique réévalué, aucun ordre passé et aucun paramètre de stratégie ou de risque modifié. La préservation des anciens résultats ne signifie pas qu'ils ont été validés : leur audit relève des phases ultérieures, non ouvertes.

## 5. Tests et stabilité EMA

- Suite complète isolée sans fichier d'environnement de production : **275/275** tests passés (9,90 s).
- Ruff sur application, tests et script de rapprochement : PASS. Mypy sur application : PASS (127 fichiers).
- Tests spécifiques de diff : maintien des identifiants, ajout, retrait limité, exclusion avant et après fenêtre, équivalence décimale et détection de bougie non clôturée.
- Test d'intégration sur le compte démo et lecture du broker : PASS sur la fenêtre observée (voir audit précédent).
- Validation du candidat complet par le validateur de décision et rapprochement H1/M15 (OHLC/volumes), puis relecture transactionnelle : PASS.

EMA200 calculée sur les clôtures du lot de décembre, sans changement de paramètres :

| Profondeur | H1 | M15 |
|---:|---:|---:|
| 250 | 3685,664909 | 3652,189804 |
| 329 | 3680,088988 | 3651,176972 |
| 500 | Non disponible | 3651,423399 |
| 750 | Non disponible | 3651,544219 |
| 1 000 | Non disponible | 3651,532187 |

L'écart H1 entre 250 et 329 est de 5,575921 ; insuffisant pour conclure à la convergence. Sur les séquences brutes non qualifiées UTC, les valeurs H1 à 750/1 000/1 500/2 000 sont respectivement 3682,030857 / 3682,068851 / 3682,069282 / 3682,069309. Ce contrôle de sensibilité indique le besoin d'une profondeur supplémentaire, mais ne certifie pas ces données ni ne justifie un changement de stratégie. Définir un critère de convergence indépendamment des P&L et valider sur un historique UTC qualifié.

## 6. Gate 1 et conditions restantes

| Critère | Statut |
|---|---|
| MT5 démo, mapping, unités, tick courant et bougies clôturées | PASS observé |
| Contrôles fail-closed et tests de régression | PASS automatisé |
| Sauvegarde complète et correction Supabase décembre | PASS |
| Concordance H1/M15 décembre, doublons et OHLCV | PASS |
| Protection historique signaux et performances | PASS, 11 empreintes identiques |
| Qualification UTC des données anciennes et calendrier saisonnier | BLOQUÉ |
| Profondeur et convergence EMA200 H1 sur données qualifiées | BLOQUÉ |
| SLA réel sur plusieurs cycles et récupération d'une panne Supabase dans un environnement isolé | À démontrer |

### Actions de clôture

1. Obtenir une preuve temporelle indépendante du broker pour les périodes anciennes (horaires officiels du serveur, changements saisonniers et jours fériés), ou collecter prospectivement une profondeur suffisante certifiée. Ne pas déclarer les 2 123 bougies anciennes fiables par défaut.
2. Construire un lot de replay séparé versionné et valider convergence H1/M15 sur les profondeurs retenues, sans adapter les paramètres au P&L.
3. À la reprise des cotations, mesurer plusieurs cycles H1/M15 du collecteur en mode démo, avec l'exécution automatique désactivée, contrôler absence de données périmées, SLA de 180 secondes après clôture, idempotence et refus en cas de source indisponible. Tester l'indisponibilité DB uniquement en environnement isolé, pas en interrompant Supabase actif.
4. Documenter les résultats et prononcer le gate seulement quand tous les critères sont satisfaits.

**Décision :** phase 1 toujours ouverte. L'intégrité de la fenêtre corrigée est validée ; l'historique saisonnier, la profondeur EMA H1 et l'intégration sur plusieurs cycles ne sont pas encore intégralement validés. Ne pas ouvrir la phase 2.

## Suite : qualification complémentaire

Voir [AUDIT_PHASE_1_QUALIFICATION_COMPLEMENTAIRE.md](AUDIT_PHASE_1_QUALIFICATION_COMPLEMENTAIRE.md) : lot séparé étendu, convergence EMA200 mesurée et cycles live programmés. Le gate demeure ouvert.
