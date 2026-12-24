# Traceable-Agent

Le moteur d'enquête, qui occupait la racine de ce dépôt, est dans [`examples/enquete/`](examples/enquete/README.md).

## Passer sur cette branche avec un dossier déjà utilisé

`git` ne déplace pas les fichiers qu'il ignore. Après le changement de branche, à la racine du dépôt :

```bash
mv .env examples/enquete/.env
mv investigations/*/ examples/enquete/investigations/
mv data/maxizoo.duckdb data/maxizoo_dictionnaire.md examples/enquete/data/
```

Les commandes `inv` se lancent ensuite depuis `examples/enquete/`.
