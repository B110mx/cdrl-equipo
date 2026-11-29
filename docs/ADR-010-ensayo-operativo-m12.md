# ADR-010: Ensayo operativo local M12 (carga, fallo de dependencia y recuperación)

## Estado
Aceptado

## Contexto
Antes de cerrar el ciclo del almacén documental de eventos, el equipo requiere validar de forma reproducible tres propiedades operativas mínimas sin depender de infraestructura en la nube:

1. Comportamiento ante carga repetida e idempotencia de escritura.
2. Observación controlada de un fallo real de conectividad hacia la dependencia de almacenamiento.
3. Recuperación verificable de lecturas y escrituras idempotentes alineada con `docs/runbook-operativo.md`.

## Decisión
Se implementa un ensayo operativo local automatizado (`scripts/run_m12.py`) y su verificación reproducible (`scripts/verify_m12.py` + `tests/test_m12_operacion.py`) sobre **DynamoDB Local** en Docker Compose:

* **Carga sintética determinista:** se generan entre 1 y 200 eventos (por defecto 30) con identificadores `uuid5` deterministas para asegurar repetibilidad entre ejecuciones.
* **Idempotencia verificada:** cada evento se escribe dos veces mediante `put_event_idempotent`, exigiendo cero duplicados y conteo constante antes de repetir, después de repetir y después de la recuperación.
* **Medición de latencia:** se utiliza `time.perf_counter_ns` con cálculo de percentiles *nearest-rank* (`p50`, `p95`, `maximum`) en milisegundos para escritura inicial, repetición idempotente y lectura.
* **Fallo controlado de dependencia:** se reserva un puerto TCP local sin escucha en `127.0.0.1` para forzar un rechazo real de conexión (`EndpointConnectionError` / `ConnectTimeoutError`) sin detener el contenedor de Compose.
* **Recuperación:** tras el fallo inyectado se valida una lectura y una escritura idempotente mediante el cliente local sano, en coherencia con el **runbook** operativo.
* **Restricción de entorno:** el script rechaza cualquier `DYNAMODB_ENDPOINT_URL` que no sea HTTP local (`localhost` o `127.0.0.1`) para impedir ejecuciones accidentales fuera del entorno de prueba.

## Verificación y criterios de aceptación
* `make setup` prepara entorno, servicios locales e inicialización idempotente.
* `make verify` ejecuta `scripts/verify_m12.py` junto con las verificaciones previas, validando cobertura (`normal`, `limits`, `declared_failure`), ausencia de secretos, contrato JSON en `artifacts/m12-operational-run.json` y evidencia en `evidence/m12-operational-rehearsal.json`.
* `make run` ejecuta `scripts/run_m12.py` y produce el reporte legible por máquina.

| Requisito | Comprobación | Resultado consultable |
| --- | --- | --- |
| Un tercero puede levantar y verificar | `make setup`, `make verify`, `make run`; pasos y diagnóstico en `docs/runbook-operativo.md` | Códigos de salida y `evidence/m12-operational-rehearsal.json` |
| Carga e idempotencia | `test_normal_operacion_idempotente_en_almacen_local` y `repeated_request_added_no_events` | `operations.created_this_run`, `repeated_without_new_effect` y los tres conteos en `artifacts/m12-operational-run.json` |
| Latencia p95 | `test_normal_fixture_determinista_y_metricas_latencia` comprueba el cálculo; el ensayo mide operaciones reales locales | `latency.initial_write.p95`, `latency.idempotent_repeat.p95` y `latency.read.p95`, en milisegundos |
| Dos límites | `test_limit_tamano_de_carga_rechaza_fuera_de_rango` y `test_limit_endpoint_remoto_o_invalido_es_rechazado` | Cobertura `limits` en la evidencia |
| Fallo y recuperación | `test_declared_failure_dependencia_no_disponible_y_recuperacion`; el ensayo inyecta el fallo y repite una lectura y escritura | `failure.expected_error_type`, `operations.expected_dependency_failures`, `latency.injected_failure_ms` y `checks.recovery_*` |
| Seguridad | `scan_for_secrets` sobre archivos M12 y verificación acumulada de M09 desde `make verify` | `secrets_scan` en la evidencia M12 y `evidence/m09-nosql-security-audit.json` |

El campo `operations.observed_failure_rate` incluye el único fallo **esperado e
inyectado**; `operations.unexpected_errors` cuenta los fallos inesperados. La
evidencia registra el SHA del código ejecutado. Las mediciones concretas se
consultan en el JSON de la ejecución, porque varían entre equipos y corridas.

## Consecuencias y límites
* El ensayo es reproducible en cualquier equipo local con Docker y Python, y genera evidencia auditable con `commit_sha` y `source_dirty`.
* **Límites declarados:** la carga es secuencial y local; el `p95` depende del hardware del anfitrión y del tamaño de muestra. El fallo inyectado simula un endpoint inaccesible y no una caída completa del contenedor ni sirve para concluir capacidad, concurrencia o SLA en AWS.
