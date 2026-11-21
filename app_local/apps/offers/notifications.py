"""Notices to the ONGs that are not an adjudication result (selected stays None)."""

from apps.organizations.models import ONG

from .models import Notification

MAX_LENGTH = Notification._meta.get_field("message").max_length


def notify_new_call(emergency) -> int:
    """CU03: one notice per active ONG when an emergency opens its offer window."""
    lots = ", ".join(
        f"{lot.get_resource_type_display()} x{lot.quantity_required}"
        for lot in emergency.lots.all()
    )
    message = (
        f"Nueva convocatoria: {emergency.get_disaster_type_display()} en {emergency.zone} "
        f"(gravedad {emergency.get_severity_display()}). Lotes: {lots}. "
        f"Cierra en {emergency.convocatoria_window_minutes} minutos."
    )
    if len(message) > MAX_LENGTH:
        message = message[: MAX_LENGTH - 3] + "..."
    notices = Notification.objects.bulk_create(
        Notification(ong=ong, emergency=emergency, message=message, selected=None)
        for ong in ONG.objects.filter(is_active=True)
    )
    return len(notices)
