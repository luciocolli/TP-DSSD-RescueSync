"""Minimal list/detail views for ONGs. CRUD via admin for now."""

from django.shortcuts import get_object_or_404, render

from apps.accounts.decorators import role_required

from .models import ONG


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
            "inventory": ong.inventory.all(),
        },
    )
