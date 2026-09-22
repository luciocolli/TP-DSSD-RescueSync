from django.contrib import admin

from .models import Emergency, Lot


class LotInline(admin.TabularInline):
    model = Lot
    extra = 0


@admin.register(Emergency)
class EmergencyAdmin(admin.ModelAdmin):
    list_display = ("id", "municipality", "disaster_type", "severity", "status", "created_at")
    list_filter = ("status", "severity", "disaster_type")
    search_fields = ("zone", "description", "municipality__name")
    inlines = [LotInline]


@admin.register(Lot)
class LotAdmin(admin.ModelAdmin):
    list_display = ("emergency", "resource_type", "quantity_required", "is_support")
    list_filter = ("resource_type", "is_support")
