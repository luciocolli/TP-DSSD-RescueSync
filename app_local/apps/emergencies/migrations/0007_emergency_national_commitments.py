from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("emergencies", "0006_emergency_commitment_shortfalls"),
    ]

    operations = [
        migrations.AddField(
            model_name="emergency",
            name="national_commitments",
            field=models.JSONField(
                blank=True, default=list, verbose_name="Reparto de la reserva nacional"
            ),
        ),
    ]
