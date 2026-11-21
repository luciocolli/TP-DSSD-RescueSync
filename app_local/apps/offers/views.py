"""Offer views: list, create, edit (within window), detail, and two HTMX partials.

The partials serve the offer form: the lot options of the selected emergency and the
read-only panel with the other ONGs' offers on it.
"""

from django.contrib import messages
from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.accounts.decorators import htmx_only, role_required
from apps.bonita.services import (
    PROCESS_WARNING,
    TASK_FINISH,
    bonita_credentials,
    complete_task,
)
from apps.emergencies.models import Emergency, EmergencyStatus, Lot

from .consortium import sync_partners
from .forms import OfferForm
from .models import Offer, OfferPartner, OfferStatus, OfferVersion, PartnerStatus


def _offer_editable(offer: Offer) -> bool:
    """Ofertas solo se editan dentro de la ventana y mientras no esten validadas."""
    # Validación centralizada: ¿La emergencia sigue aceptando ofertas?
    window_is_open = offer.lot.emergency.status == EmergencyStatus.LOTS_PUBLISHED

    return offer.status in {OfferStatus.DRAFT, OfferStatus.SUBMITTED} and window_is_open


@role_required("representante_ong", "centro_coordinador", "auditor")
def offer_list(request):
    qs = Offer.objects.select_related(
        "lot__emergency__locality__province", "ong", "submitted_by"
    ).all()
    invitations = []
    if request.user.is_representante_ong:
        if request.user.ong_id:
            qs = qs.filter(ong=request.user.ong_id)
            invitations = list(
                OfferPartner.objects.filter(ong=request.user.ong_id).select_related(
                    "offer__ong", "offer__lot__emergency__locality__province"
                )
            )
            for invitation in invitations:
                invitation.can_respond = _can_respond(invitation)
        else:
            qs = qs.none()
    return render(request, "offers/list.html", {"offers": qs, "invitations": invitations})


def _can_respond(invitation: OfferPartner) -> bool:
    return invitation.status == PartnerStatus.PENDING and _offer_editable(invitation.offer)


def _other_offers_context(emergency_id, user) -> dict:
    """Context for the read-only panel: other ONGs' visible offers on the emergency."""
    emergency_id = str(emergency_id or "")
    if not emergency_id.isdigit():
        return {"other_offers": None, "panel_emergency": None}
    emergency = (
        Emergency.objects.select_related("locality__province").filter(pk=int(emergency_id)).first()
    )
    if emergency is None:
        return {"other_offers": None, "panel_emergency": None}
    offers = emergency.visible_offers()
    if user.ong_id:
        offers = offers.exclude(ong=user.ong_id)
    return {"other_offers": offers, "panel_emergency": emergency}


@htmx_only
@role_required("representante_ong")
def other_offers(request):
    """HTMX partial: refreshed when the rep picks an emergency on the offer form."""
    context = _other_offers_context(request.GET.get("emergency"), request.user)
    return render(request, "offers/_other_offers.html", context)


@htmx_only
@role_required("representante_ong")
def lot_options(request):
    """HTMX partial: lot options of the emergency picked on the offer form (if it takes offers)."""
    emergency_id = request.GET.get("emergency", "")
    lots = Lot.objects.none()
    if emergency_id.isdigit():
        lots = Lot.objects.filter(
            emergency_id=int(emergency_id), emergency__status=EmergencyStatus.LOTS_PUBLISHED
        )
    return render(request, "offers/_lot_options.html", {"lots": lots})


def _block_without_ong(request):
    messages.error(request, "Tu usuario no tiene una ONG asignada. Contacta al administrador.")
    return redirect("offers:list")


@role_required("representante_ong")
def offer_create(request):
    if not request.user.ong_id:
        return _block_without_ong(request)
    if request.method == "POST":
        form = OfferForm(request.POST, user=request.user)
        if form.is_valid():
            offer = form.save(commit=False)

            # 1. VALIDACIÓN: Evitar que se guarde si el tiempo ya pasó
            if offer.lot.emergency.status != EmergencyStatus.LOTS_PUBLISHED:
                messages.error(
                    request,
                    "El periodo de recepción de ofertas ha cerrado. No se guardaron los cambios.",
                )
                # Redirigimos a la lista de ofertas (o donde prefieras)
                return redirect("offers:list")

            offer.ong = request.user.ong
            offer.submitted_by = request.user
            offer.status = OfferStatus.SUBMITTED
            offer.save()
            sync_partners(offer, form.cleaned_data["partners"])

            OfferVersion.objects.create(
                offer=offer,
                version_number=offer.version,
                snapshot=offer.snapshot(),
                changed_by=request.user,
            )
            messages.success(request, "Oferta cargada.")
            return redirect(offer.get_absolute_url())
    else:
        form = OfferForm(user=request.user)
    emergency_id = form.data.get(form.add_prefix("emergency")) if form.is_bound else None
    context = {"form": form, "title": "Nueva oferta"}
    context.update(_other_offers_context(emergency_id, request.user))
    return render(request, "offers/form.html", context)


@role_required("representante_ong", "centro_coordinador", "auditor")
def offer_detail(request, pk: int):
    offer = get_object_or_404(
        Offer.objects.select_related("lot__emergency__locality__province", "ong"),
        pk=pk,
    )
    user = request.user
    partners = list(offer.partners.select_related("ong"))
    is_owner = user.is_representante_ong and user.ong_id is not None and offer.ong_id == user.ong_id
    invitation = next((p for p in partners if user.ong_id and p.ong_id == user.ong_id), None)
    if user.is_representante_ong and not is_owner and invitation is None:
        raise Http404
    versions = offer.versions.select_related("changed_by").all()
    other_ongs = offer.lot.emergency.partner_ongs.exclude(pk=offer.ong_id)
    can_finish = (
        offer.status == OfferStatus.ADJUDICATED
        and offer.finished_at is None
        and offer.lot.emergency.status == EmergencyStatus.EXECUTING
    )
    return render(
        request,
        "offers/detail.html",
        {
            "offer": offer,
            "versions": versions,
            "editable": _offer_editable(offer),
            "other_ongs": other_ongs,
            "can_finish": can_finish,
            "is_owner": is_owner,
            "partners": partners,
            "invitation": invitation,
            "can_respond": invitation is not None and _can_respond(invitation),
        },
    )


def _new_version(offer: Offer, user) -> None:
    offer.version += 1
    offer.save()
    OfferVersion.objects.create(
        offer=offer, version_number=offer.version, snapshot=offer.snapshot(), changed_by=user
    )


@role_required("representante_ong")
@require_POST
def offer_withdraw(request, pk: int):
    """The ONG withdraws its offer while the window is open; it is kept as a new version."""
    offer = get_object_or_404(Offer, pk=pk, ong=request.user.ong_id)
    if not _offer_editable(offer):
        messages.error(request, "La oferta ya no puede retirarse (ventana cerrada o validada).")
        return redirect(offer.get_absolute_url())
    offer.status = OfferStatus.WITHDRAWN
    _new_version(offer, request.user)
    messages.success(request, "Oferta retirada.")
    return redirect(offer.get_absolute_url())


@role_required("representante_ong")
@require_POST
def finish_activities(request, emergency_id: int):
    """CU11: the ONG marks its activities in an executing emergency as finished.

    The single Bonita task is completed once every adjudicated ONG has finished; Bonita then
    releases the national resources and the emergency closes.
    """
    with transaction.atomic():
        # Row lock: two ONGs finishing at once must not both complete the Bonita task.
        emergency = get_object_or_404(
            Emergency.objects.select_for_update(), pk=emergency_id, status=EmergencyStatus.EXECUTING
        )
        adjudicated = Offer.objects.filter(lot__emergency=emergency, status=OfferStatus.ADJUDICATED)
        mine = adjudicated.filter(ong=request.user.ong_id)
        if request.user.ong_id is None or not mine.exists():
            raise Http404
        mine.filter(finished_at__isnull=True).update(finished_at=timezone.now())
        all_done = not adjudicated.filter(finished_at__isnull=True).exists()
        if all_done:
            ok = complete_task(emergency, TASK_FINISH, **bonita_credentials(request))
            emergency.status = EmergencyStatus.CLOSED
            emergency.save(update_fields=["status", "updated_at"])
    if not all_done:
        messages.success(request, "Actividades finalizadas. Faltan otras ONGs de la emergencia.")
    else:
        if not ok:
            messages.warning(request, PROCESS_WARNING)
        messages.success(request, "Todas las ONGs finalizaron: la emergencia se cerro.")
    return redirect("offers:list")


@role_required("representante_ong")
def notification_list(request):
    """Adjudication notices for the user's ONG. Opening the page marks them as read."""
    notifications = list(
        request.user.ong.notifications.select_related("emergency__locality__province")
        if request.user.ong_id
        else []
    )
    if request.user.ong_id:
        request.user.ong.notifications.filter(read_at__isnull=True).update(read_at=timezone.now())
    return render(request, "offers/notifications.html", {"notifications": notifications})


@role_required("representante_ong")
def offer_edit(request, pk: int):
    if not request.user.ong_id:
        return _block_without_ong(request)
    offer = get_object_or_404(Offer, pk=pk, ong=request.user.ong_id)

    # Esta llamada ahora verifica automáticamente si la ventana de la emergencia cerró
    if not _offer_editable(offer):
        messages.error(request, "La oferta ya no puede editarse (ventana cerrada o validada).")
        return redirect(offer.get_absolute_url())

    if request.method == "POST":
        form = OfferForm(request.POST, instance=offer, user=request.user)
        if form.is_valid():
            offer = form.save(commit=False)
            sync_partners(offer, form.cleaned_data["partners"])
            _new_version(offer, request.user)
            messages.success(request, f"Oferta actualizada a v{offer.version}.")
            return redirect(offer.get_absolute_url())
    else:
        form = OfferForm(instance=offer, user=request.user)
    context = {"form": form, "title": f"Editar oferta #{offer.pk}"}
    context.update(_other_offers_context(offer.lot.emergency_id, request.user))
    return render(request, "offers/form.html", context)


@role_required("representante_ong")
@require_POST
def respond_invitation(request, pk: int, answer: str):
    """The invited ONG accepts or rejects joining an offer while the window is open."""
    invitation = get_object_or_404(
        OfferPartner.objects.select_related("offer__lot__emergency"),
        offer_id=pk,
        ong=request.user.ong_id,
    )
    if not _can_respond(invitation):
        messages.error(
            request, "La invitacion ya no se puede responder (ventana cerrada o ya respondida)."
        )
    else:
        accepted = answer == "accept"
        invitation.status = PartnerStatus.ACCEPTED if accepted else PartnerStatus.REJECTED
        invitation.responded_at = timezone.now()
        invitation.save(update_fields=["status", "responded_at"])
        messages.success(
            request, "Te sumaste a la oferta." if accepted else "Rechazaste la invitacion."
        )
    return redirect(invitation.offer.get_absolute_url())
