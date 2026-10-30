# Service __NAME__ (PHP / Symfony)

Créé par `make new-service`. Tant qu'il n'y a pas de `composer.json`, l'image sert `public/index.php`
(qui répond déjà à /healthz et /metrics). Ajouter ensuite le projet Symfony dans ce dossier.

Route publique via la gateway : `__ROUTE__` (voir `compose.yaml`).
