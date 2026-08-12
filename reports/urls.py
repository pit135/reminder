from django.urls import path
from . import views

app_name = "reports"

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("history/deleted/", views.history_deleted, name="history_deleted"),
    path("new/", views.report_create, name="report_create"),
    path("<int:pk>/edit/", views.report_edit, name="report_edit"),
    path("<int:pk>/status/", views.report_change_status, name="report_change_status"),
    path("<int:pk>/risk/", views.report_change_risk, name="report_change_risk"),
    path("<int:pk>/delete/", views.report_delete, name="report_delete"),
    path("<int:pk>/restore/", views.report_restore, name="report_restore"),
    path("<int:pk>/detail/", views.report_detail, name="report_detail"),
    path("<int:pk>/docs/", views.report_docs, name="report_docs"),
    path("doc/<int:doc_pk>/download/", views.doc_download, name="doc_download"),
    path("doc/<int:doc_pk>/delete/", views.doc_delete, name="doc_delete"),
    path("export-sheets/", views.report_export_sheets, name="report_export_sheets"),
    path("import-sheets/", views.report_import_sheets, name="report_import_sheets"),
    path('api/search-users/', views.search_mention_users, name='search_mention_users'),
    path("calendar/", views.calendar_view, name="calendar"),
    path("calendar/feed/", views.calendar_feed, name="calendar_feed"),
]
