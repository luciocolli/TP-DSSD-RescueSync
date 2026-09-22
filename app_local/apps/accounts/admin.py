from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as DjangoUserAdmin

from .models import Municipality, User


@admin.register(Municipality)
class MunicipalityAdmin(admin.ModelAdmin):
    list_display = ("name", "province", "contact_email")
    search_fields = ("name", "province")


@admin.register(User)
class UserAdmin(DjangoUserAdmin):
    list_display = ("username", "email", "role", "municipality", "ong", "is_active")
    list_filter = ("role", "is_active", "is_staff")
    fieldsets = DjangoUserAdmin.fieldsets + (
        ("RescueSync", {"fields": ("role", "municipality", "ong")}),
    )
    add_fieldsets = DjangoUserAdmin.add_fieldsets + (
        ("RescueSync", {"fields": ("role", "municipality", "ong")}),
    )
