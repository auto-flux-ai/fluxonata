from django.urls import path

from . import views

urlpatterns = [
    path("workspaces/<slug:workspace>/dashboards/", views.DashboardListCreateView.as_view()),
    path("workspaces/<slug:workspace>/dashboards/home/", views.DashboardHomeView.as_view()),
    path("workspaces/<slug:workspace>/dashboards/preview/", views.WidgetPreviewView.as_view()),
    path("workspaces/<slug:workspace>/dashboards/<slug:slug>/", views.DashboardDetailView.as_view()),
    path(
        "workspaces/<slug:workspace>/dashboards/<slug:slug>/widgets/<slug:key>/refresh/",
        views.WidgetRefreshView.as_view(),
    ),
]
