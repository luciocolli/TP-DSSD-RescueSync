from django import forms

from apps.accounts.forms import StyledMixin

from .models import Emergency, Lot


class EmergencyForm(StyledMixin, forms.ModelForm):
    class Meta:
        model = Emergency
        fields = ("disaster_type", "severity", "zone", "description", "convocatoria_window_minutes")
        labels = {
            "disaster_type": "Tipo de desastre",
            "severity": "Severidad",
            "zone": "Zona",
            "description": "Descripción",
            "convocatoria_window_minutes": "Ventana de convocatoria (minutos)",
        }
        widgets = {
            "description": forms.Textarea(attrs={"rows": 3}),
        }


class LotForm(StyledMixin, forms.ModelForm):
    class Meta:
        model = Lot
        fields = ("resource_type", "quantity_required", "notes", "is_support")
        labels = {
            "resource_type": "Tipo de recurso",
            "quantity_required": "Cantidad requerida",
            "notes": "Notas",
            "is_support": "Lote de apoyo",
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
