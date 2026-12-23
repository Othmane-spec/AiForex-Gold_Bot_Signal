# Phase 1 - Verification UTC et amorcage EMA200 (22 decembre 2026)

Voir la [clôture du 22 décembre](AUDIT_PHASE_1_CLOTURE_20261222.md) pour le verdict après réconciliation et activation locale.

## Decision avant reconciliation

Qualification UTC empirique externe : PASS sur le lot candidat, sans certification contractuelle du calendrier du broker. Amorcage logiciel et lot historique : PASS en isolation. Activation sur base active : BLOQUEE. Gate 1 : NO-GO; phase 2 non ouverte.

## Provenance de la reference UTC

Commande retrouvee dans l historique PowerShell :

    npx dukascopy-node -i xauusd -from 2026-08-31 -to 2026-12-22 -t m15 -p bid -f csv -df iso -tz UTC -dir data/replay/phase1_utc_reference -fn xauusd-m15-utc

Source distincte de MetaQuotes-Demo : Dukascopy, via dukascopy-node; BID, M15, UTC. Documentation : https://www.dukascopy-node.app/instrument/xauusd et https://www.dukascopy-node.app/quick-start. La trace locale identifie le fournisseur et les parametres, mais le fichier n a pas ete retelecharge pour verification bit a bit.

SHA-256 du CSV local : 65e76a4f7a372cacca0c2a9880f5434ff8fe2566297bed3c5a2419902a99e5c3

9 139 bougies de reference; 6 999 bougies M15 MT5 toutes appariees, correlation globale des rendements open-close 0.9779977142; hors premieres bougies suivant interruptions 0.9990282834. 17/17 semaines meilleur decalage zero. Comparaison H1 sur les quarts UTC communs : 1 751/1 751, correlation 0.9778414015, MAE close 0.172949172. Aucune substitution de prix Dukascopy aux bougies MT5; les sessions sont propres au fournisseur.

Lot MT5 historique : 2026-09-01 09:00 UTC inclus a 2026-12-21 21:00 UTC exclu. Heure de serveur +3 puis +2. Le modele historique et ses exceptions demeurent empiriques et strictement bornes a cette capture.

## Cycles live

Rapport : data/replay/phase1_live_monitor_retry_20261222T151049Z/report.json; LIVE_CYCLES_PASS, 3/3, latences 5.735121 / 5.655354 / 5.686631 secondes (<180 s), idempotence vraie, production_writes=false et signal_worker=false.

## Correction du validateur EMA200

Le test reel des 1 250 bougies echouait sur le gap H1 2026-10-02 19:00 UTC -> 2026-10-04 22:00 UTC; le validateur courant ne reconnait pas le calendrier d ete. Nouveau module app/market_data/qualified_history.py. L option d historique dans decision_quality.py applique le calendrier strict uniquement a l amorcage XAUUSD; data_validator.py conserve ses controles generaux et accepte un predicat additionnel borne. Les bougies supplementaires et manquantes dans l intersection historique sont refusees; aucune extrapolation hors capture. Les tests synthetiques continus existants sont places hors de cette periode datee et un test de bout en bout specifique couvre le nouveau calendrier.

Validation: 37 tests cibles PASS, 2 avertissements deprecation NumPy; Ruff PASS sur les fichiers touches; mypy PASS sur les 3 modules source. Test reel sans monkeypatch: validate_ema200_history PASS 1250 H1 + 1250 M15; suppression en memoire d une bougie tout en conservant 1250 lignes rejetee. La suite complete n a pas ete relancee pendant cette intervention.

## Comparaison Supabase en lecture seule

Base active XAUUSD: 1015 H1 complets et 2844 M15 complets. La profondeur H1 manque donc de 235 lignes au minimum. Comparaison sur la fenetre historique ci-dessus, utilisant les H1 agreges depuis les M15 MT5 (coherence H1/M15 deja documentee dans l audit precedent):

| TF | Lot local | Base active dans la fenetre | Communs | OHLC divergentes | Volumes divergents | Absentes en base | Extras en base |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| H1 | 1751 | 997 | 944 | 314 | 316 | 807 | 53 |
| M15 | 6999 | 2771 | 2640 | 284 | 287 | 4359 | 131 |

La base active contient des timestamps et OHLC historiques non qualifies; un simple ajout de 235 H1 ou une modification de la variable de configuration serait insuffisant. Prochaine action: sauvegarde verifiee et staging des CSV MT5 H1/M15 originaux; reconciliation transactionnelle de market_candles XAUUSD sur le perimetre date, avec verification des dependances et conservation de toutes les lignes anciennes en archive; validation sur les nouvelles fenetres actives (profondeur, calendrier, OHLC/volume, freshness, idempotence) avant activation de BOT_MARKET_DATA_EMA200_QUALIFIED_SINCE_UTC. Ne pas activer avant preuve. Ne jamais modifier les tables de signaux, performances ou transactions. Aucun ordre, ecriture Supabase, changement .env ni redemarrage effectue pendant ce controle.
