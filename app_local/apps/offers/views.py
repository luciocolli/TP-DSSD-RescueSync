"""Offer views: list, create, edit (within window), detail."""

from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render

from apps.accounts.decorators import role_required

from .forms import OfferForm
from .models import Offer, OfferStatus, OfferVersion


def _offer_editable(offer: Offer) -> bool:
    """Ofertas solo se editan dentro de la ventana y mientras no esten validadas."""
    return offer.status in {OfferStatus.DRAFT, OfferStatus.SUBMITTED}


@role_required("representante_ong", "centro_coordinador", "auditor")
def offer_list(request):
    qs = Offer.objects.select_related("lot__emergency", "ong", "consortium", "submitted_by").all()
    if request.user.is_representante_ong:
        qs = qs.filter(submitted_by=request.user)
    return render(request, "offers/list.html", {"offers": qs})


@role_required("representante_ong")
def offer_create(request):
    if request.method == "POST":
        form = OfferForm(request.POST)
        if form.is_valid():
            offer = form.save(commit=False)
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
        form = OfferForm()
    return render(request, "offers/form.html", {"form": form, "title": "Nueva oferta"})


@role_required("representante_ong", "centro_coordinador", "auditor")
def offer_detail(request, pk: int):
    offer = get_object_or_404(
        Offer.objects.select_related("lot__emergency", "ong", "consortium"), pk=pk
    )
    versions = offer.versions.select_related("changed_by").all()
    return render(
        request,
        "offers/detail.html",
        {"offer": offer, "versions": versions, "editable": _offer_editable(offer)},
    )


@role_required("representante_ong")
def offer_edit(request, pk: int):
    offer = get_object_or_404(Offer, pk=pk, submitted_by=request.user)
    if not _offer_editable(offer):
        messages.error(request, "La oferta ya no puede editarse (ventana cerrada o validada).")
        return redirect(offer.get_absolute_url())
    if request.method == "POST":
        form = OfferForm(request.POST, instance=offer)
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
        form = OfferForm(instance=offer)
    return render(
        request, "offers/form.html", {"form": form, "title": f"Editar oferta #{offer.pk}"}
    )
