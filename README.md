<p align="center">
  <img src="docs/img/fluxonata-logo.svg" alt="Fluxonata" width="360">
</p>

<p align="center">
  <a href="https://auto-flux-ai.github.io/fluxonata/"><strong>Voir la page de présentation →</strong></a>
</p>

<p align="center">
  <strong>Plateforme d'orchestration open source et auto-hébergeable</strong><br>
  Concevez des workflows graphiques, exécutez vos actions en toute sécurité, gouvernez qui peut faire quoi.
</p>

<p align="center">
  <a href="LICENSE"><img alt="Licence AGPL-3.0" src="https://img.shields.io/badge/licence-AGPL--3.0-blue"></a>
  <img alt="Python 3.13" src="https://img.shields.io/badge/Python-3.13-3776AB?logo=python&logoColor=white">
  <img alt="Django" src="https://img.shields.io/badge/Django-6-092E20?logo=django&logoColor=white">
  <img alt="React" src="https://img.shields.io/badge/React-19-61DAFB?logo=react&logoColor=black">
  <img alt="PostgreSQL" src="https://img.shields.io/badge/PostgreSQL-17-4169E1?logo=postgresql&logoColor=white">
  <img alt="Version 0.38" src="https://img.shields.io/badge/version-0.38%20(d%C3%A9veloppement)-orange">
</p>

> *Fluxonata is a self-hosted, AGPL-3.0 workflow orchestration platform: a visual workflow editor, sandboxed action execution (containers), remote runners, approvals, RBAC across workspaces, an audit trail and optional, governed AI assistance. The interface is in French.*

<p align="center">
  <img src="docs/img/25-vitrine-schema.png" alt="Éditeur de workflows de Fluxonata : un scénario d'incident avec branches parallèles et sous-workflows" width="900">
</p>

## Pourquoi Fluxonata

Fluxonata automatise des procédures d'exploitation et de métier **sans enfermer l'équipe dans un outil opaque** : tout est versionné, relisible, auditable, et reste sur votre infrastructure.

- **Éditeur graphique de workflows** : conditions, branches parallèles, jonctions, boucles « pour chaque », workflows imbriqués, attentes, interactions et approbations humaines, gestion d'erreurs et compensations. Une vue liste, entièrement utilisable au clavier, est équivalente au canevas.
- **Actions et tâches script** : écrivez du Python, JavaScript/TypeScript, shell ou PowerShell. Chaque action s'exécute dans un **conteneur jetable** (utilisateur non privilégié, système de fichiers en lecture seule, ressources limitées, réseau coupé sauf autorisation explicite).
- **Approbations encadrées** : chaque demande humaine est adressée à un **groupe d'approbation** (membres du groupe et rôle approbateur, contrôlé côté serveur), mise en page en Markdown (tableaux compris), avec le temps d'attente visible dans l'exécution et des **notifications par e-mail** (serveur SMTP unique de la plateforme, file d'envoi fiable, message Markdown personnalisable avec aperçu).
- **Assistants externes (MCP de conception)** : un assistant compatible MCP conçoit, valide et essaie à blanc des workflows, formulaires, actions et skills au nom d'une personne, à trois niveaux d'autonomie réglés par espace (contrôle, validation automatique, débridage total), jamais en production.
- **Ansible, cache, documents** : étape *Playbook Ansible* (rôles et inventaires de la bibliothèque, laboratoire de validation), **cache nommé** entre workflows, **modèles de document** Markdown, fichiers générés (PDF, Word, Excel…) et pauses jusqu'à une date.
- **Constructeur de formulaires** : une bibliothèque de formulaires (dossiers, étiquettes, modèles fournis, versions publiées) conçue **une fois** puis réutilisée comme formulaire d'entrée d'un workflow (catalogue et page de lancement) ou comme formulaire public sans connexion. Éditeur visuel (11 types de champ, sections, conditions d'affichage, valeurs calculées, listes dynamiques alimentées par une connexion, **contrôles personnalisés** réutilisables, mise en page et style), validation côté serveur, import/export en paquet. Voir le [guide](docs/USER_GUIDE.md#formulaires).
- **Parcours guidés** : l'étape *Formulaire* pose des questions à la personne qui lance une automatisation, **dans la page du catalogue**, enchaînées avec des étapes techniques (SSH, HTTP, SQL, actions…) : chaque réponse oriente la suite, un indicateur « Traitement en cours » sépare les questions, la personne peut revenir en arrière ou reprendre plus tard. Voir le [guide](docs/USER_GUIDE.md).
- **Flux RSS / Atom, flux continus, coffres** : déclencheurs sur un flux **RSS / Atom** ou sur un flux **SSE / WebSocket**, avec un **filtre évolutif** (groupes ET / OU / NON, règles notées, essai sans rien lancer) ; étapes de workflow *Flux RSS / Atom* et *Coffre* (recherche et lecture dans un ou plusieurs **HashiCorp Vault**, sans jamais écrire une valeur secrète dans l'historique).
- **Catalogue d'automatisations** : les workflows terminés qu'un espace choisit de proposer, lançables par des personnes non techniques depuis un formulaire généré.
- **Runners distants** : déployez des agents sur vos machines, comme des runners de CI, **partagés** ou **dédiés à des espaces**. Le runner appelle la plateforme (aucun port à ouvrir), les secrets ne lui sont remis que tâche par tâche.
- **Multi-espaces et gouvernance** : espaces de travail avec environnements (développement, recette, production), rôles (responsable, concepteur, opérateur, approbateur, lecteur), politiques versionnées, promotion vers la production avec revue, approbations.
- **Secrets et connexions** : coffre chiffré au repos, injection au moment de l'exécution, masquage dans les journaux, sorties réseau filtrées contre les attaques SSRF.
- **Déclencheurs** : planifications avec fuseaux horaires, webhooks signés, API REST documentée (OpenAPI), jetons de service limités en droits.
- **Assistance IA facultative et encadrée** : génération de brouillons de workflows, **assistant de conversation dans l'éditeur** (« ajoute une décision après l'analyse »), skills IA versionnés, étapes IA dans les workflows. Désactivée par défaut ; mode *local strict* (aucune donnée ne quitte l'infrastructure, ex. un modèle local compatible OpenAI) ; le résultat est toujours un **brouillon à relire**, le code généré doit être relu et confirmé avant publication.
- **Fiabilité** : exécution durable reprenant après panne (baux, jetons de barrière), livraison « au moins une fois », journal d'audit, sauvegarde/restauration testées, métriques.
- **Accessibilité** : interface conçue pour le niveau WCAG 2.2 AA (contrôles automatisés axe-core dans la suite de tests).

## Aperçu

| | |
|---|---|
| ![Catalogue](docs/img/03-catalogue.png) | ![Fiche d'une automatisation](docs/img/28-catalogue-fiche.png) |
| **Catalogue d'automatisations** : des workflows prêts à l'emploi | **Fiche** : informations à fournir, version, lancement |
| ![Éditeur de script](docs/img/15-editeur-script.png) | ![Exécution en attente d'approbation](docs/img/09-execution-en-attente-approbation.png) |
| **Tâche script** : éditeur de code et test isolé | **Suivi d'exécution** et approbation humaine |
| ![Plateforme : utilisateurs](docs/img/29-utilisateurs.png) | ![Plateforme : runners](docs/img/30-runners.png) |
| **Utilisateurs** : comptes, espaces et rôles | **Runners** : agents partagés ou dédiés à des espaces |

D'autres écrans (formulaires, connexions, déclencheurs, skills IA, approbation sur mobile…) sont présentés dans le [guide d'utilisation](docs/USER_GUIDE.md).

## Démarrage rapide

Prérequis : Linux ou WSL2, Docker, Python 3.12+, Node 22+, Git.

```bash
git clone https://github.com/auto-flux-ai/fluxonata.git
cd fluxonata
scripts/dev-up.sh      # PostgreSQL, migrations, données fictives, API, orchestrateur, worker, interface
scripts/smoke.sh       # vérification de bout en bout
```

Ouvrez <http://127.0.0.1:5173> et connectez-vous avec un compte de démonstration (mot de passe `demo-fluxonata`, **développement uniquement**) :

| Compte | Rôle |
|---|---|
| `alice` | concepteur |
| `bob` | lecteur |
| `claire` | approbatrice |
| `admin` | administrateur (de l'espace et de la plateforme) |

Pour arrêter : `scripts/dev-down.sh`. Puis suivez le [premier workflow en 5 minutes](docs/FIRST_WORKFLOW.md).
Pour essayer l'automatisation et l'assistant IA sur des scénarios réalistes sans toucher à la production, voir les [tests d'automatisation encadrés](examples/tests-automatisation/README.md).

Pour un déploiement sur un hôte (Docker Compose, TLS, sauvegardes, runners), voir le [guide d'installation](docs/INSTALL.md).

## Documentation

| Sujet | Document |
|---|---|
| Installer (développement, production, mises à jour, sauvegardes) | [docs/INSTALL.md](docs/INSTALL.md) |
| Utiliser l'application, pas à pas | [docs/USER_GUIDE.md](docs/USER_GUIDE.md) · [docs/FIRST_WORKFLOW.md](docs/FIRST_WORKFLOW.md) |
| Administrer : rôles, politiques, utilisateurs, SSO, IA | [docs/ADMIN.md](docs/ADMIN.md) |
| Assistants externes (MCP de conception) : outils, niveaux d'autonomie | [docs/MCP_DESIGN.md](docs/MCP_DESIGN.md) |
| Déployer des runners distants | [docs/RUNNERS.md](docs/RUNNERS.md) · [runner/README.md](runner/README.md) |
| Écrire une action | [docs/ACTION_SDK.md](docs/ACTION_SDK.md) |
| API REST | [docs/API.md](docs/API.md) · [docs/openapi.json](docs/openapi.json) |
| Sécurité et signalement de vulnérabilités | [SECURITY.md](SECURITY.md) |
| Contribuer | [CONTRIBUTING.md](CONTRIBUTING.md) |

## Architecture

```mermaid
flowchart LR
  U[Navigateur<br/>React + TypeScript] -->|HTTPS| API[API Django / DRF]
  API --> PG[(PostgreSQL<br/>source de vérité)]
  ORCH[Orchestrateur] --> PG
  W[Workers intégrés] --> PG
  W --> C1[[Conteneurs d'actions<br/>jetables et isolés]]
  R[Runners distants] -->|HTTPS, jeton| API
  R --> C2[[Conteneurs d'actions]]
```

Monolithe modulaire Django/DRF (`backend/` : `tenancy`, `catalog`, `workflows`, `runs`, `triggers`, `vault`, `bundles`, `ai`, `audit`, `core`),
PostgreSQL comme unique source de vérité, **processus séparés** : API, orchestrateur, workers. Le code d'une action ne s'exécute jamais dans le processus web.
Interface React/TypeScript strict (`frontend/`), protocole d'actions indépendant du langage (`workers/`), agent runner autonome (`runner/`).

## Sécurité et limites (en toute transparence)

- Les actions tournent dans des conteneurs non privilégiés, sans réseau, en lecture seule : adapté à du code **de confiance ou peu fiable**, **pas** à du code hostile en multi-tenant (le noyau est partagé ; voir `ORCH_HARDENED` et les runtimes de type gVisor dans le guide d'installation).
- Livraison des tâches **au moins une fois** : aucune promesse « exactement une fois » pour les effets externes (les actions à effet non idempotent ne sont jamais rejouées automatiquement).
- Le journal d'audit est *append-only* au niveau applicatif, pas contre un administrateur de base de données.
- Un runner distant compromis expose le code et les secrets des tâches qu'il reçoit (pas ceux des autres espaces) : dédiez des runners aux espaces sensibles.
- **Version 0.38 (développement)** : la plateforme n'a pas fait l'objet d'un audit de sécurité externe ni d'une étude utilisateur ; le SSO (OpenID Connect et SAML, réglé dans l'interface) a été testé contre un Keycloak 26 réel, pas contre un fournisseur d'entreprise (AD FS, Entra ID…).

## Vérifier le projet

```bash
scripts/ci.sh                  # format, lint, types, migrations, tests, build, audits, secrets, SBOM, E2E + accessibilité
scripts/resilience.sh          # arrêt brutal des services, redémarrage de PostgreSQL
scripts/restore-test.sh        # sauvegarde → restauration → vérification
```

## Contribuer

Les contributions sont les bienvenues : lisez [CONTRIBUTING.md](CONTRIBUTING.md). Pour une faille de sécurité, n'ouvrez pas de ticket public : voir [SECURITY.md](SECURITY.md).

## Licence

[AGPL-3.0](LICENSE) — voir aussi [NOTICE](NOTICE). Vous pouvez utiliser, étudier, modifier et redistribuer Fluxonata librement ; si vous le modifiez et le proposez à d'autres (y compris comme service en ligne), vous devez publier vos modifications sous la même licence. Aucune fonctionnalité « enterprise », aucun compteur, aucune clé d'activation.
