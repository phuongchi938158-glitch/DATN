from http.client import HTTPConnection
import json
from threading import Thread
import unittest

from mec_service.app import MecServer, Settings


class MecHttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        settings = Settings("unit-test-pod", 100, 1000, 64, 1)
        cls.server = MecServer(("127.0.0.1", 0), settings)
        cls.server_thread = Thread(target=cls.server.serve_forever)
        cls.server_thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server_thread.join()
        cls.server.server_close()

    def get(self, path):
        client = HTTPConnection(*self.server.server_address, timeout=2)
        try:
            client.request("GET", path)
            response = client.getresponse()
            return response.status, response.getheader("X-Request-ID"), json.load(response)
        finally:
            client.close()

    def test_health_and_readiness(self):
        for path in ("/healthz", "/readyz"):
            with self.subTest(path=path):
                status, _, body = self.get(path)
                self.assertEqual((status, body), (200, {"status": "ok"}))

    def test_work_reports_pod_request_id_and_payload(self):
        status, request_id, body = self.get("/work?iterations=100&payload_bytes=32")
        self.assertEqual(status, 200)
        self.assertEqual(body["pod_id"], "unit-test-pod")
        self.assertEqual(body["request_id"], request_id)
        self.assertRegex(request_id, r"^[0-9a-f]{32}$")
        self.assertEqual(body["payload"], "x" * 32)
        self.assertGreaterEqual(body["service_ms"], 0)

    def test_invalid_workload_returns_400(self):
        status, request_id, body = self.get("/work?iterations=1001")
        self.assertEqual(status, 400)
        self.assertEqual(body["request_id"], request_id)
        self.assertIn("error", body)
