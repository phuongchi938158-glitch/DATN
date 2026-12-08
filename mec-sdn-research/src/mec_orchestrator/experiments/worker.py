"""Standard-library UE load worker. Run inside the UE network namespace."""

import asyncio
import json
import sys
from time import monotonic


async def fetch(host, port, path, timeout):
    writer = None
    start = monotonic()
    response = {"status": None, "pod_id": None, "bytes": 0, "error": None}
    try:
        async with asyncio.timeout(timeout):
            reader, writer = await asyncio.open_connection(host, port)
            request = f"GET {path} HTTP/1.0\r\nHost: {host}\r\nConnection: close\r\n\r\n"
            writer.write(request.encode("ascii"))
            await writer.drain()
            data = await reader.read()
        response["bytes"] = len(data)
        header, body = data.split(b"\r\n\r\n", 1)
        status_line, *headers = header.splitlines()
        response["status"] = int(status_line.split()[1])
        if response["status"] == 200:
            sizes = [int(line.partition(b":")[2]) for line in headers
                     if line.lower().startswith(b"content-length:")]
            if sizes != [len(body)]:
                raise ValueError("Incomplete or malformed response body")
            pod_id = json.loads(body)["pod_id"]
            if not isinstance(pod_id, str) or not pod_id:
                raise ValueError("Invalid Pod ID")
            response["pod_id"] = pod_id
        else:
            response["error"] = "http_status"
    except TimeoutError:
        response["error"] = "timeout"
    except OSError:
        response["error"] = "connection"
    except (IndexError, ValueError, TypeError, KeyError):
        response["error"] = "invalid_response"
    finally:
        if writer is not None:
            writer.close()
    end = monotonic()
    return {**response, "started": start, "ended": end, "latency_ms": (end - start) * 1000}


def emit(data):
    print(json.dumps(data, separators=(",", ":")), flush=True)


async def run(config):
    base = monotonic() + 0.3
    start = base
    emit({"event": "start", "started": base, "end": base + sum(w["seconds"] for w in config["windows"])})
    active = set()
    summaries = []

    async def send(due, path):
        result = await fetch(config["host"], config["port"], path, config["timeout"])
        return {"due": due, "admitted": True, **result}

    async def publish(index, window, start_at, records):
        if index:
            await summaries[index - 1]
        completed = await asyncio.gather(*(r for r in records if isinstance(r, asyncio.Task)))
        responses = iter(completed)
        emit({
            "event": "window", "index": index, "phase": window["phase"], "start": start_at,
            "end": start_at + window["seconds"],
            "requests": [next(responses) if isinstance(r, asyncio.Task) else r for r in records],
        })

    for index, window in enumerate(config["windows"]):
        rps = window["offered_rps"]
        path = f'/work?iterations={window["iterations"]}&payload_bytes={window["payload_bytes"]}'
        records = []
        for i in range(rps * window["seconds"]):
            due = start + i / rps
            await asyncio.sleep(max(0, due - monotonic()))
            if (monotonic() - due) * 1000 > config["late_ms"]:
                records.append({"due": due, "admitted": False, "error": "scheduler_late"})
            elif len(active) >= config["max_inflight"]:
                records.append({"due": due, "admitted": False, "error": "inflight_limit"})
            else:
                task = asyncio.create_task(send(due, path))
                active.add(task)
                task.add_done_callback(active.discard)
                records.append(task)
        # Publishing waits for responses without pausing the next window's arrivals.
        await asyncio.sleep(max(0, start + window["seconds"] - monotonic()))
        summaries.append(asyncio.create_task(publish(index, window, start, records)))
        start += window["seconds"]
    await asyncio.gather(*summaries)


if __name__ == "__main__":
    asyncio.run(run(json.loads(sys.argv[1])))
