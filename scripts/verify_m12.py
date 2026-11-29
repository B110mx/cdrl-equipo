"""Verificación reproducible del ensayo operativo local M12."""

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

ARTIFACT_PATH = ROOT / "artifacts" / "m12-operational-run.json"
EVIDENCE_PATH = ROOT / "evidence" / "m12-operational-rehearsal.json"

REQUIRED_FILES = (
    "docs/ADR-010-ensayo-operativo-m12.md",
    "docs/runbook-operativo.md",
    "scripts/run_m12.py",
    "scripts/verify_m12.py",
    "tests/test_m12_operacion.py",
)

SECRET_PATTERNS = (
    ("aws_access_key", re.compile(r"\b(?:AKIA|ASIA)" + r"[0-9A-Z]{16}\b")),
    (
        "private_key_block",
        re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE " + r"KEY-----"),
    ),
    ("github_token", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_" + r"[A-Za-z0-9]{36}\b")),
    ("bearer_token", re.compile(r"(?i)bearer\s+[A-Za-z0-9\-._~+/]{24,}=*")),
)


def git_metadata() -> tuple[str, bool]:
    """Obtiene commit_sha y source_dirty del repositorio local."""
    commit_sha = "unknown"
    source_dirty = True

    rev = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    if rev.returncode == 0 and rev.stdout.strip():
        commit_sha = rev.stdout.strip()

    status = subprocess.run(
        ["git", "status", "--porcelain"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    if status.returncode == 0:
        source_dirty = bool(status.stdout.strip())

    return commit_sha, source_dirty


def check_required_files() -> list[str]:
    """Verifica que existan los entregables esperados de M12."""
    missing = [rel for rel in REQUIRED_FILES if not (ROOT / rel).is_file()]
    if missing:
        raise RuntimeError(f"Faltan archivos requeridos de M12: {', '.join(missing)}")
    return list(REQUIRED_FILES)


def run_operational_rehearsal() -> dict:
    """Ejecuta scripts/run_m12.py y valida el contrato de su reporte JSON."""
    env = os.environ.copy()
    existing_pythonpath = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = (
        f"{ROOT}{os.pathsep}{existing_pythonpath}" if existing_pythonpath else str(ROOT)
    )

    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "run_m12.py")],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        details = (result.stderr or result.stdout).strip()
        raise RuntimeError(
            f"scripts/run_m12.py falló con código {result.returncode}: {details}"
        )

    if not ARTIFACT_PATH.is_file():
        raise RuntimeError(
            f"No se generó el reporte esperado en {ARTIFACT_PATH.relative_to(ROOT).as_posix()}"
        )

    report = json.loads(ARTIFACT_PATH.read_text(encoding="utf-8"))
    if report.get("module") != "m12-operational-rehearsal":
        raise RuntimeError(f"Campo 'module' inválido en reporte: {report.get('module')!r}")
    if report.get("status") != "passed":
        raise RuntimeError(f"Campo 'status' inválido en reporte: {report.get('status')!r}")

    operations = report.get("operations", {})
    if operations.get("unexpected_errors") != 0:
        raise RuntimeError(
            f"Se reportaron errores inesperados: {operations.get('unexpected_errors')!r}"
        )
    if operations.get("expected_dependency_failures") != 1:
        raise RuntimeError(
            "expected_dependency_failures debe ser 1, recibido: "
            f"{operations.get('expected_dependency_failures')!r}"
        )

    limits = report.get("limits", [])
    if not isinstance(limits, list) or len(limits) < 3:
        raise RuntimeError("El reporte debe declarar al menos 3 límites en 'limits'.")

    return report


def run_test_suite() -> dict:
    """Ejecuta tests/test_m12_operacion.py y comprueba cobertura por categoría."""
    loader = unittest.TestLoader()
    suite = loader.loadTestsFromName("tests.test_m12_operacion")

    discovered_methods: list[str] = []

    def collect_names(test_group) -> None:
        for item in test_group:
            if isinstance(item, unittest.TestSuite):
                collect_names(item)
            else:
                discovered_methods.append(item._testMethodName)

    collect_names(suite)

    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)
    if not result.wasSuccessful():
        raise RuntimeError(
            f"Pruebas M12 fallidas: {len(result.failures)} failures, {len(result.errors)} errors."
        )

    coverage = {
        "normal": [m for m in discovered_methods if m.startswith("test_normal_")],
        "limits": [m for m in discovered_methods if m.startswith("test_limit_")],
        "declared_failure": [
            m for m in discovered_methods if m.startswith("test_declared_failure_")
        ],
    }

    missing_categories = [name for name, tests in coverage.items() if not tests]
    if missing_categories:
        raise RuntimeError(
            f"Cobertura incompleta en tests/test_m12_operacion.py: faltan {', '.join(missing_categories)}"
        )

    return {
        "tests_run": result.testsRun,
        "coverage": coverage,
    }


def scan_for_secrets() -> dict:
    """Verifica ausencia de secretos en los archivos y artefactos de M12."""
    targets = [ROOT / rel for rel in REQUIRED_FILES]
    if ARTIFACT_PATH.is_file():
        targets.append(ARTIFACT_PATH)

    findings: list[str] = []
    for path in targets:
        content = path.read_text(encoding="utf-8", errors="ignore")
        rel = path.relative_to(ROOT).as_posix()
        for label, pattern in SECRET_PATTERNS:
            if pattern.search(content):
                findings.append(f"{rel}: posible {label}")

    if findings:
        raise RuntimeError(f"Se detectaron posibles secretos: {'; '.join(findings)}")

    return {
        "status": "passed",
        "files_scanned": len(targets),
        "findings": 0,
    }


def write_evidence(report: dict, test_summary: dict, secrets_summary: dict) -> Path:
    """Guarda la evidencia auditable de M12 en evidence/m12-operational-rehearsal.json."""
    commit_sha, source_dirty = git_metadata()
    EVIDENCE_PATH.parent.mkdir(parents=True, exist_ok=True)

    evidence = {
        "module": "m12-operational-rehearsal",
        "status": "passed",
        "verified_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "commit_sha": commit_sha,
        "source_dirty": source_dirty,
        "artifact": {
            "path": ARTIFACT_PATH.relative_to(ROOT).as_posix(),
            "status": report.get("status"),
            "operations": report.get("operations"),
            "limits_count": len(report.get("limits", [])),
        },
        "tests": test_summary,
        "secrets_scan": secrets_summary,
    }

    EVIDENCE_PATH.write_text(
        json.dumps(evidence, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return EVIDENCE_PATH


def main() -> int:
    check_required_files()
    report = run_operational_rehearsal()
    test_summary = run_test_suite()
    secrets_summary = scan_for_secrets()
    evidence_file = write_evidence(report, test_summary, secrets_summary)

    print(
        f"[OK] Verificación M12 completada. Evidencia generada en "
        f"{evidence_file.relative_to(ROOT).as_posix()}"
    )
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"[ERROR] Verificación M12 fallida: {exc}", file=sys.stderr)
        raise SystemExit(1)