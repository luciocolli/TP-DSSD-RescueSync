from django import forms

from apps.accounts.forms import StyledMixin

from .models import Offer


class OfferForm(StyledMixin, forms.ModelForm):
    class Meta:
        model = Offer
        fields = ("lot", "ong", "consortium", "quantity_committed", "notes")
        labels = {
            "lot": "Lote",
            "ong": "ONG",
            "consortium": "Consorcio",
            "quantity_committed": "Cantidad comprometida",
            "notes": "Notas",
        }
        widgets = {
            "notes": forms.Textarea(attrs={"rows": 2}),
        }

    def clean(self):
        cleaned = super().clean()
        if not cleaned.get("ong") and not cleaned.get("consortium"):
            raise forms.ValidationError("La oferta debe pertenecer a una ONG o a un consorcio.")
        if cleaned.get("ong") and cleaned.get("consortium"):
            raise forms.ValidationError("Elegi ONG o consorcio, no ambos.")
        return cleaned
