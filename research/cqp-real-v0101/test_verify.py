"""Offline request/response checks before running the actual Bitmagnet stack."""
import io
import json
import unittest
import urllib.error
from unittest.mock import patch
import verify


class TestPublicFixtureTransport(unittest.TestCase):
    def test_http503_stays_failed_status(self):
        err=urllib.error.HTTPError('http://fixture.invalid',503,'upstream error',{},io.BytesIO(b'{"errors":["unavailable"]}'))
        with patch('urllib.request.urlopen',side_effect=err):
            code,body=verify.request('http://fixture.invalid')
        self.assertEqual(code,503)
        self.assertEqual(json.loads(body)['errors'],['unavailable'])

    def test_clean_empty_remains_empty(self):
        self.assertEqual(verify.parse_json(b'{"results":[]}')['results'],[])

    def test_malformed_response_cannot_be_clean_empty(self):
        with self.assertRaises(json.JSONDecodeError):
            verify.parse_json(b'{"unexpected":')

    def test_fixture_auth_is_scoped(self):
        self.assertTrue(verify.BASIC.startswith('Basic '))
        self.assertNotIn('infoHash',verify.BASIC)


if __name__ == '__main__': unittest.main()
