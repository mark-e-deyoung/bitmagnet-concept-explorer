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
            status, result = assert_e2e.bce('fixture-source-one', auth=False)
        self.assertEqual(status, 401)
        self.assertEqual(result.get('status'), 'http_error_without_json')

    def test_upstream_503_json_preserves_error(self):
        err = urllib.error.HTTPError('http://cqp-bce:3086', 503, 'Service Unavailable', {}, io.BytesIO(json.dumps({'error':'fixture refusal'}).encode()))
        with mock.patch.object(assert_e2e.urllib.request, 'urlopen', side_effect=err):
            status, result = assert_e2e.bce('simulate-503')
        self.assertEqual(status, 503)
        self.assertEqual(result['error'], 'fixture refusal')

if __name__ == '__main__':
    unittest.main()
