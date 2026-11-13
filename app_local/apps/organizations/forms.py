from django import forms

from apps.accounts.forms import StyledMixin
from apps.emergencies.models import Lot

from .models import InventoryItem


class InventoryItemForm(StyledMixin, forms.ModelForm):
    """Inventory row of the user's ONG. Resource types match the lots, so metric 8.4 lines up."""

    resource_type = forms.ChoiceField(label="Recurso", choices=Lot.RESOURCE_CHOICES)

    class Meta:
        model = InventoryItem
        fields = ("resource_type", "available_quantity")
        labels = {"available_quantity": "Cantidad disponible"}

    def __init__(self, *args, ong, **kwargs):
        super().__init__(*args, **kwargs)
        self.ong = ong

    def clean_resource_type(self):
        value = self.cleaned_data["resource_type"]
        others = InventoryItem.objects.filter(ong=self.ong, resource_type=value)
        if self.instance.pk:
            others = others.exclude(pk=self.instance.pk)
        if others.exists():
            raise forms.ValidationError("Ya cargaste ese recurso; edita la fila existente.")
        return value

    def save(self, commit=True):
        self.instance.ong = self.ong
        return super().save(commit)
