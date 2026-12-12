"""Keep test request bodies in memory; the server's own upload spooling is tested separately."""
from functools import partial

import pytest
from werkzeug import test as werkzeug_test


@pytest.fixture(scope='session', autouse=True)
def in_memory_test_requests():
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(werkzeug_test, 'stream_encode_multipart',
                      partial(werkzeug_test.stream_encode_multipart, use_tempfile=False))
        yield
