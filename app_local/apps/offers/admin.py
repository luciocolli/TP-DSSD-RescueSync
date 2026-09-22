from django.contrib import admin

from .models import Consortium, ConsortiumMember, Offer, OfferVersion


@admin.register(Consortium)
class ConsortiumAdmin(admin.ModelAdmin):
    list_display = ("name", "lead_ong", "created_at")
    search_fields = ("name", "lead_ong__name")


@admin.register(ConsortiumMember)
class ConsortiumMemberAdmin(admin.ModelAdmin):
    list_display = ("consortium", "ong", "share_percent")


class OfferVersionInline(admin.TabularInline):
    model = OfferVersion
    extra = 0
    readonly_fields = ("version_number", "snapshot", "changed_by", "created_at")


@admin.register(Offer)
class OfferAdmin(admin.ModelAdmin):
    list_display = ("id", "lot", "ong", "consortium", "quantity_committed", "status", "version")
    list_filter = ("status",)
    search_fields = ("ong__name", "consortium__name", "lot__emergency__zone")
    inlines = [OfferVersionInline]
