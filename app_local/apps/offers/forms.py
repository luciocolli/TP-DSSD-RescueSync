from django import forms
from django.db.models import Q

from apps.accounts.forms import StyledMixin
from apps.organizations.models import ONG

from .models import Offer


class OfferForm(StyledMixin, forms.ModelForm):
    """Offer form. The owning ONG is never chosen here: it comes from the user."""

    class Meta:
        model = Offer
        fields = ("lot", "partner_ongs", "quantity_committed", "notes")
        labels = {
            "lot": "Lote",
            "partner_ongs": "Organizaciones participantes",
            "quantity_committed": "Cantidad comprometida",
            "notes": "Notas",
        }
        help_texts = {
            "partner_ongs": "Otras ONGs que participan en esta oferta. Ctrl/Cmd para elegir varias.",
        }
        widgets = {
            "notes": forms.Textarea(attrs={"rows": 2}),
            "partner_ongs": forms.SelectMultiple(attrs={"size": 5}),
        }

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user
        owner_id = self.instance.ong_id or user.ong_id
        # Active ONGs, plus current partners even if they were deactivated since.
        allowed = Q(is_active=True)
        if self.instance.pk:
            allowed |= Q(pk__in=self.instance.partner_ongs.values("pk"))
        self.fields["partner_ongs"].queryset = ONG.objects.filter(allowed).exclude(pk=owner_id)
        self.fields["partner_ongs"].required = False
        if self.instance.pk:
            # The lot cannot change once the offer exists; disabled fields ignore POST data.
            self.fields["lot"].disabled = True
