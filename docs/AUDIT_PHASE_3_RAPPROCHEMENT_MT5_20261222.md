# Phase 3 — Exécution manuelle et rapprochement MT5
Date : 22/12/2026 | Version : broker-v3

## Conclusion
**Code et tests isolés : PASS. Gate 3 opérationnel : BLOQUÉ.**
Phase 2 acceptée par Othmane le 22/12/2026. Aucun ordre envoyé, aucun worker
démarré, aucune modification des données historiques Supabase ni déploiement.
L'accès au terminal MT5 n'a pas été réessayé ; un export réel du compte démo
reste indispensable. La preuve synthétique ne remplace pas la preuve broker.

## Avant et après
Les deux confirmations historiques XAUUSD SELL du 16/11 ne renseignent
ni l'identité du compte, ni un ticket broker, ni le prix/volume effectivement
exécuté. Les heures sont les heures de **déclaration**, pas des fills certifiés.

| Déclaration UTC | Signal | Statut historique | Qualification actuelle |
|---|---|---|---|
| 01:05:29 | f9b8b0a4-3b72-4677-a7e5-873dcf2185d7 | EXECUTED / OPEN | UNMATCHED |
| 15:27:30 | 80d3f927-40da-4d1c-b578-d3b757db6aba | EXECUTED / OPEN | UNMATCHED |

Aucun TradeOutcome réel constaté. Le dashboard projette ces enregistrements
comme UNMATCHED sans écraser leurs statuts persistés. La revue SQL
`ops/phase3_unmatched_review.sql` est strictement en lecture seule.
Une éventuelle correction persistée des anciennes lignes sera proposée
séparément après vérification et approbation explicite.

| Table | Nombre avant/après | Empreinte identique |
|---|---:|---|
| signals | 209 / 209 | oui |
| user_executions | 2 / 2 | oui |
| performance_trades | 134 / 134 | oui |
| trade_exits | 109 / 109 | oui |
| trade_outcomes | 0 / 0 | oui |

Détails et empreintes : `data/replay/phase3_broker_v3_20261222/audit.json`.
La comparaison porte sur le contenu complet des lignes, ordonné par ID.

## Contrat
- ACCEPTED = acceptation du signal, pas de confirmation broker.
- EXECUTION_CONFIRMED = déclaration manuelle ; ACTUAL reste UNMATCHED jusqu'à
  preuve du broker.
- CLOSE_REPORTED = déclaration de clôture, conservée séparément du résultat.
- CLOSED = clôture intégrale vérifiée par les deals et absence de position ouverte.
- EXPIRED/CANCELLED = signal sans exécution déclarée uniquement.
- Identité : pseudonyme SHA-256 serveur + login, position identifier ; clé
  position unique par compte, jamais un ticket arbitrairement inventé.
- Rapprochement : symbole exact du broker (suffixes inclus), sens, ouverture
  dans la période de validité du signal, heure d'ouverture à une seconde près,
  volume exact et VWAP à la précision du champ décimal existant.
- Historique des deals complets et contrôle stable des positions ouvertes avant
  et après la lecture. L'absence de donnée ou d'accès ne prouve pas la fermeture.
- Positions avec entrées multiples avant toute sortie, sorties partielles et
  finales ; réouvertures, reversals et additions après sortie volontairement
  refusées (UNMATCHED) plutôt qu'attribuées arbitrairement.
- PnL net : somme signée des profits, commissions, swaps et fees de tous les
  deals de la position. R = PnL net / risque monétaire initial déclaré.
  Pas d'estimation de PnL manquant. Les frais séparés non attribuables
  à la position doivent être revus et comparés sur le relevé du broker.
- Pas de fusion ACTUAL/SIMULATED dans le journal de deals ; rapport Telegram
  quotidien/hebdomadaire explicitement simulé. Les agrégats USD ne mélangent
  pas des montants ACTUAL libellés en devises différentes.
- Clés d'événement persistées par position/deal/chat, notifications distinctes,
  déduplication lors du redémarrage après commit. Une panne entre l'envoi
  externe Telegram et le commit laisse une fenêtre de livraison en double ;
  pas de promesse d'exactly-once externe.
- Les états et le journal versionné sont stockés dans les métadonnées existantes.
  Aucun changement de schéma requis.

## Tests exécutés
Dans une copie isolée sans .env de production, base SQLite et gateway/Telegram
simulés : **326 réussis, 0 échec, 2 avertissements NumPy préexistants**.
Ruff : PASS ; mypy : PASS sur les 17 fichiers sources de la phase ; TypeScript
dashboard (tsc --noEmit --incremental false) : PASS.
Cas distincts : comptes/positions incompatibles, position déjà revendiquée,
identité Telegram, deals dupliqués, absence de preuve, volume résiduel incorrect,
prix/heure, temps non qualifié, type de deal ambigu, frais, ouverture multiple,
clôture partielle puis totale, rollback/relecture, diagnostic dashboard,
notifications après redémarrage. Voir `tests/unit/test_phase3_broker_reconciliation.py`.

Exemple synthétique : volume initial 1, sortie partielle 0,4 (résiduel 0,6),
PnL net cumulé 392 USD ; après sortie intégrale, PnL net 84 USD,
R = 0,084 sur 1 000 USD déclarés. Ce n'est pas un résultat de trading observé.

## Actions restantes du Gate 3
1. Exporter depuis le compte démo MT5 l'historique complet des deals du
   16 novembre 2026 pour les deux déclarations ci-dessus. Ne pas ouvrir de
   position pour cet audit. Joindre un relevé de position démo historique
   complet, idéalement avec clôture partielle et finale, agrémenté de l'état
   ouvert/fermé et du total net de frais. Une position sans historique
   complet ou sans preuve d'association au signal reste UNMATCHED.
2. Identifier le compte et confirmer la devise. Masquer le login dans la
   copie partagée ; le pseudonyme de compte peut être calculé localement
   via account_key(serveur, login) sans aucune connexion MT5.
3. Qualifier indépendamment les horodatages des deals (UTC ou offset
   exact et période, à partir d'une preuve indépendante). Les offsets des
   bougies de phase 1 ne qualifient pas automatiquement les deals.
   Paramètres facultatifs MT5_DEAL_CLOCK_ACCOUNT_KEY,
   MT5_DEAL_CLOCK_OFFSET_HOURS, MT5_DEAL_CLOCK_VALID_FROM,
   MT5_DEAL_CLOCK_VALID_UNTIL, MT5_DEAL_CLOCK_PROOF : en l'absence de preuve,
   le nouvel import refuse de certifier. Ne pas choisir une valeur par défaut.
4. Rejouer l'évidence dans un environnement isolé et comparer aux transactions
   du relevé : opening / closing, commission, fee, swap, net, R documenté,
   devise, solde des volumes ; relever les écarts selon la précision broker.
   Le Gate 3 reste bloqué sans au moins un scénario contrôlé sur compte démo.
5. Soumettre à décision humaine toute correction historique et l'activation.
   Aucune écriture de production ni phase 4 avant validation.

Données à fournir : position ID, tickets d'ordre et de deal, symbole, BUY/SELL,
IN/OUT/OUT_BY, horodatage brut et fuseau connu, volumes, prix, profit,
commission, swap, fee (y compris zéros explicites), devise du compte,
preuve de position courante/fermée, identité pseudonyme du compte et risque
initial documenté si connu. Ni mot de passe, ni clé API, ni session d'accès.

## Références API officielles
- https://www.mql5.com/en/docs/python_metatrader5/mt5historydealsget_py
- https://www.mql5.com/en/docs/constants/tradingconstants/dealproperties
- https://www.mql5.com/en/docs/python_metatrader5/mt5positionsget_py
- https://www.mql5.com/en/docs/python_metatrader5/mt5accountinfo_py


## Suivi de la vérification MT5 en lecture seule (22/12/2026)
Le terminal MetaTrader 5 déjà ouvert a été détecté (serveur MetaQuotes-Demo,
compte démo, mode hedge). Les tentatives de capture de sa fenêtre ont échoué
avec le message « window is minimized » même après confirmation de son
affichage par l'utilisateur. Aucun accès programmatique direct au broker
n'a été effectué, aucun ordre n'a été envoyé. La recherche ciblée de relevés
déjà exportés dans les fichiers locaux n'a pas trouvé de rapport MT5 pertinent.
Aucun deal ni solde de position n'a pu être attesté par cette tentative.
Gate 3 toujours bloqué ; ne pas inventer de rapprochement ni modifier les
deux anciens enregistrements. Reprendre via une fenêtre accessible ou un
export d'historique en lecture seule.

## Résultat de la reprise de contrôle MT5 (22/12/2026)
La fenêtre maximisée a finalement permis une vérification directe, sans API
ni ordre, sur MetaQuotes-Demo (compte masqué se terminant par 1631, hedge).
La vue Historique / Positions puis **All History** ne présentait qu'une
opération de balance ; après passage à **Deals**, le seul deal était de type
balance, horodaté 2026-12-14 20:04:33 (heure affichée, non qualifiée UTC),
montant démo 100 000,00 USD ; aucune opération BUY/SELL, aucune commission
de trading, bénéfice trading 0,00. L'onglet Trade montrait zéro position
et zéro ordre en attente, balance = equity = 100 000,00 USD.
Preuve de lecture : `data/replay/phase3_broker_v3_20261222/mt5_demo_ui_observation.json`.

**Scénario négatif authentique : PASS** — aucune position ni deal à rapprocher
sur le compte consulté. Les deux anciennes déclarations du 16 novembre
restent UNMATCHED, car aucune preuve ne les associe au compte actuel et
aucune opération correspondante n'existe dans son historique affiché.
Ce constat ne permet pas d'affirmer qu'aucun trade n'a été exécuté sur un
autre compte. Il ne démontre pas non plus un cas positif de fermeture avec
frais ; le Gate 3 opérationnel complet reste bloqué sur cette preuve.
Aucun résultat historique modifié ni ordre envoyé.

## Décision utilisateur
Othmane confirme ne jamais avoir exécuté d'ordre sur le compte démo consulté.
Il consulte les signaux et leurs résultats Telegram uniquement et demande
l'ouverture de la phase 4. Les deux déclarations historiques ne prouvent
pas une exécution ; aucun changement historique. Le scénario positif de
rapprochement est explicitement reporté ; il ne constitue pas un Gate 3 PASS.
