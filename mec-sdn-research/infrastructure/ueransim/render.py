"""Render UERANSIM settings from the Core topology and private subscriber."""

import json
from ipaddress import IPv4Network
from pathlib import Path
import sys
from tempfile import NamedTemporaryFile

import yaml

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
CORE = HERE.parent / "open5gs"
sys.path.insert(0, str(CORE))
from provision import subscriber_document
from render import read_yaml, validate_topology


def render(topology: dict, versions: dict, secret: dict) -> dict[str, str]:
    core = validate_topology(topology)
    subscriber = subscriber_document(core, secret)
    ran = topology["ran"]
    plmn = {"mcc": core["mcc"], "mnc": core["mnc"]}
    slice_id = {"sst": core["sst"], "sd": int(core["sd"], 16)}
    gnb = {
        **plmn,
        "nci": "0x000000010",
        "idLength": 32,
        "tac": core["tac"],
        "linkIp": ran["gnb_address"],
        "ngapIp": ran["gnb_address"],
        "gtpIp": ran["gnb_address"],
        "amfConfigs": [{"address": core["addresses"]["amf"], "port": 38412}],
        "slices": [slice_id.copy()],
        "ignoreStreamIds": True,
    }
    ue = {
        **plmn,
        "supi": f"imsi-{subscriber['imsi']}",
        "protectionScheme": 0,
        "routingIndicator": "0000",
        "key": subscriber["security"]["k"],
        "op": subscriber["security"]["opc"],
        "opType": "OPC",
        "amf": subscriber["security"]["amf"],
        "tunNetmask": str(IPv4Network(core["ue_subnet"]).netmask),
        "gnbSearchList": [ran["gnb_address"]],
        "uacAic": {"mps": False, "mcs": False},
        "uacAcc": {"normalClass": 0, **{f"class{number}": False for number in range(11, 16)}},
        "sessions": [{"type": "IPv4", "apn": core["dnn"], "slice": slice_id.copy()}],
        "configured-nssai": [slice_id.copy()],
        "default-nssai": [slice_id.copy()],
        "integrity": {"IA1": True, "IA2": True, "IA3": True},
        "ciphering": {"EA1": True, "EA2": True, "EA3": True},
        "integrityMaxRate": {"uplink": "full", "downlink": "full"},
    }
    env = {
        "BASE_IMAGE": versions["images"]["ubuntu"],
        "UERANSIM_COMMIT": versions["ueransim"]["commit"],
        "UERANSIM_ARCHIVE_SHA256": versions["ueransim"]["archive_sha256"],
        "IP_GNB": ran["gnb_address"],
        "IP_UE": ran["ue_address"],
    }
    return {
        "ran.env": "".join(f"{name}={value}\n" for name, value in env.items()),
        "gnb.yaml": yaml.safe_dump(gnb, sort_keys=False),
        "ue.yaml": yaml.safe_dump(ue, sort_keys=False),
    }


def main() -> int:
    path = CORE / "subscriber.local.json"
    try:
        if path.stat().st_mode & 0o077:
            raise ValueError("subscriber.local.json must have mode 600")
        outputs = render(
            read_yaml(ROOT / "config/topology.yaml"),
            read_yaml(ROOT / "config/versions.yaml"),
            json.loads(path.read_text()),
        )
        generated = HERE / "generated"
        generated.mkdir(mode=0o700, exist_ok=True)
        generated.chmod(0o700)
        for name, content in outputs.items():
            with NamedTemporaryFile(mode="w", dir=generated, delete=False) as output:
                output.write(content)
                temporary = Path(output.name)
            # Only the file is mounted. Host access is restricted by the parent directory.
            temporary.chmod(0o644)
            temporary.replace(generated / name)
    except (OSError, ValueError, TypeError, KeyError, yaml.YAMLError) as error:
        print(f"RAN configuration: {error}", file=sys.stderr)
        return 1
    print("Rendered RAN environment and gNB/UE configs")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
