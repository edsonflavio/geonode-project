import sys
from pathlib import Path
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests" / "stubs"))  # geonode.* de mentira


def pytest_configure():
    import django
    from django.conf import settings

    if not settings.configured:
        settings.configure(
            INSTALLED_APPS=["geonode_mgb"],
            DATABASES={"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}},
            SITEURL="http://geonode.test",
            USE_TZ=True,
            MGB_SCHEMA_ORDERING="none",
            MGB_STRICT_REQUIRED=False,
            METADATA_FORM_PROFILE="mgb2_full",
        )
        django.setup()


@pytest.fixture(autouse=True)
def mgb_storage(monkeypatch):
    from geonode_mgb import handlers
    from tests.fakes import MGBAuditEvent, MGBField

    monkeypatch.setattr(handlers, "MGBField", MGBField)
    monkeypatch.setattr(handlers, "MGBAuditEvent", MGBAuditEvent)
    MGBField.objects.records.clear()
    MGBAuditEvent.objects.records.clear()
    yield
    MGBField.objects.records.clear()
    MGBAuditEvent.objects.records.clear()
