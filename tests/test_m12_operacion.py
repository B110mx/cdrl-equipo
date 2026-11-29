"""Pruebas automatizadas del ensayo operativo local M12."""

import json
import os
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import run_m12
from src.document_store import DocumentEventStore

ROOT = Path(__file__).resolve().parents[1]


class TestM12Operacion(unittest.TestCase):
    """Valida carga determinista, límites, fallo de dependencia y recuperación."""

    def test_normal_fixture_determinista_y_metricas_latencia(self):
        first = run_m12.fixture(0, 10)
        second = run_m12.fixture(0, 10)
        self.assertEqual(first, second)
        self.assertEqual(first["device_id"], "sensor-m12-operativo-010")
        self.assertEqual(first["metric"], "temperature")

        summary = run_m12.latency_summary([10.0, 20.0, 30.0, 40.0, 50.0])
        self.assertEqual(summary["unit"], "ms")
        self.assertEqual(summary["count"], 5)
        self.assertEqual(summary["p50"], 30.0)
        self.assertEqual(summary["p95"], 50.0)
        self.assertEqual(summary["maximum"], 50.0)

    def test_normal_operacion_idempotente_en_almacen_local(self):
        store = DocumentEventStore()
        events = [run_m12.fixture(index, 3) for index in range(3)]
        for event in events:
            store.put_event_idempotent(event)

        for event in events:
            repeated = store.put_event_idempotent(event)
            self.assertFalse(repeated["created"])

        for event in events:
            loaded = store.get_event(event["event_id"])
            self.assertIsNotNone(loaded)
            self.assertEqual(loaded["event_id"], event["event_id"])

        items = store.events_by_device(
            events[0]["device_id"],
            events[0]["recorded_at"],
            events[-1]["recorded_at"],
        )
        self.assertEqual(len(items), 3)

    def test_limit_tamano_de_carga_rechaza_fuera_de_rango(self):
        with patch.dict(os.environ, {"M12_LOAD_EVENTS": "1"}):
            self.assertEqual(run_m12.load_size(), 1)
        with patch.dict(os.environ, {"M12_LOAD_EVENTS": "200"}):
            self.assertEqual(run_m12.load_size(), 200)

        for invalid in ("0", "201", "-5", "abc"):
            with patch.dict(os.environ, {"M12_LOAD_EVENTS": invalid}):
                with self.assertRaises(ValueError):
                    run_m12.load_size()

    def test_limit_endpoint_remoto_o_invalido_es_rechazado(self):
        rejected_endpoints = (
            "https://dynamodb.us-east-1.amazonaws.com",
            "http://10.0.0.5:8000",
            "http://localhost",
            "http://localhost:8000/extra",
        )
        for endpoint in rejected_endpoints:
            with patch.dict(os.environ, {"DYNAMODB_ENDPOINT_URL": endpoint}):
                with self.assertRaises(ValueError):
                    run_m12.main()

    def test_declared_failure_dependencia_no_disponible_y_recuperacion(self):
        blocked_socket, failed_client = run_m12.unavailable_client()
        try:
            failed_store = DocumentEventStore(client=failed_client)
            with self.assertRaises(run_m12.DEPENDENCY_ERRORS):
                failed_store.get_event("evt-m12-fault-probe")
        finally:
            blocked_socket.close()

        store = DocumentEventStore()
        event = run_m12.fixture(0, 3)
        store.put_event_idempotent(event)
        recovered = store.get_event(event["event_id"])
        self.assertIsNotNone(recovered)
        self.assertEqual(recovered["event_id"], event["event_id"])

    def test_reporte_maquina_m12_cumple_contrato_y_limites(self):
        artifact = ROOT / "artifacts/m12-operational-run.json"
        self.assertTrue(artifact.is_file(), "Falta el resultado M12 en artifacts/")
        report = json.loads(artifact.read_text(encoding="utf-8"))
        self.assertEqual(report.get("module"), "m12-operational-rehearsal")
        self.assertEqual(report.get("status"), "passed")
        self.assertEqual(report["operations"]["unexpected_errors"], 0)
        self.assertEqual(report["operations"]["expected_dependency_failures"], 1)
        self.assertGreaterEqual(len(report.get("limits", [])), 3)


if __name__ == "__main__":
    unittest.main()
