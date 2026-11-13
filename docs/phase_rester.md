# Phases restantes par niveau de priorité

## Priorité haute

Les fondations des phases nécessaires avant une utilisation réelle sont
maintenant en place. Il reste leur validation et leur déploiement opérationnels
sur l’environnement cible.

## Priorité moyenne

Ces phases renforcent la fiabilité et l’exploitation du système :


## Priorité basse

Ces éléments sont importants, mais doivent être réalisés après la stabilisation
du pipeline principal :


Les phases 2 à 6 sont maintenant complétées au niveau fondation. Il reste
uniquement leurs vérifications opérationnelles sur l’environnement de
production : PostgreSQL/concurrence, supervision MT5 et validation sur données
historiques approuvées.

La phase 14 est également complétée au niveau fondation : les endpoints
`/health`, `/ready`, `/metrics`, les contrôles de readiness et le runbook sont
présents. Il reste le raccordement Prometheus/Grafana, la supervision cible,
les sauvegardes/restaurations et la rotation des secrets.

Le projet n’est pas encore prêt pour la production. L’ordre recommandé est :
**priorité haute**, puis **priorité moyenne**, puis **priorité basse**.