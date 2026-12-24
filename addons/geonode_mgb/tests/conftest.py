import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests" / "stubs"))  # geonode.* de mentira


def pytest_configure():
    import django
    from django.conf import settings

    if not settings.configured:
        settings.configure(
            INSTALLED_APPS=["geonode_mgb"],
            SITEURL="http://geonode.test",
            USE_TZ=True,
            MGB_SCHEMA_ORDERING="none",
            MGB_STRICT_REQUIRED=False,
            METADATA_FORM_PROFILE="mgb2_full",
        )
        django.setup()
