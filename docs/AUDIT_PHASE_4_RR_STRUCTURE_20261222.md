# Phase 4 - Correction du RR net pondéré par objectif structurel H1 (22/12/2026)

## Décision et périmètre

Politique utilisateur inchangée : RR net pondéré >= 2,0, pas d'ordre MT5.
Le défaut précédent était mathématique : 40 % à 1,2R et 60 % à 2,5R
donnaient au mieux 1,98R brut. Le plan précédent ne pouvait donc jamais
franchir le filtre net. Ne pas réduire le seuil ni déplacer artificiellement le SL.

## Correction

- Le pipeline NET_WEIGHTED utilise uniquement les bougies clôturées avant
  la décision, avec le swing H1 confirmé par deux bougies de chaque côté
  (confirmation disponible à la clôture de la deuxième bougie droite).
- TP1 à 1R (40 %), TP2 au niveau H1 confirmé, encore non retouché selon
  les H1/M15 clôturées disponibles (60 %), TP3 absent (0 %).
  Le swing H1 le plus proche est utilisé, jamais sauté pour sélectionner
  une cible plus lointaine. Le stop initial reste intact jusqu'à TP2.
  Si le niveau est derrière TP1, absent ou à plus de 5R, aucun signal.
  La limite de 5R est une nouvelle règle conservatrice non optimisée ;
  elle reste à valider empiriquement. Le TP2 SELL est ajusté du spread
  observé (prix Ask estimé), puis arrondi vers l'entrée sur le pas broker.
  Le niveau et sa date de confirmation sont ajoutés aux notes du plan.
- Le moteur de risque existant recalcule le RR net pondéré **après** arrondi
  avec slippage, commission et tick-value profit/loss, et impose le seuil
  sans exception. Aucun changement du calcul de taille, du budget ou de
  la configuration .env. Le mode historique FINAL_TARGET demeure réservé
  aux scénarios offline existants ; le runner live impose NET_WEIGHTED.
- Un niveau H1 non retouché n'est pas une garantie d'atteinte ; les
  résistances/supports M15 intermédiaires ne constituent pas un veto
  supplémentaire et le spread réel futur, le swap et les gaps sont inconnus.

## Preuves

355 tests réussis, zéro échec, 35 avertissements de dépréciation NumPy
liés aux comparaisons temporelles pandas (dont 2 préexistants). Exécution
sur copie de tests isolée sans .env, avec SQLite et dépendances externes
simulées. Ruff et mypy PASS sur les modules modifiés ; BUY, SELL, spread,
confirmation causale, rejeu sans futur, invalidation de niveau retouché,
niveau proche bloquant, et filtre RR net positif/négatif intégrés.

Diagnostic reproductible : python -m ops.phase4_structural_rr_replay.
Sources : 108 signaux figés de phase 2 et H1/M15 MT5 de phase 1
(empreintes des sources brutes contrôlées par load_frames). Fenêtres
325 H1 / 283 M15, dernières bougies clôturées aux bornes de décision.
Hypothèses historiques non certifiées : spread 0,15 USD, slippage 0,20 USD
par remplissage, commission aller-retour 7 USD/lot de 100 oz, tick 0,01,
sans swap. Niveaux d'entrée et SL historiques conservés sauf arrondi
sur grille. Aucun résultat futur n'est utilisé pour choisir les objectifs.

| Diagnostic RR | Nombre |
| --- | ---: |
| RR net >= 2,0 | 10 |
| RR net insuffisant | 31 |
| Pas d'objectif H1 utilisable | 52 |
| Fenêtre de données insuffisante / non disponible | 15 |
| Total | 108 |

RR net des 10 cas éligibles : environ 2,077 à 3,063 ; 1 BUY, 9 SELL.
Ce ne sont ni des recommandations, ni une simulation de réalisation
des objectifs, ni un taux de réussite, ni une validation de l'ensemble
des filtres de risque, ni un signal rétroactif. Les 108 signaux originaux
n'ont pas été modifiés. Rapport JSON : 
data/replay/phase4_risk_v4_20261222/structural_rr_review.json.

## Gate 4

- Incompatibilité déterministe RR : PASS, corrigée.
- Calcul, sélection causale et régression : PASS offline.
- Compte demo plat : preuve UI de phase 3 conservée, pas de nouvelle
  preuve de la référence de compte ou des estimations MT5 authentiques
  durant cette intervention. Comparaison order_calc_profit / order_calc_margin
  réelle non exécutée ; les tests existants utilisent des mocks.
- Contention réelle PostgreSQL : non testée ; aucun postgres/psql local
  disponible dans PATH, Docker Desktop moteur Linux inaccessible.
  Le test de concurrence simulée passe. Ne pas verrouiller la production
  pour réaliser ce test.
- Gate 3 rapprochement positif reporté : pas d'exécution broker réelle
  dans ce compte signal-only. Aucun ordre envoyé, aucune écriture en
  production, aucun worker démarré ni redémarré.
- Gate 4 global : VALIDATION TECHNIQUE OFFLINE, QUALIFICATION OPÉRATIONNELLE
  NON CERTIFIÉE. Deux contrôles externes restent à réaliser dans un
  environnement autorisé. Ne pas considérer le nouveau plan comme
  profitable ni activer le worker sur la base de ce seul diagnostic.

Documentation officielle des calculateurs MT5 (pas une preuve d'exécution):
https://www.mql5.com/en/docs/python_metatrader5/mt5ordercalcprofit_py
https://www.mql5.com/en/docs/python_metatrader5/mt5ordercalcmargin_py
