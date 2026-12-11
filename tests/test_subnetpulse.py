import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.error import HTTPError, URLError

from subnetpulse.anomalies import detect_anomalies
from subnetpulse.cli import main
from subnetpulse.client import MockSource, SourceError, TaoswapSource
from subnetpulse.dashboard import make_handler
from subnetpulse.metrics import compute_metrics, entropy
from subnetpulse.store import Store


METAGRAPH = {
    "subnet": {"id": 1, "name": "Alpha <Beta>"},
    "count": 4,
    "neurons": [
        {"uid": 0, "stake": "4", "vtrust": "0.8", "consensus": 0.4, "incentive": 1,
         "emission": 0, "last_update": 100, "hotkey": "first", "weights": [[2, 1]]},
        {"uid": 1, "stake": 0, "vtrust": 0.7, "emission": 4, "validator_permit": False},
        {"uid": 2, "stake": 0, "vtrust": 0},
        {"uid": 0, "mechid": 1, "stake": 10},
    ],
}
CATALOG = {"results": [{"id": 1, "symbol": "α", "name": "<Alpha>"}]}


def response(payload):
    return io.BytesIO(json.dumps(payload).encode())


class ClientTests(unittest.TestCase):
    @patch("subnetpulse.client.urlopen")
    def test_mapping(self, request):
        request.return_value = response(METAGRAPH)
        snapshot = TaoswapSource(timeout=3).fetch_snapshot(1)
        request.assert_called_once_with("https://api.taoswap.org/metagraph/1/", timeout=3)
        first, second, third = snapshot["neurons"]
        self.assertEqual(first, {
            "uid": 0, "stake": 4.0, "validator_trust": 0.8, "consensus": 0.4,
            "incentive": 1.0, "emission": 0.0, "last_update": 100, "hotkey": "first",
            "weights": {"2": 1.0}, "active": True, "validator_permit": True,
        })
        self.assertTrue(second["active"])
        self.assertFalse(second["validator_permit"])
        self.assertFalse(third["active"])
        self.assertEqual(third["weights"], {})

    @patch("subnetpulse.client.urlopen")
    def test_catalog(self, request):
        request.return_value = response(CATALOG)
        self.assertEqual(TaoswapSource().list_subnets(), CATALOG["results"])
        request.assert_called_once_with("https://api.taoswap.org/v2/subnets/", timeout=10)

    @patch("subnetpulse.client.urlopen")
    def test_graceful_errors(self, request):
        for error in (TimeoutError("timeout"), URLError("offline"),
                      HTTPError("https://api.taoswap.org", 503, "Unavailable", {}, None)):
            with self.subTest(error=error), self.assertRaises(SourceError):
                request.side_effect = error
                TaoswapSource().fetch_snapshot(1)
        request.side_effect = None
        request.return_value = io.BytesIO(b"invalid JSON")
        with self.assertRaises(SourceError):
            TaoswapSource().list_subnets()
        request.return_value = response({"neurons": []})
        with self.assertRaises(SourceError):
            TaoswapSource().fetch_snapshot(1)


class AnalyticsTests(unittest.TestCase):
    def test_metrics_and_anomalies(self):
        source = MockSource()
        history = [source.fetch_snapshot(1) for _ in range(3)]
        current = source.fetch_snapshot(1)
        current["neurons"] = current["neurons"][:3]
        current["neurons"][0].update(stake=200, emission=200)
        current["neurons"][1]["weights"] = current["neurons"][0]["weights"]
        metrics = compute_metrics(current, history[-1])
        self.assertEqual(metrics["nakamoto"], 1)
        self.assertEqual(metrics["deregistered"], 5)
        self.assertEqual(metrics["churn"], 5 / 8)
        self.assertAlmostEqual(sum(metrics["emission_share"].values()), 1)
        self.assertEqual(entropy([1, 1]), 1)
        self.assertEqual({alert["kind"] for alert in detect_anomalies(current, history)}, {
            "deregistration_spike", "concentration_jump", "emission_z_score", "weight_copying",
        })

    def test_empty_and_replaced_neuron(self):
        previous = MockSource().fetch_snapshot(1)
        current = {**previous, "neurons": [{**previous["neurons"][0], "hotkey": "replacement"}]}
        metrics = compute_metrics(current, previous)
        self.assertEqual((metrics["added"], metrics["deregistered"]), (1, 8))
        self.assertEqual(compute_metrics({"neurons": []})["health_score"], 0)


class IntegrationTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "test.sqlite3"
        self.store = Store(self.path)

    @patch("subnetpulse.client.urlopen")
    def test_cli_live_and_history(self, request):
        request.side_effect = [response(METAGRAPH), response(METAGRAPH), URLError("offline")]
        with redirect_stdout(io.StringIO()) as output, redirect_stderr(io.StringIO()) as errors:
            args = ["--db", str(self.path)]
            self.assertEqual(main(args + ["report", "1", "--live"]), 0)
            self.assertEqual(main(args + ["watch", "1", "--live", "--once"]), 0)
            self.assertEqual(main(args + ["top"]), 0)
            self.assertEqual(main(args + ["report", "1", "--live"]), 1)
        self.assertIn("Health score", output.getvalue())
        self.assertIn("offline", errors.getvalue())
        series = self.store.load_series(1)
        self.assertEqual(len(series), 2)
        self.assertEqual(self.store.load_series(1, 1), series[-1:])
        alerts = [{"kind": "test", "message": "Saved alert"}]
        self.store.save_alerts(1, series[-1]["timestamp"], alerts)
        self.assertEqual(self.store.load_alerts(1), alerts)

    @patch("subnetpulse.client.urlopen")
    def test_dashboard(self, request):
        request.side_effect = [response(CATALOG), response(METAGRAPH), response(CATALOG)]
        handler = make_handler(self.store, TaoswapSource(), 15)
        def read(path):
            connection = Mock()
            connection.makefile.return_value = io.BytesIO(
                f"GET {path} HTTP/1.1\r\nHost: localhost\r\n\r\n".encode()
            )
            with redirect_stderr(io.StringIO()):
                handler(connection, ("127.0.0.1", 0), Mock())
            return b"".join(call.args[0] for call in connection.sendall.call_args_list).decode()

        index = read("/")
        self.assertIn("&lt;Alpha&gt;", index)
        self.assertIn("Awaiting snapshot", index)
        self.assertIn('http-equiv="refresh" content="15"', index)
        detail = read("/subnet/1")
        self.assertIn("Alpha &lt;Beta&gt;", detail)
        self.assertIn("Health score", detail)
        self.assertIn("Alerts", detail)
        self.assertIn("Emission by neuron", detail)
        self.assertIn("/ 100", read("/"))
        self.assertIn("Health score", read("/subnet/1"))
        self.assertIn("404", read("/missing").splitlines()[0])
        self.assertEqual(request.call_count, 3)
