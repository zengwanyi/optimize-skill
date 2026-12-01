"""Offline transport failure checks; never send API requests."""
import io
import json
from pathlib import Path
import ssl
import sys
import unittest
from unittest.mock import patch
import urllib.error

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from skilltrain import openai_backend


def reply(finish='stop'):
    return io.BytesIO(json.dumps({'choices': [{'finish_reason': finish,
                        'message': {'role': 'assistant', 'content': 'OK'}}]}).encode())


class RetryTests(unittest.TestCase):
    def setUp(self):
        env = patch.dict('os.environ', {'OPENAI_API_KEY': 'test-secret',
                                      'OPENAI_BASE_URL': 'https://example.invalid/v1'})
        env.start()
        self.addCleanup(env.stop)
        sleep = patch.object(openai_backend.time, 'sleep')
        self.sleep = sleep.start()
        self.addCleanup(sleep.stop)

    def call(self):
        return openai_backend.request([{'role': 'user', 'content': 'test'}], 'test', 60)

    def test_ssl_eof_recovers(self):
        error = urllib.error.URLError(ssl.SSLEOFError('connection closed'))
        with patch.object(openai_backend.urllib.request, 'urlopen', side_effect=[error, reply()]) as send:
            self.assertEqual(self.call()['content'], 'OK')
            self.assertEqual(send.call_count, 2)
            self.assertLessEqual(send.call_args.kwargs['timeout'], 60)
        self.sleep.assert_called_once_with(1)

    def test_bad_key_is_not_retried_and_is_redacted(self):
        error = urllib.error.HTTPError('url', 401, 'Unauthorized', {}, io.BytesIO(b'test-secret'))
        with patch.object(openai_backend.urllib.request, 'urlopen', side_effect=error) as send:
            with self.assertRaisesRegex(RuntimeError, r'HTTP 401: \[REDACTED\]'):
                self.call()
            self.assertEqual(send.call_count, 1)
        self.sleep.assert_not_called()

    def test_server_error_recovers(self):
        error = urllib.error.HTTPError('url', 502, 'Bad Gateway', {}, io.BytesIO(b'upstream'))
        with patch.object(openai_backend.urllib.request, 'urlopen', side_effect=[error, reply()]):
            self.assertEqual(self.call()['content'], 'OK')

    def test_connection_failures_are_bounded(self):
        with patch.object(openai_backend.urllib.request, 'urlopen', side_effect=TimeoutError) as send:
            with self.assertRaises(TimeoutError):
                self.call()
            self.assertEqual(send.call_count, 3)
        self.assertEqual(self.sleep.call_count, 2)

    def test_certificate_failure_is_not_retried(self):
        error = urllib.error.URLError(ssl.SSLCertVerificationError('invalid certificate'))
        with patch.object(openai_backend.urllib.request, 'urlopen', side_effect=error) as send:
            with self.assertRaises(urllib.error.URLError):
                self.call()
            self.assertEqual(send.call_count, 1)

    def test_truncation_is_still_rejected(self):
        with patch.object(openai_backend.urllib.request, 'urlopen', return_value=reply('length')) as send:
            with self.assertRaisesRegex(RuntimeError, 'truncated'):
                self.call()
            self.assertEqual(send.call_count, 1)

    def test_exhausted_deadline_sends_nothing(self):
        with patch.object(openai_backend.urllib.request, 'urlopen') as send:
            with patch.object(openai_backend.time, 'monotonic', side_effect=[0, 61]):
                with self.assertRaises(TimeoutError):
                    self.call()
            send.assert_not_called()


if __name__ == '__main__':
    unittest.main()
