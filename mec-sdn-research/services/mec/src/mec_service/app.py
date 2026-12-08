import json
import os
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import BoundedSemaphore
from time import monotonic_ns
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

from . import workload


@dataclass(frozen=True)
class Settings:
    pod_id: str
    default_iterations: int
    max_iterations: int
    max_payload_bytes: int
    max_inflight: int

    def __post_init__(self) -> None:
        if not 0 <= self.default_iterations <= self.max_iterations:
            raise ValueError("Default iterations must be within the configured limit")
        if self.max_payload_bytes < 0 or self.max_inflight < 1:
            raise ValueError("Invalid payload or concurrency limit")

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            pod_id=os.environ.get("POD_ID", "local"),
            default_iterations=int(os.environ.get("MEC_DEFAULT_ITERATIONS", "75000")),
            max_iterations=int(os.environ.get("MEC_MAX_ITERATIONS", "300000")),
            max_payload_bytes=int(os.environ.get("MEC_MAX_PAYLOAD_BYTES", "1048576")),
            max_inflight=int(os.environ.get("MEC_MAX_INFLIGHT", "2")),
        )


class MecServer(ThreadingHTTPServer):
    def __init__(self, address: tuple[str, int], settings: Settings) -> None:
        self.settings = settings
        self.work_slots = BoundedSemaphore(settings.max_inflight)
        super().__init__(address, Handler)

    def get_request(self):
        client, address = super().get_request()
        client.settimeout(5)
        return client, address


class Handler(BaseHTTPRequestHandler):
    server: MecServer

    def do_GET(self) -> None:
        target = urlsplit(self.path)
        if target.path in ("/healthz", "/readyz"):
            self.respond(200, {"status": "ok"})
        elif target.path == "/work":
            self.handle_work(target.query)
        else:
            self.respond(404, {"error": "unknown path"})

    def handle_work(self, query: str) -> None:
        request_id = uuid4().hex
        settings = self.server.settings
        metadata = {"request_id": request_id, "pod_id": settings.pod_id}
        try:
            params = parse_qs(query, strict_parsing=True, max_num_fields=2)
            if params.keys() - {"iterations", "payload_bytes"}:
                raise ValueError("Unknown benchmark option")
            iterations = bounded_int(
                params, "iterations", settings.default_iterations, settings.max_iterations
            )
            payload_bytes = bounded_int(params, "payload_bytes", 0, settings.max_payload_bytes)
        except ValueError as error:
            self.respond(400, {**metadata, "error": str(error)})
            return

        if not self.server.work_slots.acquire(blocking=False):
            self.respond(503, {**metadata, "error": "benchmark capacity reached"})
            return

        try:
            started = monotonic_ns()
            workload.run(iterations)
            body = {
                **metadata,
                "service_ms": (monotonic_ns() - started) / 1_000_000,
                "payload": "x" * payload_bytes,
            }
            self.respond(200, body)
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            self.log_message("Client disconnected or timed out for request %s", request_id)
        finally:
            self.server.work_slots.release()

    def respond(self, status: int, body: dict) -> None:
        encoded = json.dumps(body, separators=(",", ":")).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(encoded)))
        if "request_id" in body:
            self.send_header("X-Request-ID", body["request_id"])
        self.end_headers()
        self.wfile.write(encoded)


def bounded_int(params: dict[str, list[str]], key: str, default: int, maximum: int) -> int:
    values = params.get(key)
    if values is None:
        return default
    if len(values) != 1 or not values[0].isascii() or not values[0].isdecimal():
        raise ValueError(f"{key} must be one nonnegative integer")
    value = int(values[0])
    if value > maximum:
        raise ValueError(f"{key} exceeds the configured maximum")
    return value


def main() -> None:
    settings = Settings.from_env()
    port = int(os.environ.get("MEC_PORT", "8080"))
    with MecServer(("0.0.0.0", port), settings) as server:
        server.serve_forever()


if __name__ == "__main__":
    main()
