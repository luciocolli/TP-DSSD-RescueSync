import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("offers", "0004_remove_consortium"),
        ("organizations", "0001_initial"),
    ]

    operations = [
        migrations.AlterField(
            model_name="offer",
            name="ong",
            field=models.ForeignKey(
                help_text="ONG que crea la oferta (la del usuario que la carga).",
                on_delete=django.db.models.deletion.PROTECT,
                related_name="offers",
                to="organizations.ong",
            ),
        ),
    ]
