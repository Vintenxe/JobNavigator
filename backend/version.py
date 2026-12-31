"""The released version (major.minor), shown in Settings and on /health.

Its own module, free of imports, so Dockerfile.backend can stamp it into the
image at build time (/opt/jobnavigator/image-version) without loading the app;
image_check.py compares that stamp with this value at startup.
"""
APP_VERSION = "3.1"

# The shape of the database this code expects. Raise it with every release or commit that adds
# to REQUIRED_COLUMN_STATEMENTS (backend/seed.py) or a data migration: the first start then
# backs the database up even when APP_VERSION stays the same (upgrade_backup.py).
SCHEMA_REVISION = "2"
