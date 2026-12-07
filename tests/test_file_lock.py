"""Check real process exclusion and release, including exception exits."""

from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from skilltrain.file_lock import lock_exclusive


CHILD = """
import sys
from skilltrain.file_lock import lock_exclusive
with open(sys.argv[1], 'a+b') as stream:
    try:
        lock_exclusive(stream)
    except BlockingIOError:
        sys.exit(2)
"""


class ProcessLockTests(unittest.TestCase):
    def test_second_process_is_blocked_then_acquires_after_exception_close(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / '.lock'
            def attempt():
                result = subprocess.run([sys.executable, '-c', CHILD, str(path)],
                                        cwd=Path(__file__).resolve().parents[1],
                                        capture_output=True, text=True, timeout=15)
                self.assertIn(result.returncode, (0, 2), result.stderr)
                return result.returncode
            with self.assertRaisesRegex(RuntimeError, 'interrupted'):
                with path.open('a+b') as stream:
                    lock_exclusive(stream)
                    self.assertEqual(attempt(), 2)
                    raise RuntimeError('interrupted')
            self.assertEqual(attempt(), 0)
            self.assertEqual(attempt(), 0)


if __name__ == '__main__':
    unittest.main()
