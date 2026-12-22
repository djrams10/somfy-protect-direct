# Somfy Protect Direct (beta)

[![Open your Home Assistant instance and open a repository inside HACS](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=djrams10&repository=somfy-protect-direct&category=integration)

**Ajouter le dépôt à HACS / Add repository to HACS** — HACS must already be installed. Experimental preview; OAuth configuration is required before use.


Independent, unofficial Home Assistant integration for Somfy Protect. Not affiliated with Somfy.

## Status / État
Experimental source preview, not a validated HACS release. Real-time alarm status, battery and connectivity sensors. Alarm control is disabled by default.

## Configuration
The public source deliberately excludes mobile OAuth application credentials. A compatible, authorized OAuth client ID and secret must be supplied to the Home Assistant process via `SOMFY_CLIENT_ID` and `SOMFY_CLIENT_SECRET`. Then add Somfy Protect Direct Beta in Devices & services and enter your account credentials. Do not share tokens or passwords. The credentials menu has not yet been validated end-to-end.

## Français
Intégration communautaire indépendante. Version expérimentale, non validée pour HACS. Les identifiants OAuth applicatifs autorisés doivent être fournis via les variables d’environnement ci-dessus. Les commandes de l’alarme sont désactivées par défaut. Ne publiez jamais vos jetons ni mots de passe.

License and redistribution review pending. No Somfy logo is distributed.
