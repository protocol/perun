from django.urls import path

from . import views

urlpatterns = [
    path("api/public/queues", views.queue_stats),
    path("api/tickets", views.list_tickets),
    path("api/queues/count", views.queue_count),
    path("api/tickets/count", views.ticket_count),
    path("api/tickets/<int:ticket_id>", views.get_ticket),
    path("api/tickets/<int:ticket_id>/body", views.ticket_body),
    path("api/tickets/<int:ticket_id>/delete", views.delete_ticket),
    path("api/tickets/<int:ticket_id>/title", views.retitle_ticket),
    path("api/sla/refresh", views.sla_refresh),
    path("api/preview", views.preview),
    path("api/preview/safe", views.preview_safe),
    path("api/sla/<int:ticket_id>", views.sla_lookup),
    path("api/sla/<int:ticket_id>/history", views.sla_history),
    path("api/sla/<int:ticket_id>/archive", views.sla_archive),
    path("api/sla/<int:ticket_id>/digest", views.sla_digest),
    path("api/sla/<int:ticket_id>/trend", views.sla_trend),
    path("staff/audit", views.staff_audit),
    path("staff/queues/<int:queue_id>/pause", views.pause_queue),
    path("staff/overview", views.staff_overview),
    path("staff/reindex", views.staff_reindex),
    path("staff/me/tickets", views.my_tickets),
]
