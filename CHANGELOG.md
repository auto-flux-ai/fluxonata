# Journal des modifications

Changements notables de Fluxonata, du plus récent au plus ancien.

## Modifications

**Controles : reprise de la valeur d'un sous-champ voisin**

- Controles : un controle imbrique reprend la valeur d'un sous-champ voisin (slot_map @cle) pour un emplacement valeur

## Modifications

**Formulaires : valeur par defaut d'une liste**

- Formulaires : valeur par defaut d'une liste (ecrite, reprise d'un autre champ, ou d'un emplacement valeur dans un controle), modifiable, suivie tant que la personne n'a pas choisi

## Modifications

**Formulaires : libelle ou valeur d'un element de liste dans les regles**

- Formulaires : {liste.label} et {liste.value} dans les regles (remplissage, textes, valeur composee) ; libelle des listes dynamiques tire des reponses enregistrees du service

## Modifications

**Formulaires et controles : groupes de champs (cadre, titre, repli, condition d'affichage), deplacement entre grilles, cibles CSS**

- Formulaires et controles : groupes de champs (cadre avec titre, repli, condition d'affichage, grille propre), deplacement entre grilles, cibles CSS du groupe

## Modifications

**Formulaires : apercu CSS avance avec tous les champs, deplacement d'un champ ou controle entre sections**

- Apparence avance (CSS) : l'apercu affiche tous les champs et controles, meme ceux masques par une regle ou une condition
- Editeur de formulaire : deplacer un champ ou un controle vers une autre section (glisser-deposer et liste de la barre d'outils)

## Modifications

**Coffre : operation set_metadata (poser ou retirer des metadonnees personnalisees d'une entree)**

- Coffre : operation set_metadata (poser ou retirer des metadonnees personnalisees d'une entree, PATCH sur /metadata/ seulement, droits d'ecriture, mode test simule, journal sans valeur)

## Modifications

**Coffre : les parametres de recherche sur les metadonnees sont des champs connus de l'etape**

- Coffre : les parametres de recherche sur les metadonnees sont des champs connus de l'etape (plus d'avertissement champ ignore)

## Modifications

**Coffre : filtre sur les metadonnees KV v2, recherche recursive, operations metadata et check, erreurs distinctes, journal par appel**

- Coffre : filtre sur les metadonnees KV v2, recherche recursive, operations metadata et check, erreurs Vault/Fluxonata distinctes, journal par appel

## Modifications

**Coffre : second coffre sur le meme Vault (copie de la connexion, zone propre vide, lecture seule, noms de cles seulement), avertissement http**

- Coffre : second coffre sur le meme Vault (copie de la connexion, zone propre vide, lecture seule, noms de cles seulement), avertissement http

## Modifications

**Controles personnalises : les lignes minimales d'un controle en lignes repetees recoivent aussi les valeurs d'emplacement**

- Controles personnalises : les lignes minimales d'un controle en lignes repetees recoivent aussi les valeurs d'emplacement avant toute saisie

## Modifications

**Controles personnalises : emplacements qui donnent une valeur, liaison a un champ du formulaire ou a un appel, verrou**

- Controles personnalises : emplacements qui donnent une valeur, liaison a un champ du formulaire ou a un appel, verrou, fenetre Lier les emplacements

## Modifications

**Controles personnalises : un controle imbrique recoit les emplacements de son parent (slot_map), MCP et documentation**

- Controles personnalises : un controle imbriqué recoit les emplacements de son parent (slot_map)

## Modifications

**Controles personnalises : recherche a la frappe dans les emplacements, onglet Emplacements, fenetre Service en onglets, guide MCP**

- Controles personnalises : recherche a la frappe dans les emplacements, onglet Emplacements, fenetre Service en onglets, MCP guide

## Modifications

**Controles personnalises : emplacements de source (une connexion par emplacement), listes dynamiques dans les sous-champs**

- Controles personnalises : emplacements de source (une connexion par emplacement), listes dynamiques dans les sous-champs
- Controles personnalises : retire un nom de produit tiers du texte d'aide des emplacements

## Modifications

**API store : recherche côté serveur dans le cache (?q=, fields, in, chemins pointés) ; MCP : listes dynamiques de plus de 200 éléments, exemple de recherche**

- MCP de conception : get_api_product et la rubrique api_store annoncent les parametres de recherche du cache (q, fields, in) ; test
- MCP de conception : exemple valide form_source_search (combobox, q, in, fields sur la lecture du cache), lu sur la vraie reponse de la route ; doc

## Modifications

**API store : recherche côté serveur dans le cache (?q=, fields, in, chemins pointés) ; MCP : listes dynamiques de plus de 200 éléments**

- API store : la recherche du cache peut cibler des champs (?q=…&fields=name,id) ; guide MCP et doc ; tests
- API store : la recherche du cache peut viser une liste (?q=…&in=reseaux), les autres listes sont rendues telles quelles ; guide MCP et doc ; tests
- API store : la recherche du cache accepte des chemins pointes (fields=config.vlan, interfaces.nom ; in=inventaire.reseaux), a travers objets et tableaux ; guide MCP et doc ; tests

## Modifications

**API store**

- MCP de conception : le topic listes signale la coupe silencieuse a 200 options et enseigne le parametre q (combobox) et la liste en deux temps ; tests
- API store : lecture du cache avec recherche cote serveur (?q=, filtre des listes de la valeur, filter {q,total,kept}) ; guide MCP : listes et cache ; tests

## Modifications

**API store : lecture du cache par GET ; MCP : outils de lecture de l'API store**

- API store : lecture du cache d'un workflow par GET (clé de souscription) ; MCP de conception : outils de lecture list_api_products et get_api_product, rubrique api_store

## Modifications

**Fenêtre de widget : champs contenus dans leur colonne ; exécutions planifiées masquées par défaut (filtre Origine)**

- Fenetre de widget : les champs de la colonne gauche ne debordent plus sous l'apercu (colonne de grille minmax(0,1fr))
- Executions : les lancements planifies sont masques par defaut (filtre Origine, pastille « Planifiees masquees », badge « Planifiee »)

## Modifications

**Jar de cookies par run (cookie_jar) pour l'étape HTTP, jar nommé, liste dans l'éditeur, MCP ; icônes des widgets**

- Cookies d'un run : analyse de Set-Cookie et regles (domaine, chemin, Secure, expiration, origine)
- Cookies d'un run : jar chiffre par run et par connexion, fusion sous verrou, peremption
- Etape http : jar de cookies par run (cookie_jar: run), cookies renvoyes a la meme connexion et origine, valeurs masquees
- Cookies d'un run : jar detruit a la fin du run (reussi, echoue, annule), purge de securite, pas de jar recree apres la fin
- Jar de cookies : validateur (cookie_jar connu et controle), guide de conception, guide utilisateur, ADR 0046, scenario vCenter simule
- Jar de cookies nomme par etape (cookie_jar: run:<nom>) : deux sessions d'une meme connexion restent separees
- Editeur : liste « Session par cookie » dans l'etape Requete HTTP (aucune, pour ce run, jar a part)
- Tableaux de bord : les actions d'un widget (modifier, dupliquer, supprimer) sont des icones avec infobulle
- Tableaux de bord : les icones d'un widget en edition sont dans le coin superieur droit
- MCP de conception : rubrique session_cookie (cookie_jar), exemple valide en 3 etapes, tests d'ecriture, de relecture et de patch
- Jar de cookies : textes sans nom de produit tiers (service SOAP generique)

## Modifications

**Tableaux de bord : services publics, chemins imbriqués et mosaïque d'état**

- Editeur de graphique : panneau de proprietes court et fenetre a onglets avec apercu en direct
- Tableaux de bord et widgets partages par espace (lot 1, ADR 0045)
- Tableaux de bord : placement libre des widgets (grille de 12 colonnes, glisser-deposer, clavier, compactage)
- Tableaux de bord, lot 2 : jauge, liste, texte, horloge, evolution des indicateurs, galerie de modeles et editeur de widget a apercu reel
- Widgets : l'editeur ne propose que les environnements existants dans l'espace
- Tableaux de bord : page liste habillee, deplacee dans Concevoir, suppression avec confirmation
- Indicateur « Executions par workflow » : tous les workflows, pas seulement ceux en echec
- Widgets : message explicite quand un indicateur interne n'a aucune execution sur la periode
- Tableaux de bord : ouverture au role catalogue (case « visible des utilisateurs du catalogue »)
- Tableaux de bord : reglages du tableau habilles (carte, visibilite groupee, barre d'actions)
- Tableaux de bord : onglets Design / Informations a l'edition, liste en cartes avec miniature de la mise en page
- Tableaux de bord : le glisser suit la fenetre et s'arrete au relachement (le widget continuait de suivre la souris)
- Editeur de widget : l'origine d'un indicateur interne est indiquee dans l'onglet Source
- Tableaux de bord : connexion sans authentification, chemins imbriques (cve.id) et mosaique d'etat

## Modifications

**Graphiques de formulaire : lignes lues depuis une API externe**

- Graphiques : lignes lues depuis une API externe (connexion de l'espace, lecture par le worker, gardes-fous des listes dynamiques)

## Modifications

**Formulaires : bloc graphique ; courses logiques tranchees par la base**

- Courses logiques : une seule evaluation IA, operation Git ou promotion vivante, tranchee par la base
- Formulaires : bloc graphique (histogramme, courbe, nuage de points, camembert, radar)

## Modifications

**API : une violation d'unicite concurrente repond 409 au lieu de 500 (gestionnaire d'erreurs global)**

- API : une violation d'unicite concurrente repond 409 au lieu de 500 (gestionnaire d'erreurs global)

## Modifications

**Correctifs : creation simultanee de workflow (400 au lieu de 500), connexions persistantes nginx vers l'API, en-tetes de securite sans doublon**

- Workflows : la creation simultanee du meme identifiant renvoie 400 et non 500
- nginx : connexions persistantes vers l'API (keepalive) pour ne plus epuiser les ports locaux
- nginx : en-tetes de securite envoyes une seule fois sur les routes de l'API

## Modifications

**Securite : migration 0029 (defaut SQL), garde reseau des etapes SSH sur runner impose, verrou de connexion par compte**

- Tests : restaurer la couverture de publication
- Migrations : 0029 garantit le defaut SQL de mask_blob sur toute base (idempotente, sans toucher 0028)
- Securite : la politique d'adresses de la plateforme s'applique aux etapes SSH envoyees a un runner impose
- Securite : verrou de connexion par compte avec attente bornee (0,8 s) avant refus

## Modifications

**Exécuter les étapes SSH sur un runner imposé**

- Interface : isoler les paramètres de plate-forme
- feat: exécuter SSH sur le runner imposé

## Modifications

**Securite : isoler les executions et renforcer les controles**

- Sécurité : confiner la pagination HTTP à son origine
- Sécurité : sérialiser le quota des formulaires publics
- Sécurité : sérialiser les essais de connexion par compte
- Sécurité : respecter les droits de dossier sur les remarques
- Sécurité : réserver les exécutions partielles aux éditeurs
- Sécurité : échouer proprement les sous-workflows introuvables
- Sécurité : préserver les anciens écrivains après migration
- Sécurité : préparer un démon rootless séparé
- Securite : isoler le worker compact du moteur execution
- Interface : retirer le lien source de la navigation

## Modifications

**Licence : passage a l'AGPL-3.0 (DCO, lien Code source dans l'interface, note sur les extensions)**

- Licence : passage a l'AGPL-3.0 (LICENSE, NOTICE, DCO, lien Code source dans l'interface, note sur les extensions)

## Modifications

**Documentation : page de presentation en mode sombre**

- Documentation : page de presentation en mode sombre par defaut (lueur, bandeau, grille de capacites)

## Modifications

**Documentation : referencement de la page de presentation**

- Documentation : referencement de la page de presentation (canonical, JSON-LD, Open Graph, robots, sitemap, lien du README)

## Modifications

**Documentation : page de presentation de l'application (GitHub Pages)**

- Documentation : page de presentation de l'application (GitHub Pages)

## Modifications

**Securite : paquets, webhooks, listes dynamiques, SFTP, TLS LDAP et MySQL, masquage des secrets, compte de base d'application**

- Securite : constats moyens de l'audit (paquets, webhooks, listes dynamiques, SFTP, TLS LDAP/MySQL, masquage, MCP, reseau, compte PostgreSQL)
- Migrations : geler runs/0028 (champ mask_blob, ajout sans risque) dans la base examinee

## Modifications

**Architecture : suppression d'un cycle d'imports differes**

- Architecture : guard_ansible dans un module sans dependance (supprime le cycle d'imports differes introduit par PUT draft)

## Modifications

**Securite : sous-workflows gouvernes, jeton limite d'environnement, cle d'idempotence bornee, proprietaire actif des declencheurs**

- Securite : sous-runs gouvernes, jeton limite d'environnement sur l'execution directe, cle d'idempotence bornee, proprietaire actif des declencheurs

## Modifications

**Securite : portees des jetons sur les approbations, configuration de production durcie, limite de connexion par compte**

- Securite : portees des jetons sur les approbations, revue Ansible non levable par jeton, config prod durcie, limite de connexion par compte

## Modifications

**Mise a jour**

- Editeur : ajouter un traitement d'erreur directement depuis « Etapes suivantes »

## Modifications

**Mise a jour**

- Securite : Django 6.1.2 -> 6.1.4 (corrige notamment une injection SQL dans les filtres range/in et une ecriture de fichier via RasterField)
- Maintenabilite du moteur : preparation Ansible isolee, mise en file commune, frontieres runs/workflows clarifiees

## Modifications

**Mise a jour**

- Typage : deux erreurs mypy corrigees (environnements actifs, message d'erreur du serveur cible)
- Complexite : publication (closure) et rendu d'une operation d'integration (render) decoupes en petites fonctions, comportement inchange ; baseline reverrouillee (57 -> 56)
- Planifications : choix des jours dans un fieldset (accessibilite) et describe() renomme describeSchedule (collision avec le describe des tests) ; linter frontend propre
- Frontend : mise en forme (Biome, biome.format.json) des fichiers ajoutes ou modifies par les chantiers publication, environnements, planifications et schema
- Tests frontend : scrollIntoView absent de jsdom comble dans l'initialisation (exception non interceptee apres la fin d'un test)
- Assistant IA : ai/service.py allege de 534 lignes (resume des modifications dans ai/changes.py, nettoyage des etapes et scripts dans ai/clean_steps.py, champs des etapes dans ai/step_keys.py) ; comportement inchange, noms reexportes
- Validation : workflows/validation.py allege de 430 lignes (constantes dans validation_data.py, format d'un probleme dans issues.py, etape script dans validate_script.py) ; comportement inchange
- Validation : validateurs des etapes de service (SMTP, SFTP, SSH, annuaire, coffre, flux, agent, SQL) dans validate_services.py ; validation.py passe de 2520 a 1881 lignes, comportement inchange
- Complexite : baseline suivant _validate_agent dans son nouveau fichier
- Test du laboratoire Ansible : attendre le fil de l'agent avant le demontage (interblocage PostgreSQL intermittent au vidage de la base)
- E2E : trois scenarios remis d'aplomb avec l'interface (reglages runner et cache dans l'onglet Environnement, duree de vie du cache en liste, lien « Voir l'execution » vers /runs)
- E2E : les trois environnements sont ouverts le temps de la suite (setup global), le reglage de la pile est remis ensuite
- E2E coffre externe : le controle d'accessibilite lit la page entiere (fenetre a la hauteur de la page) pour ne plus dependre du defilement ni de la longueur de la liste des espaces
- Mise en forme frontend : baseline reverrouillee (276 -> 275 fichiers non conformes)

## Modifications

**Mise à jour**

- Workflows : deux connexions entre les memes etapes refusees par le validateur, et liens superposes visibles dans le schema

## Modifications

**Mise à jour**

- Editeur : une etape qui n'a que le lien « En cas d'erreur » montre sa sortie normale vers Fin

## Modifications

**Mise à jour**

- iTop : connexion par jeton (en-tete Auth-Token) en plus du mot de passe, chemin de test prerempli

## Modifications

**Integration iTop (API REST) et fonction d'expression pluck()**

- Integration iTop (API REST : chercher, creer, modifier, faire avancer un ticket, supprimer en simulation, appel libre), fonction d'expression pluck(), iTop de test jetable dans infra/itop-test

## Modifications

**Publication d'un workflow vers un autre serveur ; dependance react-router-dom corrigee**

- Publication vers un autre serveur : un workflow et ses dependances (sous-workflows, actions, formulaires) partent signes vers la production, apres verification a blanc et approbation d'un administrateur ; envoi et reception fermes par defaut, serveurs cibles et jeton chiffre reglables dans Plate-forme → Publication
- Dependances : react-router-dom 7.18.4 → 7.18.7 (corrige deux avis eleves sur react-router ; npm audit : 0 vulnerabilite)

## v0.38.8

**Plate-forme : onglet Environnements (ouvrir ou fermer dev, recette, production depuis l'interface), plus de bandeau d'alerte avec un seul environnement**

- Plate-forme : onglet Environnements (ouvrir ou fermer dev, recette, production depuis l'interface) ; un serveur a un seul environnement ouvert : plus de bandeau ni de couleurs d'alerte

## v0.38.7

**Planifications : formulaire en clair (frequence, jours, heure, fuseau, prochains lancements, champs d'entree du workflow)**

- Planifications : formulaire en clair (frequence, jours, heure, fuseau, phrase et prochains lancements, champs d'entree du workflow) au lieu de l'expression cron et du JSON

## v0.38.6

**Lancements programmes : le lien Voir l'execution ouvre la page de l'execution du workflow**

- Lancements programmes : le lien « Voir l'execution » ouvre la page de l'execution du workflow (/runs/<id>) au lieu d'une erreur

## v0.38.5

**Requete HTTP : connexion calculee et taille de reponse reglable ; Cache : choix du workflow en lecture, ecriture et suppression**

- Requete HTTP : connexion calculee et taille de reponse reglable ; Cache : choix du workflow en lecture, ecriture et suppression, heritage de la duree de vie et du caractere sensible

## v0.38.4

**MCP : parcours guides, flux RSS / Atom, HTTP sans authentification**

- MCP : l'assistant sait poser les parcours guides (etape Formulaire), les flux RSS / Atom avec filtre et la requete HTTP sans authentification (rubriques parcours, flux, httppublic, exemples valides, declencheurs de flux)

## v0.38.3

**Exécutions : onglet Interaction masqué à l'arrêt, correctifs**

- Exécutions : l'onglet Interaction disparaît quand l'exécution est arrêtée ; correctifs de la suite de tests (fil des flux, cycle d'imports, identifiants OpenAPI du coffre, sorties statiques)

## v0.38.2

**Exécutions : onglet Interaction**

- Exécutions : onglet Interaction (la question en attente s'affiche en premier dans le détail de l'exécution, l'onglet disparaît sans question)

## v0.38.1

**Mise à jour**

- Workflows : etape Formulaire (parcours guide : questions posees dans la page du catalogue, etapes techniques entre les questions, retour en arriere, reprise, indicateur de traitement en cours), etape Requete HTTP sans authentification, etape Coffre pour les assistants en debridage total (list_vaults), commande seed_guided_demo
- Documentation : parcours guides (etape Formulaire, catalogue, retour en arriere, exemple), requete HTTP sans authentification, etape Coffre pour les assistants, captures du parcours guide, ADR 0040 et 0041

## v0.38.0

**Mise à jour**

- Workflows : etape Coffre (recherche et lecture dans plusieurs HashiCorp Vault, references de secrets jamais ecrites en base), etape Flux RSS / Atom avec filtre, duree de vie du cache au choix (dont illimitee)
- Documentation : constructeur de formulaires dans le README et captures (bibliotheque, concepteur, controles), declencheurs de flux et coffres externes, etapes Coffre et Flux RSS / Atom, version 0.38
- Tests : valeur factice du coffre renommee (analyse de secrets)

## v0.38.0

**Mise à jour**

- Workflows : etape Coffre (recherche et lecture dans plusieurs HashiCorp Vault, references de secrets jamais ecrites en base), etape Flux RSS / Atom avec filtre, duree de vie du cache au choix (dont illimitee)
- Documentation : constructeur de formulaires dans le README et captures (bibliotheque, concepteur, controles), declencheurs de flux et coffres externes, etapes Coffre et Flux RSS / Atom, version 0.38

## v0.37.0

**Mise à jour**

- Declencheurs : flux RSS / Atom et flux continus (SSE, WebSocket) avec filtre evolutif (groupes ET/OU/NON, operateurs extensibles, regles notees, test sur element d'exemple, essai sans rien lancer), plafond d'executions par heure, interface (onglets Flux RSS / Atom et Flux continus), ADR 0038 et documentation

## v0.36.0

**Mise à jour**

- MCP de conception : modifications partielles (replace_in_field, append_item, insert_item, remove_item, return minimal), plan d'un workflow et lecture d'un champ ou d'une plage de lignes, listes paginees et filtrables (total, next_cursor, folder, tag, compact), parametres inconnus refuses, get_run avec fields sur tout chemin et children failed, wait_run avec return_fields, validate_workflow avec conseils sur demande, resume des changements a la publication, diff compact, taille de chaque reponse et usage_report

## v0.35.0

**Mise à jour**

- MCP de conception : descriptions de get_run (avancement des boucles et sous-workflows, etat peut-etre en retard) et de request_run (accuse court) completees ; get_autonomy donne le contrat du serveur (serveur.contrat) pour savoir si le serveur interroge est a jour

## v0.34.0

**Mise à jour**

- MCP de conception : wait_run attend jusqu'a 600 s en flux SSE (50 s sans flux), diff_workflow compare deux versions, request_run rend un accuse de 238 caracteres, la lecture courte de get_run donne l'avancement des boucles et des sous-workflows et signale un etat peut-etre en retard

## v0.33.0

**Mise à jour**

- MCP de conception : economie de contexte pour les assistants (wait_run attend une execution en un appel ; get_run court par defaut avec events, max_chars, fields et as_of ; get_workflow rend le brouillon seul par defaut avec part=meta, nodes et fields ; get_pins ; patch_workflow rend changed_nodes et peut omettre la validation ; guide en index court puis une rubrique avec ses seuls exemples ; list_runs filtrable et compact ; request_run rend un accuse court)

## Modifications

**Mise à jour**

- Documentation : guide utilisateur et administration mis a jour (approbations et groupes d'approbation, notifications e-mail, assistants externes et niveaux d'autonomie, reglages d'exploitation, page Informations d'un workflow), 12 nouvelles captures et toutes les captures regenerees sur une pile jetable (scripts/screenshots.sh)

## v0.32.0

**Mise à jour**

- Groupes d'approbation par workflow (obligatoires, membres du groupe ET role approbateur, controle serveur) ; notifications e-mail des approbateurs (SMTP unique de la plateforme, file d'envoi, message Markdown avec editeur et apercu, overlays de configuration et d'essai) ; liste des groupes pour l'assistant (list_approval_groups) ; plafond de profondeur des sous-workflows a 100

## v0.31.0

**Mise à jour**

- Profondeur des sous-workflows : le plafond reglable passe de 20 a 100 niveaux (5 par defaut)

## v0.30.0

**Mise à jour**

- Execution : temps d'attente d'une approbation visible (en attente depuis…, approuvee/refusee apres…) dans le tableau des etapes et le resume ; get_run le donne a l'assistant

## v0.29.0

**Mise à jour**

- Profondeur des sous-workflows reglable par espace (5 par defaut, 1 a 20) dans Exploitation > Reglages ; fenetre d'approbation : tableaux Markdown affiches en vrai tableau, fenetre agrandie, champ commentaire pleine largeur au-dessus des boutons

## v0.28.0

**Mise à jour**

- MCP de conception : patch_workflow modifie le brouillon par operations (tout ou rien, revision exigee, memes gardes que update_workflow) ; get_run liste les iterations des boucles et ouvre les executions filles ; refus d'approbation lisible (« Refusee par … : motif ») avec error_code ; get_workflow part=diff compare le brouillon a la derniere version publiee

## v0.27.0

**Mise à jour**

- MCP de conception : plus de limite d'ecritures en debridage total ; list_connections donne le chemin de l'adresse de base et la facon dont le secret est envoye ; page d'erreur HTML reduite a un extrait, destination d'une redirection visible ; sortie trop grande coupee champ par champ et relue par tranches (step + field) ; approbation composee de sections (titre, texte, bloc de code, compteur, avertissement) ; get_autonomy liste les outils reellement offerts

## v0.26.0

**Mise à jour**

- MCP de conception : les champs que l'execution ne lit pas sont signales (unknown_field), rubrique foreach du guide ; publication refusee si le brouillon a change depuis la lecture (revision) ; get_run avec durees et resume, get_workflow par partie ; essai a blanc : valeurs imposees pour les etapes http et les boucles ; liste dans query d'une etape http envoyee en parametres repetes ; get_autonomy donne l'espace et le proprietaire du jeton

## v0.25.1

**Mise à jour**

- MCP de conception : l'outil get_autonomy dit a l'assistant son niveau (controle, validation automatique ou debridage total), ce qu'il peut faire et ce qui reste interdit, relu a chaque appel

## v0.25.0

**Mise à jour**

- MCP de conception : « debridage total » (option d'espace, avec la validation automatique) : l'assistant publie et active lui-meme workflows, formulaires, controles, actions et skills en dev et recette ; jamais la production
- Interface : fiche du catalogue avec en-tete soigne ; Suivi et schema d'execution a la hauteur de la fenetre ; onglet Journal dans l'inspecteur ; page Informations d'un workflow en trois onglets (Informations, Enchainements, Environnement) avec export dans le menu Plus ; recherche globale (nom ou identifiant) dans toutes les listes a arborescence

## v0.24.0

**Mise à jour**

- MCP de conception : validation automatique des lancements demandes (option d'espace, dev et recette), etapes SSH en mode reel modifiables, corps Markdown d'une Interaction utilisateur

## v0.23.0

**Mise à jour**

- Entrees de workflow : un champ facultatif a null est un champ omis (sous-workflow, boucles, lancement, declencheur, formulaire, API) ; un champ obligatoire a null reste refuse ; inputs donne comme une expression est refuse clairement avant toute ecriture ; un schema nullable est compatible avec un champ de formulaire

## v0.22.0

**Mise à jour**

- Schema : un double clic sur une etape Action ouvre son code en lecture seule dans une fenetre centrale (version appelee, autres versions consultables, adaptee aux petits ecrans)

## v0.21.0

**MCP : suivi des executions et demande de lancement confirmee par une personne ; suppression d'une action ne dependant plus que d'anciennes versions**

- Suppression d'une action : seul l'usage courant la protege (brouillon et derniere version publiee), les anciennes versions remplacees sont listees et ne s'executent plus avec une erreur claire
- MCP de conception : suivre les executions et demander un lancement en dev ou recette, confirme par une personne dans Approbations

## v0.20.0

**Ansible : etape Playbook dans les workflows, roles et inventaires en arborescence, contrat des roles, IDE des roles**

- Ansible : actions « playbook », runner dedie, inventaires geres, roles de bibliotheque, onglet Ansible et workflow de test
- Ansible : laboratoire de validation sur de vraies machines SSH, runner dedie, workflow de validation complet
- Bibliotheque : Roles Ansible et Inventaires deviennent des onglets de la page Actions
- Action Ansible : la fiche montre les etiquettes de runner et les roles figes ; panneau de proprietes aligne
- Action : formulaire « Nouvelle version » (code, contrat, etiquettes et roles Ansible repris de la derniere version)
- Nouvelle version : fenetre centrale a onglets, editeur avance (coloration, essai du brouillon dans le bac a sable), panneau d'essai repliable
- Nouvelle version : contrat edite champ par champ (JSON en Avance), fenetre qui suit la taille de l'ecran
- Nouvelle version : un onglet Entrees et un onglet Sorties
- Nouvelle version : onglet General en cartes, roles choisis + recherche, test E2E qui nettoie ses objets
- Nouvelle version : plus d'espace parasite entre les etiquettes et les roles (colonnes Ansible en ligne)
- Roles d'une action : lignes alignees (nom et description, version, corbeille)
- Roles Ansible et inventaires : arborescence de dossiers (creation, deplacement, recherche), comme les actions
- Role Ansible : page d'edition dans l'esprit d'un editeur de code (explorateur, onglets, editeur colore, barre d'etat)
- Roles Ansible : contrat d'usage (a quoi il sert, variables, resultats, exemple d'appel) enregistre avec la version
- Contrat d'un role : etat en tete, edition par champs, apercu fixe, exemple dans l'editeur de code
- MCP de conception : roles et inventaires Ansible (lecture, rangement), rubrique ansible du guide, proposition d'action Ansible
- Etape de workflow « Playbook Ansible » : playbook ecrit dans le workflow, roles de la bibliotheque figes a la publication, essai sur les machines
- Etape Playbook : champs alignes dans le panneau de proprietes (colonnes empilees, roles lisibles)

## v0.19.2

**Editeur : deplacer plusieurs etapes ensemble (Maj + clic, rectangle de selection)**

- Editeur : deplacer plusieurs etapes ensemble (Maj + clic, rectangle de selection)

## v0.19.1

**Editeur : liens avec Debut et Fin, liens supprimes sans effet sur les etapes, points de connexion vert et rouge, calage des liens presque droits**

- Editeur : supprimer un lien ne supprime plus l'etape restee selectionnee
- Editeur : un lien supprime n'est plus recree d'office vers Debut ou Fin
- Editeur : liens avec Debut et Fin, points de connexion vert/rouge, calage des liens presque droits

## Modifications

**Test du catalogue : la date relative accepte « le mois dernier »**

- Test E2E du catalogue : la date relative accepte « le mois dernier » et les formes voisines

## v0.19.0

**Pause jusqu'a une date, fichiers generes telechargeables, modele de document, connexions orthogonales et notes redimensionnables**

- Pause jusqu'a une date, fichiers generes telechargeables, modele de document Markdown, connexions orthogonales et notes redimensionnables

## v0.18.0

**Image de marque de la plate-forme : nom, logos, couleur d'accent contrôlée, fonds de la barre du haut et du menu de gauche, page de connexion personnalisable**

- Image de marque de la plate-forme : nom, logos (logo, logo pour fond fonce, icone), couleur d'accent controlee (contraste AA), fonds de la barre du haut et du menu de gauche avec texte deduit, page de connexion, apercu ; administration en onglets

## v0.17.0

**MCP de conception : étapes Cache, essai à blanc et lecture du cache ; connexions OAuth2 : chemin de test conservé, redirections expliquées**

- MCP de conception : étapes Cache (guide et exemples validés), essai à blanc qui simule le cache, outil list_caches (jamais les valeurs), réglage de publication visible mais non modifiable par un assistant
- Connexions OAuth2 : le « chemin de test » est conservé et proposé dans le formulaire (il était écarté sans erreur) ; recette Keycloak pour administrer tous les domaines

## v0.16.0

**Cache nommé entre workflows : nœud Cache, publication automatique, reconstruction, page et onglet Caches ; connexion qui redirige mieux expliquée**

- Cache nommé entre workflows : nœud « Cache » (lire, écrire, supprimer) par espace et environnement (ADR 0032, lot 1)
- Cache nommé, lot 2 : publication automatique du résultat d'un workflow, API de gestion et page « Caches »
- Cache nommé, lot 3 : reconstruction automatique par le workflow producteur, verrou de reconstruction, valeurs sensibles
- Connexions : le test d'une connexion qui redirige dit où et quoi faire (adresse finale ou chemin de test), sans afficher la requête de l'adresse
- Résumé du workflow : « Résultat sensible » aligné comme les autres commutateurs, avec son aide
- Résumé du workflow : la section Exécution devient « Exécution et cache » avec deux onglets (Exécution, Cache)
- Workflow : onglet « Cache » (visible quand la publication dans le cache est activée) pour voir et invalider les valeurs publiées

## v0.15.1

**Liste des exécutions limitée aux workflows et sous-workflows**

- Exécutions : la liste ne montre que les workflows et leurs sous-workflows (plus d'exécutions d'actions ni de tâches script)

## v0.15.0

**Mode d'exécution séquentiel, sous-workflows dans les exécutions, racine « Root » des dossiers, export de paquet complet**

- SSO : migration enregistrée dans la base gelée et nom d'opération distinct pour le détail d'un fournisseur (deux échecs de la CI complète)
- SSO : mise en forme de la vue de détail d'un fournisseur (ruff format)
- Workflows : mode d'exécution concurrent ou séquentiel (un seul lancement à la fois, les suivants attendent en file, statut « En attente »)
- Exécutions : les sous-workflows s'affichent sous leur workflow parent, lignes repliables et dépliables
- Workflows : le mode d'exécution se règle par un commutateur « Exécution séquentielle » (désactivé = concurrent)
- Dossiers : « Tous » devient « Root » et la racine ne montre que les éléments sans dossier (workflows, actions, skills, formulaires, contrôles)
- Paquets : l'export propose toutes les actions, workflows et formulaires de l'espace (la liste était limitée aux 50 premiers)
- Dossiers : à la racine (Root) une recherche porte sur tous les dossiers ; scénarios E2E adaptés à la racine sans dossier

## v0.14.0

**SSO OpenID Connect et SAML 2.0, conditions sur le bouton d'envoi, éditeur CSS avancé**

- SSO : les champs d'une règle de droits sont alignés (grille à quatre colonnes, hauteurs égales, deux colonnes sur petit écran)

## v0.13.1

**Fluxonata 0.13.1 : navigation toujours visible au défilement**

- Interface : la barre du haut et le menu de gauche restent affichés au défilement

## v0.13.0

**Fluxonata 0.13.0 : déploiement en cluster actif/actif**

- Déploiement multi-instances : ORCH_NUM_PROXIES (nombre de proxys de confiance) pour que les limites de débit par adresse ne soient plus contournables par X-Forwarded-For
- Documentation : page « Déploiement en cluster actif/actif » (réglages obligatoires, topologies, vérifications, limites non démontrées)
- Essai de cluster actif/actif sur éléments jetables (scripts/cluster-test.sh) : répartition, session partagée, limite de connexion sous X-Forwarded-For falsifié, arrêt et retour d'une instance ; résultats dans la page Cluster

## v0.12.9

**Fluxonata 0.12.9 : Referrer-Policy renforcée**

- Sécurité : Referrer-Policy origin (le Referer du journal d'erreurs nginx ne porte plus l'adresse d'une page à jeton)

## v0.12.8

**Fluxonata 0.12.8 : mise à jour de sécurité de nginx (1.30.7)**

- Sécurité : image nginx 1.27.5 → 1.30.7 (web et runner-edge), correctifs de sécurité nginx d'octobre-novembre 2026

## v0.12.7

**Fluxonata 0.12.7 : documentation d'API des produits et progression des exécutions**

- Documentation : page « Dimensionnement et montée en charge » (horizontal, vertical, limites non démontrées)
- API store : documentation générée d'un produit (endpoints, schémas, exemples curl/Python/JS, OpenAPI)
- API store : le suivi d'exécution renvoie la progression (étapes passées, total, étape en cours, états)

## v0.12.6

**Fluxonata 0.12.6 : inverser une condition d'un formulaire**

- Formulaires : bouton « ! » au début d'une condition ou d'un groupe pour l'inverser (« n'est pas l'une de… »)

## v0.12.5

**Fluxonata 0.12.5 : une règle sur le champ lui-même peut avoir n'importe quel effet**

- Formulaires : une règle qui lit le champ lui-même peut avoir n'importe quel effet (masquer, remplir, verrouiller…)

## v0.12.4

**Fluxonata 0.12.4 : une condition peut lire le champ lui-même**

- Formulaires : une condition peut lire le champ lui-même (« Code (ce champ) »), pour adapter une aide, un texte ou l'obligation

## v0.12.3

**Fluxonata 0.12.3 : les colonnes d'un formulaire ne se déplacent plus l'une l'autre**

- Formulaires : une colonne qui change (liste qui apparaît, champs masqués) ne déplace plus les champs de l'autre colonne

## v0.12.2

**Fluxonata 0.12.2 : les conditions d'un formulaire lisent n'importe quel champ**

- Formulaires : une condition peut lire n'importe quel champ, même un champ qui la lit déjà (boucles évaluées jusqu'à stabilité)

## v0.12.1

**Fluxonata 0.12.1 : import de paquets et exploitation**

- Paquets : un import refusé affiche sa raison (politique de signature, secret détecté…) au lieu d'« Erreur »
- Exploitation : le dossier des artefacts est inscriptible par l'API dès l'installation (l'export et l'import de paquets échouaient sur un volume créé en root) ; les dossiers créés par le worker restent accessibles à l'API
- Interface : les fichiers statiques sont compressés et les fichiers à empreinte mis en cache un an (premier chargement allégé) ; les polices intégrées au CSS ne sont plus bloquées par la politique de sécurité

## v0.12.0

**Fluxonata 0.12.0 : extensions et API store (optionnelle)**

- Extensions : on peut brancher des modules additionnels (menu, page d'interface, routes d'API) sans toucher au code de la plateforme ; le cœur ne dépend d'aucune extension. Les fichiers d'interface d'une extension sont revalidés à chaque chargement (ETag).
- API store (extension optionnelle, inactive par défaut) : produits regroupant des workflows, plans (quotas par minute et par jour, environnements, approbation automatique ou manuelle), souscriptions, clés hachées dont la durée de validité se choisit (l'option « illimitée » est réservée aux administrateurs), point d'application unique des appels, API de gestion, point d'accès MCP par produit.
- API store, interface : catalogue (plans à choisir, étapes numérotées), souscriptions actives et archivées (réactiver ou supprimer une souscription archivée), usage, approbations, administration en liste filtrable avec recherche de workflows.
- Documentation : activation de l'API store (`ORCH_EXTENSIONS`, migrations, redémarrage, désactivation, rôle `ui`) dans `docs/INSTALL.md` ; description complète dans `docs/API_STORE.md` et `docs/EXTENSIONS.md`, avec la revue de sécurité et ses limites connues.

## v0.11.2

**Fluxonata 0.11.2 : l'affichage moderne des formulaires respecte la disposition des contrôles**

- Formulaires : l'affichage moderne respecte la disposition des contrôles (côte à côte)

## v0.11.1

**Fluxonata 0.11.1 : tester une connexion GitLab (chemin de test facultatif)**

- Validation : extraire la résolution de la référence de formulaire d'entrée (complexité 12 -> 10)
- Connexions : chemin de test facultatif (la racine d'une API répond souvent 404, ex. GitLab /api/v4/)

## v0.11.0

**Fluxonata 0.11.0 : formulaires rattachés par référence, {{ inputs }}, variables JSON, insertion et suppression d'étapes, renommer**

- MCP : un formulaire rattaché à un workflow l'est toujours par référence à la bibliothèque
- Expressions : {{ inputs }} seul donne tout l'objet des entrées du workflow
- Variables du workflow : type « json » avec zone de saisie JSON mise en forme
- Éditeur de workflow : un élément ajouté s'intercale, un élément supprimé referme la ligne
- Renommer un workflow, une action, un skill, un formulaire ou un contrôle

## v0.10.0

**Fluxonata 0.10.0 : marge et padding dans le concepteur CSS, cible libre sur le parent d'un élément**

- Concepteur CSS : marge et padding dans un éditeur en deux boîtes imbriquées (côtés liés ou un par un, unités, marge négative, centrage auto)
- Cible libre : viser le parent d'un élément (boutons Parent et Enfant, fil d'Ariane cliquable pour choisir n'importe quel niveau)
- Documentation : marge et padding, viser le parent dans la cible libre

## v0.9.0

**Fluxonata 0.9.0 : formulaires plus puissants (type d'affichage, marges, lignes repliables) et concepteur CSS guidé**

- Contrôles personnalisés : replier et déplier les lignes répétées (avec résumé et « Tout replier / Tout déplier ») et les détails des options cochées d'une liste de choix
- Concepteur CSS : style à l'intérieur d'un contrôle ou d'un seul sous-champ (le libellé d'un champ ne déborde plus sur ses enfants), parties des contrôles, déplacement et ordre, et « cible libre » guidée (survoler, cliquer, choisir) à la place du chemin à écrire
- Formulaires : type d'affichage (standard, pleine page, moderne) avec marges latérales réglables en mode moderne ; un style invalide donné en liste est refusé proprement au lieu d'une erreur 500
- Documentation : replier les listes, concepteur CSS (portée, cible libre, déplacement), type d'affichage et marges ; guide des assistants MCP à jour

## v0.8.1

**Fluxonata 0.8.1 : Makefile d'exploitation (démarrer, arrêter, sauvegarder, mettre à jour et revenir en arrière)**

- Makefile d'exploitation : démarrer, arrêter, sauvegarder, mettre à jour et revenir en arrière (développement et production), documenté dans INSTALL.md

## v0.8.0

**Fluxonata 0.8.0 : les assistants MCP rangent et renomment workflows, formulaires, contrôles, actions et skills dans des dossiers**

- Assistants MCP : ranger dans des dossiers et renommer les workflows, formulaires, contrôles, actions et skills (list_folders, create_folder, update_item_info), sans toucher au contenu ni au code des actions

## v0.7.2

**Fluxonata 0.7.2 : un contrôle personnalisé ne peut plus s'utiliser lui-même (éditeur, serveur et assistants MCP)**

- Assistants MCP : le guide de conception dit qu'un contrôle ne peut pas s'utiliser lui-même ; guide utilisateur à jour

## v0.7.1

**Fluxonata 0.7.1 : onglet Informations du workflow plus compact, aide en bulle mieux placée**

- Onglet Informations du workflow : Exécution sous Enchaînements (plus compact) et champs sur toute la largeur de leur carte
- Aide en bulle : le « ? » est remonté pour ne plus déborder sur le champ

## v0.7.0

**Fluxonata 0.7.0 : runner imposé par workflow, contrôles personnalisés et formulaires pour les assistants MCP, dossiers qui n'affichent que leurs propres éléments**

- **Runner imposé par workflow.** Un workflow peut se voir imposer un runner précis (*Résumé → Exécution*) : ses actions et scripts ne s'exécutent que sur lui, jamais sur un worker intégré ni sur un autre runner. Une case étend ce choix aux sous-workflows (étape Workflow, boucles), y compris à ceux qui ont leur propre runner. Le runner est figé au lancement et affiché sur l'exécution ; hors ligne ou en pause, l'action l'attend (la Santé de l'espace l'explique) ; s'il ne peut pas exécuter l'étape ou s'il est supprimé, l'étape échoue avec un message clair, sans bascule silencieuse. Un avertissement apparaît à l'édition si une étape est incompatible.
- **Assistants MCP : contrôles personnalisés et formulaires.** De nouveaux outils créent et modifient des brouillons de contrôles de tous les types (groupe, lignes répétées, liste de choix, choix unique), les vérifient sans rien écrire, les ajoutent à un formulaire, et vérifient un formulaire (avec ou sans son workflow). Le guide d'écriture couvre désormais la grille, les valeurs calculées, les listes dynamiques, le style et le CSS. Aucun outil ne publie ni ne supprime : un contrôle créé par un assistant reste un brouillon qu'une personne publie.
- **Dossiers.** Choisir un dossier (actions, workflows, formulaires, contrôles, skills) n'affiche plus que ses propres éléments, sans ceux de ses sous-dossiers ; le nombre à côté de chaque dossier est celui de ses propres éléments.
- Corrections de la vérification : un test d'analyse pure n'interroge plus la base, et plusieurs scénarios de test sont alignés sur les dossiers.
- **Mise à jour :** deux migrations additives s'appliquent (`runs` 0018, `workflows` 0015) ; aucune donnée existante n'est modifiée. Redémarrez l'API (et les workers) pour charger les nouvelles routes.

## v0.6.0

**Fluxonata 0.6.0 : agents d'exécution isolables, version du workflow appelé, publication et suppression en lot, certificat de connexion optionnel, duplication de lignes**

- **Agents d'exécution : plus de fausse promesse d'isolation.** Un agent qui partage le démon Docker du plan de contrôle n'est plus présenté comme isolé : l'invariant « la compromission de l'agent n'atteint pas le plan de contrôle » est ajouté, trois niveaux (démonstration, production isolée, client sensible) sont documentés, et ce mode exige désormais un accord explicite.
- **Production isolée des agents.** Nouvelle topologie : plan de contrôle sans aucun socket Docker, front HTTPS dédié aux agents (il ne sert que le protocole des runners), et kit d'agent autonome (`infra/agent/` : jeton en fichier, images épinglées par empreinte, sonde de santé, rotation, mise à jour, révocation, nettoyage, unité systemd, Docker rootless). L'essai sur une machine distincte n'a pas été réalisé.
- **Agent** : peut refuser de démarrer sans images épinglées par empreinte, étiquette ses conteneurs et nettoie les restes d'un arrêt brutal, sonde `--healthcheck`.
- **Correction** : le résultat tardif d'un agent n'ajoute plus de fichiers à une exécution déjà reprise ou terminée.
- **Scripts Python** : même résultat sur le worker intégré et sur un agent distant (dix cas vérifiés).
- **Éditeur de workflow** : le sélecteur de version du workflow appelé (étapes Workflow, Boucle sur liste, Boucle conditionnelle) affiche la valeur réellement enregistrée, avec la nouvelle option « Toujours la dernière version publiée » (non figée à la publication). « Brouillon enregistré » n'apparaît qu'une fois la valeur confirmée par le serveur ; un refus ou un conflit est expliqué ; la publication est annulée si le brouillon n'est pas enregistré. Aucune étape existante n'est modifiée.
- **Connexions** : option « Ne pas vérifier le certificat du serveur » (HTTP, OAuth, AWS, SMTP, IMAP), désactivée par défaut, avec avertissement, badge et audit.
- **Contrôles à lignes répétées** : bouton « Dupliquer » sur chaque ligne (mêmes valeurs saisies, sous-contrôle compris).
- **Workflows** : sélection de plusieurs workflows et publication groupée, avec le résultat de chacun.
- **Suppression d'actions et de workflows** : refusée tant qu'un autre workflow les appelle (une fenêtre liste lesquels) ; l'historique d'exécutions et les déclencheurs peuvent être supprimés avec eux, chacun sur accord exprès (nom à saisir pour l'historique).
- Guide utilisateur et documentation des runners mis à jour.

## v0.5.0

**Fluxonata 0.5.0 : nœud « Commandes SSH » (exécution directe, rebonds, session interactive, hôte choisi dans l'étape), onglets Entrées et Sorties des étapes, aperçu du workflow appelé, connexions modifiables, fenêtre d'approbation à onglets avec objet et corps en Markdown, pages chargées à la demande, durcissement (masquage des journaux, typage, accessibilité, images et actions épinglées) et couverture de tests**

- Nœud « Commandes SSH » : commandes directes ou session interactive (terminal borné, envoi, attente d'un motif, réponses automatiques), rebonds ordonnés, clé du serveur toujours vérifiée par son empreinte, hôte, port et empreinte choisis dans l'étape (la connexion devient une identité réutilisable), secrets par référence, mode test simulé, résultats partiels conservés à l'annulation, éditeur dédié et deux workflows d'exemple
- Assistants (MCP de conception, IA) : les étapes SSH ne sont créées ou modifiées qu'en mode test, les commandes et envois sensibles leur sont masqués ; chargement des clés privées SFTP et SSH réparé
- Éditeur de workflow : onglet « Entrées » (variables lues par l'étape, à copier) et onglet « Sorties » (variables produites et façon de les utiliser) pour tous les types d'étape ; double-clic sur une étape « Workflow » pour en voir le contenu en lecture seule dans une fenêtre superposée
- Connexions : bouton « Modifier » (libellé, paramètres, secret : conserver, choisir un secret existant ou en créer un)
- Approbations : fenêtre de demande centrée et plus grande, à deux onglets (« Demande » : titre, demandeur, objet et corps mis en page en Markdown ; « Contexte de la demande »), commentaire et boutons toujours visibles ; l'étape d'approbation définit l'objet et le corps de la demande (variables remplacées au lancement) ; le Markdown est rendu sans HTML et seuls les liens http, https et mailto sont cliquables
- Interface : pages et éditeur de code chargés à la demande (JavaScript initial de 2,06 Mo à 0,47 Mo) ; corrections de l'éditeur de code (saisie écrasée par un écho tardif), de la navigation pendant un chargement et du curseur d'une formule calculée ; une boucle en échec désigne l'itération qui a échoué
- Sécurité : secrets et jetons d'adresse masqués dans les journaux, rapports d'erreur et journaux nginx (formes base64, URL et JSON comprises) ; jeton de l'agent isolé dans son propre fichier ; images Docker et actions GitHub épinglées par empreinte, dépendances Python exactes, droits minimaux pour la CI
- Accessibilité : zones de lecture défilantes nommées et focalisables, noms de groupes, commandes segmentées au clavier, focus des fenêtres, titre propre à chaque page
- Exploitation : règles d'alerte Prometheus testées, exercice de restauration sur base jetable, notification d'échec des tâches planifiées, procédure de mise à niveau de la migration tenancy/0014
- Mise à niveau : deux migrations qui n'ajoutent que des colonnes avec valeur par défaut (type de connexion « ssh », objet et corps des approbations), compatibles avec l'ancien code pendant un déploiement par rôles ; l'API reste en v1 (les approbations gagnent les champs `subject` et `body`) et le schéma OpenAPI est complété
- Qualité : typage Python sans erreur sur tout le backend, linter frontend sans diagnostic, contrôles de complexité, de mise en forme et de couverture en CI, fonctions trop complexes découpées, couverture de tests de 90,1 % à 92,1 % (3 265 tests)

## v0.4.13

**Fluxonata 0.4.13 : la clé publique de l'instance s'affiche dans une fenêtre copiable depuis l'onglet Paquets**

- Paquets : la clé publique de l'instance s'affiche dans une fenêtre, avec un bouton Copier

## v0.4.12

**Fluxonata 0.4.12 : tracé libre des liens dans l'éditeur de workflow (points de passage glissés ou placés au clavier)**

- Éditeur de workflow : tracé libre des liens par points de passage

## v0.4.11

**Fluxonata 0.4.11 : liste double (disponibles / sélectionnés, mise en ordre) pour les cases multiples et les contrôles « liste à cocher » des formulaires**

- Formulaires : liste double (disponibles / sélectionnés, mise en ordre) pour les cases multiples et les contrôles « liste à cocher »

## v0.4.10

**Fluxonata 0.4.10 : les zones « une ligne par élément » du concepteur de formulaires acceptent la saisie (ajout de colonnes d'un tableau et d'options d'une liste)**

- Formulaires : zones « une ligne par élément » utilisables (colonnes d'un tableau, options d'une liste)

## v0.4.9

**Fluxonata 0.4.9 : listes dynamiques de formulaire dépendantes d'autres champs et connexion choisie parmi une liste fermée, règles « lecture seule », champs masqués qui libèrent leur place, ETag exposé par l'étape HTTP**

- Formulaires : listes dépendantes d'autres champs (attente des champs lus, purge, chemin composé)
- Formulaires : la connexion d'une liste dynamique peut dépendre d'un champ, parmi une liste fermée
- Étape HTTP : l'ETag de la réponse est exposé (steps.<id>.output.headers.etag)
- Règles de formulaire : effet « lecture seule » et éditeur du « Quand » pour une condition simple
- Fixtures des règles : retour au format d'origine (un espace d'indentation)
- Formulaires : un champ masqué libère sa place, ceux du dessous remontent (colonne par colonne)
- Formulaires : « remplir le champ » s'applique aussi quand la même règle masque le champ

## v0.4.8

**Fluxonata 0.4.8 : listes dynamiques de formulaire mises en forme depuis la réponse d'un service (objet, filtre, libellé calculé, tri, liste dépendante) dans une fenêtre à onglets, déclencheurs et listes dans le guide de l'assistant externe**

- Formulaires : mettre en forme la réponse d'un service pour les listes dynamiques (ADR 0026)
- MCP de conception : déclencheurs (list_triggers) et listes dynamiques de formulaire dans le guide
- Banc MCP de conception : 23 outils attendus (list_triggers, seul nom autorisé contenant « trigger »)
- Formulaires : liste dynamique d'un champ à choix simple dans une fenêtre à onglets

## v0.4.7

**Fluxonata 0.4.7 : l'assistant externe (MCP de conception) connaît les étapes natives, expressions, intégrations et erreurs, et lit le catalogue d'intégrations**

- MCP de conception : étapes natives, expressions, intégrations et erreurs dans le guide
- Banc MCP de conception : 22 outils attendus (list_integrations ajouté)

## v0.4.6

**Fluxonata 0.4.6 : l'éditeur ne montre plus la dernière exécution d'une étape (fuite possible de secrets), valeurs sensibles masquées dans les aperçus**

- Concepteur : retrait de « Dernière exécution » (fuite possible de secrets), masquage des valeurs sensibles dans les aperçus, curseur blanc de l'éditeur de code

## v0.4.5

**Fluxonata 0.4.5 : constructeur de formulaires et contrôles personnalisés, étape e-mail, refonte UX, lots d'architecture, assistant externe (MCP de conception) avec jetons personnels**

- Étape « Envoyer un e-mail » (SMTP) : connexion TLS obligatoire, mode test par défaut, jamais rejouée, tests contre un serveur local
- Relevé e-mail : peu de commandes IMAP (en-têtes en un seul FETCH, corps par lots de 10 limités à 512 Ko), échéance par relevé, délai dépassé signalé clairement
- Constructeur de formulaires (1/6) : définition JSON versionnée, liaison aux entrées du workflow, visibilité et validation côté serveur, publication
- Constructeur de formulaires (2/6) : listes dynamiques exécutées par le worker (connexion du coffre, core.netsec, cache 60 s, file bornée, message neutre en cas d'échec)
- Constructeur de formulaires (3/6) : formulaires dans les paquets (export de la définition publiée, import désactivé et non publié, liaison au workflow vérifiée, paquets piégés refusés)
- Constructeur de formulaires (4/6) : éditeur visuel (sections, 11 types de champ, règles d'affichage, listes dynamiques, aperçu, brouillon/publication), page publique, export de formulaires dans les paquets ; E2E + axe
- Constructeur de formulaires (5/6) : ADR 0020, tâche T155, journal, guide utilisateur, OpenAPI, état du projet
- Concepteur de formulaires pour le formulaire du catalogue : input_form dans le graphe du workflow (validé à la publication), éditeur partagé dans l'onglet « Formulaire d'entrée », catalogue et page Lancer, listes dynamiques authentifiées par le worker ; tests et E2E
- Constructeur de formulaires : icônes partout (sélecteur Simple / Par étapes / Concepteur, types de champ, actions, onglets, lignes de tableau), confirmation avant de quitter le concepteur, correction du débordement du panneau de propriétés
- Bibliothèque de formulaires (phase 1) : entrée « Formulaires » du menu, formulaires et modèles versionnés (dossiers, étiquettes, publication), rattachement par version figée aux workflows et aux formulaires publics, paquets, migration des définitions existantes ; correction du contraste du badge du filtre de catalogue
- Page d'un formulaire : onglet de l'éditeur renommé (plus de doublon), ligne « Entrées de référence » mise en page
- Formulaires (phase 2, serveur) : placement sur grille de 12 colonnes (validation, ordre de lecture ligne puis colonne), blocs de contenu (titre, texte, séparateur), style fermé avec couleur d'accent contrôlée (contraste)
- Formulaires (phase 2) : mise en page libre sur grille de 12 colonnes (glisser-déposer, clavier, saisie numérique), blocs de contenu, style du formulaire avec aperçu, rendu sur la page publique, le catalogue et la page Lancer ; tests unitaires et E2E
- Formulaires : CSS personnalisé (serveur) — sous-ensemble strict analysé et réécrit sous forme canonique, cantonné à la racine du formulaire (pas d'url(), @import, position fixe, !important ni échappement), point de contrôle en direct
- Éditeur de formulaires : barre d'outils à icônes (annuler/rétablir, Ajouter, onglets, pastille de validité), palette avec recherche, style en rangées d'icônes, onglet CSS personnalisé avec aperçu et contrôle ligne par ligne ; tests et E2E
- Style des formulaires : barre horizontale de petites icônes, chacune ouvrant un menu contextuel d'options en icônes seules (infobulles, clavier, Échap)
- Éditeur de formulaires : l'éditeur occupe la hauteur de la fenêtre, seul le formulaire défile (barre d'outils, palette, propriétés, menu de placement et barre de style toujours accessibles) ; en-tête compact à actions en icônes ; test E2E de défilement
- Concepteur CSS sans code : cibles × états × écrans, sélection par clic dans l'aperçu, inspecteur à icônes (typographie, couleurs, bordure, espacement, taille, ombres, disposition, effets), thèmes, menu des règles, CSS généré en direct et passage au code ; Échap ferme les menus même sans focus ; tests unitaires et E2E
- Concepteur CSS : une session expirée ou une panne réseau n'est plus présentée comme « CSS refusé » (message clair, réglages conservés dans la page, bouton Réessayer) ; test E2E
- Menus contextuels : ils se replient vers la gauche près du bord droit au lieu de faire défiler la page horizontalement (menu des thèmes) ; test qui reproduit le débordement
- Formulaires : un champ remplit sa case (la limite de 560 px de .field ne s'applique plus aux formulaires conçus) ; test pleine largeur et demi-largeur
- Formulaires : hauteur des champs (cartouche et rendu à la hauteur réelle, un texte long vaut deux champs courts, poignée du bas, Maj + flèches) ; panneau de placement numérique retiré ; tests serveur, unitaires et E2E
- Formulaires : moteur de règles (serveur) — conditions riches (égal, contient, commence/finit par, dans la liste, vide, comparaisons, ignorer la casse, comparaison à un autre champ, groupes ET/OU imbriqués) et effets (afficher, masquer, obligatoire, facultatif, textes, limiter les choix) appliqués à la soumission ; cas d'évaluation partagés
- Formulaires : éditeur de conditions en fenêtre centrée ; une règle lit n'importe quel autre champ (côte à côte, dessous) avec refus des boucles et évaluation dans l'ordre des dépendances ; tests serveur, unitaires et E2E
- Formulaires : effet « Remplir le champ » dans les règles (valeur définie dans la règle, champs insérables, imposée par le serveur) ; tests serveur, unitaires et E2E
- Formulaires : valeur composée dans les conditions (plusieurs champs concaténés comme opérande de gauche) ; tests serveur, unitaires, cas partagés et E2E
- Formulaires : champs calculés (formules entre champs, langage fermé identique serveur et navigateur, valeur imposée par le serveur) ; éditeur dans la fenêtre des conditions (onglet Calcul) ; tests serveur, unitaires, cas partagés et E2E
- Formulaires : le bouton « Définir un calcul » est retiré des propriétés ; le calcul se résume et s'ouvre depuis « Conditions, règles et calcul »
- Contrôles personnalisés : bibliothèque versionnée (groupe, lignes répétées, liste à cocher avec détails), concepteur à icônes, palette de l'éditeur de formulaires, validation serveur par ligne, count()/sum_col() ; « Formulaires » et « Contrôles » rangés dans Bibliothèques ; tests serveur, unitaires, cas partagés et E2E
- Contrôles : choix à détails (liste déroulante ou radio, champs propres à chaque option), détails par case, affichage en tableau avec totaux, contrôles imbriqués sur 3 niveaux ; la clé d'un champ renommée ne le désélectionne plus ; tests serveur, unitaires, cas partagés et E2E
- Contrôles : menu déroulant avec recherche (cases par groupes, options désactivées, texte d'invite) pour la liste à cocher et le choix ; tests serveur, cas partagés et E2E
- Contrôles : le concepteur s'ouvre aussi pour un contrôle sans sous-champs (page blanche corrigée)
- Contrôles : fenêtre « Options du contrôle » (arborescence groupes → options, ajout en masse, propriétés et détails de l'option) à la place de l'éditeur étroit des réglages ; tests unitaires et E2E
- Contrôles : réglages rangés en cartes (contrôle et type compacts, options, affichage), bouton des options visible sans défiler ; description, icône et étiquettes repliées
- Contrôles lus depuis un service : options à la volée (groupes, options désactivées, paramètres tirés du formulaire) et valeur préremplie validée par le contrôle ; appels par le worker, essai sur une réponse d'exemple ; correctif des tests d'isolation form-lookup ; tests serveur, unitaires, cas partagés et E2E
- Démo : API fictive locale pour les contrôles lus depuis un service (lancée par dev-up.sh)
- Plate-forme → Réseau : adresses internes autorisables depuis l'interface (administrateurs de plate-forme, confirmation, audit, jamais métadonnées ni lien local) en plus de ORCH_EGRESS_ALLOWLIST ; tests serveur et E2E
- La lecture d'un service appartient au formulaire, pas au contrôle : source et préremplissage passent au champ du formulaire (le contrôle déclare seulement « options fournies par le formulaire »), essai sur réponse d'exemple dans les propriétés du champ, options d'exemple dans l'aperçu du contrôle ; tests serveur, cas partagés et E2E
- Options d'un même groupe rapprochées quand options fixes et options d'un service se mélangent ; démo complète d'un formulaire lu depuis une API (workflow demo-marques-api)
- Données depuis un service : édition dans une fenêtre centrée (onglets Options et Valeur préremplie, appliquée à la validation) comme les conditions ; résumé dans les propriétés du champ ; E2E
- Données depuis un service : champs d'une même rangée alignés par le bas (libellés sur deux lignes)
- Formulaire : plus de bouton de rechargement ; le chargement d'un service est automatique ou piloté par « Conditions et règles » (effet « Charger les options / la valeur préremplie ») ; tests serveur, cas partagés, unitaires et E2E
- Fenêtre « Service » plus ergonomique : sections à icônes (Appel, Dans la réponse, Essai), libellés courts, aide dans des info-bulles, tout sur un écran
- Concepteur de contrôle refait : sections (Général, Type, Options/Lignes, Champs) une à la fois, options éditées en place, cartes de choix à radios natifs, interrupteurs et info-bulles, en-tête à boutons libellés ; E2E et accessibilité sur chaque section
- Type d'un contrôle verrouillé après la création : refus côté serveur, section « Type » remplacée par un rappel en lecture seule dans Général, avertissement dans la fenêtre de création
- Éditeur de tableau pour les lignes répétées en mode tableau : bandeau de colonnes, réglages de la colonne, aperçu réel, retour à l'éditeur complet ; briques communes du concepteur extraites ; E2E et accessibilité
- Liste de choix : un seul type à la création (un ou plusieurs choix), modèle d'option dessiné une fois (racine option → champs enfants), options réduites à valeur/libellé/groupe ; anciens champs propres signalés et retirables ; E2E et accessibilité
- Concepteur de contrôle : « Liste modifiable par le formulaire » et « Options fournies par le formulaire » s'excluent, et la seconde reste décochable pour corriger un ancien brouillon invalide
- Onglet Test d'un contrôle : options et valeur envoyées en JSON (lecture et vérification par le serveur), contrôle rempli avec ses enfants, exemples construits depuis la description ; E2E et accessibilité
- Options lues d'un service : chacune peut porter les valeurs de ses champs enfants (nom, prénom…), pré-remplies quand on la choisit ; onglet Test et exemples adaptés ; tests serveur et E2E
- Onglet Test : options envoyables même si le contrôle ne les reçoit pas encore, avertissement quand le modèle n'a aucun champ enfant, clés du JSON sans champ correspondant nommées ; E2E
- Menu déroulant avec recherche : un clic sur le texte d'une option la coche (le menu ne se refermait plus avant le clic) ; E2E sur un contrôle à options reçues avec champs enfants pré-remplis
- Section Documentation d'un contrôle : schéma JSON, exemple, champs, options reçues et interactions avec le formulaire et le workflow, générés depuis le brouillon en direct ; vitest, E2E et accessibilité
- Documentation du contrôle en volet latéral masquable (grands écrans), mise à jour pendant la conception ; tableaux de la documentation focalisables ; E2E
- Documentation en volet : plus de gros bouton dans le menu de gauche, une petite icône discrète en haut à droite pour la réafficher
- Lignes répétées en tableau : les champs d'une ligne restent en colonnes sous les en-têtes, même dans une zone étroite ; E2E à deux largeurs
- Correspondance des entrées du workflow et des champs du formulaire (appliquée au lancement et aux formulaires publics, figée à la publication) ; onglet Formulaire d'entrée refait : bandeau, onglets Correspondance / Aperçu, fenêtre de choix ; tests serveur, vitest et E2E
- UX — lot 0 : mesures de base (textes < 12 px, cibles < 24 px, saut de la barre d'onglets, largeur du canevas), enregistrées sans être bloquantes
- UX — P-2 : commande purge_e2e pour lister puis supprimer, sur demande, les objets laissés par les tests de bout en bout
- UX — lot 1 : fondations visuelles (jetons de taille et de couleur, espacement des mots, pastilles réservées au statut, étiquettes monochromes, icônes SVG, rôles en français)
- UX — lot 2 : composants partagés (PageTabs unique, SegmentedControl, Tooltip, ConfirmDialog unique, Toast) ; l'annulation d'une exécution passe par la fenêtre de confirmation
- UX — lot 3 : gabarit d'éditeur commun (EditorShell, StatusLine, onglets sans saut), enregistrement automatique du formulaire et du contrôle (useAutosave), onglet Utilisation du contrôle, nomenclature des onglets
- UX — cohérence des en-têtes : fiches Action et Skill IA dans le même gabarit que formulaire, contrôle et workflow (action principale puis « Plus » à droite)
- UX — boutons d'action des listes alignés sur la liste des actions (dans la barre de recherche) ; arborescence de dossiers pour les contrôles
- Rôle Catalogue : groupes d'utilisateurs et droits par automatisation, lancement depuis le catalogue, page Mes exécutions limitée (entrées masquées, progression), relance pré-remplie ; menu et routes réduits
- Déconnexion : la page de connexion s'affiche aussitôt, sans recharger (la requête « me » reste attachée à l'écran)
- E2E catalogue : tolère les exécutions d'un essai précédent
- UX — lot 4 (partie) : canevas d'abord (palette repliée à la sélection, inspecteur 340 px), fenêtre de publication du workflow, seuils bloquants dans les mesures
- UX — lot 5 (partie) : Apparence (Simple / Avancé), fenêtre de publication du formulaire avec changements et utilisation, aperçu seul sur téléphone
- UX — lot 5 (suite) : inspecteur en groupes repliables, barre d'outils de placement à place fixe (aucun décalage à la sélection), Déplacer / Redimensionner / Supprimer séparés
- UX — lot 6 (partie) : Aperçu & test avec mode développeur, colonne Utilisation des contrôles, ponctuation
- UX — lot 7 (partie) : menu par intention, recherche globale Ctrl+K, dates lisibles
- UX — lot 8 : en-tête mobile sur une ligne, espace et environnement dans le tiroir, liseré d'environnement, arbre de dossiers replié, tableaux en cartes, KPI sur 2 colonnes
- UX — reprise des lots 4 à 7 : connexions (Tester / Plus), accueil réordonné et guide masquable, cartes de catalogue homogènes, aperçu du formulaire en largeur, Début/Fin étiquetés
- Architecture — lot 1 : garde-fous de CI (graphe d'imports, migrations, contrat d'API, compatibilité)
- Architecture — lot 2 : rôles de déploiement et privilèges par rôle
- Architecture — lot 3 : moteur et orchestrateur (réveils, équité, arrêt propre)
- Architecture — lot 4 : exécution par agents et stockage S3 des artefacts
- Architecture — lot 5 : requêtes N+1 des listes et livraison atomique des webhooks
- Architecture — lot 6 : exploitation (PITR, mises à jour, bancs) et documentation
- AR8.1 — pagination plafonnée à 500 et lecture complète des listes par pages de 500
- Exécutions — page en onglets, inspecteur de variables et agencement automatique
- État « proposed » pour les actions et les skills IA, et panneau Propositions
- MCP de conception : outils de lecture et de brouillon, essai à blanc et test d'action (ADR 0025)
- Jetons personnels en libre-service pour connecter un assistant (Mon compte)
- Interface — retouches des connexions, déclencheurs, onglet Git et éditeur de schéma
- Test du refus d'un secret : motif de clé privée scindé pour le scanner de secrets

## v0.4.4

**Fluxonata 0.4.4 : paramètres liste et objet saisis en JSON dans l'éditeur, texte JSON déjà enregistré interprété comme liste**

- Paramètres liste/objet d'une action : saisis en JSON dans l'éditeur, texte JSON déjà enregistré interprété comme liste, erreur claire à la validation

## v0.4.3

**Fluxonata 0.4.3 : correctifs IMAP et réseau (IPv4 d'abord), essai à blanc de l'assistant d'édition exécuté par le worker, suivi des jobs IA sans limitation**

- Issues : IMAP (attribut ssl_context, erreurs distinguées, serveur TLS de test), adresses IPv4 d'abord et essayées une à une, essai à blanc de l'assistant d'édition exécuté par le worker (job), cause du bac à sable indisponible affichée
- Assistant IA : le suivi d'un job n'est plus limité comme un appel au modèle (message « Requête ralentie » pendant une modification)

## Modifications

**Documentation : mise à niveau d'une installation de production (Docker Compose) pas à pas**

- Documentation : mise à niveau d'une installation de production (Docker Compose) pas à pas, sauvegarde, vérification, retour arrière

## v0.4.2

**Fluxonata 0.4.2 : assistants IA de création d'actions et de skills, tests d'automatisation encadrés**

- Assistants IA de création d'actions et de skills : proposition contrôlée, révision, relecture obligatoire côté serveur
- E2E : la fiche d'une action a des onglets (Versions)

## Modifications

**Tests d'automatisation : actions et skills à importer sur une plate-forme vierge (paquet, 2 skills, installateur)**

- Tests d'automatisation : actions et skills à importer sur une plate-forme vierge (paquet, 2 skills, installateur, test)

## Modifications

**Exemples : tests d'automatisation encadrés (plan, 10 scénarios avec prompts, outil de webhook signé)**

- Exemples : tests d'automatisation encadrés (plan, 10 scénarios avec prompts, outil de webhook signé)

## v0.4.1

**Fluxonata 0.4.1 : jeux de test des actions, fiche d'action à onglets, code en lecture seule, saisie JSON des objets et listes**

- Fiche d'une action : onglets Contrat, Code, Versions, Utilisée par, Gestion ; code en lecture seule dans l'éditeur, différences colorées
- Fiche d'une action : onglets Gestion et Utilisée par habillés (doublon supprimé)
- Jeux de test d'une action : enregistrer, modifier, supprimer, proposés au lancement d'un essai
- Jeux de test : lint
- Formulaires : objets et listes saisis en JSON (jeux de test, lancement d'un essai, lancement d'un workflow)
- Formulaires : objets et listes dans un éditeur JSON (coloration, erreurs en ligne, mise en forme)

## v0.4.0

**Fluxonata 0.4.0 : coffre externe HashiCorp Vault, tags, refonte de l'interface, aide en bulles, éditeur de script**

- Retire du suivi Git les sauvegardes locales et des captures d'essai ; les ignore
- Coffre externe (HashiCorp Vault) : AppRole, KV v2 en lecture et écriture, références avec autorisations par espace, secrets dynamiques avec baux ; sélection du fournisseur par secret et par connexion
- Coffre externe : tests contre un vrai Vault et un vrai PostgreSQL (AppRole, KV v2, identifiants dynamiques utilisés pour se connecter, révocation)
- Coffre externe : webhooks signés, rotate_keys, interface Vault (plate-forme, secrets, connexions), ADR 0019, documentation

## v0.3.1

**Fluxonata 0.3.1 : fichiers binaires, Premier arrivé, dossiers privés, Git natif, Exploitation et Mes exécutions refaites, disponibilité des formulaires publics, catalogue avec saisie sur la fiche**

- E2E : délai d'attente des assertions porté à 15 s, attentes plus larges du test mobile (tests intermittents sous charge)
- Fichiers binaires : stockage par exécution, réponse HTTP enregistrée comme fichier, corps brut et multipart avec fichiers, lecture/écriture SFTP binaire, téléchargement
- Étape « Premier arrivé » : la première branche gagne, les autres sont annulées ou laissées terminer ; validation des lectures après la course
- Partage par dossier privé, Git natif (GitHub, GitLab), E2E et documentation
- Exploitation et Mes exécutions refaites ; formulaires publics à durée et nombre d'utilisations limités
- E2E : attente de l'approbation portée à 90 s (démarrage du conteneur sous charge)
- Liste des dossiers lue une seule fois par page ; E2E des dossiers : nettoyage retrouve le workflow par son nom
- Pages publiques : seul le formulaire est chargé (ni appel de session ni code de l'application) ; E2E : contrôle de la publication
- Catalogue : le formulaire de saisie est affiché sur la fiche (plus d'étape intermédiaire) ; délais E2E
- E2E : dossier privé ciblé par son nom (des dossiers privés d'anciens essais subsistent)

## v0.3.0

**Fluxonata 0.3.0 : intégrations, étapes de données, déclencheurs, mise au point, exploitation**

- Assistant IA : suppression de notes et de variables sur demande explicite
- E2E dossiers : noms uniques, test rejouable sur une base de démonstration déjà utilisée
- Assistant IA : langage des expressions expliqué (pas de calcul), réponse honnête quand l'erreur signalée reste
- Éditeur : nœuds Début/Fin déplaçables, lignes ajustables à la souris et au clavier, enregistrés dans le brouillon
- Assistant IA : refus d'approbation sur la sortie d'erreur, étapes isolées signalées, variable non recréée, cas d'évaluation « achat »
- Assistant IA : plan compilé par la plateforme (génération), opérations explicites (modification et correction), cas d'évaluation élargis, consommation affichée
- Documentation : architecture de l'assistant IA (plan et opérations), consommation, ADR 0014
- Éditeur : une position enregistrée pour chaque nœud dès la première modification d'un brouillon sans positions
- Validation : entrées des sous-workflows contrôlées (types, obligatoires, références sans accolades) ; assistant : liaisons réservées retirées, fusion des entrées, réponse honnête ; avertissement plus clair
- Assistant IA : essai à blanc (scripts et décisions exécutés dans le bac à sable, reste simulé), génération suivie en direct (barre de progression et journal), avertissement « étape ignorée » exact
- Actions : contrat obligatoire (description, entrées et sorties décrites, absence déclarée) affiché sur la fiche ; assistant : refus d'approbation et branches, contrôle plus précis ; listes triées sur une clé unique
- Assistant IA : plan avant génération, suivi et annulation des générations (bouton « Générations »), correction en plusieurs passes, essai à blanc enrichi, nouvelles tentatives, contrôles plus justes
- Actions : 9 actions d'opérations utiles, chacune avec un mode test (simulation) et un contrat complet
- Liste des workflows : toujours rechargée à l'ouverture (compteurs de dossiers à jour)
- Expressions : default(valeur, repli) pour lire une sortie d'étape non garantie ; l'assistant protège mécaniquement ces lectures
- Choix multiple (switch) : moteur, validateur, essai à blanc, assistant et éditeur
- Expliquer l'erreur : diagnostic déterministe (chemin, références cassées, journaux) transmis à l'assistant, correction proposée
- Workflow d'erreur, relance d'une exécution, attente reprise par appel HTTP
- Lecture des listes paginées : détecte les doublons dus aux insertions concurrentes et relit
- Étape Requête HTTP par connexion (worker, SSRF, mode test par défaut), éditeur, essai à blanc, ADR 0018
- Reprendre à l'étape en échec
- Expressions : calculs et fonctions ; feuille de route vers la parité et au-delà
- Expressions : noms de variables non ambigus (ruff)
- Test : fonction inconnue plutôt que abs (désormais valide)
- Connexions typées : clé d'API, Basic, OAuth2 (identifiants client et autorisation par une personne)
- Étape HTTP : pagination et nouvelles tentatives (Retry-After)
- Intégrations déclaratives : 24 services, palette, modèles de connexion, documentation générée
- Transformation de données sans code, fonctions de date, assistant : étapes HTTP et transformation
- Débogage : aperçu d'expressions, données épinglées, test d'étape, comparaison et filtres d'exécutions, export CSV
- Formulaires publics : page sans connexion, plafond horaire, piège anti-robots, gestion dans Déclencheurs
- Déclencheurs : interrogation d'un service (nouveaux éléments), workflow de succès
- Déclencheurs : webhooks de fournisseurs (GitHub, GitLab, Jira, jeton) et e-mail entrant IMAP
- ruff
- Transformation : scinder un texte, découper une liste en lots
- Exécuter jusqu'à une étape (brouillon, développement) ; correction proposée ouverte dans l'assistant de l'éditeur
- Variables : valeur par environnement
- Historique des versions : comparaison détaillée (étapes, champs, liaisons) y compris avec le brouillon
- Modèles de workflows : galerie (8 modèles), modèles du workspace, export / import JSON
- Commentaires sur les étapes
- Exploitation : tableau de bord, alertes, conservation des exécutions
- Attente reprise par formulaire public
- Connexion SigV4 et intégration S3, réponses XML
- Étape Requête SQL en lecture seule (PostgreSQL)
- ruff
- Évaluations de l'assistant dans l'interface d'administration
- MCP : serveur (workflows exposés comme outils) et intégration client
- Agent IA borné : outils du catalogue, validation humaine, mode test
- Workflows as code : export/import en lot et script de synchronisation
- Boucle « Répéter tant que » bornée
- Boucle pour chaque : cadence limitée
- Sauvegarde planifiée avec rotation, modèles systemd
- Suggestions de chemins dans les champs d'expression
- Requête SQL : MySQL / MariaDB en lecture seule
- Étape Annuaire LDAP en lecture seule
- Étape Fichier SFTP (liste, lecture, écriture, suppression)
- Déclencheur : dossier SFTP surveillé
- Étape HTTP : corps formulaire et multipart texte
- OIDC testé contre un vrai Keycloak ; en-tête Host avec port non standard
- Renouvellement des jetons avec chevauchement
- SCIM 2.0 Users : provisionnement et déprovisionnement
- Images d'exécution épinglées par empreinte (--write)
- Feuille de route : état final, OpenAPI et documentation des intégrations régénérés

## v0.2.0

**Assistant IA fiable : tous les types d'étapes, contrôle et correction automatiques**

- Assistant IA de conversation dans l'éditeur de workflows
- Assistant IA de l'éditeur : création et reformulation de notes
- Éditeur : brouillons sans positions affichables, limite de demande à 6000 caractères
- Validation : étapes potentiellement ignorées, contrôles statiques des scripts, messages plus clairs
- Assistant IA : tous les types d'étapes, contrôle et correction automatiques, banc d'essai (T100-T102)

## v0.1.1

**Journal des modifications et publication automatique des releases**

- Patch note automatique à chaque export public (journal des modifications, message de commit, release GitHub)
