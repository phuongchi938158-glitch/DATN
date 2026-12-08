"""Render Open5GS and Compose inputs without accessing Docker or the network."""

import argparse
import json
from ipaddress import IPv4Address, IPv4Network
from pathlib import Path
import re
import sys

import yaml


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
NFS = ("nrf", "scp", "amf", "smf", "upf", "ausf", "udm", "udr", "nssf", "pcf", "bsf")
SERVICES = ("mongo", *NFS)


def read_yaml(path: Path) -> dict:
    result = yaml.safe_load(path.read_text())
    if not isinstance(result, dict):
        raise ValueError(f"{path}: expected a mapping")
    return result


def validate_topology(topology: dict) -> dict:
    core = topology["core"]
    bridge = IPv4Network(core["bridge_subnet"])
    ue = IPv4Network(core["ue_subnet"])
    if bridge.overlaps(ue):
        raise ValueError("Core bridge and UE pool overlap")
    if set(core["addresses"]) != set(SERVICES):
        raise ValueError("Core must define exactly one address for each Compose service")
    reserved = [
        core["bridge_gateway"],
        *core["addresses"].values(),
        topology["ran"]["gnb_address"],
        topology["ran"]["ue_address"],
    ]
    addresses = [IPv4Address(value) for value in reserved]
    if len(set(addresses)) != len(addresses):
        raise ValueError("Core bridge addresses must be unique")
    if any(
        address not in bridge or address in (bridge.network_address, bridge.broadcast_address)
        for address in addresses
    ):
        raise ValueError("Core and RAN addresses must be usable hosts in the core bridge")
    ue_gateway = IPv4Address(core["ue_gateway"])
    if ue_gateway not in ue or ue_gateway in (ue.network_address, ue.broadcast_address):
        raise ValueError("UE gateway must be usable in the UE pool")
    for key, expression in {
        "mcc": r"[0-9]{3}",
        "mnc": r"[0-9]{2,3}",
        "sd": r"[0-9a-fA-F]{6}",
        "dnn": r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?",
        "ue_tun": r"[a-zA-Z][a-zA-Z0-9_-]{0,14}",
    }.items():
        if not isinstance(core[key], str) or not re.fullmatch(expression, core[key]):
            raise ValueError(f"Invalid core.{key}")
    if core["sd"].lower() == "ffffff":
        raise ValueError("SD ffffff is reserved as the no-SD value")
    for key, maximum in (("tac", 0xFFFFFF), ("sst", 255)):
        if type(core[key]) is not int or not 1 <= core[key] <= maximum:
            raise ValueError(f"Invalid core.{key}")
    return core


def nf_configs(core: dict) -> dict[str, dict]:
    addresses = core["addresses"]
    plmn = {"mcc": core["mcc"], "mnc": core["mnc"]}
    slice_id = {"sst": core["sst"], "sd": core["sd"]}
    session = {
        "subnet": core["ue_subnet"],
        "gateway": core["ue_gateway"],
        "dnn": core["dnn"],
    }

    def bind(nf: str, port: int | None = None) -> dict:
        endpoint = {"address": addresses[nf]}
        if port is not None:
            endpoint["port"] = port
        return {"server": [endpoint]}

    def sbi(nf: str, via: str | None = "scp") -> dict:
        endpoint = bind(nf, 7777)
        if via:
            endpoint["client"] = {via: [{"uri": f"http://{addresses[via]}:7777"}]}
        return endpoint

    configs = {
        name: {name: {"sbi": sbi(name)}}
        for name in ("ausf", "udm", "udr", "pcf", "bsf", "nssf")
    }
    for name in ("udr", "pcf"):
        configs[name]["db_uri"] = f"mongodb://{addresses['mongo']}/open5gs"
    configs["nssf"]["nssf"]["sbi"]["client"]["nsi"] = [
        {"uri": f"http://{addresses['nrf']}:7777", "s_nssai": slice_id},
    ]
    configs["nrf"] = {"nrf": {"sbi": sbi("nrf", None), "serving": [{"plmn_id": plmn}]}}
    configs["scp"] = {"scp": {"sbi": sbi("scp", "nrf")}}
    configs["amf"] = {
        "amf": {
            "sbi": sbi("amf"),
            "ngap": bind("amf", 38412),
            "guami": [{"plmn_id": plmn, "amf_id": {"region": 2, "set": 1}}],
            "tai": [{"plmn_id": plmn, "tac": core["tac"]}],
            "plmn_support": [{"plmn_id": plmn, "s_nssai": [slice_id]}],
            "security": {
                "integrity_order": ["NIA2", "NIA1", "NIA0"],
                "ciphering_order": ["NEA2", "NEA1", "NEA0"],
            },
            "network_name": {"full": "MEC lab", "short": "MEC"},
            "amf_name": "mec-amf",
            "time": {"t3512": {"value": 540}},
        }
    }
    smf_pfcp = bind("smf", 8805)
    smf_pfcp["client"] = {"upf": [{"address": addresses["upf"], "port": 8805}]}
    configs["smf"] = {
        "smf": {
            "sbi": sbi("smf"),
            "pfcp": smf_pfcp,
            "gtpc": bind("smf", 2123),
            "gtpu": bind("smf", 2152),
            "session": [session],
            "dns": ["8.8.8.8", "8.8.4.4"],
            "mtu": 1400,
        },
    }
    configs["upf"] = {
        "upf": {
            "pfcp": bind("upf", 8805),
            "gtpu": bind("upf", 2152),
            "session": [{**session, "dev": core["ue_tun"]}],
        },
    }
    return configs


def render(topology: dict, versions: dict) -> dict[str, str]:
    core = validate_topology(topology)
    prefix = IPv4Network(core["ue_subnet"]).prefixlen
    env = {
        "CORE_SUBNET": core["bridge_subnet"],
        "CORE_GATEWAY": core["bridge_gateway"],
        "UE_TUN": core["ue_tun"],
        "UE_GATEWAY_CIDR": f"{core['ue_gateway']}/{prefix}",
        "OPEN5GS_COMMIT": versions["open5gs"]["commit"],
        "OPEN5GS_ARCHIVE_SHA256": versions["open5gs"]["archive_sha256"],
        "BASE_IMAGE": versions["images"]["ubuntu"],
        "MONGO_IMAGE": versions["images"]["mongo"],
        "FREEDIAMETER_REV": versions["meson_revisions"]["freeDiameter"],
        "LIBTINS_REV": versions["meson_revisions"]["libtins"],
        "PROMETHEUS_CLIENT_C_REV": versions["meson_revisions"]["prometheus-client-c"],
        "USRSCTP_REV": versions["meson_revisions"]["usrsctp"],
    }
    env.update({f"IP_{name.upper()}": core["addresses"][name] for name in SERVICES})
    for key, value in env.items():
        if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_./:@-]+", value):
            raise ValueError(f"Invalid Compose environment value for {key}")
    outputs = {"core.env": "".join(f"{key}={value}\n" for key, value in env.items())}
    for name, config in nf_configs(core).items():
        outputs[f"configs/{name}.yaml"] = yaml.safe_dump(json.loads(json.dumps(config)), sort_keys=False)
    return outputs


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=HERE / "generated")
    parser.add_argument("--check", action="store_true", help="check generated files for drift")
    args = parser.parse_args()
    try:
        outputs = render(
            read_yaml(ROOT / "config/topology.yaml"), read_yaml(ROOT / "config/versions.yaml")
        )
        for name, content in outputs.items():
            path = args.output / name
            if args.check:
                if not path.is_file() or path.read_text() != content:
                    raise ValueError(f"{path} is missing or stale. Run render.py.")
            else:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(content)
    except (OSError, ValueError, KeyError, TypeError, yaml.YAMLError) as error:
        print(f"Core configuration: {error}", file=sys.stderr)
        return 1
    print(f"{'Checked' if args.check else 'Rendered'} {len(outputs)} core files")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
