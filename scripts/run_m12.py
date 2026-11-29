"""Ensayo operativo local M12: carga, fallo de dependencia y recuperación."""

import json
import math
import os
import socket
import sys
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlparse

import boto3
from botocore.config import Config
from botocore.exceptions import (
    ConnectTimeoutError, ConnectionClosedError, EndpointConnectionError,
    ReadTimeoutError,
)

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.evidence_support import source_revision
from src.document_store import DocumentEventStore


NAMESPACE = uuid.UUID("dce20a04-bcbd-4a3d-b013-72d5920a6c83")
START = datetime(2026, 11, 23, 12, 0, tzinfo=timezone.utc)
DEPENDENCY_ERRORS = (
    ConnectTimeoutError, ConnectionClosedError, EndpointConnectionError,
    ReadTimeoutError,
)


def load_size():
    raw = os.getenv("M12_LOAD_EVENTS", "30")
    try:
        count = int(raw)
    except ValueError as error:
        raise ValueError("M12_LOAD_EVENTS debe ser un entero entre 1 y 200") from error
    if not 1 <= count <= 200:
        raise ValueError("M12_LOAD_EVENTS debe estar entre 1 y 200")
    return count


def fixture(index, count):
    """La identidad y el contenido son idénticos en ejecuciones repetidas."""
    return {
        "event_id": str(uuid.uuid5(NAMESPACE, f"{count}:{index}")),
        "device_id": f"sensor-m12-operativo-{count:03d}",
        "recorded_at": (START + timedelta(seconds=index)).isoformat()
        .replace("+00:00", "Z"),
        "metric": "temperature",
        "value": 20 + index % 10,
        "unit": "celsius",
        "metadata": {"source": "synthetic-m12-operational"},
    }


def timed(operation):
    started = time.perf_counter_ns()
    result = operation()
    return result, (time.perf_counter_ns() - started) / 1_000_000


def latency_summary(samples):
    ordered = sorted(samples)
    return {
        "unit": "ms",
        "count": len(ordered),
        "p50": round(ordered[math.ceil(0.50 * len(ordered)) - 1], 3),
        "p95": round(ordered[math.ceil(0.95 * len(ordered)) - 1], 3),
        "maximum": round(ordered[-1], 3),
    }


def unavailable_client():
    """Reserva un puerto TCP sin escuchar para provocar rechazo local real."""
    blocked_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    blocked_socket.bind(("127.0.0.1", 0))
    port = blocked_socket.getsockname()[1]
    client = boto3.client(
        "dynamodb",
        region_name=os.getenv("AWS_REGION", "us-east-1"),
        endpoint_url=f"http://127.0.0.1:{port}",
        aws_access_key_id="local", aws_secret_access_key="local",
        config=Config(connect_timeout=1, read_timeout=1,
                      retries={"total_max_attempts": 1}),
    )
    return blocked_socket, client


def main():
    endpoint = os.getenv("DYNAMODB_ENDPOINT_URL", "http://localhost:8000")
    parsed_endpoint = urlparse(endpoint)
    if (parsed_endpoint.scheme != "http"
            or parsed_endpoint.hostname not in {"localhost", "127.0.0.1"}
            or parsed_endpoint.port is None
            or parsed_endpoint.username is not None
            or parsed_endpoint.password is not None
            or parsed_endpoint.path not in {"", "/"}
            or parsed_endpoint.query or parsed_endpoint.fragment):
        raise ValueError("Este ensayo controlado requiere DynamoDB Local")

    count = load_size()
    events = [fixture(index, count) for index in range(count)]
    store = DocumentEventStore()
    writes, repeats, reads = [], [], []
    created = 0
    unexpected_repeat_effects = 0
    unexpected_read_failures = 0

    for event in events:
        result, duration = timed(lambda event=event:
                                 store.put_event_idempotent(event))
        writes.append(duration)
        created += int(result["created"])

    first_page = store.events_by_device(
        events[0]["device_id"], events[0]["recorded_at"],
        events[-1]["recorded_at"])
    count_before_repeat = len(first_page)

    for event in events:
        result, duration = timed(lambda event=event:
                                 store.put_event_idempotent(event))
        repeats.append(duration)
        if result["created"]:
            unexpected_repeat_effects += 1

    for event in events:
        result, duration = timed(lambda event=event:
                                 store.get_event(event["event_id"]))
        reads.append(duration)
        if result is None or result["event_id"] != event["event_id"]:
            unexpected_read_failures += 1

    count_after_repeat = len(store.events_by_device(
        events[0]["device_id"], events[0]["recorded_at"],
        events[-1]["recorded_at"]))

    blocked_socket, failed_client = unavailable_client()
    fault_type = None
    fault_started = time.perf_counter_ns()
    try:
        failed_store = DocumentEventStore(client=failed_client)
        try:
            failed_store.get_event(events[0]["event_id"])
        except DEPENDENCY_ERRORS as error:
            fault_type = type(error).__name__
    finally:
        blocked_socket.close()
    fault_ms = (time.perf_counter_ns() - fault_started) / 1_000_000

    recovered, recovery_ms = timed(lambda: store.get_event(
        events[0]["event_id"]))
    repeated_after_recovery, recovery_repeat_ms = timed(
        lambda: store.put_event_idempotent(events[0]))
    final_count = len(store.events_by_device(
        events[0]["device_id"], events[0]["recorded_at"],
        events[-1]["recorded_at"]))

    checks = {
        "load_wrote_or_reused_all_events": len(writes) == count,
        "repeated_request_added_no_events": (
            count_before_repeat == count_after_repeat == final_count == count
            and unexpected_repeat_effects == 0),
        "all_reads_returned_expected_event": unexpected_read_failures == 0,
        "dependency_unavailable_observed": fault_type is not None,
        "recovery_read_succeeded": (
            recovered is not None
            and recovered["event_id"] == events[0]["event_id"]),
        "recovery_repeat_was_idempotent": (
            repeated_after_recovery["created"] is False),
    }
    # Escrituras, repeticiones, lecturas, fallo y dos operaciones de recuperación.
    total_attempts = 3 * count + 3
    unexpected_errors = unexpected_repeat_effects + unexpected_read_failures
    report = {
        "module": "m12-operational-rehearsal",
        "status": "passed" if all(checks.values()) else "failed",
        "technical_author": "Luis Bryan Rojas Rodriguez",
        **source_revision(),
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "command": "python scripts/run_m12.py",
        "environment": "docker-compose-dynamodb-local",
        "method": {
            "fixture": "synthetic-deterministic-m12",
            "load": "sequential; no concurrency or throughput claim",
            "events": count,
            "clock": "time.perf_counter_ns",
            "percentile": "nearest-rank",
            "warmup": 0,
            "fault": "isolated loopback endpoint refuses the DynamoDB request",
            "recovery": "read and idempotent write through healthy local client",
        },
        "operations": {
            "created_this_run": created,
            "reused_on_first_pass": count - created,
            "repeated_without_new_effect": count - unexpected_repeat_effects,
            "read_successes": count - unexpected_read_failures,
            "unexpected_errors": unexpected_errors,
            "expected_dependency_failures": int(fault_type is not None),
            "observed_failure_rate": round(
                (unexpected_errors + int(fault_type is not None))
                / total_attempts, 6),
            "attempts_including_injected_fault": total_attempts,
            "count_before_repeat": count_before_repeat,
            "count_after_repeat": count_after_repeat,
            "count_after_recovery": final_count,
        },
        "latency": {
            "initial_write": latency_summary(writes),
            "idempotent_repeat": latency_summary(repeats),
            "read": latency_summary(reads),
            "injected_failure_ms": round(fault_ms, 3),
            "recovery_read_ms": round(recovery_ms, 3),
            "recovery_repeat_ms": round(recovery_repeat_ms, 3),
        },
        "failure": {
            "expected_error_type": fault_type,
            "dependency_process_stopped": False,
            "healthy_client_restored": checks["recovery_read_succeeded"],
        },
        "checks": {name: {"status": "passed" if passed else "failed"}
                   for name, passed in checks.items()},
        "limits": [
            "Local sequential workload; p95 depends on host and sample size.",
            "Fault is an isolated unavailable endpoint, not an outage of the Compose container.",
            "No AWS, production SLA, concurrency or capacity conclusion.",
        ],
    }
    output = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    (ROOT / "artifacts").mkdir(exist_ok=True)
    (ROOT / "artifacts/m12-operational-run.json").write_text(
        output, encoding="utf-8")
    print(output, end="")
    return 0 if report["status"] == "passed" else 1


if __name__ == "__main__":
    sys.exit(main())
