import importlib.util
from pathlib import Path
import unittest

import yaml


ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "ran_render", ROOT / "infrastructure/ueransim/render.py"
)
ran_render = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ran_render)


class UeransimConfigTests(unittest.TestCase):
    def test_render_aligns_ran_core_and_subscriber(self):
        topology = ran_render.read_yaml(ROOT / "config/topology.yaml")
        versions = ran_render.read_yaml(ROOT / "config/versions.yaml")
        core = topology["core"]
        core["mnc"] = "07"
        core["sd"] = "00a01f"
        secret = {"msin": "0000000001", "key": "a" * 32, "opc": "b" * 32}

        output = ran_render.render(topology, versions, secret)
        gnb = yaml.safe_load(output["gnb.yaml"])
        ue = yaml.safe_load(output["ue.yaml"])
        amf = core["addresses"]["amf"]
        slice_id = {"sst": core["sst"], "sd": 0x00A01F}

        self.assertEqual(gnb["amfConfigs"], [{"address": amf, "port": 38412}])
        self.assertEqual(ue["gnbSearchList"], [gnb["linkIp"]])
        self.assertEqual(ue["mnc"], "07")
        self.assertEqual(ue["supi"], "imsi-999070000000001")
        self.assertEqual(gnb["slices"], [slice_id])
        self.assertEqual(ue["sessions"], [{"type": "IPv4", "apn": core["dnn"], "slice": slice_id}])
        self.assertEqual(ue["configured-nssai"], [slice_id])
        self.assertEqual(ue["opType"], "OPC")
        self.assertEqual(ue["key"], secret["key"])
        self.assertIn(f"IP_UE={topology['ran']['ue_address']}\n", output["ran.env"])
        for token in (secret["key"], secret["opc"]):
            self.assertNotIn(token, output["ran.env"])
            self.assertNotIn(token, output["gnb.yaml"])
