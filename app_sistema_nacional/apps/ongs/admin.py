from django.contrib import admin

from .management.commands.seed_nacional import reset_demo_data
from .models import ONG, Certification, Resource


class CertificationInline(admin.TabularInline):
    model = Certification
    extra = 0


class ResourceInline(admin.TabularInline):
    model = Resource
    extra = 0


@admin.register(ONG)
class ONGAdmin(admin.ModelAdmin):
    list_display = ("name", "tax_id", "is_enabled", "created_at")
    list_filter = ("is_enabled",)
    search_fields = ("name", "tax_id")
    inlines = [CertificationInline, ResourceInline]
    actions = ["enable", "reset_demo"]

    @admin.action(description="Habilitar")
    def enable(self, request, queryset):
        updated = queryset.update(is_enabled=True)
        self.message_user(request, f"{updated} ONG(s) enabled.")

    @admin.action(description="Restablecer datos de demo")
    def reset_demo(self, request, queryset):
        # Acts on the whole demo dataset, not only the selection (Render's free plan has no shell).
        reset_demo_data()
        self.message_user(
            request, "Datos de demo restablecidos: compromisos borrados, stock y certificaciones."
        )


@admin.register(Certification)
class CertificationAdmin(admin.ModelAdmin):
    list_display = ("ong", "resource_type", "level", "valid_until")
    list_filter = ("resource_type", "level")


@admin.register(Resource)
class ResourceAdmin(admin.ModelAdmin):
    list_display = ("ong", "resource_type", "total_quantity", "committed_quantity")
    list_filter = ("resource_type",)
