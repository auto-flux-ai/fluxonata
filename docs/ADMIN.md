# Administration

## Rôles et droits
| Rôle | Consulter | Modifier | Publier | Lancer | Approuver | Connexions | Administrer |
|---|---|---|---|---|---|---|---|
| Administrateur / Responsable d'espace | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ |
| Concepteur | ✔ | ✔ | ✔ | ✔ | — | ✔ | — |
| Opérateur | ✔ | — | — | ✔ | — | — | — |
| Approbateur | ✔ | — | — | — | ✔ | — | — |
| Lecteur | ✔ | — | — | — | — | — | — |

Les droits sont vérifiés **côté serveur** à chaque requête ; l'interface ne fait que masquer des boutons. Un utilisateur qui n'appartient pas à un espace reçoit
un `404` (l'existence des objets n'est pas révélée). `tests/test_isolation_sweep.py` parcourt automatiquement toutes les routes d'espace.

## Administrateurs de la plate-forme
Deux niveaux distincts :
- **Administrateur d'espace** (rôle ci-dessus) : gère *son* espace — membres, jetons, politiques, audit, santé de l'espace.
- **Administrateur de la plate-forme** (drapeau `is_superuser` du compte) : crée et administre les **espaces**, voit les **processus partagés** (workers, orchestrateur) et gère les autres administrateurs de la plate-forme. Menu « Plate-forme ».

Principes (testés dans `tests/test_platform.py`) :
- **Aucun accès implicite aux données** : être administrateur de la plate-forme ne donne accès à *aucun* espace (réponse `404`). Pour intervenir, il faut être ajouté comme membre — action explicite, journalisée (« Ajouter un administrateur » sur l'espace, ou à la création).
- Jamais un compte de service ni un jeton d'API (`403`).
- Au moins un administrateur de la plate-forme reste toujours (refus de retirer le dernier, dans l'interface comme en ligne de commande).
- Tout est audité (`platform.*`) dans un journal propre à la plate-forme, invisible des espaces.

Écrans : **Espaces** (créer — environnements dev/recette/production créés automatiquement —, renommer, ajouter un administrateur, archiver/restaurer), **Processus** (état des workers et de l'orchestrateur, « oublier » les processus arrêtés), **Administrateurs**, **Journal**.
**Archiver un espace** le rend inaccessible (`404`, il disparaît du sélecteur), désactive ses planifications et refuse ses webhooks ; rien n'est supprimé, les exécutions déjà en cours se terminent, la restauration réactive l'accès (les planifications restent désactivées : à réactiver volontairement).

Ligne de commande (premier démarrage, dépannage) :
```bash
python manage.py bootstrap --workspace principal --admin-user admin   # le premier administrateur est aussi administrateur de la plate-forme (--no-platform-admin pour l'éviter)
python manage.py platform_admin alice            # accorder
python manage.py platform_admin alice --revoke   # retirer (refusé s'il est le dernier)
```
**Workers** : ce sont des processus système. Les démarrer, les arrêter ou en ajouter relève de l'exploitation (`docker compose up --scale worker=N`, systemd) ; l'interface ne fait que les *observer*. Il n'existe pas (encore) de pools de workers ni de quotas par espace : tous les espaces partagent la même flotte.

## Utilisateurs (administrateurs de la plate-forme)
Plate-forme → **Utilisateurs** : liste (recherche par identifiant ou e-mail) avec état, espaces et rôles, dernière connexion.
- **Créer** un compte local : identifiant (non modifiable), e-mail facultatif, **espaces et rôles** (un ou plusieurs, un rôle par espace). Sans mot de passe saisi, un **mot de passe provisoire** est généré, **affiché une seule fois** ; la personne doit en choisir un nouveau à sa première connexion (tant que ce n'est pas fait, seule cette route répond, **côté serveur**).
- **Espaces et rôles** : ajouter la personne à un autre espace, changer son rôle, la retirer — appliqué immédiatement, journalisé aussi dans le journal de l'espace (`member.add|role|remove`, `via: platform`). Un espace garde toujours au moins un responsable.
- **Modifier** : e-mail. **Réinitialiser le mot de passe** : l'ancien cesse de marcher, nouveau mot de passe provisoire (comptes SSO : non applicable, le mot de passe est chez le fournisseur d'identité).
- **Désactiver / réactiver** : un compte désactivé ne peut plus se connecter et ses sessions ouvertes s'arrêtent aussitôt ; ses appartenances, ses exécutions, ses approbations et son nom dans le journal sont conservés. **Il n'y a pas de suppression de compte** (l'historique perdrait son auteur). Garde-fous : on ne se désactive pas soi-même, on ne désactive pas le dernier administrateur de la plate-forme actif.
- Mots de passe choisis : 12 caractères au moins, pas un mot de passe courant ni uniquement des chiffres, pas proche de l'identifiant. Tout le monde change le sien dans **Mon compte** (clic sur son nom dans l'en-tête) ; les autres sessions sont alors fermées.
- Les **comptes de service** ne sont pas des personnes : ils se gèrent dans leur espace (Jetons et comptes de service). Les comptes **SSO** sont créés par le fournisseur d'identité à la première connexion ; on peut ensuite les placer dans des espaces.
- Tout est audité (`platform.user_create|update|deactivate|reactivate|reset_password|membership`, `auth.password_change`) ; aucun mot de passe, provisoire ou non, n'est écrit dans le journal.
- Un administrateur de **l'espace** peut toujours ajouter à son espace un compte existant (Administration → Membres) ; créer le compte reste réservé à la plate-forme.

## Écrans (Administration d'un espace)
- **Santé** : base, orchestrateur, workers (nombre), file d'attente, exécutions orphelines, effets incertains, rappels en échec — avec la marche à suivre. Le détail des processus est réservé à la plate-forme.
- **Membres** : ajout d'un compte existant, changement de rôle, retrait (un espace garde toujours au moins un responsable).
- **Groupes** : groupes d'utilisateurs de l'espace. Ils donnent accès à des automatisations du catalogue (rôle Catalogue) et désignent **qui peut décider une approbation** (voir « Groupes d'approbation »).
- **Jetons et comptes de service** : identités non humaines ; jetons limités en droits (consulter/lancer/modifier/publier — jamais approuver ni administrer),
  en durée (1–365 jours) et en environnements ; le jeton n'est affiché qu'une fois, seul son hachage SHA-256 est conservé.
- **Politiques** : versionnées ; chaque exécution conserve la version qui l'a gouvernée.
  `prod_requires_promotion`, `promotion_requires_review`, `forbid_self_review`, `forbid_self_approval_in_prod`, `require_signed_packages`.
- **Runners** (dédiés à l'espace) : agents installés sur vos machines qui exécutent les actions de l'espace, et case « Autoriser les runners partagés » pour réserver l'exécution à vos runners. Voir `docs/RUNNERS.md`. La plate-forme gère en plus tous les runners (onglet Runners de Plate-forme).
- **Audit** : filtre par type, export NDJSON. Append-only **applicatif** : un administrateur de base de données peut le modifier ; exportez vers un stockage indépendant
  si une exigence de preuve l'impose.
- **Assistant IA** : désactivé par défaut (voir ci-dessous). Les **skills IA** de la bibliothèque (Bibliothèques → Skills IA) ne sont que de la configuration versionnée ; ils s'exécutent uniquement via une étape IA, sous la politique de l'espace.

## Groupes d'approbation
Chaque étape d'approbation d'un workflow désigne un **groupe d'approbation** (champ `group`, le **nom** d'un groupe de l'espace). C'est obligatoire : le validateur refuse la publication sans groupe (`missing_approval_group`), avec un groupe inconnu (`unknown_approval_group`) ou sans membre pouvant approuver (`empty_approval_group`).
- **Règle de décision, vérifiée côté serveur** : il faut être **membre du groupe ET avoir un rôle qui permet d'approuver** (approbateur, responsable d'espace, administrateur). Le groupe restreint, il n'élargit jamais les droits. Les règles existantes restent en vigueur (pas d'auto-approbation en production).
- La demande **mémorise** son groupe au moment où elle est créée. Les demandes créées avant l'arrivée des groupes gardent la règle d'origine (tout approbateur de l'espace). Si un groupe est supprimé alors qu'une demande le nomme, **personne** ne peut la décider ; pour l'éviter, l'API **refuse de supprimer** un groupe qui a des demandes en attente.
- Les groupes se gèrent dans **Administration → Groupes** (nom, description, membres). Le sélecteur de l'éditeur de workflow ne montre que le nom, la description et le **nombre** de personnes qui peuvent réellement approuver : jamais leurs noms.
- Un assistant externe lit cette liste (`list_approval_groups`) mais ne crée ni ne modifie jamais un groupe.

## Réglages d'exploitation d'un espace
*Exploitation → Réglages* (administrateurs et responsables de l'espace, chaque changement est audité) :
- **Conservation des exécutions** : nombre de jours (1 à 3650) au bout desquels les exécutions terminées et leurs fichiers sont supprimés par un processus de fond ; vide = tout conserver. Le journal d'audit n'est jamais supprimé ici.
- **Profondeur des sous-workflows** : nombre de niveaux d'appels imbriqués (`5` par défaut, de `1` à `100`). Au-delà, l'étape échoue avec `DEPTH_EXCEEDED` et un message qui nomme la limite. Chaque niveau est une exécution active de plus, et un cycle entre deux workflows ne s'arrête que par cette limite : gardez une valeur modeste là où un cycle est possible.

## Assistants externes (MCP de conception)
Un assistant compatible MCP conçoit dans un espace au nom de la personne propriétaire de son jeton (jeton généré dans *Mon compte → Assistant IA (MCP)*, ou compte de service au rôle Concepteur). Trois **niveaux d'autonomie** se règlent par espace, par un administrateur, dans la page *Approbations* :
- **Contrôle** (défaut) : l'assistant propose, une personne publie et confirme chaque lancement demandé.
- **Validation automatique** : les lancements demandés en développement et en recette partent sans confirmation (qui l'a activée et quand reste affiché et audité).
- **Débridage total** : l'assistant publie et active lui-même workflows, formulaires, contrôles, versions d'action et skills en développement et en recette, sans limite d'écritures horaire.
**Jamais** la production, les promotions, les décisions d'approbation, les suppressions, les connexions, les secrets ni les utilisateurs, quel que soit le niveau. Chaque appel est audité (`mcp.design.*`). Le détail des outils : `docs/MCP_DESIGN.md` ; la décision : ADR 0025.

## Notifications e-mail (administrateurs de la plate-forme)
Plate-forme → **Notifications e-mail** : **un seul serveur SMTP** pour toute l'installation, qui prévient les approbateurs à chaque demande d'approbation.
- **Réglages** : serveur, port, sécurisation (STARTTLS 587 ou TLS direct 465), identifiant, mot de passe (chiffré, jamais renvoyé par l'API ni réaffiché), adresse et nom d'expéditeur, interrupteur d'activation, objet et corps du message (Markdown, variables `{titre}`, `{objet}`, `{workflow}`, `{demandeur}`, `{groupe}`, `{environnement}`, `{message}`), avec aperçu. Un bouton envoie un **e-mail d'essai**.
- **Destinataires** : un message par personne, parmi les membres du groupe d'approbation de l'étape qui peuvent approuver et qui ont une adresse e-mail valable ; pas le demandeur s'il ne peut pas décider sa propre demande. Le message contient le texte de la demande (rendu en HTML avec une version texte) et aucun lien.
- **Envoi** : jamais dans l'API ni dans l'orchestrateur. La demande met un message en **file** (`MailOutbox`) ; le worker de rôle `aux` (celui des étapes SMTP, qui détient la clé du coffre) l'envoie avec 5 reprises espacées. Les erreurs définitives (authentification, destinataire ou expéditeur refusés, TLS, serveur refusé) abandonnent le message. Une panne SMTP n'arrête jamais un workflow.
- **Sécurité** : TLS obligatoire et certificat vérifié ; l'adresse du serveur est vérifiée comme toute sortie réseau (un serveur interne doit être autorisé dans **Réseau**) ; le mot de passe est chiffré comme un secret ; la configuration et chaque essai sont audités (`platform.mail_settings`, `platform.mail_test`), chaque envoi par `smtp.send`, sans jamais le mot de passe.
- **Où ça tourne** : un déploiement par rôles doit avoir un worker `aux` qui atteint le serveur SMTP (réseau `egress`). Voir `docs/INSTALL.md`.

## Promotion en production
Une version de workflow doit être **promue** avant de s'exécuter en production : demande par un concepteur, revue par une **autre** personne ayant le droit d'approuver
(configurable). Les exécutions planifiées et les webhooks suivent la même règle. Les approbations humaines en production ne peuvent pas être auto-approuvées.

## Connexions et secrets
*Connexions* : assistant en 4 étapes. Le secret est chiffré (Fernet, clés hors base et hors dépôt, rotation : `manage.py rotate_keys`), n'est jamais réaffiché,
n'est injecté (variable d'environnement via un fichier privé) que dans l'action qui déclare le slot correspondant, et est masqué dans journaux et résultats
(défense complémentaire : l'egress réseau coupé reste le vrai garde-fou). Chaque injection est auditée.
**Ce que le masquage couvre** : la valeur du secret (4 caractères ou plus) et ses représentations courantes — base64 standard et URL-safe (avec ou sans `=`), encodage URL (`%20`, `+`), chaîne JSON échappée —, y compris un début de journal tranché par la limite de taille (fragment d'au moins 4 caractères, 8 pour une forme encodée). **Ce qu'il ne couvre pas** : valeur de moins de 4 caractères, hexadécimal, base64 d'un texte plus long contenant le secret, valeur découpée, inversée ou transformée par l'action. Un secret qu'une action transforme avant de l'afficher peut donc rester lisible dans ses journaux.

### Coffre externe (HashiCorp Vault)
![Coffres externes](img/49-coffres-externes.png)

Un administrateur de la plate-forme déclare un ou **plusieurs** Vault (Plate-forme → *Coffre externe*, sélecteur « Coffre » puis « Ajouter un coffre » ; dix au plus, noms uniques). Le coffre « principal » porte les secrets et les connexions des espaces ; les autres sont interrogés par l'étape *Coffre* des workflows, chacun avec ses autorisations par espace. Pour chaque coffre : adresse (https), AppRole (`role_id` + `secret_id`, ce dernier chiffré et jamais réaffiché),
point de montage KV v2, préfixe des secrets de Fluxonata, autorité de certification privée si besoin, puis **Tester la connexion** (joindre, se connecter, écrire / relire / supprimer un secret d'essai)
et **Activer**. Un guide de mise en place (politique Vault, rôle) est dans l'écran. Pour un Vault du réseau interne, l'opérateur ajoute son adresse à `ORCH_EGRESS_ALLOWLIST`.
Chaque espace atteint sa zone `<préfixe>/<espace>/` ; d'autres chemins (par exemple `secret/partage/*`, `database/creds/*`) se donnent par **Accès par espace** (lecture seule ou écriture).
Ensuite, à la création d'un secret, d'une connexion ou d'un webhook signé, on choisit **le coffre de Fluxonata ou Vault** : valeur écrite par Fluxonata dans Vault, secret existant (chemin + clé + version),
ou identifiants dynamiques (le nom d'utilisateur est alors fourni par Vault). Administration → *Secrets* liste les secrets, leur emplacement, permet de tester la lecture (sans jamais montrer la valeur), de remplacer ou de supprimer
(avec, pour un secret écrit par Fluxonata, suppression facultative dans Vault). Si Vault ne répond pas, les étapes concernées échouent avec un message explicite ; rien n'est lu dans le coffre de Fluxonata à la place. Voir `docs/DECISIONS/0019-coffre-externe-vault.md`.

## Authentification
Comptes locaux, plus des fournisseurs d'identité réglés dans l'interface (**Plate-forme → Authentification (SSO)**, administrateurs de la plate-forme seulement ; ADR 0031) :
**OpenID Connect** (Keycloak, Entra ID, Okta, Authentik… ; code + PKCE) et **SAML 2.0** (AD FS, Entra ID, Keycloak… ; connexion initiée par l'application, réponse signée).
- **Fournisseur** : nom (affiché sur le bouton de la page de connexion), réglages de connexion, correspondance des attributs (identifiant, e-mail, nom, groupes), domaines d'e-mail autorisés. Le secret
  d'un client OpenID Connect est chiffré et jamais réaffiché. Pour SAML : importer les métadonnées du fournisseur (adresse ou XML) ou saisir l'identifiant, l'adresse de connexion et le certificat de signature (public).
- **Adresses à donner au fournisseur** (onglet du même nom) : URI de redirection (OpenID Connect) ou identifiant du service, adresse de réponse et métadonnées (SAML). Derrière un proxy, réglez `ORCH_PUBLIC_URL`.
- **Comptes et droits** : créer le compte à la première connexion ou non ; refuser ou accepter sans accès une personne dont aucun groupe ne correspond ; **règles groupe → droit** (rôle dans un espace, groupe
  d'utilisateurs, administration de la plate-forme) et **simulateur**. Le rôle le plus élevé gagne ; un espace n'est piloté que s'il figure dans une règle.
- **Qui décide** : un droit donné à la main n'est **jamais** modifié par un fournisseur. Un droit donné par un fournisseur est mis à jour (ajouté, changé, retiré) à chaque connexion ; l'écran des membres et des
  utilisateurs le signale (« Donné par le SSO »), et le changer à la main le reprend à la main. Supprimer un fournisseur garde les droits qu'il a donnés. Le dernier administrateur de la plate-forme n'est jamais retiré.
- Les comptes sont liés par (émetteur, sujet), **jamais par e-mail**. Un fournisseur interne doit figurer dans **Plate-forme → Réseau** (ou `ORCH_EGRESS_ALLOWLIST`).
- **Limites** : pas d'assertions SAML chiffrées ni de déconnexion unique ; SCIM ne gère que les utilisateurs ; testé contre Keycloak 26 réel (OpenID Connect et SAML), **non testé contre AD FS ni Entra ID**.
- Fournisseur par l'environnement (historique, toujours pris en charge) : `ORCH_OIDC_ISSUER`, `ORCH_OIDC_CLIENT_ID`, `ORCH_OIDC_CLIENT_SECRET`, `ORCH_OIDC_REDIRECT_URI`, `ORCH_OIDC_GROUP_ROLES` (JSON groupe → espace/rôle) ;
  visible, non modifiable dans l'écran SSO.

## Assistant IA (facultatif)
Modes : *désactivé* (défaut), *local strict* (aucun envoi cloud, aucun repli externe), *cloud autorisé* (fournisseur choisi explicitement, données masquées,
budget quotidien). Fournisseurs : serveur local compatible OpenAI (llama.cpp, Ollama, vLLM), API Messages d'Anthropic (facultatif, payant), faux fournisseur déterministe.
Toute génération reste un **brouillon** ; la décision d'autorisation n'est jamais prise par un modèle. Les licences des poids de modèles s'évaluent séparément du code.

**Serveur local (Ollama, llama.cpp, vLLM)** : le fournisseur de type « serveur local compatible OpenAI » prend l'adresse **racine** du serveur (par ex. `http://hote:11434` ; un `/v1` final est toléré). Par principe de sécurité (SSRF), la plate-forme refuse les adresses privées, y compris le serveur d'IA local : l'hôte doit être autorisé explicitement par l'exploitant via `ORCH_EGRESS_ALLOWLIST` (liste d'hôtes séparés par des virgules, pour l'API **et** les workers). Sous WSL, l'hôte Windows est l'adresse de la passerelle (`ip route | awk '/default/ {print $3}'`) et peut changer au redémarrage ; Ollama doit écouter au-delà de `localhost` (variable `OLLAMA_HOST=0.0.0.0` côté Windows, pare-feu à restreindre). Un modèle de 20–30 milliards de paramètres peut mettre une à deux minutes à répondre au premier appel (chargement) : réglez le délai du fournisseur en conséquence.

## Exploitation
Journaux JSON avec `correlation_id` (`X-Request-ID`), `run_id`, `execution_id` ; `GET /api/v1/health/live/` (vivacité) et `/health/ready/` (disponibilité) ;
métriques Prometheus sur `/api/v1/metrics/` si `ORCH_METRICS_TOKEN` est défini ; rétention : `manage.py prune_data`.

**Alertes d'exploitation (Prometheus).** `infra/monitoring/` fournit des règles prêtes à l'emploi (`fluxonata.rules.yml` : API injoignable, orchestrateur absent, aucun travailleur, file bloquée, échecs en hausse, étapes incertaines, rappels abandonnés) et un exemple de configuration (`prometheus.example.yml`, jeton lu dans un fichier). Elles ne citent que des séries exposées par `/api/v1/metrics/` (un test le vérifie). Les destinataires (e-mail, chat, astreinte) se déclarent dans votre Alertmanager : ce dépôt n'en configure aucun et n'envoie rien. `scripts/alerts-test.sh` vérifie la syntaxe et le déclenchement sur des séries synthétiques (promtool dans un conteneur sans réseau). Les alertes fonctionnelles « une exécution échoue » et « taux d'échec » (webhook ou e-mail, par espace) se règlent dans Exploitation → Alertes.

**Jetons dans l'adresse.** Les formulaires publics (`/f/<jeton>`, `/api/v1/forms/<jeton>/`), les formulaires de reprise (`/r/<jeton>`, `/api/v1/resume-forms/<jeton>/`)
et les reprises (`/api/v1/hooks/resume/<jeton>/`) sont des adresses « capacité » : qui la connaît peut s'en servir. Les adresses ne changent pas, mais les journaux
livrés remplacent le jeton par `[jeton]` (route, méthode, statut, identifiant de corrélation conservés) :
- journaux de l'application et messages `django.request` / `django.server` : filtre `core.logging.RedactUrlTokensFilter` (réglé dans `fluxonata/settings.py`), traces d'exception du format JSON comprises ;
- gunicorn (journal d'accès **et** journal d'erreurs) : `--logger-class core.gunicorn_logging.RedactingLogger`, déjà dans les commandes livrées (image, compose par rôles, Kubernetes) ;
  **si vous lancez gunicorn autrement, ajoutez cette option** ;
- nginx livré (`infra/nginx.conf`, `infra/nginx.roles.conf`) : format de journal d'accès `fluxonata` (adresse et Referer masqués) **et** `error_log … crit` sur les routes à jeton (`/api/v1/forms/`, `/api/v1/resume-forms/`, `/api/v1/hooks/resume/`, pages `/f/` et `/r/`), décision du 2026-11-09.
La route est reconnue aussi lorsqu'elle est écrite avec des lettres encodées en pourcent (`/api/v1/%66orms/<jeton>/`), une barre encodée (`%2f`), des barres doublées ou une autre casse : nginx et Django l'acheminent comme la forme littérale, et la forme brute est celle que les journaux recevraient (constaté sur un nginx réel, corrigé le 2026-11-09).
**Limites.** **nginx : ce qui est démontré, ce qui est perdu.** Avec l'image nginx livrée et ses modules (mesure d'origine faite sur la 1.27.5 ; image passée à la **1.30.7** le 2026-11-20 pour des correctifs de sécurité, et l'absence de jeton dans les journaux d'accès et d'erreurs **refaite** sur cette version avec les configurations compacte et par rôles, mais pas la reproduction de la fuite « sans mesure particulière »), la directive `error_log` n'accepte aucun format (`format=json` est refusé par `nginx -t`) et la ligne `request:` d'une erreur d'amont (502, 504) est la ligne de requête brute : sans mesure particulière, le jeton y figure (reproduit avec des jetons synthétiques). Un masquage fait après l'écriture ne supprime pas cette fuite initiale. Les configurations livrées limitent donc le journal d'erreurs à `crit` **sur les routes à jeton uniquement** : les messages de niveau inférieur à `crit` (par exemple `connect() failed`, `upstream timed out`) n'y sont plus écrits, les autres routes gardent le niveau habituel. Le diagnostic de ces routes passe par le journal d'accès, qui reçoit en fin de ligne `rt=` (durée de la requête), `ua=` (adresse de l'amont), `us=` (statut de l'amont) et `urt=` (durée de l'amont) : **si un outil analyse ce journal, il doit tolérer ces quatre champs ajoutés**. **Referer (2026-11-20) :** hors routes à jeton, le journal d'erreurs écrit l'en-tête `Referer` brut ; la politique `Referrer-Policy` livrée est donc `origin` (et non `same-origin`, qui envoyait l'adresse complète, jeton compris, aux appels de l'interface vers `/api/`). Vérifié par `test_nginx_referrer_policy_never_sends_the_path…` (fichiers de configuration) ; non rejoué sur un nginx réel. Limites : une requête rejetée avant le choix de la route (ligne de requête invalide) reste écrite par le journal d'erreurs général ; un autre nginx ou une autre configuration de modules n'est pas couvert par cette vérification. Un proxy, un répartiteur de charge ou un
pare-feu placé devant a ses propres journaux. `/api/v1/hooks/<uuid>/` (webhooks signés) n'est pas masqué : l'identifiant est public, la requête est authentifiée par signature. Si `ADMINS` est réglé, le rapport d'erreur envoyé par e-mail (objet, corps texte et HTML) est masqué de la même façon, y compris l'adresse de la requête, `PATH_INFO`, `HTTP_REFERER` et le paramètre d'adresse `token` ;
les **noms** des champs POST y restent, leurs **valeurs** sont remplacées (un formulaire envoyé en `application/x-www-form-urlencoded` ou `multipart` y recopiait sinon ses saisies) ; les corps JSON, `Authorization` et les cookies n'y figurent pas.
Vérifié avec le backend de messagerie en mémoire de Django (aucun envoi réel) ; non vérifié : un autre backend ou un relais qui ajouterait ses propres en-têtes.

## Adresses internes autorisées (Plate-forme → Réseau)
Par principe (SSRF), le serveur refuse d'appeler une adresse interne (cette machine, un réseau privé). Un **administrateur de plate-forme** autorise ici, une par une, les adresses internes que les connexions, les listes dynamiques et les contrôles lus depuis un service doivent joindre :
- une adresse = un **nom d'hôte ou une IP exacts** (pas de plage, de joker, de schéma, de port ni de chemin) ; le port reste libre ;
- **jamais autorisables par l'interface** : métadonnées cloud, adresses de lien local (169.254.0.0/16, fe80::/10), « cet hôte » (0.0.0.0), multidiffusion et plages réservées ; un nom ajouté ici qui répond avec une telle adresse reste refusé ;
- l'ajout demande une **confirmation** explicite, concerne **tous les espaces**, s'applique en **quelques secondes** à l'API et aux workers (sans redémarrage) et est **journalisé** (« Adresse interne autorisée / retirée ») ; 100 adresses au plus ;
- les adresses de `ORCH_EGRESS_ALLOWLIST` (environnement) sont affichées en lecture seule : l'opérateur les garde sous sa responsabilité.
Les jetons d'API n'ont jamais ces droits (comme pour toute la plate-forme) ; l'autorisation est décidée par le serveur.


## Flux continus (SSE, WebSocket) et flux RSS / Atom

- Les **flux continus** sont tenus par le rôle `aux` des workers (`run_worker`), un thread par flux, avec un bail en base (60 s) : un seul worker écoute un flux, un autre prend le relais si celui-ci tombe. Au plus 20 flux par worker, 10 par espace. Sans worker `aux`, aucun flux ne se connecte.
- Toute sortie réseau passe par `core.netsec` (liste d'autorisation d'accès sortant `ORCH_EGRESS_ALLOWLIST` pour les adresses internes). Le processus web n'ouvre jamais de connexion : l'essai est exécuté par un worker.
- Plafond d'exécutions par heure et par déclencheur (60 par défaut) ; l'excédent d'un flux continu est compté « perdu », celui d'un flux RSS est différé.
- Migrations `triggers.0014` et `0015` à l'installation de cette version.

### Étape « Coffre » (lecture dans Vault depuis un workflow)
- Le concepteur nomme un coffre, cherche (noms) ou lit une entrée ; la sortie ne contient **jamais** de valeur secrète (seulement des références `vault-ref:…`, des noms de clés, types, tailles et la description des certificats publics). La référence est remplacée par la valeur uniquement dans une requête HTTP sortante, par le worker, qui revérifie le droit de l'espace sur le chemin ; la valeur est masquée dans la réponse et n'est jamais stockée.
- Droits : zone propre de l'espace (`<préfixe>/<espace>/`) et motifs accordés **par coffre** (Plate-forme → Coffre externe → Accès par espace). La politique de l'AppRole côté Vault reste le dernier mot : donnez-lui `list` sur `metadata/` des chemins concernés. Un concepteur qui peut écrire un workflow peut référencer tout chemin que l'espace a le droit de lire (même règle que pour une référence de secret).
- Un assistant externe (MCP) ne peut ni créer ni modifier ces étapes, ni écrire une référence `vault-ref:`, **sauf si le débridage total est activé dans l'espace** : il dispose alors de l'outil `list_vaults` (noms, points de montage et zones, jamais d'adresse ni de secret) et de la rubrique `coffre` du guide, et peut poser des étapes `vault`. Les droits de l'espace sur chaque chemin sont revérifiés à l'exécution quoi qu'il écrive. Audit : `vault.lookup` (coffre, opération, chemin, nombre de clés ; jamais de valeur).
- Limite : coffres HashiCorp Vault KV v2 seulement ; les autres gestionnaires de secrets ne sont pas pris en charge dans cette version.
