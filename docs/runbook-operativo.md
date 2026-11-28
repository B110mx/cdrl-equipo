# Runbook operativo CDRL

## Alcance y condiciones

Este procedimiento prepara y repite el ensayo local del repositorio con
Docker Compose, PostgreSQL y DynamoDB Local. Usa exclusivamente fixtures
sintéticos. No es un procedimiento de producción ni certifica disponibilidad,
seguridad o rendimiento en AWS.

Requisitos:

- GNU Make disponible como `make` en PATH.
- Docker Desktop con el motor Linux iniciado y el plugin `docker compose`.
- Python 3.12, que es la versión usada por CI.
- Puertos locales `5432` y `8000` disponibles, o puertos alternativos
  coordinados mediante `.env`.
- Git y acceso al repositorio del equipo.

En Windows, abrir una terminal con GNU Make instalado y Docker Desktop activo.
Si se usa WSL, ejecutar Make, Python y los comandos del proyecto desde la misma
distribución Linux; Docker Desktop debe tener habilitada su integración con esa
distribución. No mezclar rutas ni entornos virtuales de Windows y WSL.

Para preparar una terminal reproducible en Windows, una opción es WSL 2 con
Ubuntu 24.04 y la integración WSL de Docker Desktop. En PowerShell, instala la
distribución si aún no existe y completa su configuración inicial:

```powershell
wsl --install -d Ubuntu-24.04
```

Dentro de Ubuntu instala Make y las herramientas de Python:

```text
sudo apt update
sudo apt install make python3 python3-venv python3-pip
```

Abre el repositorio y ejecuta todos los comandos desde esa terminal WSL. En
Docker Desktop habilita la integración de Ubuntu y confirma el motor con
`docker info`. También es válido usar otra instalación de GNU Make/Python 3.12
en Windows si `make --version`, `python --version` y Docker funcionan en la
misma terminal.

## Preparación inicial

Desde la raíz del repositorio:

1. Comprueba las herramientas y el motor:

   ```text
   make --version
   python --version
   docker compose version
   docker info
   ```

   Usa Python 3.12. Si `docker info` no conecta, inicia Docker Desktop y espera
   a que el motor indique que está activo antes de continuar.

2. Revisa la configuración resuelta sin iniciar servicios:

   ```text
   docker compose config --quiet
   ```

3. La configuración local sintética del Compose tiene valores predeterminados.
   Si necesitas personalizarlos, copia `.env.example` a `.env` y edita solo
   valores locales:

   ```powershell
   if (-not (Test-Path .env)) { Copy-Item .env.example .env }
   ```

   En WSL/Linux:

   ```text
   if [ ! -f .env ]; then cp .env.example .env; fi
   ```

   Si `.env` ya existe, consérvalo y no lo sobrescribas. `.env` está excluido
   de Git. No pongas credenciales reales, tokens, datos
   personales ni cadenas de conexión en `.env.example`, en el repositorio, en
   capturas o en los reportes. Los valores incluidos son solo para desarrollo
   local. Si cambias `DYNAMODB_PORT`, cambia también
   `DYNAMODB_ENDPOINT_URL` para que apunte al mismo puerto local.

4. Ejecuta el flujo en orden y detente ante el primer comando fallido:

   ```text
   make setup
   make verify
   make run
   ```

   En una shell que admita encadenamiento, `make setup && make verify && make run`
   también detiene el flujo ante un fallo. `setup` crea `.venv`, instala
   dependencias, inicia PostgreSQL y DynamoDB Local, genera fixtures e inicializa
   los esquemas, migraciones y roles. `verify` ejecuta la verificación acumulada;
   `run` ejecuta los ensayos implementados y escribe sus resultados en
   `artifacts/`.

5. Considera el ensayo repetible solo si los tres comandos terminan con código
   cero, el reporte de verificación tiene estado `passed` y no se omitieron
   pruebas requeridas. Conserva la salida real de `make verify` para la entrega;
   los reportes versionados pueden corresponder a ejecuciones anteriores.

## Diagnóstico

| Síntoma | Diagnóstico | Acción |
| --- | --- | --- |
| `make` no se reconoce | GNU Make falta o no está en PATH. | Instala/habilita GNU Make en la terminal elegida, abre una terminal nueva y confirma con `make --version`. |
| Docker no conecta con el daemon | Docker Desktop está cerrado, arrancando o el motor Linux no está disponible. | Inicia Docker Desktop; confirma con `docker info` y `docker compose ps`. |
| `docker compose config --quiet` falla | YAML, interpolación o `.env` inválidos. | Corrige la variable o sintaxis señalada; no compartas valores secretos al reportar el error. |
| Puerto ocupado o servicio no saludable | Otro proceso usa el puerto o el contenedor no terminó de iniciar. | Consulta `docker compose ps` y `docker compose logs --tail=100 postgres dynamodb`; revisa el healthcheck de PostgreSQL. Si hace falta, configura puertos locales libres en `.env`; al cambiar DynamoDB, mantén sincronizado `DYNAMODB_ENDPOINT_URL`. |
| La inicialización no conecta a DynamoDB Local | DynamoDB Local aún no responde o endpoint/puerto no coincide. | Confirma que el servicio está activo, que `DYNAMODB_ENDPOINT_URL` apunta al host y puerto publicados, y vuelve a ejecutar `make setup`. |
| Falla PostgreSQL durante setup/verify | El contenedor no está listo, las credenciales locales no coinciden con el volumen existente o el puerto publicado no está disponible. | Revisa el estado y los logs localmente, corrige `.env` y vuelve a iniciar el servicio. No pegues logs sin revisar que no expongan configuración. |
| Pruebas fallan con servicios saludables | Puede ser un fallo funcional, datos locales incompatibles o una regresión. | Conserva código de salida, categoría y reporte machine-readable; no presentes como aprobado un resultado con fallos u omisiones. Repite `make verify` después de la corrección. |

Comandos de inspección y recuperación no destructiva:

```text
docker compose ps -a
docker compose logs --tail=100 postgres dynamodb
docker compose up -d --wait postgres dynamodb
docker compose restart postgres dynamodb
```

`docker compose down` detiene y elimina los contenedores, pero conserva los
volúmenes nombrados. No uses `docker compose down -v` como diagnóstico o
recuperación normal: elimina los datos locales de ambos volúmenes. Solo procede
con esa limpieza si se confirmó que los datos son descartables y se autorizó
reiniciar desde cero.

## Fallo controlado, recuperación y rollback

- **Fallo controlado:** `make verify` debe ejecutar los casos negativos y el
  fallo declarado definidos por las pruebas del repositorio. Un fallo esperado
  dentro de una prueba no equivale a una ejecución fallida: el verificador debe
  reportar el caso como aprobado y terminar correctamente. `artifacts/` y
  `evidence/` contienen reportes de ensayos anteriores; no los presentes como
  salida de la ejecución actual sin volver a correr el comando.
- **Recuperación ante interrupción local:** conserva el reporte fallido, revisa
  el diagnóstico anterior, restaura los servicios con `docker compose up -d
  --wait postgres dynamodb` y repite `make setup`, `make verify` y `make run`
  en ese orden. El setup está diseñado para volver a aplicar la inicialización
  y migraciones; no elimina volúmenes.
- **Rollback de código:** vuelve al commit o tag aprobado anterior mediante el
  flujo Git del equipo y repite la verificación desde ese checkout. Un rollback
  de código no revierte automáticamente datos ni migraciones.
- **Rollback documental M07:** `scripts/run_m07.py` es una demostración aislada,
  no forma parte de los targets actuales de `make run`. Si se ejecuta por
  separado, confirma primero que `DYNAMODB_ENDPOINT_URL` apunte a DynamoDB Local.
  El script migra un fixture sintético y lo restaura a su versión previa; no es
  una restauración general de datos.
- No hay en este runbook una restauración general probada de una base real.
  Ante pérdida o corrupción de datos que deban conservarse, detén escrituras,
  conserva la evidencia, y acuerda restauración con el responsable del entorno
  antes de ejecutar comandos destructivos.

## AWS Academy Learner Lab: límites de uso

Usa AWS Academy únicamente si el Learner Lab está habilitado para el equipo,
la sesión está activa, los servicios/permisos requeridos están disponibles y
la actividad/instructor autoriza ese uso. Trabaja dentro de los créditos y
límites temporales del laboratorio; detén o elimina recursos al terminar según
sus reglas. No uses una cuenta personal con facturación ni guardes credenciales
del laboratorio en el repositorio, `.env`, reportes o historial compartido.

`make setup` inicia PostgreSQL y DynamoDB Local mediante Compose. No existe un
selector cloud integral en los targets de Make: para el ensayo reproducible,
mantén `DYNAMODB_ENDPOINT_URL=http://localhost:8000` (o el puerto local
configurado) y la conexión PostgreSQL local. Si `DYNAMODB_ENDPOINT_URL` se
establece explícitamente vacío, el SDK puede conectarse a AWS; no ejecutes así
el flujo normal. La presencia de `AWS_REGION` o del SDK no prueba uso de AWS.

Si el instructor autoriza un experimento cloud separado, registra qué servicio
realmente se ejecutó en AWS, qué quedó local, y las restricciones/permisos
observados, sin publicar credenciales. Este repositorio no configura ni valida
la cadena completa de PostgreSQL y DynamoDB en AWS Academy. Si el requisito
exige esa configuración integral, se necesita una configuración y validación
cloud específica que los targets actuales no proporcionan.

## Límites de interpretación

Los p95 y tasas de fallo solo se reportan si el artefacto de la ejecución actual
los midió; identifica servicio, modo (Compose o AWS), carga, duración y
configuración. Una medición local o un fixture no permite inferir rendimiento,
capacidad, costo, SLA o tolerancia a fallos en producción/AWS. Informa fallos
observados y límites del ensayo, no conclusiones más amplias que la evidencia.
