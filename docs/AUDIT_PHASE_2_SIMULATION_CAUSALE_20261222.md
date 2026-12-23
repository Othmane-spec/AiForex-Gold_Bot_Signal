# Phase 2 — Simulation causale et vérité des performances

**Date** — 22 décembre 2026. **Version** — causal-v2.

Gate 2 technique validé sur les scénarios déterministes et le replay isolé, sous réserve de la validation du propriétaire du projet. La performance historique réelle reste indéterminée. Aucun déploiement, redémarrage, ordre, signal réel ou écriture Supabase n'a été effectué pendant cette phase.

## 1. Diagnostic

Le moteur antérieur avançait la génération au début de la bougie contenant le signal, supposait une entrée antérieure possible, expirait même avec couverture incomplète, créait des objectifs absents et pouvait ignorer le reliquat après le dernier objectif. Son pont de persistance supprimait les anciennes simulations de signaux rejetés et committait la transaction de l'appelant. L'API reconstruisait également un TP3 théorique à l'affichage.

## 2. Contrat et moteur causal-v2

- Nouveau plan versionné dans les métadonnées du signal, avec type d'entrée PRICE_TOUCH au prix indiqué, expiration d'entrée exclusive, direction, SL, seules cibles présentes, fractions, BE, trailing et hypothèses de coûts figées. Aucun ordre broker n'est déduit. L'entrée utilise l'ask en BUY et le bid en SELL, les sorties la cotation opposée.
- Deux cibles avec la configuration actuelle 40 % / 60 % / 0 %. Trois cibles 40 % / 35 % / 25 %. Le dernier objectif réel liquide la totalité du reliquat. Les fractions positives des objectifs présents totalisent exactement 1.
- Six états PENDING, OPEN, CLOSED, EXPIRED, AMBIGUOUS, DATA_UNAVAILABLE. Une conclusion d'expiration exige l'échéance effective et les observations clôturées de toute la fenêtre. Un trade ouvert continue après l'expiration de l'entrée.
- Aucun mouvement intrabar n'est ordonné arbitrairement. Si un touch recoupe génération/expiration, si l'entrée et une sortie sont touchées sans chronologie observable, ou si stop/TP/BE nouvellement activé peuvent se concurrencer, le résultat reste AMBIGUOUS. Une bougie manquante ou invalide bloque la suite. Les heures d'événements intrabar sont des heures d'observation à clôture, pas des heures d'exécution exactes.
- Le moteur accepte également M1 lorsque les observations sont complètes. Le pont actuel utilise M15, seul flux de décision qualifié disponible. Pour trois cibles, le trailing suit un swing confirmé sur trois bougies M15 clôturées, appliqué à partir de la bougie suivante et sans éloignement du stop. Il est inutile après le dernier TP d'un plan à deux cibles.
- Les coûts sont des estimations, avec spread fixe à la génération en unités de prix, slippage défavorable par remplissage et commission aller-retour convertie en R selon la taille de contrat XAUUSD en USD. Le stop en gap est rempli sur la cotation d'ouverture si elle est moins favorable, plus slippage. Le swap réel reste inconnu. Un paramètre optionnel permet une estimation par jour UTC, jamais assimilée au calendrier exact du courtier. Le R net de chaque sortie est brut moins coûts. Les USD estimés utilisent le risque notionnel figé du plan et non un paramètre mutable du dashboard. Les MFE/MAE produits à partir des seules bougies intégralement détenues sont des bornes inférieures.
- Persistance limitée aux nouveaux plans causal-v2. Les anciens enregistrements, même rejetés et ouverts, sont préservés. Verrou de ligne du signal PostgreSQL, aucune validation de transaction interne, tests SQLite de rollback et de répétition sans duplication. Les résultats certains fermés et expirés ne sont plus écrasés.
- L'API de performance et la liste des trades proposent `source=SIMULATED&simulation_version=causal-v2` et `source=SIMULATED&simulation_version=legacy`. Les états incertains sont comptés séparément. Le TP3 hors plan est signalé UNPLANNED, jamais généré à l'affichage. Le détail du dashboard n'invente plus les allocations, ni un montant nul en présence d'un résultat indéterminé. La publication des nouveaux plans contient l'échéance, le type d'entrée et les règles de gestion.

Le modèle prix-touch, la réallocation du reliquat vers le dernier TP, le trailing et les coûts estimés constituent les conventions explicites retenues pour cette version. Le contrôle des arrondis et de la taille réelle de position selon les contraintes du broker relève de la phase 4. La qualification des exécutions réelles et les événements de notification de leur cycle de vie relèvent de la phase 3.

## 3. Replay isolé sur la baseline XAUUSD

Capture Supabase en lecture seule de 108 signaux non rejetés, 108 enregistrements SIMULATED et 100 sorties. Ces trois jeux sont strictement identiques à la relecture après intervention. Le lot ACTUAL reste hors replay. Les 7 072 M15 MT5 proviennent des captures qualifiées en phase 1, jusque 22/12/2026 17 h 15 UTC (dernière clôture). Le fichier brut d'origine est vérifié par son SHA-256 avant recherche des prix. La grille de calendrier validée est utilisée dans sa fenêtre bornée, puis la fermeture quotidienne observée le 21 décembre est intégrée au jeu figé. La fraîcheur live au-delà de cette date de coupure reste non établie.

Le scénario historique strict ne certifie aucun des 108 plans faute de contrat versionné intégral (type d'entrée, gestion, frais, notamment). Le **scénario séparé d'estimation** applique exclusivement les niveaux historiques présents. Il utilise 100 % sur un objectif unique ou 40/60 % sur deux objectifs, le BE conservé quand présent (TP1 par hypothèse sinon, NONE pour un seul objectif), spread 0,15 USD, slippage 0,20 USD par remplissage, commission 7 USD aller-retour pour 100 oz et 500 USD notionnels par R. Ces valeurs sont des hypothèses déclarées pour la comparaison, jamais des valeurs historiques certifiées. Le swap est exclu faute de preuve.

| État | Baseline persistée | Scénario causal-v2 |
|---|---:|---:|
| CLOSED | 55 | 1 |
| EXPIRED | 52 | 13 |
| OPEN | 1 | 0 |
| AMBIGUOUS | 0 | 94 |
| Sorties fictives TP3 | 14 | 0 |

Les 94 ambiguïtés sont liées à un touch recoupant l'instant de génération ou l'expiration dans une même bougie M15. Sur les 14 cas TP3 d'origine, 13 deviennent ambigus et 1 expiré dans le scénario. Le R agrégé de la baseline est +7,30 R sur 55 clôtures, contre -1,0537540945 R sur la seule clôture du scénario. Le seul cas clôturé dans les deux jeux passe de -1 R à -1,0537540945 R sous les coûts déclarés. Ces échantillons ne permettent aucune conclusion de rentabilité ni comparaison robuste du win rate.

Supabase ne contient pas de bougies M1. Le contrôle d'accès à MT5 pour obtenir un échantillon M1 a été bloqué par la vérification automatique, car la commande avait déclenché une connexion de télémétrie vers un hôte externe non autorisé dont le contenu transmis est inconnu. Aucun contournement ni nouvelle tentative. La résolution des cas ambigus nécessitera des observations plus fines d'une source qualifiée et, pour la reconstitution stricte, les plans et frais originaux.

## 4. Validation

| Critère Gate 2 | Résultat |
|---|---|
| Aucune expiration anticipée | PASS sur les scénarios déterministes de couverture, échéance, interruption et bougies incomplètes |
| Aucun TP fictif | PASS sur les tests et les 108 replays |
| Allocation 100 %, sans reliquat implicite | PASS sur plans à une, deux et trois cibles |
| R et PnL agrégés égaux aux sorties et coûts | PASS sur les tests BUY/SELL, arrêt en gap, BE, trailing et sorties partielles, calcul Decimal |
| Incertitude jamais présentée comme certitude | PASS, R/PnL non renseignés pour AMBIGUOUS et DATA_UNAVAILABLE |
| Replay versionné et reproductible | PASS, deux exécutions donnent le même JSON canonicalisé |
| Aucune réécriture historique | PASS, comparaison en lecture seule Supabase |

Suite Python exécutée dans une copie temporaire sans .env ni les identifiants du poste. 304 tests réussis dont 18 nouvelles évaluations de phase 2, deux avertissements NumPy antérieurs. Ruff PASS et mypy PASS sur les modules applicatifs vérifiés. Contrôle TypeScript du dashboard PASS (`tsc --noEmit --incremental false`).

## 5. Pièces et exécution hors ligne

Le dossier `data/replay/phase2_causal_v2_20261222/` contient les fichiers signals.jsonl, trades.jsonl, exits.jsonl, frame_counts.jsonl et report.json. Le rapport détaillé inclut empreintes, plans du scénario, transitions, identifiants des 14 cas TP3, coûts et sorties par signal. Il n'est pas écrit dans les tables de production.

Pour reproduire, depuis la racine du projet, avec les données de phase 1 conservées.

    & .venv/Scripts/python.exe ops/reevaluate_simulations.py

L'ancien mode --apply de ce script a été retiré pour empêcher l'écrasement des résultats historiques.
