from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("geonode_mgb", "0001_initial"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]
    operations = [
        migrations.CreateModel(
            name="MGBAuditEvent",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("field_name", models.CharField(max_length=64)),
                ("action", models.CharField(
                    choices=(("saved", "Gravado"), ("cleared", "Limpo"),), max_length=8,
                )),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("actor", models.ForeignKey(
                    null=True, on_delete=django.db.models.deletion.SET_NULL, to=settings.AUTH_USER_MODEL,
                )),
                ("resource", models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE, to="base.resourcebase",
                )),
            ],
            options={
                "db_table": "geonode_mgb_audit_event",
                "indexes": [models.Index(
                    fields=("resource", "created_at"), name="idx_mgb_audit_resource_time",
                )],
            },
        ),
    ]
