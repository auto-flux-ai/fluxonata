"""Shared dashboards of a workspace (ADR 0045): widgets whose data a worker reads from a source and keeps as a bounded snapshot.

The web process never calls a source: it serves the last snapshot. A worker refreshes each widget on its own interval, once, whatever the
number of viewers (`dashboards.refresh`)."""

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone

from tenancy.models import Environment, Workspace

KINDS = ("kpi", "chart", "table")


class Dashboard(models.Model):
    workspace = models.ForeignKey(Workspace, on_delete=models.CASCADE, related_name="dashboards")
    slug = models.SlugField(max_length=64)
    name = models.CharField(max_length=120)
    description = models.CharField(max_length=500, blank=True)
    is_home = models.BooleanField(default=False)  # the one shown on the home page of the workspace
    published = models.BooleanField(
        default=True
    )  # a draft (made by an assistant, or not yet shared) is seen by editors only
    # also shown to the members whose role is « catalogue » (they hold no view right on the workspace): a choice of the publisher
    for_catalog = models.BooleanField(default=False)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    last_viewed_at = models.DateTimeField(default=timezone.now)  # an abandoned dashboard stops being refreshed

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["workspace", "slug"], name="uniq_dashboard_slug_per_workspace"),
            models.UniqueConstraint(
                fields=["workspace"], condition=Q(is_home=True), name="uniq_home_dashboard_per_workspace"
            ),
        ]
        ordering = ["name", "id"]

    def __str__(self) -> str:
        return f"{self.workspace_id}/{self.slug}"


class Widget(models.Model):
    class Kind(models.TextChoices):
        KPI = "kpi", "Indicateur"
        CHART = "chart", "Graphique"
        TABLE = "table", "Tableau"
        GAUGE = "gauge", "Jauge"
        LIST = "list", "Liste"
        TEXT = "text", "Texte"
        CLOCK = "clock", "Horloge"
        STATUS = "status", "Mosaïque d'état"

    dashboard = models.ForeignKey(Dashboard, on_delete=models.CASCADE, related_name="widgets")
    key = models.CharField(max_length=64)
    kind = models.CharField(max_length=8, choices=Kind.choices)
    title = models.CharField(max_length=120)
    source = models.JSONField(default=dict)  # {type: http|sql|workflow|metric, ...}: validated by `dashboards.schema`
    display = models.JSONField(default=dict)
    refresh_seconds = models.PositiveIntegerField(default=300)
    environment = models.CharField(max_length=8, choices=Environment.Kind.choices, default=Environment.Kind.PROD)
    layout = models.JSONField(default=dict)  # {span, height}
    position = models.PositiveSmallIntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["dashboard", "key"], name="uniq_widget_key_per_dashboard")]
        ordering = ["position", "id"]


class WidgetSnapshot(models.Model):
    """The last reading of a widget: what every viewer sees. Bounded (`refresh.MAX_SNAPSHOT_BYTES`); the error is a neutral message, never
    what the source said."""

    class Status(models.TextChoices):
        PENDING = "pending", "Jamais lu"
        RUNNING = "running", "Lecture en cours"
        OK = "ok", "À jour"
        ERROR = "error", "En erreur"

    widget = models.OneToOneField(Widget, on_delete=models.CASCADE, related_name="snapshot")
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.PENDING)
    data = models.JSONField(null=True, blank=True)
    error = models.CharField(max_length=200, blank=True)
    fetched_at = models.DateTimeField(null=True, blank=True)
    next_at = models.DateTimeField(default=timezone.now, db_index=True)
    failures = models.PositiveSmallIntegerField(default=0)
    claimed_by = models.CharField(max_length=80, blank=True)
    heartbeat_at = models.DateTimeField(null=True, blank=True)
