import importlib.util
import json
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("n6", ROOT / "infrastructure/ovs/n6.py")
n6 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(n6)


class N6EvidenceTests(unittest.TestCase):
    def test_counts_are_keyed_by_flow_cookie(self):
        output = """OFPST_FLOW reply (OF1.3)
 cookie=0x34, duration=3s, table=0, n_packets=6, n_bytes=440, priority=200,tcp,actions=output:2
 cookie=0x35, duration=3s, table=0, n_packets=4, n_bytes=250, priority=200,tcp,actions=output:1
 cookie=0x36, duration=1s, table=0, n_packets=2, n_bytes=148, priority=300,tcp,actions=drop
"""
        self.assertEqual(n6.flow_counts(output), {0x34: 6, 0x35: 4, 0x36: 2})

    def test_reject_response_without_original_ue_source(self):
        response = 'HTTP/1.0 200 OK\n\n{"probe":"mec-n6","source":"10.47.0.1"}'
        with self.assertRaisesRegex(ValueError, "source"):
            n6.confirm_response(response, "10.46.0.3")

    def test_mec_response_must_come_from_a_ready_pod(self):
        data = {
            "pod_id": "mec-other",
            "request_id": "a" * 32,
            "payload": "x" * 32,
            "service_ms": 12.5,
        }
        response = (
            f'HTTP/1.0 200 OK\nX-Request-ID: {data["request_id"]}\n\n'
            + json.dumps(data)
        )
        with self.assertRaisesRegex(ValueError, "Ready endpoint"):
            n6.confirm_mec_response(response, {"mec-ready"})
