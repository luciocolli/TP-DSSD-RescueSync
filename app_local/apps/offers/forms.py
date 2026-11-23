from django import forms
from django.urls import reverse

from apps.accounts.forms import StyledMixin
from apps.emergencies.models import Emergency, EmergencyStatus, Lot
from apps.organizations.models import ONG

from .models import Offer


class OfferForm(StyledMixin, forms.ModelForm):
    """Offer form. The owning ONG is never chosen here: it comes from the user.

    The lot is a dependent Emergency -> Lot select: picking an emergency loads (HTMX) only
    that emergency's lots and refreshes the read-only panel with the other ONGs' offers on
    it. Only emergencies accepting offers (lots published) are listed.
    """

    emergency = forms.ModelChoiceField(
        queryset=Emergency.objects.filter(status=EmergencyStatus.LOTS_PUBLISHED).select_related(
            "municipality", "locality__province"
        ),
        label="Emergencia",
        empty_label="Selecciona una emergencia",
        error_messages={"invalid_choice": "La emergencia ya no recibe ofertas."},
    )
    partners = forms.ModelMultipleChoiceField(
        queryset=ONG.objects.none(),
        required=False,
        widget=forms.CheckboxSelectMultiple,
        label="ONGs asociadas (consorcio)",
        help_text="Cada ONG elegida recibe una invitacion y tiene que aceptarla antes del cierre.",
    )

    class Meta:
        model = Offer
        fields = ("emergency", "lot", "quantity_committed", "notes")
        labels = {
            "lot": "Lote",
            "quantity_committed": "Cantidad comprometida",
            "notes": "Notas",
        }
        widgets = {
            "notes": forms.Textarea(attrs={"rows": 2}),
        }

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user
        self.fields["partners"].queryset = (
            ONG.objects.filter(is_active=True).exclude(pk=user.ong_id).order_by("name")
        )
        if self.instance.pk:
            self.fields["partners"].initial = list(
                self.instance.partners.values_list("ong_id", flat=True)
            )
        emergency_field = self.fields["emergency"]
        emergency_field.widget.attrs.update(
            {
                "hx-get": reverse("offers:lot_options"),
                "hx-target": "#id_lot",
                "hx-swap": "innerHTML",
                "hx-trigger": "change",
            }
        )
        lot_field = self.fields["lot"]
        lot_field.empty_label = "Selecciona un lote"
        lot_field.label_from_instance = lambda lot: (
            f"{lot.get_resource_type_display()} x{lot.quantity_required}"
        )
        emergency_id = self._selected_emergency_id()
        if emergency_id is not None:
            lot_field.queryset = Lot.objects.filter(emergency_id=emergency_id)
        else:
            lot_field.queryset = Lot.objects.none()
        if self.instance.pk:
            # Emergency and lot cannot change once the offer exists; disabled fields ignore POST.
            emergency_field.initial = emergency_id
            emergency_field.disabled = True
            lot_field.disabled = True

    def _selected_emergency_id(self):
        if self.instance.pk:
            return self.instance.lot.emergency_id
        if self.is_bound:
            value = self.data.get(self.add_prefix("emergency"), "")
            return int(value) if str(value).isdigit() else None
        return None
