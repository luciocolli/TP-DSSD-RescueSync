from django.contrib import admin

from .models import Locality, Province


@admin.register(Province)
class ProvinceAdmin(admin.ModelAdmin):
    list_display = ("name", "georef_id")
    search_fields = ("name",)


@admin.register(Locality)
class LocalityAdmin(admin.ModelAdmin):
    list_display = ("name", "province", "georef_id")
    list_filter = ("province",)
    search_fields = ("name",)
