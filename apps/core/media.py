"""
Private media files (payment receipts, profile pictures).

Files are never served from a public /media/ URL. The API returns a signed,
expiring URL instead (SignedImageField); ``protected_media`` checks the
signature and streams the file. Uploaded files get a random name so their
URLs cannot be guessed either.
"""

import mimetypes
from django.conf import settings
from django.core import signing
from django.core.files.storage import default_storage
from django.http import FileResponse, Http404
from django.urls import reverse
from django.views.decorators.http import require_GET
from rest_framework import serializers

SALT = "kmila.media"

def signed_media_url(name, request=None):
    token = signing.dumps(name, salt=SALT)
    url = reverse("protected-media", args=[token])
    return request.build_absolute_uri(url) if request is not None else url

class SignedImageField(serializers.ImageField):
    """ImageField that is written as usual but read as a signed, expiring URL."""

    def to_representation(self, value):
        if not value:
            return None
        return signed_media_url(value.name, self.context.get("request"))

@require_GET
def protected_media(request, token):
    try:
        name = signing.loads(token, salt=SALT, max_age=settings.MEDIA_URL_MAX_AGE)
    except signing.BadSignature:  # includes SignatureExpired
        raise Http404
    if not isinstance(name, str) or not default_storage.exists(name):
        raise Http404

    content_type = mimetypes.guess_type(name)[0] or "application/octet-stream"
    response = FileResponse(
        default_storage.open(name, "rb"),
        content_type=content_type,
        # Only images are rendered inline; anything else is downloaded.
        as_attachment=not content_type.startswith("image/"),
    )
    response["Cache-Control"] = "private, max-age=300"
    response["X-Content-Type-Options"] = "nosniff"
    response["Content-Security-Policy"] = "default-src 'none'; img-src 'self'; sandbox"
    return response
