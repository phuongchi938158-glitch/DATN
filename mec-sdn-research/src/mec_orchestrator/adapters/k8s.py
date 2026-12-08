from dataclasses import dataclass
import json
import subprocess
from typing import Protocol


@dataclass(frozen=True)
class DeploymentState:
    desired: int
    ready: int
    available: int
    updated: int
    ready_endpoints: int
    terminating_pods: int
    generation_observed: bool = True

    @property
    def converged(self) -> bool:
        return (
            self.desired > 0
            and self.generation_observed
            and self.terminating_pods == 0
            and self.ready == self.available == self.updated == self.ready_endpoints == self.desired
        )


class K8sAdapter(Protocol):
    def inspect(self) -> DeploymentState: ...
    def scale(self, expected: int, desired: int) -> None: ...
    def validate_scale(self, expected: int, desired: int) -> None: ...


def owned_by(resource: dict, kind: str, owners: set[str]) -> bool:
    return any(
        ref["kind"] == kind and ref["uid"] in owners and ref.get("controller")
        for ref in resource["metadata"].get("ownerReferences", [])
    )


def deployment_state(deployment: dict, resources: list[dict], slices: list[dict]) -> DeploymentState:
    metadata = deployment["metadata"]
    status = deployment.get("status", {})
    replica_sets = {
        item["metadata"]["uid"] for item in resources
        if item["kind"] == "ReplicaSet" and owned_by(item, "Deployment", {metadata["uid"]})
    }
    pods = [
        item for item in resources
        if item["kind"] == "Pod" and owned_by(item, "ReplicaSet", replica_sets)
    ]
    available_pods = {
        pod["metadata"]["uid"] for pod in pods
        if not pod["metadata"].get("deletionTimestamp")
        and any(c["type"] == "Ready" and c["status"] == "True"
                for c in pod.get("status", {}).get("conditions", []))
    }
    ready = {
        ref["uid"] for item in slices for endpoint in item.get("endpoints", [])
        if endpoint["conditions"].get("ready") is True
        and endpoint["conditions"].get("terminating") is not True
        and (ref := endpoint.get("targetRef") or {}).get("kind") == "Pod"
        and ref.get("uid") in available_pods
    }
    return DeploymentState(
        desired=deployment["spec"].get("replicas", 1),
        ready=status.get("readyReplicas", 0),
        available=status.get("availableReplicas", 0),
        updated=status.get("updatedReplicas", 0),
        ready_endpoints=len(ready),
        terminating_pods=sum(bool(p["metadata"].get("deletionTimestamp")) for p in pods),
        generation_observed=status.get("observedGeneration", 0) >= metadata["generation"],
    )


class KubectlAdapter:
    def __init__(self, context: str, kubeconfig: str | None = None):
        if not context:
            raise ValueError("Kubernetes context is required")
        self.prefix = ["kubectl", "--context", context, "--namespace", "mec", "--request-timeout=12s"]
        if kubeconfig:
            self.prefix.extend(["--kubeconfig", kubeconfig])

    def run(self, *args: str) -> str:
        return subprocess.run(
            [*self.prefix, *args], capture_output=True, text=True, check=True, timeout=20
        ).stdout

    def inspect(self) -> DeploymentState:
        deployment = json.loads(self.run("get", "deployment/mec", "-o", "json"))
        selector = deployment["spec"]["selector"]
        if selector != {"matchLabels": {"app": "mec"}}:
            raise ValueError("MEC Deployment selector differs from the lab manifest")
        resources = json.loads(
            self.run("get", "replicasets,pods", "-l", "app=mec", "-o", "json")
        )["items"]
        slices = json.loads(self.run(
            "get", "endpointslices", "-l", "kubernetes.io/service-name=mec", "-o", "json"
        ))["items"]
        return deployment_state(deployment, resources, slices)

    def _scale(self, expected: int, desired: int, *options: str) -> None:
        if min(expected, desired) < 1:
            raise ValueError("The lab must keep at least one MEC replica")
        self.run(
            "scale", "deployment/mec", f"--current-replicas={expected}",
            f"--replicas={desired}", *options
        )

    def scale(self, expected: int, desired: int) -> None:
        self._scale(expected, desired)

    def validate_scale(self, expected: int, desired: int) -> None:
        self._scale(expected, desired, "--dry-run=server")
