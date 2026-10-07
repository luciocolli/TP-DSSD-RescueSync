from django.contrib import admin

from .models import Commitment


@admin.register(Commitment)
class CommitmentAdmin(admin.ModelAdmin):
    list_display = ("emergency_id", "offer_id", "resource", "quantity", "status", "created_at")
    list_filter = ("status",)
    search_fields = ("emergency_id", "offer_id")
