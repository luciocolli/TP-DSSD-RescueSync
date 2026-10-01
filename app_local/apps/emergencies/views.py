"""Views for emergencies + lots. Operator and coordinator flows."""

import json

from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods

from apps.accounts.decorators import role_required
from apps.bonita.services import start_emergency_process, advance_lot_publication, advance_registration_task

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
                # Recuperamos los datos del usuario logueado
                b_user = request.session.get('bonita_username')
                b_pass = request.session.get('bonita_password')

                # 1. Instanciamos el proceso con el usuario real
                start_emergency_process(emergency, username=b_user, password=b_pass)

                # NOTA: Quité el advance_registration_task de acá porque en tu archivo 
                # services.py ya lo estás llamando adentro de start_emergency_process.
                # Así evitamos que se ejecute dos veces.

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
        lotes_data = request.POST.get("lotes_data")
        
        if lotes_data:
            # Decodificamos el string JSON a una lista de Python
            lotes_list = json.loads(lotes_data)
            lotes_guardados = 0
            
            for lote_dict in lotes_list:
                # Le pasamos el diccionario al form para que valide los tipos de datos
                form = LotForm(lote_dict, emergency=emergency)
                if form.is_valid():
                    form.save()
                    lotes_guardados += 1
            
            # Si guardamos al menos un lote, cambiamos el estado y avanzamos Bonita
            if lotes_guardados > 0:
                if emergency.status == EmergencyStatus.REGISTERED:
                    emergency.status = EmergencyStatus.LOTS_PUBLISHED
                    emergency.save(update_fields=["status", "updated_at"])

                    # Recuperamos los datos del usuario logueado (Coordinador)
                    b_user = request.session.get('bonita_username')
                    b_pass = request.session.get('bonita_password')

                    # Bonita avanza con la identidad del coordinador
                    advance_lot_publication(emergency, username=b_user, password=b_pass)
                
                messages.success(request, f"Se agregaron {lotes_guardados} lotes correctamente.")
                return redirect(emergency.get_absolute_url())
            else:
                messages.error(request, "No se pudo guardar ningún lote. Verifica los datos.")
    
    # Flujo GET normal
    form = LotForm(emergency=emergency)
    return render(
        request,
        "emergencies/lot_form.html",
        {"form": form, "emergency": emergency},
    )
