from django.urls import path

from . import forms, polls, streams_api, views

urlpatterns = [
    path("workspaces/<slug:workspace>/schedules/", views.ScheduleListCreateView.as_view()),
    path("workspaces/<slug:workspace>/schedules/preview/", views.CronPreviewView.as_view()),
    path("workspaces/<slug:workspace>/schedules/<int:pk>/", views.ScheduleDetailView.as_view()),
    path("workspaces/<slug:workspace>/webhooks/", views.WebhookListCreateView.as_view()),
    path("workspaces/<slug:workspace>/webhooks/<uuid:pk>/", views.WebhookDetailView.as_view()),
    path("workspaces/<slug:workspace>/forms/", forms.FormListCreateView.as_view()),
    path("workspaces/<slug:workspace>/forms/<int:pk>/", forms.FormDetailView.as_view()),
    path("workspaces/<slug:workspace>/forms/<int:pk>/attach/", forms.FormAttachView.as_view()),
    path(
        "workspaces/<slug:workspace>/workflows/<slug:slug>/form-lookup/<slug:field>/",
        forms.WorkflowLookupView.as_view(),
    ),
    path(
        "workspaces/<slug:workspace>/workflows/<slug:slug>/form-lookup/<slug:field>/<uuid:job>/",
        forms.WorkflowLookupView.as_view(),
    ),
    path("workspaces/<slug:workspace>/poll-triggers/", polls.PollListCreateView.as_view()),
    path("workspaces/<slug:workspace>/poll-triggers/filter-check/", polls.PollFilterCheckView.as_view()),
    path("workspaces/<slug:workspace>/poll-triggers/<int:pk>/", polls.PollDetailView.as_view()),
    path("workspaces/<slug:workspace>/poll-triggers/<int:pk>/poll-now/", polls.PollNowView.as_view()),
    path("workspaces/<slug:workspace>/stream-triggers/", streams_api.StreamListCreateView.as_view()),
    path("workspaces/<slug:workspace>/stream-triggers/<int:pk>/", streams_api.StreamDetailView.as_view()),
    path("workspaces/<slug:workspace>/stream-triggers/<int:pk>/preview/", streams_api.StreamPreviewView.as_view()),
    path("forms/<str:token>/", forms.PublicFormView.as_view()),
    path("forms/<str:token>/lookup/<slug:field>/", forms.PublicLookupView.as_view()),
    path("forms/<str:token>/lookup/<slug:field>/<uuid:job>/", forms.PublicLookupView.as_view()),
    path("resume-forms/<str:token>/", views.ResumeFormView.as_view()),
    path("hooks/resume/<str:token>/", views.ResumeWaitView.as_view()),
    path("hooks/<uuid:pk>/", views.WebhookReceiveView.as_view()),
]
