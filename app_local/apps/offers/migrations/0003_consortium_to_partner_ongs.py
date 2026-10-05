from django.db import migrations


def consortium_to_partners(apps, schema_editor):
    """For consortium offers: owner = lead ONG, partners = the other members."""
    Offer = apps.get_model("offers", "Offer")
    for offer in Offer.objects.filter(consortium__isnull=False).select_related("consortium"):
        consortium = offer.consortium
        offer.ong_id = consortium.lead_ong_id
        offer.save(update_fields=["ong"])
        member_ids = consortium.memberships.values_list("ong_id", flat=True)
        offer.partner_ongs.set([pk for pk in member_ids if pk != consortium.lead_ong_id])


def partners_to_consortium(apps, schema_editor):
    """Best effort reverse: the partner data cannot rebuild consortia; keep owners."""


def assert_all_offers_have_owner(apps, schema_editor):
    """Guard: 0005 makes Offer.ong NOT NULL, so no offer may be left without an owner."""
    Offer = apps.get_model("offers", "Offer")
    orphans = list(Offer.objects.filter(ong__isnull=True).values_list("pk", flat=True))
    if orphans:
        raise RuntimeError(
            f"Cannot continue: offers without an owner ONG and without a consortium to derive "
            f"it from: {orphans}. Fix or delete them, then re-run the migration."
        )


class Migration(migrations.Migration):
    # NOTE: not data-reversible. Consortia and their share percentages are removed in 0004
    # and cannot be rebuilt from partner_ongs; reversing keeps offer owners only.
    dependencies = [
        ("offers", "0002_offer_partner_ongs"),
    ]

    operations = [
        migrations.RunPython(consortium_to_partners, partners_to_consortium),
        migrations.RunPython(assert_all_offers_have_owner, migrations.RunPython.noop),
    ]
