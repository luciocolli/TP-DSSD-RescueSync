"""ONG list/detail and the inventory management of the ONG representative."""

from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods, require_POST

from apps.accounts.decorators import role_required

from .forms import InventoryItemForm
from .models import ONG, InventoryItem
from .stock import inventory_with_stock


@role_required("operador_municipal", "centro_coordinador", "representante_ong", "auditor")
def ong_list(request):
    ongs = ONG.objects.filter(is_active=True).prefetch_related("certifications", "inventory")
    return render(request, "organizations/list.html", {"ongs": ongs})


@role_required("operador_municipal", "centro_coordinador", "representante_ong", "auditor")
def ong_detail(request, pk: int):
    ong = get_object_or_404(ONG, pk=pk)
    return render(
        request,
        "organizations/detail.html",
        {
            "ong": ong,
            "certifications": ong.certifications.all(),
            "inventory": inventory_with_stock(ong),
        },
    )


def _no_ong(request):
    messages.error(request, "Tu usuario no tiene una ONG asignada. Contacta al administrador.")
    return redirect("offers:list")


@role_required("representante_ong")
def inventory_list(request):
    if not request.user.ong_id:
        return _no_ong(request)
    items = inventory_with_stock(request.user.ong)
    return render(request, "organizations/inventory.html", {"items": items})


@role_required("representante_ong")
@require_http_methods(["GET", "POST"])
def inventory_form(request, pk: int | None = None):
    """Create (no pk) or edit an inventory row of the user's own ONG."""
    if not request.user.ong_id:
        return _no_ong(request)
    item = get_object_or_404(InventoryItem, pk=pk, ong=request.user.ong_id) if pk else None
    form = InventoryItemForm(request.POST or None, instance=item, ong=request.user.ong)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Inventario actualizado.")
        return redirect("organizations:inventory")
    title = "Editar recurso" if item else "Nuevo recurso"
    return render(request, "organizations/inventory_form.html", {"form": form, "title": title})


@role_required("representante_ong")
@require_POST
def inventory_delete(request, pk: int):
    item = get_object_or_404(InventoryItem, pk=pk, ong=request.user.ong_id)
    item.delete()
    messages.success(request, "Recurso eliminado del inventario.")
    return redirect("organizations:inventory")
