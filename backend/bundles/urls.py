from django.urls import path

from . import deploy_views as dv
from . import views

urlpatterns = [
    path("platform/deploy/", dv.SettingsView.as_view()),
    path("platform/deploy/targets/", dv.TargetsView.as_view()),
    path("platform/deploy/targets/<int:pk>/", dv.TargetView.as_view()),
    path("platform/deploy/targets/<int:pk>/test/", dv.TargetTestView.as_view()),
    path("workspaces/<slug:workspace>/deploy/incoming/", dv.IncomingView.as_view()),
    path("workspaces/<slug:workspace>/deploy/status/", dv.StatusView.as_view()),
    path("workspaces/<slug:workspace>/deploy/requests/", dv.RequestsView.as_view()),
    path("workspaces/<slug:workspace>/deploy/requests/<int:pk>/approve/", dv.ApproveView.as_view()),
    path("workspaces/<slug:workspace>/deploy/requests/<int:pk>/reject/", dv.RejectView.as_view()),
    path("workspaces/<slug:workspace>/deploy/targets/", dv.WorkflowTargetsView.as_view()),
    path("workspaces/<slug:workspace>/workflows/<slug:slug>/publish-to/", dv.PublishToView.as_view()),
    path("workspaces/<slug:workspace>/packages/trusted-keys/", views.TrustedKeysView.as_view()),
    path("workspaces/<slug:workspace>/packages/trusted-keys/<int:pk>/", views.TrustedKeyDeleteView.as_view()),
    path("workspaces/<slug:workspace>/packages/", views.PackageListView.as_view()),
    path("workspaces/<slug:workspace>/packages/export/", views.ExportView.as_view()),
    path("workspaces/<slug:workspace>/packages/import/", views.ImportView.as_view()),
    path(
        "workspaces/<slug:workspace>/packages/<slug:slug>/versions/<str:version>/download/",
        views.DownloadView.as_view(),
    ),
]
