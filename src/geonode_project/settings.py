# Django settings for the GeoNode project.
import os
import ast

from urllib.parse import urlparse, urlunparse
from urllib.request import urlopen, Request
# Load more settings from a file called local_settings.py if it exists
try:
    from .local_settings import *
#    from geonode.local_settings import *
except ImportError:
    from geonode.settings import *

#
# General Django development settings
#
PROJECT_NAME = os.getenv("PROJECT_NAME") or os.getenv("COMPOSE_PROJECT_NAME") or "geonode"

# add trailing slash to site url. geoserver url will be relative to this
if not SITEURL.endswith("/"):
    SITEURL = "{}/".format(SITEURL)

# GeoNode defaults both cookies to Secure. On HTTP installations this prevents
# the browser from returning them, so form POSTs fail with "CSRF cookie not set".
# Keep Secure cookies when the public SITEURL uses HTTPS.
_public_scheme = urlparse(SITEURL).scheme.lower()
if _public_scheme not in ("http", "https"):
    raise ValueError("SITEURL must start with http:// or https://")
CSRF_COOKIE_SECURE = _public_scheme == "https"
SESSION_COOKIE_SECURE = _public_scheme == "https"

SITENAME = os.getenv("SITENAME", PROJECT_NAME)

# Defines the directory that contains the settings file as the LOCAL_ROOT
# It is used for relative settings elsewhere.
LOCAL_ROOT = os.path.abspath(os.path.dirname(__file__))

# Load the project's catalogs in addition to GeoNode's built-in catalogs.
LOCALE_PATHS = (os.path.join(LOCAL_ROOT, "locale"),) + tuple(
    globals().get("LOCALE_PATHS", ())
)

WSGI_APPLICATION = "geonode_project.wsgi.application"
ROOT_URLCONF = "geonode_project.urls"

# Language code for this installation. All choices can be found here:
# http://www.i18nguy.com/unicode/language-identifiers.html
# GeoNode's metadata/indexing layer normalizes configured languages to their
# two-letter codes, so the internal default must remain "pt". The public
# language choice remains "pt-br" in LANGUAGES below.
LANGUAGE_CODE = os.getenv("LANGUAGE_CODE", "pt")

# Explicitly set LANGUAGES from environment to keep the locale identifier
# aligned with the MapStore client. This must be set after the
# geonode.settings import to override any default values.
_LANGUAGES = os.getenv(
    "LANGUAGES",
    "(('en-us','English'),('pt-br','Português (Brasil)'),('it-it','Italiano'),('de-de','Deutsch'),('es-es','Español'))"
)
LANGUAGES = ast.literal_eval(_LANGUAGES) if _LANGUAGES else None

# GeoNode stores the authenticated user's language as a two-letter code and
# validates it against this separate list before updating the profile. Derive
# the choices from LANGUAGES so regional entries such as pt-br are accepted as
# their internal profile code (pt).
PROFILE_LANGUAGE_CHOICES = tuple(
    dict((code.split("-")[0].lower(), label) for code, label in LANGUAGES).items()
)

# The MGB addon is installed in the shared Django/Celery image.
if not any(app == "geonode_mgb" or app.startswith("geonode_mgb.") for app in INSTALLED_APPS):
    INSTALLED_APPS = tuple(INSTALLED_APPS) + ("geonode_mgb.apps.MGBConfig",)

MGB_ENABLED = os.getenv("MGB_ENABLED", str(globals().get("MGB_ENABLED", True))).lower() == "true"
MGB_STRICT_REQUIRED = os.getenv(
    "MGB_STRICT_REQUIRED", str(globals().get("MGB_STRICT_REQUIRED", False))
).lower() == "true"
MGB_FAIL_FAST = os.getenv("MGB_FAIL_FAST", str(globals().get("MGB_FAIL_FAST", False))).lower() == "true"
METADATA_FORM_PROFILE = os.getenv(
    "METADATA_FORM_PROFILE", str(globals().get("METADATA_FORM_PROFILE", "mgb2_full"))
).lower()
