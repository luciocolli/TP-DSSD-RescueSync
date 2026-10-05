from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("offers", "0001_initial"),
        ("organizations", "0001_initial"),
    ]

    operations = [
        migrations.AddField(
            model_name="offer",
            name="partner_ongs",
            field=models.ManyToManyField(
                blank=True,
                help_text="Otras ONGs que participan en la oferta (consorcio).",
                related_name="partner_offers",
                to="organizations.ong",
            ),
        ),
    ]
