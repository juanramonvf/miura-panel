# Roadmap de Miura Panel

Este documento separa hechos del estado publicado y propuestas en evaluación. **Nada de lo listado aquí implica fechas, compromisos de entrega ni funciones garantizadas.** El mantenedor puede reordenar, cambiar o descartar prioridades según el tiempo disponible y las necesidades reales.

## Estado publicado: v1.0.52

La última release publicada incluye panel HTTP de solo lectura con allowlist fail-closed, administración HTTPS opcional (`sep-admin`), actualización local web segura por socket Unix con `SO_PEERCRED`, gestión SSH de flota con `sep-fleet`, gestión Docker opcional con backups verificados y recuperación manual ante migraciones fallidas, instalador autocontenido con rollback y desinstalador conservador por manifiesto de propiedad.

## Prioridad 1 — siguiente versión correctiva propuesta

Resolver las 4 acciones de la interfaz de `admin-web.py` que en `v1.0.52` llaman a `sudo_exact()` (`/usr/bin/sudo -n systemctl start ...`) sobre unidades que no existen en ningún instalador del historial:

- `check` («Comprobar todos») → `server-dashboard-admin-fleet-check.service`.
- `update-all` («Actualizar todos») → `server-dashboard-admin-fleet-update.service` (además exige rol principal activo en `fleet-role.json`).
- `primary` («Designar como principal» / «Quitar rol principal») → `server-dashboard-admin-primary.service` / `server-dashboard-admin-secondary.service`.
- `update-check` (botón `↻`) → `server-dashboard-update-check.service` (también intentado por `check`).

Hoy fallan cerradas con HTTP 400 y aviso en la UI, sin modificar el sistema. Diseño recomendado para la corrección:

- **Eliminar la dependencia de `sudo` para `sep-admin`.** No se añadirán reglas sudoers ni se quitará `NoNewPrivileges`. `update-check` debería resolverse como lectura local en proceso de `panel-update.json` o mediante una consulta acotada sin privilegios, tras auditar la propuesta previa no integrada.
- **Trabajos de flota y rol mediante un mecanismo root acotado**: socket systemd/helper fijo con `SO_PEERCRED` y opcode constante, similar al de `update-local`; o, mientras no exista backend seguro, desactivar u ocultar temporalmente los botones en la UI con un mensaje honesto y alternativa CLI.
- Corregir `except subprocess.CalledProcessError` en `admin-web.py` (no captura el `ValueError` real que lanza `sudo_exact`).
- Eliminar el uso residual de `sudo -n systemctl` en `admin-fleet.py` en el camino `update`.
- Añadir tests de regresión que levanten la instalación real en un prefijo temporal y verifiquen que todo botón habilitado en la UI tiene un backend ejecutable.

También se propone decidir y documentar la política de `dist/` en futuras releases: mantener actualizados el instalador y el manifiesto de ejemplo versionados, o depender explícitamente de `MIURA_*_PATH` en CI.

## Prioridad 2 — documentación y adopción

- Mantener la documentación de ayuda esencial también en el repositorio, además del sitio oficial `https://miura.srtgateway.ovh/help/`.
- Mantener sincronizada la guía en inglés (`README.en.md`) con la española.
- Preparar issues de primer contacto (`good first issue`) con alcance acotado y verificable.
- Revisar referencias históricas que contengan datos de infraestructura antiguos.

## Prioridad 3 — capacidades Docker solo con garantías

- Evaluar nuevas estrategias de backup verificado más allá de `sqlite`, `postgres`, `mariadb` y `none` únicamente si se puede comprobar cobertura real y restauración.
- No ampliar el alcance de `ReadWritePaths` por defecto (`/srv` y `/opt`) sin necesidad justificada.

## Decisiones futuras de compatibilidad

- Mantener la compatibilidad con el actualizador `v1.0.34` y el límite de 2 MiB del instalador hasta una decisión explícita y comunicada del mantenedor.
- Conservar los alias y rutas heredados (`miura-panel-update`/`spanish-empire-panel-update`, unidades `server-dashboard-*`, `/var/www/server-dashboard`, `/etc/server-dashboard.conf`, `/etc/spanish-empire-panel`) mientras existan instalaciones activas conocidas.
