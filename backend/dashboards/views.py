"""API of the dashboards: shared by the workspace (everyone who may view sees them), edited by whoever may publish.

The web process serves snapshots and never calls a source; a worker refreshes (`dashboards.refresh`)."""

import re
from datetime import timedelta

from django.db import IntegrityError, transaction
from django.http import Http404
from django.utils import timezone
from django.utils.text import slugify
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied, Throttled
from rest_framework.response import Response
from rest_framework.views import APIView

from audit.models import record
from core.dberrors import unique_violation
from fluxonata.schema import AnyObject
from tenancy.permissions import CATALOG, EDIT, PUBLISH, VIEW, get_workspace, has_perm

from . import schema, sources
from .models import Dashboard, Widget, WidgetSnapshot

MIN_MANUAL_REFRESH = timedelta(seconds=30)
VIEW_TOUCH = timedelta(minutes=5)


def nest(problems: dict[str, str]) -> dict:
    """`widgets.3.source.path` -> {widgets: {"3": {"source.path": message}}}: the shape the editor reads."""
    out: dict = {}
    for key, msg in problems.items():
        m = re.match(r"^widgets\.(\d+)(?:\.(.+))?$", key)
        if m:
            out.setdefault("widgets", {}).setdefault(m.group(1), {})[m.group(2) or "widget"] = msg
        else:
            out[key] = msg
    return out


def snapshot_of(widget: Widget) -> dict:
    snap = getattr(widget, "snapshot", None)
    if snap is None:
        return {"status": "pending", "data": None, "fetched_at": None, "error": "", "stale": False}
    status = snap.status
    if status == WidgetSnapshot.Status.RUNNING:  # being read again: what is shown is the previous reading
        status = "error" if snap.failures else ("ok" if snap.data is not None else "pending")
    overdue = snap.fetched_at is not None and timezone.now() - snap.fetched_at > timedelta(
        seconds=widget.refresh_seconds * 3
    )
    return {
        "status": status,
        "data": snap.data,
        "fetched_at": snap.fetched_at,
        "error": snap.error,
        "stale": bool(overdue or (snap.failures and snap.data is not None)),
    }


def widget_json(w: Widget, layout: dict | None = None) -> dict:
    return {
        "key": w.key,
        "kind": w.kind,
        "title": w.title,
        "source": w.source,
        "display": w.display,
        "refresh_seconds": w.refresh_seconds,
        "environment": w.environment,
        "layout": layout or w.layout,
        "snapshot": snapshot_of(w),
    }


def dashboard_json(d: Dashboard, user) -> dict:
    widgets = list(d.widgets.select_related("snapshot").order_by("position", "id"))
    placed, _ = schema.arrange([w.layout for w in widgets])  # d'anciens widgets {span, height} sont placés à la lecture
    return {
        "slug": d.slug,
        "name": d.name,
        "description": d.description,
        "is_home": d.is_home,
        "published": d.published,
        "for_catalog": d.for_catalog,
        "widgets": [widget_json(w, lay) for w, lay in zip(widgets, placed, strict=True)],
        "can_edit": has_perm(user, d.workspace, PUBLISH),
        "updated_at": d.updated_at,
    }


def tiles_of(d: Dashboard) -> list[dict]:
    """The layout of a dashboard in miniature (for the list): where each widget sits and of what kind."""
    widgets = sorted(d.widgets.all(), key=lambda w: (w.position, w.id))
    placed, _ = schema.arrange([w.layout for w in widgets])
    return [{"kind": w.kind, **lay} for w, lay in zip(widgets, placed, strict=True)]


def touch_viewed(d: Dashboard) -> None:
    """An opened dashboard is worth refreshing; a long-unopened one is not (the readings resume on the next opening)."""
    if timezone.now() - d.last_viewed_at > VIEW_TOUCH:
        Dashboard.objects.filter(pk=d.pk).update(last_viewed_at=timezone.now())


def visible(qs, user, ws):
    """A draft is seen by whoever may edit (the assistants' and the designers' work in progress); the published ones, by every member.
    A member whose role is « catalogue » (no view right) sees only the published dashboards their publisher opened to the catalogue."""
    if has_perm(user, ws, EDIT):
        return qs
    if not has_perm(user, ws, VIEW):
        return qs.filter(published=True, for_catalog=True)
    return qs.filter(published=True)


def reader_workspace(user, workspace: str):
    """The workspace for someone who reads dashboards: the members who may view, or those of the catalogue role (see `visible`)."""
    try:
        return get_workspace(user, workspace, VIEW)
    except PermissionDenied:
        return get_workspace(user, workspace, CATALOG)


def _get(request, workspace, slug, perm=VIEW):
    ws = reader_workspace(request.user, workspace) if perm == VIEW else get_workspace(request.user, workspace, perm)
    d = visible(Dashboard.objects.select_related("workspace").filter(workspace=ws, slug=slug), request.user, ws).first()
    if d is None:
        raise Http404()
    return ws, d


def _unique_slug(ws, name: str) -> str:
    base = slugify(name)[:56] or "tableau"
    taken = set(Dashboard.objects.filter(workspace=ws, slug__startswith=base).values_list("slug", flat=True))
    slug, n = base, 2
    while slug in taken:
        slug, n = f"{base}-{n}", n + 1
    return slug


class DashboardListCreateView(APIView):
    serializer_class = AnyObject

    @extend_schema(operation_id="workspaces_dashboards_list")
    def get(self, request, workspace):
        ws = reader_workspace(request.user, workspace)
        rows = visible(Dashboard.objects.filter(workspace=ws), request.user, ws).prefetch_related("widgets")
        return Response(
            {
                "results": [
                    {
                        "slug": d.slug,
                        "name": d.name,
                        "description": d.description,
                        "is_home": d.is_home,
                        "published": d.published,
                        "for_catalog": d.for_catalog,
                        "widgets_count": len(d.widgets.all()),
                        "tiles": tiles_of(d),
                        "updated_at": d.updated_at,
                    }
                    for d in rows
                ]
            }
        )

    def post(self, request, workspace):
        ws = get_workspace(request.user, workspace, PUBLISH)
        data = request.data if isinstance(request.data, dict) else {}
        name, desc = data.get("name"), data.get("description", "")
        if not (isinstance(name, str) and name.strip() and len(name) <= 120) or not (
            isinstance(desc, str) and len(desc) <= 500
        ):
            raise serializers.ValidationError({"name": "Un nom de 120 caractères au plus."})
        if Dashboard.objects.filter(workspace=ws).count() >= schema.MAX_DASHBOARDS:
            raise serializers.ValidationError({"name": f"{schema.MAX_DASHBOARDS} tableaux de bord au plus par espace."})
        for _ in range(
            3
        ):  # two simultaneous creations may pick the same slug: the database decides, the loser tries the next
            try:
                with transaction.atomic():
                    d = Dashboard.objects.create(
                        workspace=ws,
                        slug=_unique_slug(ws, name),
                        name=name.strip(),
                        description=desc,
                        created_by=request.user,
                        updated_by=request.user,
                    )
                break
            except IntegrityError as exc:
                if unique_violation(exc) is None:
                    raise
        else:
            raise serializers.ValidationError({"name": "Création simultanée : réessayez."})
        record("dashboard.created", actor=request.user, workspace=ws, target=d, slug=d.slug)
        return Response(dashboard_json(d, request.user), status=201)


class DashboardHomeView(APIView):
    serializer_class = AnyObject

    def get(self, request, workspace):
        ws = get_workspace(request.user, workspace, VIEW)
        d = Dashboard.objects.select_related("workspace").filter(workspace=ws, is_home=True, published=True).first()
        if d is None:
            return Response({"dashboard": None})
        touch_viewed(d)
        return Response({"dashboard": dashboard_json(d, request.user)})


class DashboardDetailView(APIView):
    serializer_class = AnyObject

    def get(self, request, workspace, slug):
        _, d = _get(request, workspace, slug)
        touch_viewed(d)
        return Response(dashboard_json(d, request.user))

    def put(self, request, workspace, slug):
        ws, d = _get(request, workspace, slug, PUBLISH)
        raw = (
            {
                **request.data,
                "published": request.data.get("published", d.published),
                "for_catalog": request.data.get("for_catalog", d.for_catalog),
            }
            if isinstance(request.data, dict)
            else request.data
        )
        clean, problems = schema.check_dashboard(
            raw
        )  # without the field, the dashboard stays as it is (a draft is never published by a save)
        if not problems:
            problems = schema.check_references(ws, request.user, clean["widgets"])
        if problems:
            raise serializers.ValidationError(nest(problems))
        was_published = d.published
        try:
            with transaction.atomic():
                d = Dashboard.objects.select_for_update().get(pk=d.pk)
                _save(d, clean, request.user)
        except IntegrityError as exc:
            if unique_violation(exc) is None:
                raise
            raise serializers.ValidationError(
                {"is_home": "Un autre tableau vient d'être choisi pour l'accueil."}
            ) from None
        record(
            "dashboard.updated", actor=request.user, workspace=ws, target=d, slug=d.slug, widgets=len(clean["widgets"])
        )
        if clean["published"] != was_published:
            record(
                "dashboard.published" if clean["published"] else "dashboard.unpublished",
                actor=request.user,
                workspace=ws,
                target=d,
                slug=d.slug,
            )
        return Response(dashboard_json(Dashboard.objects.select_related("workspace").get(pk=d.pk), request.user))

    def delete(self, request, workspace, slug):
        ws, d = _get(request, workspace, slug, PUBLISH)
        record("dashboard.deleted", actor=request.user, workspace=ws, target=d, slug=d.slug)
        d.delete()
        return Response(status=204)


def _save(d: Dashboard, clean: dict, user) -> None:
    """Replaces the whole definition: widgets are matched by key (kept, changed, created, removed). A widget whose source, kind or
    environment changed starts a new reading: the old data would be about something else."""
    if clean["is_home"]:
        Dashboard.objects.filter(workspace=d.workspace, is_home=True).exclude(pk=d.pk).update(is_home=False)
    d.name, d.description, d.is_home, d.published, d.for_catalog = (
        clean["name"],
        clean["description"],
        clean["is_home"],
        clean["published"],
        clean["for_catalog"],
    )
    d.updated_by = user
    d.save()
    existing = {w.key: w for w in d.widgets.select_related("snapshot")}
    kept = set()
    for position, raw in enumerate(clean["widgets"]):
        fields = {
            "kind": raw["kind"],
            "title": raw["title"].strip(),
            "source": raw["source"],
            "display": raw.get("display", {}),
            "refresh_seconds": raw.get("refresh_seconds", 300),
            "environment": raw.get("environment", "prod"),
            "layout": raw.get("layout") or {"x": 0, "y": 0, "w": 6, "h": 4},
            "position": position,
        }
        w = existing.get(raw["key"])
        kept.add(raw["key"])
        if w is None:
            w = Widget.objects.create(dashboard=d, key=raw["key"], **fields)
            WidgetSnapshot.objects.create(widget=w)
            continue
        rewired = (w.kind, w.source, w.environment) != (fields["kind"], fields["source"], fields["environment"])
        reshaped = w.display != fields["display"]
        for name, value in fields.items():
            setattr(w, name, value)
        w.save()
        if rewired or reshaped or w.refresh_seconds != fields["refresh_seconds"]:
            snap = getattr(w, "snapshot", None) or WidgetSnapshot(widget=w)
            if rewired or reshaped:
                snap.data, snap.fetched_at, snap.error, snap.failures = None, None, "", 0
                snap.status = WidgetSnapshot.Status.PENDING
            snap.next_at = timezone.now()
            snap.save()
    d.widgets.exclude(key__in=kept).delete()
    now = timezone.now()  # a text or a clock reads nothing: it is « ready » from the start and never claimed
    WidgetSnapshot.objects.filter(widget__dashboard=d, widget__source__type="static").update(
        status=WidgetSnapshot.Status.OK,
        data={},
        error="",
        failures=0,
        fetched_at=now,
        next_at=now + timedelta(days=3650),
    )


class WidgetRefreshView(APIView):
    """Asks for a new reading now (any viewer): the worker does it, at most once in 30 seconds per widget."""

    serializer_class = AnyObject

    def post(self, request, workspace, slug, key):
        _, d = _get(request, workspace, slug)
        w = d.widgets.select_related("snapshot").filter(key=key).first()
        if w is None:
            raise Http404()
        snap = w.snapshot
        if snap.fetched_at is not None and timezone.now() - snap.fetched_at < MIN_MANUAL_REFRESH:
            raise Throttled(detail="Ce widget vient d'être lu : réessayez dans un instant.")
        touch_viewed(d)
        WidgetSnapshot.objects.filter(pk=snap.pk).update(next_at=timezone.now())
        return Response({"status": "queued"}, status=202)


class PreviewSerializer(serializers.Serializer):
    kind = serializers.ChoiceField(choices=list(schema.KINDS))
    source = serializers.JSONField()
    display = serializers.JSONField(required=False, default=dict)
    sample = serializers.JSONField(required=False, default=None, allow_null=True)


class WidgetPreviewView(APIView):
    """What a widget would show for a sample result pasted by its designer: no call to any source (an internal indicator is computed)."""

    serializer_class = PreviewSerializer

    def post(self, request, workspace):
        ws = get_workspace(request.user, workspace, PUBLISH)
        ser = PreviewSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        kind, source, display, sample = (ser.validated_data[k] for k in ("kind", "source", "display", "sample"))
        if len(str(sample)) > sources.MAX_SNAPSHOT_BYTES * 2:
            raise serializers.ValidationError({"sample": "Trop volumineux."})
        problems = schema.check_widget(
            {"key": "essai", "kind": kind, "title": "Essai", "source": source, "display": display}, "widget"
        )
        if problems:
            return Response({"problems": {k.removeprefix("widget."): v for k, v in problems.items()}})
        try:
            if source["type"] == "metric":
                probe = Widget(source=source, environment="prod", display=display, kind=kind)
                sample = sources.metric(ws, probe, request.user)
            return Response({"data": sources.check_size(sources.shape(kind, display, source, sample))})
        except sources.SourceError as exc:
            return Response({"problem": sources.message(exc.code)})
