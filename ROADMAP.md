# Roadmap de Miura Panel

Este documento separa hechos del estado publicado y propuestas en evaluación. **Nada de lo listado aquí implica fechas, compromisos de entrega ni funciones garantizadas.** El mantenedor puede reordenar, cambiar o descartar prioridades según el tiempo disponible y las necesidades reales.

## Estado publicado: v1.0.53

La última release publicada (`v1.0.53`, release inmutable publicada el 2026-12-29, con tag anotado sobre `main`, CI en `main` en verde y feed estable `stable.json` sirviendo `v1.0.53`) incluye panel HTTP de solo lectura con allowlist fail-closed, administración HTTPS opcional (`sep-admin`), actualización local web segura por socket Unix con `SO_PEERCRED`, gestión SSH de flota con `sep-fleet`, gestión Docker opcional con backups verificados y recuperación manual ante migraciones fallidas, instalador autocontenido con rollback y desinstalador conservador por manifiesto de propiedad.

La release `v1.0.53` incorpora la corrección del issue #30 descrita abajo (issue ya cerrado).

## Prioridad 1 — corrección del issue #30 (publicada) y deuda de diseño

La corrección del issue #30 está fusionada en `main` y publicada en `v1.0.53`:

- `update-check` (botón `↻`) funciona en proceso, sin `sudo` ni `systemctl`, reutilizando la consulta HTTPS acotada de `update.py` `check()` y sirviendo el estado actualizado en `GET /panel-update.json` con escritura `0600` en el `StateDirectory` de `sep-admin`.
- Las acciones web de lotes de flota (`check`, `update-all`) y cambio de rol (`primary`) se rechazan explícitamente en el backend con HTTP 400 y mensaje que remite a la CLI; en la interfaz los botones quedan deshabilitados con explicación.
- Eliminados `sudo_exact` y el `except subprocess.CalledProcessError` inalcanzable de `admin-web.py`, y sustituido el `sudo -n systemctl` residual de `admin-fleet.py` por el socket fijo de actualización local existente.
- Tests de regresión en `tests/test_admin_actions_v1053.py` y `tests/test_update_fixture.py`.

**Deuda restante (issue #35, abierto)**: decidir explícitamente si se ofrece o se retira formalmente la ejecución web de lotes sobre la lista de flota web (`sep-admin`) y el cambio de rol, eliminando en su caso los restos de esas vistas. Si se ofrece:

- Debe hacerse mediante helper/socket root fijo con `SO_PEERCRED` y opcodes constantes sobre unidades systemd definidas en el instalador, con `job.json` funcional y sin sudoers para `sep-admin`.
- Nunca deben añadirse reglas sudoers a `sep-admin` ni quitarse `NoNewPrivileges` o `RestrictSUIDSGID`.
- Hay que aclarar y documentar la convivencia de las dos listas de destinos: la lista de la web (`admin-fleet.py`, estado de `sep-admin`) y la lista por usuario de la CLI (`fleet.py`, en el home del usuario), que hoy son almacenes distintos.

También se propone mantener actualizada la política de `dist/` en futuras releases: los artefactos `v1.0.52` y los 4 de `v1.0.53` (SHA-256 `00b5a6dbdc4bf00b70fd4f7024c9f3ba792714b7fda92019cb8071691a91fa3a`) están verificados byte a byte con sus releases oficiales publicadas; en futuras releases debe verificarse igualmente su SHA-256 contra el asset oficial tras publicar el tag.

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
