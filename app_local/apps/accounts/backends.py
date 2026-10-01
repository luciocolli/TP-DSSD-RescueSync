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
                    # Traemos el nombre del rol principal
                    bonita_role_name = memberships[0].get("role_id", {}).get("name", "")

                    #print(f"\n🔥 ATENCIÓN - EL ROL EXACTO DE BONITA ES: '{bonita_role_name}'\n")
                
                # Aca esta la magia: pasamos el rol de Bonita a minúsculas antes de buscarlo (.lower())
                django_role = BONITA_ROLE_MAP.get(bonita_role_name.lower(), "auditor")

                user, created = User.objects.update_or_create(
                    username=username,
                    defaults={
                        'role': django_role,
                        'is_active': True,
                    }
                )

                if not user.municipality:
                    # Ajustá 'apps.locations.models' si tu modelo Municipality está en otra carpeta
                    from apps.accounts.models import Municipality
                    mun_default, _ = Municipality.objects.get_or_create(name="La Plata")
                    user.municipality = mun_default
                    user.save()

                return user

        except Exception as exc:
            logger.warning(f"Fallo de autenticacion en Bonita para {username}: {exc}")
            return None

    def get_user(self, user_id):
        try:
            return User.objects.get(pk=user_id)
        except User.DoesNotExist:
            return None