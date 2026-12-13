"""Production settings. HTTPS, cookie and header settings are added in Slices 11 and 12."""

import os

from .base import *  # noqa: F403

DEBUG = False

# Uploads go to S3-compatible storage, because the container's own disk is lost on every deploy (D31).
# boto3 reads AWS_ACCESS_KEY_ID and AWS_SECRET_ACCESS_KEY from the environment by itself.
# There is no bucket yet, so a missing name does not stop the app: only image uploads fail until it is set.
STORAGES = {
    "default": {
        "BACKEND": "storages.backends.s3.S3Storage",
        "OPTIONS": {
            "bucket_name": os.environ.get("S3_BUCKET_NAME") or None,
            "region_name": os.environ.get("S3_REGION_NAME") or None,
            # Only for providers other than AWS, such as Cloudflare R2 or MinIO.
            "endpoint_url": os.environ.get("S3_ENDPOINT_URL") or None,
            # Image links are signed. Newer AWS regions and some other providers reject the old default, version 2.
            "signature_version": "s3v4",
        },
    },
    # Setting STORAGES replaces Django's whole default, so this entry has to be repeated.
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}
