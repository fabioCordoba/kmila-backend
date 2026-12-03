"""Upload paths with random names, so uploaded files cannot be guessed."""

import os
import uuid

from django.utils.deconstruct import deconstructible


@deconstructible
class RandomUploadTo:
    """upload_to callable: <prefix>/<uuid4><original extension>."""

    def __init__(self, prefix):
        self.prefix = prefix

    def __call__(self, instance, filename):
        ext = os.path.splitext(filename)[1].lower()[:10]
        return f"{self.prefix}/{uuid.uuid4().hex}{ext}"

    def __eq__(self, other):
        return isinstance(other, RandomUploadTo) and other.prefix == self.prefix
