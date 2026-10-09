from django.contrib import admin

from .models import Offer, OfferVersion


class OfferVersionInline(admin.TabularInline):
    model = OfferVersion
    extra = 0
    readonly_fields = ("version_number", "snapshot", "changed_by", "created_at")


@admin.register(Offer)
class OfferAdmin(admin.ModelAdmin):
    list_display = ("id", "lot", "ong", "quantity_committed", "status", "version")
    list_filter = ("status",)
    search_fields = ("ong__name", "lot__emergency__description")
    inlines = [OfferVersionInline]
