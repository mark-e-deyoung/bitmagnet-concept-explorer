"""No-network regression for BCE's plain-text HTTP errors in the RDTE probe."""
import io
import json
import unittest
from unittest import mock
import urllib.error

import assert_e2e

class TestBCEErrorResponse(unittest.TestCase):
    def test_auth_401_is_plain_text_not_json(self):
        err = urllib.error.HTTPError('http://cqp-bce:3086', 401, 'Unauthorized', {}, io.BytesIO(b'authentication required\n'))
        with mock.patch.object(assert_e2e.urllib.request, 'urlopen', side_effect=err):
            status, result = assert_e2e.bce('fictional source one', auth=False)
        self.assertEqual(status, 401)
        self.assertEqual(result.get('status'), 'http_error_without_json')

    def test_upstream_503_json_preserves_error(self):
        err = urllib.error.HTTPError('http://cqp-bce:3086', 503, 'Service Unavailable', {}, io.BytesIO(json.dumps({'error':'fixture refusal'}).encode()))
        with mock.patch.object(assert_e2e.urllib.request, 'urlopen', side_effect=err):
            status, result = assert_e2e.bce('simulate 503')
        self.assertEqual(status, 503)
        self.assertEqual(result['error'], 'fixture refusal')

    def test_waits_for_searxng_before_search(self):
        class Ready:
            status = 200
            def __enter__(self): return self
            def __exit__(self, *args): return False
        responses = [urllib.error.URLError('connection refused'), Ready()]
        with mock.patch.object(assert_e2e.urllib.request, 'urlopen', side_effect=responses) as get, \
             mock.patch.object(assert_e2e.time, 'sleep') as sleep:
            assert_e2e.wait_searx_ready(attempts=2)
        self.assertEqual(get.call_count, 2)
        sleep.assert_called_once()

    def test_searxng_startup_refusal_is_bounded(self):
        with mock.patch.object(assert_e2e.urllib.request, 'urlopen', side_effect=urllib.error.URLError('not up')) as get, \
             mock.patch.object(assert_e2e.time, 'sleep'):
            with self.assertRaisesRegex(RuntimeError, 'not ready'):
                assert_e2e.wait_searx_ready(attempts=2)
        self.assertEqual(get.call_count, 2)

if __name__ == '__main__':
    unittest.main()
