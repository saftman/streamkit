import unittest
from pathlib import Path

from streamkit import obs


class TestDashboardLabels(unittest.TestCase):
    def test_simulated_controls_are_not_presented_as_live(self):
        web = Path(obs.__file__).resolve().parent / "web"
        dashboard = "\n".join(
            (web / name).read_text(encoding="utf-8")
            for name in ("index.html", "app.js")
        )
        readme = (web.parents[1] / "README.md").read_text(encoding="utf-8")

        for misleading in (
            "Ingest Preview",
            "real-time preview",
            "Reconnect this ingest",
            ">Fix<",
            "simulated",
        ):
            self.assertNotIn(misleading, dashboard)
        for misleading in ("Ingest Preview", "Reconnect this ingest", ">Fix<"):
            self.assertNotIn(misleading, readme)

        self.assertIn("Scene switching is not connected yet", dashboard)
        self.assertIn("shown disabled instead of simulated", readme)


if __name__ == "__main__":
    unittest.main()
