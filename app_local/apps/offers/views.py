"""Offer views: list, create, edit (within window), detail, and two HTMX partials.

The partials serve the offer form: the lot options of the selected emergency and the
read-only panel with the other ONGs' offers on it.
"""

from django.contrib import messages
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render

from apps.accounts.decorators import htmx_only, role_required
from apps.emergencies.models import Emergency, EmergencyStatus, Lot

from .forms import OfferForm
from .models import Offer, OfferStatus, OfferVersion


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
    if request.user.is_representante_ong:
        if request.user.ong_id:
            qs = qs.filter(ong=request.user.ong_id)
        else:
            qs = qs.none()
    return render(request, "offers/list.html", {"offers": qs})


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
    if user.is_representante_ong and (user.ong_id is None or offer.ong_id != user.ong_id):
        raise Http404
    versions = offer.versions.select_related("changed_by").all()
    other_ongs = offer.lot.emergency.partner_ongs.exclude(pk=offer.ong_id)
    return render(
        request,
        "offers/detail.html",
        {
            "offer": offer,
            "versions": versions,
            "editable": _offer_editable(offer),
            "other_ongs": other_ongs,
        },
    )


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
            offer.version += 1
            offer.save()
            OfferVersion.objects.create(
                offer=offer,
                version_number=offer.version,
                snapshot=offer.snapshot(),
                changed_by=request.user,
            )
            messages.success(request, f"Oferta actualizada a v{offer.version}.")
            return redirect(offer.get_absolute_url())
    else:
        form = OfferForm(instance=offer, user=request.user)
    context = {"form": form, "title": f"Editar oferta #{offer.pk}"}
    context.update(_other_offers_context(offer.lot.emergency_id, request.user))
    return render(request, "offers/form.html", context)
