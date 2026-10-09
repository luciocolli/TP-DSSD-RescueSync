"""HTMX partials for the dependent Province -> Locality select."""

from django.contrib.auth.decorators import login_required
from django.shortcuts import render

from apps.accounts.decorators import htmx_only

from .models import Locality


@htmx_only
@login_required
def locality_options(request):
    province_id = request.GET.get("province", "")
    localities = Locality.objects.none()
    if province_id.isdigit():
        localities = Locality.objects.filter(province_id=int(province_id))
    return render(request, "geo/_locality_options.html", {"localities": localities})
