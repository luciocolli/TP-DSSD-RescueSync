from django.contrib import admin

from .models import ONG, Certification, InventoryItem


class CertificationInline(admin.TabularInline):
    model = Certification
    extra = 0


class InventoryInline(admin.TabularInline):
    model = InventoryItem
    extra = 0


@admin.register(ONG)
class ONGAdmin(admin.ModelAdmin):
    list_display = ("name", "tax_id", "is_active")
    search_fields = ("name", "tax_id")
    inlines = [CertificationInline, InventoryInline]


@admin.register(Certification)
class CertificationAdmin(admin.ModelAdmin):
    list_display = ("ong", "certification_type", "level", "valid_until")
    list_filter = ("level",)


@admin.register(InventoryItem)
class InventoryItemAdmin(admin.ModelAdmin):
    list_display = ("ong", "resource_type", "available_quantity")
    list_filter = ("ong",)
