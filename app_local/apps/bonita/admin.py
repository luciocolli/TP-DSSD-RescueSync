from django.contrib import admin

from .models import ProcessInstance


@admin.register(ProcessInstance)
class ProcessInstanceAdmin(admin.ModelAdmin):
    list_display = ("emergency", "bonita_case_id", "status", "started_at", "updated_at")
    search_fields = ("emergency__locality__name", "bonita_case_id")
