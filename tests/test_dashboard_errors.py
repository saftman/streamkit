import socket
import subprocess
import sys
import unittest
from contextlib import redirect_stderr
from io import StringIO

from streamkit import server as dashboard_server


def run_cli(*args):
    return subprocess.run(
        [sys.executable, "-m", "streamkit", *args],
        capture_output=True,
        text=True,
        check=False,
        timeout=20,
    )


class DashboardCliErrors(unittest.TestCase):
    def assert_clean_error(self, res):
        self.assertEqual(res.returncode, 2, res.stderr)
        self.assertIn("error:", res.stderr)
        self.assertNotIn("Traceback", res.stderr)
        self.assertNotIn("Traceback", res.stdout)

    def test_port_out_of_range(self):
        for port in ("70000", "-1"):
            with self.subTest(port=port):
                self.assert_clean_error(run_cli("dashboard", "--port", port))

    def test_port_already_in_use(self):
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            sock.bind(("127.0.0.1", 0))
            sock.listen(1)
            port = sock.getsockname()[1]
            self.assert_clean_error(run_cli("dashboard", "--port", str(port)))
        finally:
            sock.close()

    def test_server_main_returns_2_on_bind_failure(self):
        stderr = StringIO()
        with redirect_stderr(stderr):
            code = dashboard_server.main(["--host", "127.0.0.1", "--port", "70000"])
        self.assertEqual(code, 2)
        self.assertIn("error: cannot start dashboard", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()
