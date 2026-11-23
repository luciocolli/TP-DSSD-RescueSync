"""Spanish wording for the validation reasons the national API returns in English.

The formats come from app_sistema_nacional/apps/commitments/services.py; keep them in sync.
Unknown strings (for example the seed's "Datos de demo.") are returned unchanged.
"""

import re

from apps.emergencies.models import Lot, Severity
from apps.organizations.models import Certification

RESOURCES = dict(Lot.RESOURCE_CHOICES)
SEVERITIES = dict(Severity.choices)
LEVELS = dict(Certification.LEVEL_CHOICES)

PATTERNS = [
    (r"Owner (?P<tax>\S+) is unknown\.", "La ONG {tax} no esta registrada en el Sistema Nacional."),
    (
        r"Owner (?P<tax>\S+) is not enabled\.",
        "La ONG {tax} todavia no esta habilitada en el Sistema Nacional.",
    ),
    (r"(?P<tax>.+): unknown ONG\.", "La ONG {tax} no esta registrada en el Sistema Nacional."),
    (
        r"(?P<name>.+): ONG is not enabled\.",
        "{name} todavia no esta habilitada en el Sistema Nacional.",
    ),
    (
        r"(?P<name>.+): no valid certification for (?P<resource>\w+)\.",
        "{name} no tiene una certificacion vigente para {resource}.",
    ),
    (r"No ONG in the offer\.", "La oferta no tiene ninguna ONG habilitada."),
    (
        r"Level (?P<level>\w+) covers severity (?P<severity>\w+)\.",
        "Su certificacion ({level}) alcanza para una emergencia de gravedad {severity}: "
        "participa como principal.",
    ),
    (
        r"Level (?P<level>\w+) does not cover severity (?P<severity>\w+); support role only\.",
        "Su certificacion ({level}) no alcanza para una emergencia de gravedad {severity}: "
        "participa como apoyo.",
    ),
    (
        r"Only (?P<available>\d+) units available; (?P<requested>\d+) requested\.",
        "Quedan {available} unidades libres de las {requested} ofrecidas: el resto ya lo toman "
        "otras ofertas de esta convocatoria evaluadas antes.",
    ),
]


def translate_reason(reason: str) -> str:
    for pattern, template in PATTERNS:
        match = re.fullmatch(pattern, reason)
        if match:
            values = match.groupdict()
            if "resource" in values:
                values["resource"] = RESOURCES.get(values["resource"], values["resource"])
            if "level" in values:
                values["level"] = LEVELS.get(values["level"], values["level"])
            if "severity" in values:
                values["severity"] = SEVERITIES.get(values["severity"], values["severity"])
            return template.format(**values)
    return reason
