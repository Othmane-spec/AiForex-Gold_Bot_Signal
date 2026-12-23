# Phase 4 — Risk Management cohérent
Date : 22/12/2026 | Version : risk-plan-v4

## Décisions et statut

Othmane confirme qu'il n'a exécuté aucun ordre sur le compte démo consulté ;
il observe les signaux et les résultats Telegram. Le contrôle négatif MT5
de phase 3 est acquis ; le contrôle positif de rapprochement reste différé,
et les deux déclarations historiques restent UNMATCHED dans la projection.
L'utilisateur a demandé d'ouvrir la phase 4 malgré cette limite.

Politique choisie explicitement : **RR net pondéré minimal = 2,0**.
Les taux de risque, objectifs et autres limites existants n'ont pas été
augmentés pour produire des signaux. Aucune activation du bot, aucun ordre,
aucun changement de .env ni de l'historique Supabase.

**Implémentation et suite isolée : PASS. Gate 4 opérationnel : BLOQUÉ.**
Les comparaisons de marge et de perte au broker authentique restent à effectuer
en lecture seule ; le risque réel ne doit jamais être inféré des simulations.

## Finding critique : incompatibilité arithmétique du plan actuel

Deux objectifs : 40 % à TP1, 60 % à TP2. Le moteur choisit TP1 au maximum 1,2R
et TP2 au maximum 2,5R. Donc le rendement brut pondéré maximal vaut
0,4 * 1,2 + 0,6 * 2,5 = 1,98R, inférieur à 2,0 même avec zéro frais.
Le pipeline actuel ne fournit pas de structure TP3 au générateur de plan.
**Tous ses plans à deux objectifs seront rejetés** sous la nouvelle règle.
Aucun objectif fictif n'a été ajouté et aucun ajustement opportuniste de
seuil n'a été fait. Une évolution des stratégies nécessite une analyse
structurelle et un replay indépendant, pas un simple changement de TP
destiné à satisfaire une métrique.

Exemple de test XAUUSD synthétique : entrée 2000, SL 1990, TP1 2010, TP2 2020,
40/60, slippage 0,20 par fill et commission round-trip 7 USD/lot, contrat
100 oz, tick 0,01 USD = 1 USD/lot. Dernier TP = 2R ; brut pondéré = 1,60R ;
coût = 0,047R ; net pondéré = 1,553R ; perte intégrale estimée = 1,047R ;
**RR net pondéré = 1,553 / 1,047 ≈ 1,4833**. Après TP1 puis SL,
le résultat est -0,247R (BE au TP2) ; après TP1 puis BE, +0,353R
(si le contrat de plan prévoit BE au TP1). Les frais overnight restent inconnus.
Le spread intervient dans la condition prix touché de causal-v2 ; il n'est
pas déduit une seconde fois du rendement. En dimensionnement on conserve
en plus un coussin de spread explicite. Le R calculé est une estimation,
pas un PnL ni une promesse de résultat.

## Implémentation

- Plan de risque versionné : prix et zone d'entrée conservatrice sur grille
  broker, SL/TP ordonnés et distance de sécurité, allocations positives
  exactes, absence de TP3 avec allocation nulle. Le plan phase 2 reste
  conservé ; le résultat attendu est évalué sur ce même plan.
- PnL théorique brut pondéré, net après slippage aller-retour et commission,
  RR net rapporté à la perte totale avec frais, scénarios après sortie
  partielle puis stop. Directional tick values dans la devise du compte :
  ni conversion implicite en USD ni remplacement silencieux de la valeur
  déclarée par le broker. Le USD XAUUSD est contrôlé par contrat * tick ;
  la marge et perte au SL sont comparées aux estimateurs numériques
  du broker, avec écart maximum du centime (précision devise) ou 1 %.
- Sizing arrondi vers le bas au pas de lot, plafonds de volume, risque
  monétaire arrondi vers le haut à la précision de la devise, vérification
  après arrondi. En mode contrôlé, les parts de chaque TP doivent respecter
  exactement le pas et le lot minimum : sinon réduire le volume ou rejeter.
  Coût de commission configuré USD : les autres devises restent testées
  mathématiquement mais non qualifiées en live sans coût en devise du compte.
- Fraîcheur du compte/spec/tick, marge libre, news blackout, limites
  quotidiennes et pertes consécutives. Un contexte non qualifié se ferme
  par défaut ; SL et TP obligatoires pour tout sizing.
- Phase 4 ne place jamais d'ordre : les deux méthodes MQL5
  order_calc_profit / order_calc_margin sont des **calculateurs** uniquement.
  L'invariant de sécurité autorise ces deux fonctions dans le seul corps
  de l'adaptateur d'estimation ; order_send / order_check restent interdits.
- Budget journalier des signaux : sommes des fractions réellement réservées
  dans les assessments approuvés ; annulations/expirations non exécutées
  libèrent les réserves ; signaux ouverts inter-journées comptés ;
  un signal accepté n'est pas une position ouverte. Une déclaration en cours
  peut réserver une place mais ne certifie pas une position broker.
  Verrou transactionnel PostgreSQL global (try advisory lock, sans attente)
  avant lecture/évaluation/enregistrement côté runner. Les réservations
  existantes et les positions/ordres broker sont distingués.
  Toute exposition broker non nulle non qualifiée bloque les nouvelles
  approbations ; ce comportement est volontairement conservateur.
- Drawdown réel = max(0, (equity à 00:00 UTC + flux de trésorerie externes
  cumulés - equity actuelle) / equity à 00:00 UTC).
  La référence est account-scoped, datée, et accompagnée d'une preuve
  d'historique compte entier. PnL réalisé et flottant sont inclus via equity.
  Aucun PnL SIMULATED utilisé. En cas de preuve manquante/stale, rejet.
- Un adaptateur démo narrow peut qualifier un compte à une seule opération
  initiale de balance avant la journée avec garde >24h sur le timestamp
  brut, zéro position/ordre, contrôle stable des comptes avant/après et
  concordance du solde/equity. Ce n'est ni une qualification exacte de
  l'horloge des deals ni une reconstruction d'un compte déjà tradé.
  Pour comptes tradés, le contrat d'évidence RISK_ACCOUNT_DAY_REFERENCE_V4
  (SystemEvent, source BROKER_ACCOUNT_HISTORY_VERIFIED, account_key, currency,
  day_start, equity_at_start, net_cashflow, observed_at, proof, losses,
  cooldown_until) requiert une source broker indépendante complète ; aucun
  importateur automatique général de référence de compte tradé n'est
  encore qualifié. Ne pas écrire de preuve fictive.
- Cooldown : durée inchangée, 30 minutes par défaut, trois pertes, streak
  remis à zéro à expiration d'un cooldown consommé / nouvelle journée UTC,
  cooldown débuté avant minuit susceptible de persister. Les résultats
  du compte complet doivent être vérifiés ; une preuve incomplète bloque.
- Telegram et dashboard affichent explicitement RR dernier TP et RR net
  pondéré estimé ; les anciennes performances ne reçoivent aucun chiffre
  rétroactif inventé. Métadonnées risk-plan-v4 avec seuil, hypothèses de
  coûts, lots, fraction réservée, contexte compte pseudonymisé et estimation
  de marge, pour chaque nouvelle évaluation qui dispose d'un plan numérique.

Seuils et décisions : seuil 2,0 net choisi par l'utilisateur, risque par trade
0,005, maxi 0,01, daily DD max 0,02, budget signal 0,02, deux slots, cooldown
30 minutes et trois pertes : valeurs de configuration existantes ou anciens
defaults maintenant exposés dans Settings. Aucune modification de .env.

## Tests et preuves

Suite entière sur copie isolée sans .env production, SQLite et MT5/Telegram
simulés : **351 PASS, zéro échec**, deux avertissements NumPy préexistants.
Ruff PASS, mypy PASS sur 14 modules, TypeScript dashboard PASS.
Cas : BUY/SELL, maximum 1,98R, calcul pondéré/frais/BE, prix/volume/NaN,
exactitude du lot partiel, devises, cashflow/équité, cooldown, dépendance
indisponible, contrôle de marge, compte plat, rejet stricte RR, lock simulé
avec contention et replay des tests précédents. Les anciens tests de
cycle de vie utilisent explicitement leur politique historique hors live ;
le runner live impose NET_WEIGHTED.

Preuve authentique préexistante : MT5 UI du compte démo le 22/12, historique
complet uniquement crédit de balance initial le 14/12, aucun deal BUY/SELL,
zéro position, zéro ordre, balance = equity = 100 000 USD.
Sur ce snapshot, référence de début de journée 100 000 USD et aucun flux
de la journée observée, donc DD négatif-case = 0 %. Il ne s'agit pas d'une
nouvelle interrogation API ni d'une référence live fraîche.
L'adaptateur d'estimation a été testé sur mock ; aucune comparaison réelle
order_calc_margin / order_calc_profit ni test de contention réel Postgres
n'a été exécuté. Ne pas certifier ces aspects opérationnels.

Contrôle Supabase en lecture seule : les empreintes et nombres de lignes
des cinq tables sensibles correspondent à la fin de phase 3. 209 signals,
2 user_executions, 134 performance_trades, 109 trade_exits, 0 trade_outcomes.
Aucune donnée historique écrasée. Preuve :
data/replay/phase4_risk_v4_20261222/audit.json.

## Suite / Gate 4

- Règle nette 2,0 validée par l'utilisateur mais incompatibilité déterministe
  avec le plan actuel : résoudre par une évolution de stratégie soumise à
  preuve de structure et à replay, ou une décision de politique explicite
  différente de l'utilisateur. Aucune activation tant que cette décision
  est absente.
- Comparer sizing et marge à des estimations broker authentiques sur compte
  démo, en lecture seule, sans soumettre d'ordre ; qualifier référence
  comptable et données nécessaires au cas compte tradé.
- Vérifier contention entre deux sessions PostgreSQL sur un environnement
  de test isolé. Revalidation finale broker/risque après réponse AI reste
  dans la phase 5, qui n'est pas commencée.
- Gate 3 positif différé ; Gate 4 complet non certifié. Aucun changement
  de production. Aucune activation de trading réel.

Documentation API officielle : 
https://www.mql5.com/en/docs/python_metatrader5/mt5ordercalcprofit_py
https://www.mql5.com/en/docs/python_metatrader5/mt5ordercalcmargin_py
https://www.mql5.com/en/docs/constants/environment_state/marketinfoconstants

## Mise à jour - correction du défaut RR
Voir [AUDIT_PHASE_4_RR_STRUCTURE_20261222.md](AUDIT_PHASE_4_RR_STRUCTURE_20261222.md)
pour le nouveau plan H1 structurel et les résultats de la vérification.
Le seuil net 2,0 reste inchangé ; le blocage mathématique a été corrigé,
mais les deux contrôles opérationnels externes restent non certifiés.
