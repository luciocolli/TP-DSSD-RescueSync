from django.db import migrations


class Migration(migrations.Migration):
    # NOTE: not data-reversible. Reversing recreates empty Consortium tables only; the
    # consortium data was converted to Offer.partner_ongs in 0003 and is not restored.
    dependencies = [
        ("offers", "0003_consortium_to_partner_ongs"),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name="offer",
            name="offer_has_ong_or_consortium",
        ),
        migrations.RemoveField(
            model_name="offer",
            name="consortium",
        ),
        migrations.DeleteModel(
            name="ConsortiumMember",
        ),
        migrations.DeleteModel(
            name="Consortium",
        ),
    ]
