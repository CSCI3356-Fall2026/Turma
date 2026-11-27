"""Test runner that keeps uploaded and generated files out of the real media/ folder.

Several tests run `manage.py seed` (which now writes demo listing photos) or upload images. This
points MEDIA_ROOT at a temporary folder for the whole run and deletes it afterwards.
"""

import shutil
import tempfile

from django.test.runner import DiscoverRunner
from django.test.utils import override_settings


class TempMediaRunner(DiscoverRunner):
    def setup_test_environment(self, **kwargs):
        super().setup_test_environment(**kwargs)
        self._media = tempfile.mkdtemp(prefix="turma-test-media-")
        self._media_override = override_settings(MEDIA_ROOT=self._media)
        self._media_override.enable()

    def teardown_test_environment(self, **kwargs):
        self._media_override.disable()
        shutil.rmtree(self._media, ignore_errors=True)
        super().teardown_test_environment(**kwargs)
