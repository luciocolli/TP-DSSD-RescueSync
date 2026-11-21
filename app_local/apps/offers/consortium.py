"""Explicit consortium: the offer owner invites other ONGs, which accept or reject in the window."""

from django.utils import timezone

from .models import Notification, OfferPartner, PartnerStatus


def sync_partners(offer, ongs) -> None:
    """Make the offer's invitations match `ongs`: invite new ones, drop the removed ones."""
    wanted = {ong.pk: ong for ong in ongs if ong.pk != offer.ong_id}
    offer.partners.exclude(ong_id__in=list(wanted)).delete()
    existing = set(offer.partners.values_list("ong_id", flat=True))
    for ong_id, ong in wanted.items():
        if ong_id in existing:
            continue
        OfferPartner.objects.create(offer=offer, ong=ong)
        Notification.objects.create(
            ong=ong,
            emergency=offer.lot.emergency,
            offer=offer,
            selected=None,
            message=(
                f"{offer.ong.name} te invito a sumarte a su oferta #{offer.pk} "
                f"({offer.lot.get_resource_type_display()} x{offer.quantity_committed}) para "
                f"{offer.lot.emergency.zone}. Acepta antes de que cierre la convocatoria."
            )[:255],
        )


def expire_pending(emergency) -> int:
    """The window closed: invitations nobody answered no longer count."""
    return OfferPartner.objects.filter(
        offer__lot__emergency=emergency, status=PartnerStatus.PENDING
    ).update(status=PartnerStatus.EXPIRED, responded_at=timezone.now())
