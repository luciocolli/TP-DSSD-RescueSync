# apps/accounts/backends.py
import logging
from django.contrib.auth.backends import ModelBackend
from django.contrib.auth import get_user_model
from apps.bonita.client import BonitaClient

User = get_user_model()
logger = logging.getLogger(__name__)

BONITA_ROLE_MAP = {
    "operador_municipal": "operador_municipal",
    "coordinador_regional": "centro_coordinador",
    "representante_ong": "representante_ong",
    "auditor": "auditor"
}

class BonitaAuthBackend(ModelBackend):
    def authenticate(self, request, username=None, password=None, **kwargs):
        if not username or not password:
            return None

        try:
            with BonitaClient(username=username, password=password) as client:
                bonita_user_id = client.get_current_user_id()
                memberships = client.get_user_memberships(bonita_user_id)
                
                bonita_role_name = ""
                if memberships:
                    bonita_role_name = memberships[0].get("role_id", {}).get("name", "")
                
                django_role = BONITA_ROLE_MAP.get(bonita_role_name.lower(), "auditor")

                user, created = User.objects.update_or_create(
                    username=username,
                    defaults={
                        'role': django_role,
                        'is_active': True,
                    }
                )

                if not user.municipality:
                    from apps.locations.models import Municipality # Ajustá tu ruta si es distinta
                    mun_default, _ = Municipality.objects.get_or_create(name="La Plata")
                    user.municipality = mun_default
                    user.save()

                # --- NUEVO: Guardamos las credenciales en la sesión web del usuario ---
                if request:
                    request.session['bonita_username'] = username
                    request.session['bonita_password'] = password

                return user

        except Exception as exc:
            logger.warning(f"Fallo de autenticacion en Bonita para {username}: {exc}")
            return None