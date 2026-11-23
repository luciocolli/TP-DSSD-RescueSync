"""The national validation reasons (English) are shown in Spanish."""

import pytest

from apps.offers.reasons import translate_reason


@pytest.mark.parametrize(
    "reason,expected",
    [
        ("30-1: unknown ONG.", "La ONG 30-1 no esta registrada en el Sistema Nacional."),
        (
            "Caritas: ONG is not enabled.",
            "Caritas todavia no esta habilitada en el Sistema Nacional.",
        ),
        (
            "Bomberos: no valid certification for enfermeros.",
            "Bomberos no tiene una certificacion vigente para Enfermeros.",
        ),
        ("Owner 30-1 is unknown.", "La ONG 30-1 no esta registrada en el Sistema Nacional."),
        (
            "Owner 30-1 is not enabled.",
            "La ONG 30-1 todavia no esta habilitada en el Sistema Nacional.",
        ),
        ("No ONG in the offer.", "La oferta no tiene ninguna ONG habilitada."),
        (
            "Level advanced covers severity high.",
            "Su certificacion (Avanzado) alcanza para una emergencia de gravedad Alta: "
            "participa como principal.",
        ),
        (
            "Level basic does not cover severity critical; support role only.",
            "Su certificacion (Basico) no alcanza para una emergencia de gravedad Critica: "
            "participa como apoyo.",
        ),
        (
            "Only 500 units available; 1000 requested.",
            "Quedan 500 unidades libres de las 1000 ofrecidas: el resto ya lo toman "
            "otras ofertas de esta convocatoria evaluadas antes.",
        ),
        ("Datos de demo.", "Datos de demo."),
    ],
)
def test_translate_reason(reason, expected):
    assert translate_reason(reason) == expected


def test_offer_detail_shows_spanish_reasons(client_as, rep_ong, offer):
    offer.status, offer.assignment, offer.quantity_enabled = "validated", "support", 5
    offer.validation_reasons = ["Level basic does not cover severity high; support role only."]
    offer.save()
    html = client_as(rep_ong).get(offer.get_absolute_url()).content.decode()
    assert "participa como apoyo" in html
    assert "support role" not in html
