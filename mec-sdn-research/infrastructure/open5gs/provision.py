"""Insert a lab subscriber in the running Phase 1 MongoDB on explicit invocation."""

import argparse
import json
from pathlib import Path
import re
import subprocess
import sys

from render import HERE, ROOT, read_yaml, render, validate_topology


def subscriber_document(core: dict, secret: dict) -> dict:
    prefix = core["mcc"] + core["mnc"]
    if not re.fullmatch(rf"[0-9]{{{15 - len(prefix)}}}", secret["msin"]):
        raise ValueError("Subscriber MSIN must make a 15-digit IMSI with the configured PLMN")
    for field in ("key", "opc"):
        if not re.fullmatch(r"[0-9a-fA-F]{32}", secret[field]):
            raise ValueError(f"Subscriber {field} must be 32 hexadecimal digits")
    ambr = {direction: {"value": 1_000_000_000, "unit": 0} for direction in ("uplink", "downlink")}
    return {
        "schema_version": 1,
        "imsi": prefix + secret["msin"],
        "msisdn": [],
        "imeisv": [],
        "mme_host": [],
        "mm_realm": [],
        "purge_flag": [],
        "slice": [{
            "sst": core["sst"],
            "sd": core["sd"].lower(),
            "default_indicator": True,
            "session": [{
                "name": core["dnn"],
                "type": 1,
                "qos": {
                    "index": 9,
                    "arp": {
                        "priority_level": 8,
                        "pre_emption_capability": 1,
                        "pre_emption_vulnerability": 2,
                    },
                },
                "ambr": ambr,
                "pcc_rule": [],
            }],
        }],
        "security": {"k": secret["key"].lower(), "op": None, "opc": secret["opc"].lower(), "amf": "8000"},
        "ambr": ambr,
        "access_restriction_data": 32,
        "network_access_mode": 0,
        "subscriber_status": 0,
        "operator_determined_barring": 0,
        "subscribed_rau_tau_timer": 12,
        "__v": 0,
    }


def mongo_script(document: dict) -> str:
    return "const subscriber = " + json.dumps(document) + ";\n" + """
let stage = "index creation";
try {
    const collection = db.getCollection("subscribers");
    collection.createIndex({imsi: 1}, {unique: true});
    stage = "subscriber upsert";
    const result = collection.updateOne(
        {imsi: subscriber.imsi}, {$setOnInsert: subscriber}, {upsert: true}
    );
    stage = "subscriber readback";
    const expectedSlice = subscriber.slice[0];
    const existing = collection.findOne({
        imsi: subscriber.imsi,
        "security.k": subscriber.security.k,
        "security.opc": subscriber.security.opc,
        "security.amf": subscriber.security.amf,
        slice: {$elemMatch: {
            default_indicator: true,
            sst: expectedSlice.sst,
            sd: expectedSlice.sd,
            session: {$elemMatch: {name: expectedSlice.session[0].name, type: 1}},
        }},
    }, {_id: 1});
    if (!existing) {
        throw new Error("subscriber settings differ");
    }
    print(result.upsertedCount === 1 ? "Subscriber inserted" : "Subscriber already matches");
} catch (error) {
    printjson({error: "Subscriber provisioning failed", stage, type: error.name, mongoCode: error.code});
    quit(1);
}
"""


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--docker-snap", action="store_true",
        help="load the Snap Compose override",
    )
    parser.add_argument("--sudo", action="store_true", help="run the Docker CLI via sudo")
    parser.add_argument("secrets", type=Path)
    args = parser.parse_args()
    try:
        topology = read_yaml(ROOT / "config/topology.yaml")
        versions = read_yaml(ROOT / "config/versions.yaml")
        env = HERE / "generated/core.env"
        if env.read_text() != render(topology, versions)["core.env"]:
            raise ValueError("Core environment is stale. Run render.py.")
        if args.secrets.stat().st_mode & 0o077:
            raise ValueError("Subscriber file must be private. Use chmod 600.")
        secret = json.loads(args.secrets.read_text())
        document = subscriber_document(validate_topology(topology), secret)
    except json.JSONDecodeError:
        print("Invalid subscriber JSON", file=sys.stderr)
        return 1
    except (KeyError, OSError, ValueError, TypeError) as error:
        print(f"Could not prepare subscriber: {error}", file=sys.stderr)
        return 1

    command = ["sudo", "docker"] if args.sudo else ["docker"]
    command.extend([
        "compose", "--project-name", "mec-core", "--env-file", str(env),
        "-f", str(HERE / "compose.yaml"),
    ])
    if args.docker_snap:
        command.extend(["-f", str(HERE / "compose.snap.yaml")])
    command.extend([
        "exec", "-T", "mongo", "mongosh", "--quiet", "mongodb://127.0.0.1/open5gs",
        "--file", "/dev/stdin",
    ])
    try:
        return subprocess.run(command, input=mongo_script(document), text=True, check=False).returncode
    except OSError as error:
        print(f"Could not run Docker Compose: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
