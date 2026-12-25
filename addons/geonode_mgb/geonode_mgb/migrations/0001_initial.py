"""Move MGB values to unbounded storage without changing native sparse fields."""

from django.db import migrations, models
import django.db.models.deletion


def move_legacy_values(apps, schema_editor):
    SparseField = apps.get_model("metadata", "SparseField")
    MGBField = apps.get_model("geonode_mgb", "MGBField")
    database = schema_editor.connection.alias
    legacy = SparseField.objects.using(database).filter(name__startswith="mgb_").order_by("pk")
    for row in legacy.iterator(chunk_size=500):
        existing = MGBField.objects.using(database).filter(resource_id=row.resource_id, name=row.name).first()
        if existing:
            if existing.value != row.value:
                raise RuntimeError("Conflito ao migrar campo MGB; os valores existentes foram preservados")
        else:
            MGBField.objects.using(database).create(
                resource_id=row.resource_id, name=row.name, value=row.value
            )
    legacy.delete()


def restore_legacy_values(apps, schema_editor):
    SparseField = apps.get_model("metadata", "SparseField")
    MGBField = apps.get_model("geonode_mgb", "MGBField")
    database = schema_editor.connection.alias
    for row in MGBField.objects.using(database).order_by("pk").iterator(chunk_size=500):
        if row.value is not None and len(row.value) > 1024:
            raise RuntimeError("Reversão bloqueada: há valores MGB acima de 1.024 caracteres")
        existing = SparseField.objects.using(database).filter(resource_id=row.resource_id, name=row.name).first()
        if existing:
            if existing.value != row.value:
                raise RuntimeError("Reversão bloqueada: há valores MGB divergentes na tabela antiga")
        else:
            SparseField.objects.using(database).create(
                resource_id=row.resource_id, name=row.name, value=row.value
            )


class Migration(migrations.Migration):
    initial = True
    dependencies = [("metadata", "0001_initial")]
    operations = [
        migrations.CreateModel(
            name="MGBField",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name", models.CharField(max_length=64)),
                ("value", models.TextField(blank=True, null=True)),
                ("resource", models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE,
                    related_name="mgb_fields", to="base.resourcebase",
                )),
            ],
            options={
                "db_table": "geonode_mgb_field",
                "constraints": [models.UniqueConstraint(
                    fields=("resource", "name"), name="uq_mgb_field_resource_name"
                )],
            },
        ),
        migrations.RunPython(move_legacy_values, restore_legacy_values),
    ]
