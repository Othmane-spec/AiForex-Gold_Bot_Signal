# Clôture technique de la phase 1 — XAUUSD

Le 22 décembre 2026, le Gate 1 est validé pour les données contrôlées jusqu’à la clôture de 17 h 15 UTC et les trois cycles démo observés. La phase 2 reste fermée.

**Flux en direct en retard.** À 17 h 36 UTC, Supabase contenait encore comme dernières ouvertures 16 h 00 en H1 et 17 h 00 en M15. La M15 attendue à l’ouverture de 17 h 15, clôturée à 17 h 30, manquait. Le validateur a refusé cet instantané à 17 h 35. La reprise de la collecte reste à confirmer. La connexion locale à MT5 depuis l’environnement de contrôle a échoué (IPC -10003). La cause du retard reste inconnue.

## Référence et périmètre

La [trace de téléchargement et les empreintes](AUDIT_PHASE_1_PROVENANCE_UTC_EMA200_20261222.md) identifient Dukascopy via dukascopy-node, XAUUSD BID M15 UTC. Le fichier local n’a pas été téléchargé une seconde fois. Le meilleur décalage est nul sur 17 semaines sur 17 pour les rendements MT5 normalisés. La qualification du calendrier reste empirique et limitée à la capture. Les prix intégrés proviennent de MT5.

## Réconciliation Supabase

La transaction porte uniquement sur les bougies complètes XAUUSD H1 et M15 de market_candles du 1er septembre 2026 à 09 h 00 inclus au 21 décembre à 21 h 00 exclu, en UTC.

| Contrôle | Résultat |
|---|---|
| Sauvegarde avant transaction | 3 768 lignes relues, identifiants inclus |
| Modifications | 5 166 ajouts, 603 mises à jour, 184 lignes hors grille retirées et conservées dans la sauvegarde |
| Relecture | 1 751 H1 et 6 999 M15, aucun ajout, retrait ou changement restant |
| Protection | Empreintes identiques sur 11 tables, dont 209 signaux et 134 performances |
| Ensemble avec les données suivantes | 1 769 H1 et 7 072 M15, aucun doublon ni bougie invalide |
| Agrégation | 1 769 H1 concordent en prix et volume. La M15 ouverte à 17 h 00 appartient à une H1 encore ouverte, exclue du calcul H1. |

## Décision et amorçage

Les contrôles de décision et d’historique passent à 17 h 15 sur 1 250 bougies clôturées par unité, dont 250 pour la structure. EMA200 H1 3 668,494461 et M15 3 624,461387. La configuration locale BOT_MARKET_DATA_EMA200_QUALIFIED_SINCE_UTC vaut désormais `2026-09-01T09:00:00+00:00`. Un nouveau processus a relu cette valeur. Aucun service redémarré, exécution automatique désactivée.

Le [contrôle complémentaire](AUDIT_PHASE_1_QUALIFICATION_COMPLEMENTAIRE.md) documente le replay et les pannes simulées. Le moniteur MT5 démo du 22 décembre a réussi dès la première tentative à 15 h 15, 15 h 30 et 16 h 00 UTC, en 5,735 s, 5,655 s et 5,687 s sur 180 s autorisées. Les trois cycles sont idempotents, sans écriture de production ni génération de signal. La suite isolée compte 286 tests réussis et deux avertissements de dépréciation NumPy.

## Pièces locales

Conserver le dossier hors Git `data/replay/phase1_close_20261222T1730Z/`. Le fichier `backup.jsonl` contient l’état initial de la fenêtre, y compris les lignes retirées. Son SHA-256 est `c314fa53f93631ac48e5c662227d21cddd55ce56ada3cb353b869f7a9a0906d1`. Avant toute restauration, comparer les empreintes de la fenêtre à `reconciliation.json` pour éviter d’écraser des modifications ultérieures.

Les fichiers `snapshot.jsonl`, `tail.jsonl` et `validation.json` documentent le contrôle hors ligne. Depuis la racine, exécuter avec la configuration enregistrée et le dépôt dans PYTHONPATH. Le contrôle relit les captures et actualise le résultat de fraîcheur à l’heure d’exécution.

    $env:PYTHONPATH = (Get-Location).Path
    & .venv/Scripts/python.exe data/replay/phase1_close_20261222T1730Z/verify_snapshot.py

Rapport du moniteur conservé dans `data/replay/phase1_live_monitor_retry_20261222T151049Z/report.json`.
