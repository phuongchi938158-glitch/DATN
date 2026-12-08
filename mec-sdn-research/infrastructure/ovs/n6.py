"""Provision and verify the dedicated OVS N6 lab bridge."""

import argparse
from ipaddress import IPv4Address, IPv4Network, ip_network
import json
from pathlib import Path
import re
import subprocess
import sys

import yaml

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
IMAGE = "mec-n6-tools:ubuntu24.04"
PROBE = "mec-n6-probe"
LABEL = "mec.n6.role"
ROUTE_PROTOCOL = "242"
HTTP = """exec 3<>"/dev/tcp/$1/$2"
printf 'GET %s HTTP/1.0\r\nHost: mec-n6\r\n\r\n' "$3" >&3
cat <&3"""


def command(*args, capture=False, check=True):
    return subprocess.run(args, text=True, check=check, capture_output=capture, timeout=45)


def docker(*args, **kwargs):
    return command("docker", *args, **kwargs)


def docker_object(kind, name, required=True):
    result = docker(kind, "inspect", name, capture=True, check=False)
    if result.returncode:
        if not required and ("No such" in result.stderr):
            return None
        raise ValueError(result.stderr.strip() or f"Cannot inspect {kind} {name}")
    return json.loads(result.stdout)[0]


def named_container(project, service):
    name = docker(
        "ps", "--filter", f"label=com.docker.compose.project={project}", "--filter",
        f"label=com.docker.compose.service={service}", "--format", "{{.Names}}", capture=True,
    ).stdout.splitlines()
    if len(name) != 1:
        raise ValueError(f"Expected one running container for {project}/{service}")
    return name[0]


def configuration():
    topology = yaml.safe_load((ROOT / "config/topology.yaml").read_text())
    desired = yaml.safe_load((HERE / "desired-state.yaml").read_text())
    n6 = topology["n6"]
    subnet = IPv4Network(n6["subnet"])
    ue = IPv4Network(topology["core"]["ue_subnet"])
    upf, edge = IPv4Address(n6["upf_address"]), IPv4Address(n6["edge_address"])
    if subnet.prefixlen != 30 or ue.overlaps(subnet) or {upf, edge} != set(subnet.hosts()):
        raise ValueError("N6 needs a separate /30 with one address per endpoint")
    ports = desired["ports"]
    names = [n6["ovs_bridge"], *(p[k] for p in ports.values() for k in ("host", "peer"))]
    if len(set(names)) != 5 or any(not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_-]{0,14}", n) for n in names):
        raise ValueError("OVS bridge and four veth names must be unique Linux interface names")
    if {ports["upf"]["ofport"], ports["edge"]["ofport"]} != {1, 2}:
        raise ValueError("Expected OpenFlow ports 1 and 2")
    if desired["protocol"] != "OpenFlow13" or not desired["forwarding"]["allow_arp_between_ports"]:
        raise ValueError("This link requires OpenFlow13 and bidirectional ARP")
    port = topology["kubernetes"]["node_port"]
    if type(port) is not int or not 1024 <= port <= 65535:
        raise ValueError("Invalid TCP probe port")
    return {
        "BRIDGE": n6["ovs_bridge"], "PROTOCOL": desired["protocol"], "N6_SUBNET": str(subnet),
        "UPF_ADDRESS": str(upf), "EDGE_ADDRESS": str(edge), "UE_SUBNET": str(ue),
        "UPF_CIDR": f"{upf}/{subnet.prefixlen}", "EDGE_CIDR": f"{edge}/{subnet.prefixlen}",
        "UPF_PORT": ports["upf"]["host"], "UPF_PEER": ports["upf"]["peer"],
        "EDGE_PORT": ports["edge"]["host"], "EDGE_PEER": ports["edge"]["peer"],
        "UPF_OFPORT": str(ports["upf"]["ofport"]), "EDGE_OFPORT": str(ports["edge"]["ofport"]),
        "ALLOW_ARP": "1", "ALLOW_ICMP": str(int(desired["forwarding"]["allow_icmp"])),
        "PROBE_PORT": str(port),
        "KIND_CLUSTER": topology["kubernetes"]["cluster_name"],
        "KUBE_CONTEXT": topology["kubernetes"]["kube_context"],
    }


def helper(env, operation, capture=False):
    args = ["run", "--rm", "--cap-drop", "ALL"]
    if operation in ("police-read", "police-set", "police-dry-run"):
        args.extend(["--network", "none"])
    else:
        args.extend(["--network", "host", "--pid", "host", "--cap-add", "NET_ADMIN",
                     "--cap-add", "SYS_ADMIN", "--security-opt", "apparmor=unconfined"])
        if env.get("EDGE_KIND") == "1" and operation in ("apply", "inspect"):
            # Procfs restricts access to the privileged kind node's namespace handle.
            args.extend(["--cap-add", "SYS_PTRACE"])
    args.extend(["--mount", "type=bind,src=/run/openvswitch,dst=/run/openvswitch,readonly"])
    for key, value in env.items():
        args.extend(["-e", f"{key}={value}"])
    return docker(*args, IMAGE, "bash", "/usr/local/share/mec-n6/link.sh", operation, capture=capture)


def require_probe(optional=False):
    obj = docker_object("container", PROBE, required=not optional)
    if obj and (
        (obj["Config"]["Labels"] or {}).get(LABEL) != "phase3-probe"
        or obj["HostConfig"]["NetworkMode"] != "none"
    ):
        raise ValueError(f"Refusing to use unowned container {PROBE}")
    return obj


def kind_endpoint(env):
    name = f'{env["KIND_CLUSTER"]}-control-plane'
    endpoint = docker_object("container", name)
    labels = endpoint["Config"]["Labels"] or {}
    if labels.get("io.x-k8s.kind.cluster") != env["KIND_CLUSTER"] or labels.get("io.x-k8s.kind.role") != "control-plane":
        raise ValueError(f"Refusing to use {name} as the configured kind control plane")
    return endpoint


def endpoints(env, edge):
    upf = docker_object("container", named_container("mec-core", "upf"))
    target = require_probe() if edge == "probe" else kind_endpoint(env)
    for name, endpoint in (("UPF", upf), ("EDGE", target)):
        if not endpoint["State"]["Running"]:
            raise ValueError(f"{name} is not running")
        env[f"{name}_PID"] = str(endpoint["State"]["Pid"])
    env["EDGE_KIND"] = "1" if edge == "kind" else "0"


def preflight(env):
    planned = IPv4Network(env["N6_SUBNET"])
    observed = []
    routes = json.loads(command("ip", "-j", "-4", "route", "show", "table", "all", capture=True).stdout)
    observed.extend((r["dst"], "host route") for r in routes if r.get("dst") not in (None, "default", "0.0.0.0/0"))
    ids = docker("network", "ls", "-q", capture=True).stdout.split()
    networks = json.loads(docker("network", "inspect", *ids, capture=True).stdout) if ids else []
    for obj in networks:
        observed.extend(
            (entry["Subnet"], obj["Name"]) for entry in obj["IPAM"]["Config"] or [] if "Subnet" in entry
        )
    for cidr, source in observed:
        existing = ip_network(cidr, strict=False)
        if existing.version == 4 and existing.overlaps(planned):
            raise ValueError(f"N6 subnet {planned} overlaps {source}: {existing}")


def ue_route(ue, env, tun, operation):
    route = f'{env["EDGE_ADDRESS"]}/32'
    docker("exec", ue, "ip", "route", operation, route, "dev", tun, "proto", ROUTE_PROTOCOL)


def get_tun(ue, env):
    interfaces = json.loads(docker("exec", ue, "ip", "-j", "-4", "address", "show", capture=True).stdout)
    pool = IPv4Network(env["UE_SUBNET"])
    addresses = [
        (i["ifname"], a["local"]) for i in interfaces if i["ifname"].startswith("uesimtun")
        for a in i["addr_info"] if IPv4Address(a["local"]) in pool
    ]
    if len(addresses) != 1:
        raise ValueError("Expected one active IPv4 UE TUN address")
    return addresses[0]


def apply(env, edge):
    preflight(env)
    ue = named_container("mec-ran", "ue")
    tun, _ = get_tun(ue, env)
    if require_probe(optional=True):
        raise ValueError("N6 probe already exists; use inspect or cleanup first")
    route = docker("exec", ue, "ip", "route", "show", f'{env["EDGE_ADDRESS"]}/32', capture=True)
    if route.stdout:
        raise ValueError("UE already has a route to the N6 endpoint")
    if edge == "probe":
        docker("run", "-d", "--network", "none", "--cap-drop", "ALL", "--name", PROBE,
               "--label", f"{LABEL}=phase3-probe", IMAGE, "python3", "-u",
               "/usr/local/share/mec-n6/probe.py", env["PROBE_PORT"])
    bridge_created = False
    try:
        endpoints(env, edge)
        helper(env, "apply")
        bridge_created = True
        ue_route(ue, env, tun, "add")
    except (ValueError, subprocess.SubprocessError):
        if bridge_created:
            helper(env, "cleanup")
        if edge == "probe":
            docker("rm", "-f", PROBE)
        raise


def cleanup(env):
    probe = require_probe(optional=True)
    helper(env, "cleanup")
    result = docker(
        "ps", "--filter", "label=com.docker.compose.project=mec-ran",
        "--filter", "label=com.docker.compose.service=ue", "--format", "{{.Names}}", capture=True,
    )
    for ue in result.stdout.splitlines():
        route = f'{env["EDGE_ADDRESS"]}/32'
        owned = docker("exec", ue, "ip", "route", "show", "exact", route, "proto", ROUTE_PROTOCOL, capture=True)
        if owned.stdout:
            docker("exec", ue, "ip", "route", "del", route, "proto", ROUTE_PROTOCOL)
    if probe:
        docker("rm", "-f", PROBE)


def flow_counts(output):
    return {
        int(cookie, 16): int(packets) for cookie, packets in
        re.findall(r"cookie=(0x[0-9a-f]+),[^\n]*?n_packets=(\d+)", output)
    }


def request(ue, env, path="/n6", check=True):
    return docker("exec", ue, "timeout", "6", "bash", "-c", HTTP, "n6-check",
                  env["EDGE_ADDRESS"], env["PROBE_PORT"], path, capture=True, check=check)


def confirm_response(response, source):
    headers, body = response.split("\n\n", 1)
    if not headers.startswith("HTTP/1.0 200") or json.loads(body) != {"probe": "mec-n6", "source": source}:
        raise ValueError("Unexpected HTTP response or UE source address")
    print(response.rstrip(), flush=True)


def ready_mec_pods(env):
    result = command(
        "kubectl", "--context", env["KUBE_CONTEXT"], "--request-timeout=10s", "-n", "mec",
        "get", "endpointslice", "-l", "kubernetes.io/service-name=mec", "-o", "json", capture=True,
    )
    pods = {
        ep["targetRef"]["name"] for item in json.loads(result.stdout)["items"]
        for ep in item["endpoints"] if ep["conditions"].get("ready") is True
        and ep.get("targetRef", {}).get("kind") == "Pod"
    }
    if not pods:
        raise ValueError("MEC has no Ready Pod in its EndpointSlices")
    return pods


def confirm_mec_response(response, pods):
    headers, body = response.split("\n\n", 1)
    data = json.loads(body)
    request_id = data.get("request_id", "")
    if (
        not headers.startswith("HTTP/1.0 200") or data.get("pod_id") not in pods
        or not re.fullmatch(r"[a-f0-9]{32}", request_id)
        or f"x-request-id: {request_id}" not in headers.lower().splitlines()
        or data.get("payload") != "x" * 32
        or not isinstance(data.get("service_ms"), (int, float)) or data["service_ms"] < 0
    ):
        raise ValueError("MEC response does not match the Ready endpoint and requested workload")
    print(response.rstrip(), flush=True)


def verify(env, edge):
    endpoints(env, edge)
    ue = named_container("mec-ran", "ue")
    tun, source = get_tun(ue, env)
    route = docker("exec", ue, "ip", "-j", "route", "get", env["EDGE_ADDRESS"], capture=True)
    if json.loads(route.stdout)[0]["dev"] != tun:
        raise ValueError("UE route must use its PDU TUN interface")
    print(route.stdout.rstrip())
    before = helper(env, "flows", capture=True).stdout
    path = "/n6"
    confirm = confirm_response
    expected = source
    if edge == "kind":
        expected = ready_mec_pods(env)
        confirm = confirm_mec_response
        path = "/work?iterations=75000&payload_bytes=32"
        for probe_path in ("/healthz", "/readyz"):
            response = request(ue, env, probe_path).stdout
            header, body = response.split("\n\n", 1)
            if not header.startswith("HTTP/1.0 200") or json.loads(body) != {"status": "ok"}:
                raise ValueError(f"MEC {probe_path} failed from the UE")
            print(f"{probe_path}: HTTP 200")
    confirm(request(ue, env, path).stdout, expected)
    after = helper(env, "flows", capture=True).stdout
    print(after.rstrip())
    initial, final = flow_counts(before), flow_counts(after)
    if any(final.get(cookie, 0) <= initial.get(cookie, 0) for cookie in (0x34, 0x35)):
        raise ValueError("OVS TCP counters failed to advance in both directions")
    try:
        helper(env, "block")
        blocked = request(ue, env, path, check=False)
        drops = helper(env, "flows", capture=True).stdout
        if blocked.returncode != 124 or not flow_counts(drops).get(0x36):
            raise ValueError("Negative control did not time out and increment the OVS drop counter")
        print(f"Negative control: timeout (124), drop packets={flow_counts(drops)[0x36]}")
    finally:
        helper(env, "unblock")
    confirm(request(ue, env, path).stdout, expected)
    helper(env, "inspect")
    print("UE-to-N6 OpenFlow traversal verified")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("apply", "inspect", "verify", "police", "cleanup"))
    parser.add_argument("--edge", choices=("probe", "kind"), default="probe")
    parser.add_argument("--rate", type=int, default=0)
    parser.add_argument("--burst", type=int, default=0)
    args = parser.parse_args()
    try:
        env = configuration()
        if args.operation == "apply":
            apply(env, args.edge)
        elif args.operation == "cleanup":
            cleanup(env)
        elif args.operation == "verify":
            verify(env, args.edge)
        elif args.operation == "inspect":
            endpoints(env, args.edge)
            helper(env, "inspect")
            helper(env, "flows")
        else:
            if min(args.rate, args.burst) < 0 or max(args.rate, args.burst) > 2**31 - 1:
                raise ValueError("Policing rate and burst must be nonnegative 32-bit values")
            helper({**env, "RATE": str(args.rate), "BURST": str(args.burst)}, "police")
    except (ValueError, OSError, KeyError, subprocess.SubprocessError) as error:
        print(f"N6: {error}", file=sys.stderr)
        if isinstance(error, subprocess.CalledProcessError) and error.stderr:
            print(error.stderr.rstrip(), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
