"""Views for emergencies + lots. Operator and coordinator flows."""

from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods

from apps.accounts.decorators import role_required
from apps.bonita.services import start_emergency_process, advance_lot_publication

from .forms import EmergencyForm, LotForm
from .models import Emergency, EmergencyStatus


@role_required("operador_municipal", "centro_coordinador", "auditor")
def emergency_list(request):
    qs = Emergency.objects.select_related("municipality", "operator")
    if request.user.is_operador:
        qs = qs.filter(municipality=request.user.municipality)
    return render(request, "emergencies/list.html", {"emergencies": qs})


@role_required("operador_municipal")
@require_http_methods(["GET", "POST"])
def emergency_create(request):
    if request.method == "POST":
        form = EmergencyForm(request.POST)
        if form.is_valid():
            emergency = form.save(commit=False)
            emergency.operator = request.user
            emergency.municipality = request.user.municipality
            emergency.save()
            # Kick off Bonita process (best-effort; never block UX)
            try:
                start_emergency_process(emergency)
            except Exception as exc:  # noqa: BLE001 - Bonita is external
                messages.warning(request, f"Bonita no respondio: {exc}")
            messages.success(request, "Emergencia registrada.")
            return redirect(emergency.get_absolute_url())
    else:
        form = EmergencyForm()
    return render(request, "emergencies/form.html", {"form": form, "title": "Nueva emergencia"})


@role_required("operador_municipal", "centro_coordinador", "auditor")
def emergency_detail(request, pk: int):
    emergency = get_object_or_404(Emergency.objects.select_related("municipality"), pk=pk)
    lots = emergency.lots.prefetch_related("offers__ong").all()
    return render(
        request,
        "emergencies/detail.html",
        {"emergency": emergency, "lots": lots},
    )


@role_required("centro_coordinador")
@require_http_methods(["GET", "POST"])
def lot_create(request, emergency_id: int):
    emergency = get_object_or_404(Emergency, pk=emergency_id)
    if request.method == "POST":
        form = LotForm(request.POST, emergency=emergency)
        if form.is_valid():
            form.save()
            if emergency.status == EmergencyStatus.REGISTERED:
                emergency.status = EmergencyStatus.LOTS_PUBLISHED
                emergency.save(update_fields=["status", "updated_at"])

                advance_lot_publication(emergency)

            messages.success(request, "Lote agregado.")
            return redirect(emergency.get_absolute_url())
    else:
        form = LotForm(emergency=emergency)
    return render(
        request,
        "emergencies/lot_form.html",
        {"form": form, "emergency": emergency},
    )
