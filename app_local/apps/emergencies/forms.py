from django import forms
from django.urls import reverse

from apps.accounts.forms import StyledMixin
from apps.geo.models import Locality, Province

from .models import Emergency, Lot


class EmergencyForm(StyledMixin, forms.ModelForm):
    """Zone is a dependent Province -> Locality select (HTMX loads the localities)."""

    province = forms.ModelChoiceField(
        queryset=Province.objects.all(),
        label="Provincia",
        empty_label="Selecciona una provincia",
    )

    class Meta:
        model = Emergency
        fields = (
            "disaster_type",
            "severity",
            "province",
            "locality",
            "description",
            "convocatoria_window_minutes",
        )
        labels = {
            "disaster_type": "Tipo de desastre",
            "severity": "Severidad",
            "locality": "Localidad",
            "description": "Descripción",
            "convocatoria_window_minutes": "Ventana de convocatoria (minutos)",
        }
        widgets = {
            "description": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["province"].widget.attrs.update(
            {
                "hx-get": reverse("geo:localities"),
                "hx-target": "#id_locality",
                "hx-swap": "innerHTML",
                "hx-trigger": "change",
            }
        )
        locality_field = self.fields["locality"]
        locality_field.required = True
        locality_field.empty_label = "Selecciona una localidad"
        province_id = self._selected_province_id()
        if province_id is not None:
            locality_field.queryset = Locality.objects.filter(province_id=province_id)
        else:
            locality_field.queryset = Locality.objects.none()
        if self.instance.pk and self.instance.locality_id:
            self.fields["province"].initial = self.instance.locality.province_id

    def _selected_province_id(self):
        if self.is_bound:
            value = self.data.get(self.add_prefix("province"), "")
            return int(value) if str(value).isdigit() else None
        if self.instance.pk and self.instance.locality_id:
            return self.instance.locality.province_id
        return None

    def clean(self):
        cleaned = super().clean()
        province = cleaned.get("province")
        locality = cleaned.get("locality")
        if province and locality and locality.province_id != province.pk:
            self.add_error("locality", "La localidad no pertenece a la provincia elegida.")
        return cleaned


class LotForm(StyledMixin, forms.ModelForm):
    class Meta:
        model = Lot
        fields = ("resource_type", "quantity_required", "notes")
        labels = {
            "resource_type": "Tipo de recurso",
            "quantity_required": "Cantidad requerida",
            "notes": "Notas",
        }

    def __init__(self, *args, emergency=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.emergency = emergency

    def save(self, commit=True):
        instance = super().save(commit=False)
        if self.emergency:
            instance.emergency = self.emergency
        if commit:
            instance.save()
        return instance
