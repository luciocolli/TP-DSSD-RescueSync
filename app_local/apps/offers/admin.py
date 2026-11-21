from django.contrib import admin

from .models import Notification, Offer, OfferPartner, OfferVersion


class OfferPartnerInline(admin.TabularInline):
    model = OfferPartner
    extra = 0
    readonly_fields = ("invited_at", "responded_at")


class OfferVersionInline(admin.TabularInline):
    model = OfferVersion
    extra = 0
    readonly_fields = ("version_number", "snapshot", "changed_by", "created_at")


@admin.register(Offer)
class OfferAdmin(admin.ModelAdmin):
    list_display = ("id", "lot", "ong", "quantity_committed", "status", "assignment", "version")
    list_filter = ("status", "assignment")
    search_fields = ("ong__name", "lot__emergency__description")
    inlines = [OfferPartnerInline, OfferVersionInline]


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = ("ong", "emergency", "selected", "created_at", "read_at")
    list_filter = ("selected",)
