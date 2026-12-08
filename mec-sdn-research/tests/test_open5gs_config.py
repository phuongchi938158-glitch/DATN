from copy import deepcopy
import importlib.util
from pathlib import Path
import unittest

import yaml


ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "core_render", ROOT / "infrastructure/open5gs/render.py"
)
core_render = importlib.util.module_from_spec(spec)
spec.loader.exec_module(core_render)


class Open5GSConfigTests(unittest.TestCase):
    topology = core_render.read_yaml(ROOT / "config/topology.yaml")
    versions = core_render.read_yaml(ROOT / "config/versions.yaml")

    def test_open5gs_endpoints_match_topology(self):
        files = core_render.render(self.topology, self.versions)
        core = self.topology["core"]
        amf = yaml.safe_load(files["configs/amf.yaml"])["amf"]
        smf = yaml.safe_load(files["configs/smf.yaml"])["smf"]
        upf = yaml.safe_load(files["configs/upf.yaml"])["upf"]
        nssf = yaml.safe_load(files["configs/nssf.yaml"])["nssf"]
        self.assertEqual(amf["ngap"]["server"][0]["address"], core["addresses"]["amf"])
        self.assertEqual(amf["time"]["t3512"]["value"], 540)
        self.assertTrue(smf["dns"])
        self.assertEqual(smf["pfcp"]["client"]["upf"], upf["pfcp"]["server"])
        self.assertEqual(amf["plmn_support"][0]["s_nssai"][0], nssf["sbi"]["client"]["nsi"][0]["s_nssai"])
        self.assertEqual(upf["session"][0], {**smf["session"][0], "dev": core["ue_tun"]})
        self.assertEqual(len(files), 12)

    def test_rejects_overlapping_pools(self):
        topology = deepcopy(self.topology)
        topology["core"]["ue_subnet"] = topology["core"]["bridge_subnet"]
        with self.assertRaisesRegex(ValueError, "overlap"):
            core_render.render(topology, self.versions)

    def test_rejects_duplicate_core_and_ran_addresses(self):
        topology = deepcopy(self.topology)
        topology["ran"]["gnb_address"] = topology["core"]["addresses"]["amf"]
        with self.assertRaisesRegex(ValueError, "unique"):
            core_render.render(topology, self.versions)
