from django import forms

from .models import Emergency, Lot


class EmergencyForm(forms.ModelForm):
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


class LotForm(forms.ModelForm):
    class Meta:
        model = Lot
        fields = ("resource_type", "quantity_required", "notes", "is_support")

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
