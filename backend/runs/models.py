import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone


class Runner(models.Model):
    """A remote execution agent (like a GitLab runner). It talks to the platform over HTTPS only, authenticates with a
    token (only its SHA-256 is stored), is shared across spaces or dedicated to some of them, and never sees the database,
    the vault key or any job it was not given."""

    class Scope(models.TextChoices):
        SHARED = "shared", "Partagé"
        DEDICATED = "dedicated", "Dédié à des espaces"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=60, unique=True)
    description = models.CharField(max_length=200, blank=True)
    scope = models.CharField(max_length=10, choices=Scope.choices, default=Scope.SHARED)
    workspaces = models.ManyToManyField("tenancy.Workspace", blank=True, related_name="runners")
    tags = models.JSONField(default=list, blank=True)
    runtimes = models.JSONField(
        default=list
    )  # which runtimes the agent is allowed to run (subset of RUNTIMES, never "ai")
    max_concurrent = models.PositiveSmallIntegerField(default=2)
    paused = models.BooleanField(default=False)
    token_hash = models.CharField(max_length=64, unique=True)
    token_prefix = models.CharField(max_length=16)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    last_contact_at = models.DateTimeField(null=True, blank=True)
    last_ip = models.GenericIPAddressField(null=True, blank=True)
    agent_version = models.CharField(max_length=40, blank=True)
    platform = models.CharField(max_length=120, blank=True)

    class Meta:
        ordering = ["name", "id"]

    def __str__(self):
        return self.name


class Execution(models.Model):
    class Status(models.TextChoices):
        QUEUED = "queued", "En attente"
        RUNNING = "running", "En cours"
        SUCCEEDED = "succeeded", "Réussie"
        FAILED = "failed", "Échouée"
        CANCELLED = "cancelled", "Annulée"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey("tenancy.Workspace", on_delete=models.CASCADE, related_name="executions")
    environment = models.ForeignKey("tenancy.Environment", on_delete=models.PROTECT, related_name="+")
    action_version = models.ForeignKey("catalog.ActionVersion", on_delete=models.PROTECT, related_name="+")
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    inputs = models.JSONField()
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.QUEUED, db_index=True)
    result = models.JSONField(null=True, blank=True)
    error = models.JSONField(null=True, blank=True)  # {"code", "message", "next_step"}
    idempotency_key = models.CharField(max_length=128, null=True, blank=True)
    step_run = models.ForeignKey(
        "runs.StepRun", null=True, blank=True, on_delete=models.CASCADE, related_name="executions"
    )
    priority = models.IntegerField(default=0)
    cancel_requested = models.BooleanField(default=False)
    connections = models.JSONField(default=dict, blank=True)  # slot -> connection name
    limits = models.JSONField(null=True, blank=True)  # per-execution override of the version limits (script tasks)
    # Valeurs de secret remises au runner distant, chiffrées au prêt et lues à la fin : la liste de masquage est figée à l'attribution (audit Z4-F02)
    mask_blob = models.TextField(blank=True, default="", db_default="")
    # Execution-level lease/fencing (the Postgres rows are the source of truth, no broker in P1)
    attempt_count = models.PositiveIntegerField(default=0)  # also the fencing token of the live attempt
    lease_expires_at = models.DateTimeField(null=True, blank=True, db_index=True)
    worker_id = models.CharField(max_length=80, blank=True)
    runner = models.ForeignKey("Runner", null=True, blank=True, on_delete=models.SET_NULL, related_name="executions")
    # Runner imposé par le workflow (ou hérité de son parent) : seul CE runner peut prendre l'exécution, ni un worker intégré, ni un autre runner.
    # `pinned` reste vrai si le runner est supprimé : l'exécution n'est alors jamais reprise par un autre (elle échoue, voir `services.fail_pinned`).
    pinned_runner = models.ForeignKey("Runner", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    pinned = models.BooleanField(default=False, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["workspace", "idempotency_key"],
                name="uniq_exec_idempotency",
                condition=models.Q(idempotency_key__isnull=False),
            )
        ]


class Attempt(models.Model):
    class Status(models.TextChoices):
        RUNNING = "running", "En cours"
        SUCCEEDED = "succeeded", "Réussie"
        FAILED = "failed", "Échouée"
        LOST = "lost", "Perdue (lease expirée)"

    execution = models.ForeignKey(Execution, on_delete=models.CASCADE, related_name="attempts")
    number = models.PositiveIntegerField()
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.RUNNING)
    worker_id = models.CharField(max_length=80)
    started_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    exit_code = models.IntegerField(null=True, blank=True)
    logs = models.TextField(blank=True)  # separate from the result

    class Meta:
        constraints = [models.UniqueConstraint(fields=["execution", "number"], name="uniq_attempt_number")]
        ordering = ["number"]


class ExecutionEvent(models.Model):
    """Ordered per-execution event stream; `seq` is the catch-up cursor."""

    execution = models.ForeignKey(Execution, on_delete=models.CASCADE, related_name="events")
    seq = models.PositiveIntegerField()
    type = models.CharField(max_length=40)
    message = models.CharField(max_length=300)
    data = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["execution", "seq"], name="uniq_event_seq")]
        ordering = ["seq"]


class WorkflowRun(models.Model):
    class Status(models.TextChoices):
        QUEUED = (
            "queued",
            "En attente",
        )  # workflow séquentiel : attend la fin du lancement précédent (voir runs.queueing)
        RUNNING = "running", "En cours"
        COMPENSATING = "compensating", "Compensation en cours"
        SUCCEEDED = "succeeded", "Réussie"
        FAILED = "failed", "Échouée"
        CANCELLED = "cancelled", "Annulée"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey("tenancy.Workspace", on_delete=models.CASCADE, related_name="workflow_runs")
    environment = models.ForeignKey("tenancy.Environment", on_delete=models.PROTECT, related_name="+")
    workflow_version = models.ForeignKey("workflows.WorkflowVersion", on_delete=models.PROTECT, related_name="+")
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    inputs = models.JSONField()
    # Frozen at launch: later catalog/workflow changes never affect a running instance.
    definition = models.JSONField()
    status = models.CharField(max_length=14, choices=Status.choices, default=Status.RUNNING, db_index=True)
    outputs = models.JSONField(null=True, blank=True)
    error = models.JSONField(null=True, blank=True)
    parent_step = models.ForeignKey(
        "runs.StepRun", null=True, blank=True, on_delete=models.CASCADE, related_name="child_runs"
    )
    child_index = models.IntegerField(null=True, blank=True)
    priority = models.IntegerField(default=0)
    cancel_requested = models.BooleanField(default=False)
    # Quand l'orchestrateur doit repasser sur ce run (AR4.4). NULL = tout de suite. Calculé à la fin de chaque `advance`, ramené à « maintenant » par les
    # événements externes (approbation, annulation, reprise, fin d'exécution) ; un filet de sécurité borne le retard d'un événement oublié.
    next_check_at = models.DateTimeField(null=True, blank=True, db_index=True)
    idempotency_key = models.CharField(max_length=128, null=True, blank=True)
    callback_url = models.CharField(max_length=500, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["workspace", "idempotency_key"],
                name="uniq_run_idempotency",
                condition=models.Q(idempotency_key__isnull=False),
            )
        ]


class StepRun(models.Model):
    class Status(models.TextChoices):
        RUNNING = "running", "En cours"
        RETRY_WAIT = "retry_wait", "Nouvelle tentative programmée"
        WAITING = "waiting", "En attente"
        UNCERTAIN = "uncertain", "Issue incertaine : décision requise"
        SUCCEEDED = "succeeded", "Réussie"
        FAILED = "failed", "Échouée"
        SKIPPED = "skipped", "Ignorée"
        CANCELLED = "cancelled", "Annulée"

    TERMINAL = ("succeeded", "failed", "skipped", "cancelled")

    run = models.ForeignKey(WorkflowRun, on_delete=models.CASCADE, related_name="steps")
    node_id = models.CharField(max_length=64)
    node_type = models.CharField(max_length=20)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.RUNNING)
    attempt = models.PositiveIntegerField(default=0)
    output = models.JSONField(null=True, blank=True)
    error = models.JSONField(null=True, blank=True)
    available_at = models.DateTimeField(null=True, blank=True)
    resume_payload = models.JSONField(null=True, blank=True)  # body received by a wait that resumes on an HTTP call
    agent_state = models.JSONField(null=True, blank=True)  # state of an « agent » step (phase, iteration, steps taken…)
    http_job = models.JSONField(
        null=True, blank=True
    )  # request of an « http » step: state queued|running|done + outcome
    started_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    seq = models.PositiveIntegerField(default=0)  # completion order (used for reverse compensation)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["run", "node_id"], name="uniq_step_per_run")]


class FormInteraction(models.Model):
    """A question put to the person who launched a run, by a « Formulaire » step: the form (a frozen copy of its definition), what was prefilled,
    and the answers. A step can ask again (the person went back, or the workflow loops): each time is a new `turn`. Going back marks the
    interactions it undoes `superseded` instead of deleting them: what was answered stays readable, and prefills the question when it is asked again."""

    class Status(models.TextChoices):
        PENDING = "pending", "En attente de réponse"
        ANSWERED = "answered", "Répondue"
        SUPERSEDED = "superseded", "Remplacée (retour en arrière)"

    run = models.ForeignKey(WorkflowRun, on_delete=models.CASCADE, related_name="interactions")
    step_run = models.ForeignKey(StepRun, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    node_id = models.CharField(max_length=64)
    turn = models.PositiveIntegerField()
    title = models.CharField(max_length=200, blank=True)
    intro = models.TextField(blank=True)
    definition = models.JSONField()
    prefill = models.JSONField(default=dict, blank=True)
    answers = models.JSONField(null=True, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING, db_index=True)
    answered_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    answered_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["run", "turn"], name="uniq_interaction_turn")]
        ordering = ["turn"]


class RunEvent(models.Model):
    run = models.ForeignKey(WorkflowRun, on_delete=models.CASCADE, related_name="events")
    seq = models.PositiveIntegerField()
    type = models.CharField(max_length=40)
    node_id = models.CharField(max_length=64, blank=True)
    message = models.CharField(max_length=300)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["run", "seq"], name="uniq_runevent_seq")]
        ordering = ["seq"]


class Approval(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "En attente"
        APPROVED = "approved", "Approuvée"
        REJECTED = "rejected", "Refusée"

    step_run = models.OneToOneField(StepRun, on_delete=models.CASCADE, related_name="approval")
    workspace = models.ForeignKey("tenancy.Workspace", on_delete=models.CASCADE, related_name="approvals")
    title = models.CharField(max_length=200)
    instructions = models.TextField(blank=True)
    subject = models.CharField(max_length=200, blank=True)  # the object of the request
    body = models.TextField(blank=True)  # the request itself, written in Markdown
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING, db_index=True)
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    comment = models.CharField(max_length=500, blank=True)
    allow_self_approval = models.BooleanField(default=False)
    # Groupe d'approbation du workflow au moment de la demande : seuls ses membres (ayant un rôle qui permet d'approuver) décident.
    # Vide pour les demandes d'avant les groupes. `group_name` garde le nom si le groupe est supprimé : personne ne décide alors.
    group = models.ForeignKey(
        "tenancy.UserGroup", null=True, blank=True, on_delete=models.SET_NULL, related_name="approvals"
    )
    group_name = models.CharField(max_length=80, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    decided_at = models.DateTimeField(null=True, blank=True)


class MailOutbox(models.Model):
    """File d'envoi des e-mails de la plateforme (notifications d'approbation, essai d'envoi) : jamais envoyés par le processus web,
    repris avec attente croissante, le serveur SMTP étant celui de `tenancy.MailSettings`."""

    class Status(models.TextChoices):
        PENDING = "pending", "À envoyer"
        SENT = "sent", "Envoyé"
        FAILED = "failed", "Échec"

    kind = models.CharField(max_length=12, default="approval")  # approval | test
    approval = models.ForeignKey(Approval, null=True, blank=True, on_delete=models.SET_NULL, related_name="mails")
    to_address = models.CharField(max_length=254)
    subject = models.CharField(max_length=200)
    body = models.TextField()  # texte brut
    html = models.TextField(blank=True, default="")  # version mise en forme (rendue au moment de la demande)
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.PENDING, db_index=True)
    attempts = models.PositiveSmallIntegerField(default=0)
    next_attempt_at = models.DateTimeField(default=timezone.now)
    last_error = models.CharField(max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    sent_at = models.DateTimeField(null=True, blank=True)


class Artifact(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey("tenancy.Workspace", on_delete=models.CASCADE, related_name="artifacts")
    execution = models.ForeignKey(Execution, null=True, on_delete=models.CASCADE, related_name="artifacts")
    name = models.CharField(max_length=120)
    content_type = models.CharField(max_length=100)
    size = models.PositiveIntegerField()
    sha256 = models.CharField(max_length=64)
    storage_key = models.CharField(max_length=200, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)


class RunFile(models.Model):
    """A file (any bytes) produced or read by a step of a run: kept in PostgreSQL with the run, deleted with it (retention).
    Steps exchange it by reference (`{"file_id": …}`); the content never travels in step outputs."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey("tenancy.Workspace", on_delete=models.CASCADE, related_name="run_files")
    run = models.ForeignKey(WorkflowRun, on_delete=models.CASCADE, related_name="files")
    step_id = models.CharField(max_length=100, blank=True)
    name = models.CharField(max_length=120)
    content_type = models.CharField(max_length=100, default="application/octet-stream")
    size = models.PositiveIntegerField()
    sha256 = models.CharField(max_length=64)
    data = models.BinaryField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "id"]


class RunCookieJar(models.Model):
    """The cookies an HTTP step received (`cookie_jar: "run"`), kept ENCRYPTED, for ONE run and ONE connection, so that the
    next steps of the run (on any worker) send them back. Never readable by a workflow; deleted when the run ends
    (`runs.cookie_store`), and with the run. Nothing but ciphertext is stored here (ADR 0046)."""

    PURPOSE = "run-cookie-jar"

    run = models.ForeignKey(WorkflowRun, on_delete=models.CASCADE, related_name="cookie_jars")
    connection = models.CharField(max_length=120)
    name = models.CharField(max_length=32, blank=True, default="")  # « run:<name> » : a jar of its own (default: none)
    ciphertext = models.TextField(blank=True)
    key_id = models.CharField(max_length=16, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True, db_index=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["run", "connection", "name"], name="runs_one_cookie_jar_per_name")
        ]


class CallbackDelivery(models.Model):
    """Transactional outbox for outbound run-completion callbacks (retries with backoff, SSRF-checked)."""

    class Status(models.TextChoices):
        PENDING = "pending", "À envoyer"
        DELIVERED = "delivered", "Remis"
        FAILED = "failed", "Abandonné"

    run = models.ForeignKey(WorkflowRun, on_delete=models.CASCADE, related_name="callbacks")
    url = models.CharField(max_length=500)
    payload = models.JSONField()
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING, db_index=True)
    attempts = models.PositiveIntegerField(default=0)
    next_attempt_at = models.DateTimeField(db_index=True)
    last_error = models.CharField(max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)


class AlertRule(models.Model):
    """Tells someone (a chat webhook, a monitoring endpoint) when runs fail. The destination address is a secret: it is
    stored encrypted and never returned (only its host is shown)."""

    class Event(models.TextChoices):
        RUN_FAILED = "run_failed", "Une exécution échoue"
        FAILURE_RATE = "failure_rate", "Le taux d'échec dépasse un seuil"

    workspace = models.ForeignKey("tenancy.Workspace", on_delete=models.CASCADE, related_name="alert_rules")
    name = models.CharField(max_length=120)
    event = models.CharField(max_length=14, choices=Event.choices)
    enabled = models.BooleanField(default=True)
    environment = models.CharField(max_length=4, blank=True)  # dev | test | prod | "" (any)
    workflow = models.ForeignKey(
        "workflows.Workflow", null=True, blank=True, on_delete=models.CASCADE, related_name="+"
    )
    threshold_percent = models.PositiveIntegerField(default=30)
    min_runs = models.PositiveIntegerField(default=10)
    window_minutes = models.PositiveIntegerField(default=60)
    cooldown_minutes = models.PositiveIntegerField(default=60)
    format = models.CharField(max_length=5, default="slack")  # slack ({"text": …}) | json (full facts)
    url_ciphertext = models.TextField()
    key_id = models.CharField(max_length=16)
    url_host = models.CharField(max_length=200, blank=True)
    last_fired_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    def _purpose(self) -> str:
        return f"alert:{self.workspace_id}"

    def set_url(self, url: str) -> None:
        from vault import crypto

        self.key_id, self.url_ciphertext = crypto.encrypt(url, self._purpose())

    def reveal_url(self) -> str:
        from vault import crypto

        return crypto.decrypt(self.url_ciphertext, self._purpose())


class AlertDelivery(models.Model):
    """Outbox of alerts (retried with backoff, SSRF-checked at send time)."""

    rule = models.ForeignKey(AlertRule, on_delete=models.CASCADE, related_name="deliveries")
    payload = models.JSONField()
    status = models.CharField(max_length=10, default="pending", db_index=True)  # pending | delivered | failed
    attempts = models.PositiveIntegerField(default=0)
    next_attempt_at = models.DateTimeField(db_index=True)
    last_error = models.CharField(max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)


class ServiceInstance(models.Model):
    """Registry of running processes (workers, orchestrator), updated by their own heartbeat."""

    kind = models.CharField(max_length=20)  # worker | orchestrator
    name = models.CharField(max_length=120, unique=True)
    hostname = models.CharField(max_length=120, blank=True)
    pid = models.PositiveIntegerField(default=0)
    started_at = models.DateTimeField(auto_now_add=True)
    last_seen_at = models.DateTimeField(db_index=True)
    info = models.JSONField(default=dict, blank=True)


class CacheEntry(models.Model):
    """Entrée du cache nommé d'un espace (ADR 0032) : une valeur JSON sous une clé, par espace et par environnement.

    Un test ou une recette n'écrit donc jamais dans le cache de la production. Écriture explicite seulement (nœud « Cache ») ;
    `version` augmente à chaque écriture et sert de preuve de ce qu'une exécution a lu."""

    workspace = models.ForeignKey("tenancy.Workspace", on_delete=models.CASCADE, related_name="cache_entries")
    environment = models.ForeignKey("tenancy.Environment", on_delete=models.CASCADE, related_name="+")
    key = models.CharField(max_length=120)
    value = models.JSONField(null=True)
    version = models.PositiveIntegerField(default=1)
    size_bytes = models.PositiveIntegerField(default=0)
    expires_at = models.DateTimeField(null=True, blank=True)
    sensitive = models.BooleanField(
        default=False
    )  # valeur visible seulement des administrateurs de l'espace dans l'API et la page (lot 3)
    written_by_workflow = models.CharField(max_length=80, blank=True)
    written_by_run = models.ForeignKey(
        "runs.WorkflowRun", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField()

    class Meta:
        ordering = ["key"]
        constraints = [models.UniqueConstraint(fields=["workspace", "environment", "key"], name="uniq_cache_entry_key")]


class CacheBuild(models.Model):
    """Verrou de reconstruction d'une clé du cache (ADR 0032, lot 3) : le workflow producteur lancé par un lecteur dont la valeur manquait.

    Un second lecteur qui trouve la valeur absente pendant que `run` est actif attend ce même lancement au lieu d'en démarrer un autre.
    La ligne n'est jamais « libérée » : un lancement terminé (ou disparu) ne retient plus rien."""

    workspace = models.ForeignKey("tenancy.Workspace", on_delete=models.CASCADE, related_name="+")
    environment = models.ForeignKey("tenancy.Environment", on_delete=models.CASCADE, related_name="+")
    key = models.CharField(max_length=120)
    run = models.ForeignKey("runs.WorkflowRun", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    started_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["workspace", "environment", "key"], name="uniq_cache_build_key")]


class ScheduledLaunch(models.Model):
    """Lancement d'un workflow **programmé** à une date et une heure (nœud « Programmer », ADR 0034). Créé par une étape, exécuté plus tard par
    l'orchestrateur (`runs.scheduled_launch.fire_due`) ; indépendant du run qui l'a programmé, qui peut déjà être terminé."""

    class Status(models.TextChoices):
        PENDING = "pending", "Programmé"
        FIRED = "fired", "Lancé"
        CANCELLED = "cancelled", "Annulé"
        REFUSED = "refused", "Refusé"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey("tenancy.Workspace", on_delete=models.CASCADE, related_name="scheduled_launches")
    environment = models.ForeignKey("tenancy.Environment", on_delete=models.CASCADE, related_name="+")
    workflow = models.ForeignKey("workflows.Workflow", on_delete=models.CASCADE, related_name="scheduled_launches")
    version = models.CharField(
        max_length=40, default="latest"
    )  # « latest » : la version publiée la plus récente à l'heure dite
    inputs = models.JSONField(default=dict)
    run_at = models.DateTimeField(db_index=True)
    timezone = models.CharField(max_length=64, default="Europe/Paris")  # pour l'affichage seulement : run_at est en UTC
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING, db_index=True)
    note = models.CharField(max_length=300, blank=True)
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    source_run = models.ForeignKey(WorkflowRun, null=True, on_delete=models.SET_NULL, related_name="scheduled_launches")
    source_node = models.CharField(max_length=64, blank=True)
    fired_run = models.ForeignKey(WorkflowRun, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    fired_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["run_at", "created_at"]
        constraints = [
            # une étape rejouée (reprise après une panne entre la création et la fin de l'étape) ne programme jamais deux fois
            models.UniqueConstraint(
                fields=["source_run", "source_node"],
                name="uniq_launch_per_step",
                condition=models.Q(source_run__isnull=False),
            )
        ]
        indexes = [models.Index(fields=["status", "run_at"], name="launch_due_idx")]


class RunRequest(models.Model):
    """Demande de lancement déposée par un ASSISTANT externe (MCP de conception, ADR 0025 amendement du 2026-11-26).

    L'assistant ne lance jamais : il dépose cette demande (workflow, version, environnement dev ou recette, entrées) ; une PERSONNE connectée
    la confirme ou la refuse dans l'interface. Seule la confirmation crée le run, au nom de la personne qui confirme. Une demande expire."""

    class Status(models.TextChoices):
        PENDING = "pending", "En attente de confirmation"
        LAUNCHED = "launched", "Confirmée et lancée"
        REFUSED = "refused", "Refusée"
        EXPIRED = "expired", "Expirée"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey("tenancy.Workspace", on_delete=models.CASCADE, related_name="run_requests")
    workflow_version = models.ForeignKey("workflows.WorkflowVersion", on_delete=models.CASCADE, related_name="+")
    environment = models.ForeignKey("tenancy.Environment", on_delete=models.CASCADE, related_name="+")
    inputs = models.JSONField(default=dict)
    reason = models.CharField(
        max_length=300, blank=True
    )  # pourquoi l'assistant demande ce lancement (montré à la personne)
    client = models.CharField(max_length=120, blank=True)  # client MCP annoncé
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING, db_index=True)
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    expires_at = models.DateTimeField()
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    decided_at = models.DateTimeField(null=True, blank=True)
    comment = models.CharField(max_length=300, blank=True)
    run = models.ForeignKey(WorkflowRun, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]


DEFAULT_MAIL_SUBJECT = "Approbation demandée : {titre}"
DEFAULT_MAIL_BODY = (
    "Bonjour,\n\n"
    "**{demandeur}** demande votre approbation pour le workflow « {workflow} » ({environnement}).\n\n"
    "## {titre}\n\n{objet}\n\n"
    "{message}\n\n"
    "---\n\n"
    "Cette demande est réservée au groupe « {groupe} ». Connectez-vous à Fluxonata, rubrique Approbations, pour la décider."
)


class MailSettings(models.Model):
    """Envoi d'e-mails de la plateforme (notifications des approbateurs) : un seul serveur SMTP pour toute l'installation,
    réglé par un administrateur de la plateforme. Une seule ligne (pk=1). Le mot de passe est chiffré comme tout secret."""

    enabled = models.BooleanField(default=False)
    host = models.CharField(max_length=200, blank=True)
    port = models.PositiveIntegerField(default=587)
    tls = models.CharField(max_length=8, default="starttls")  # ssl (465) | starttls (587)
    username = models.CharField(max_length=200, blank=True)
    secret_ciphertext = models.TextField(blank=True)
    key_id = models.CharField(max_length=16, blank=True)
    from_address = models.CharField(max_length=254, blank=True)
    from_name = models.CharField(max_length=100, blank=True)
    subject_template = models.CharField(max_length=200, default=DEFAULT_MAIL_SUBJECT)
    body_template = models.TextField(default=DEFAULT_MAIL_BODY)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    updated_at = models.DateTimeField(auto_now=True)

    PURPOSE = "platform-mail"

    @classmethod
    def get(cls) -> "MailSettings":
        return cls.objects.get_or_create(pk=1)[0]

    def set_secret(self, value: str) -> None:
        from vault import crypto

        self.key_id, self.secret_ciphertext = crypto.encrypt(value, self.PURPOSE)

    def reveal_secret(self) -> str:
        from vault import crypto

        return crypto.decrypt(self.secret_ciphertext, self.PURPOSE) if self.secret_ciphertext else ""

    @property
    def configured(self) -> bool:
        return bool(self.host and self.from_address and self.username and self.secret_ciphertext)
