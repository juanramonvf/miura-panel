# Auditoría y candidato Miura Panel v1.0.48

## Base e investigación

- `origin/main` verificado el 2026-12-11: `edfe9885155d016d3136be83067706c6d1ceab7c`; tag `v1.0.47`; `version.json=1.0.47`.
- Checkout independiente: `/srv/programador/projects/miura-panel-v1048-20261211`. El checkout anterior `/srv/programador/projects/miura-panel-v1047-20261210` no se modificó.
- Comparación `git diff v1.0.46..v1.0.47 -- index.html`: únicamente cambian `installedAtLoad` y la etiqueta visible de `v1.0.46` a `v1.0.47`. La actualización de versión no eliminó el indicador; el defecto ya estaba en el código compartido por ambas versiones.
- Causa raíz reproducida: el botón nace con `hidden`. `checkPanelVersion()` solo lo mostraba para `status === "ok"`; en estado distinto lo ocultaba explícitamente, y una excepción de fetch se ignoraba, manteniendo el `hidden` inicial. La prueba con feed `status=error` reprodujo el indicador ausente. No se consultó producción; no afirmamos qué respuesta concreta recibió la instalación real.

## Corrección

- Indicador persistente: “Miura Panel al día” (verde), “Nueva versión disponible · Actualizar” solo cuando un feed válido anuncia SemVer superior, o “No se pudo comprobar” (ámbar) cuando el estado no es verificable. Versiones inferiores/iguales no ofrecen actualización; se compara SemVer instalado/publicado sin confiar solo en el booleano `update_available`.
- El control discreto de comprobación manual solo aparece con HTTPS y sesión autenticada. Comprobación y actualización continúan usando `/api/admin/update-check` y `/api/admin/update-local`, `credentials: same-origin` y CSRF existente; no se añadió endpoint ni acceso HTTP privilegiado.
- La actualización bloquea segundo inicio, informa el estado real de `systemd` (`ActiveState`, `SubState`, `Result`, `ExecMainStatus`), detecta la reconexión por `/version.json` y confirma la versión sin recargar la página. Ante fallo comunica resultado/código del servicio y si la versión anterior sigue servida (rollback verificado a nivel de versión) o no se pudo confirmar. La ampliación de estado solo se entrega por la ruta existente autenticada `/api/admin/state`.

## TDD y verificación

- RED previo: `python3 -m unittest` sobre las tres regresiones nuevas dio 3 fallos: el estado de feed fallido dejaba el control oculto; la oferta no tenía la etiqueta requerida; no existían datos de causa/rollback ni bloqueo/reconexión sin reload.
- GREEN final: `python3 -m unittest tests.test_frontend_refresh tests.test_update_fixture tests.test_release_artifacts tests.test_package_release -v` — 31 tests OK. Cubre estado actualizado/disponible/erróneo, semver downgrade, control manual, HTTPS/auth/CSRF, doble inicio, progreso systemd, reconexión sin reload y rollback.
- `python3 -m py_compile admin-web.py tests/test_frontend_refresh.py tests/test_update_fixture.py` — OK.
- `git diff --check` — OK.
- Empaquetado autocontenido: `python3 scripts/release/package_release.py 1.0.48 /tmp/miura-v1.0.48-package-final2` — OK; construyó instalador y completó dos instalaciones demo dentro de prefijos temporales, sin activar servicios del sistema real. Tamaño 1,782,052 bytes; SHA256 `4223ef00244f9b7005ab2b3369a982a6c6eada416aceb93a723672d864bbf084`.
- Verificados con `sha256sum -c`: instalador, manifest candidato y sus sidecars en `dist/` y `artifacts/v1.0.48/`.
- Suite E2E de instalación/actualización no repetida, según alcance; no hubo acceso a producción ni publicación.

## Artefactos y publicación

- Instalador candidato: `artifacts/v1.0.48/install-spanish-empire-panel-v1.0.48.sh`.
- Manifest: `artifacts/v1.0.48/miura-panel-update-manifest.json`; URL usa el canal `development/v1.0.48-candidate`, no se ha publicado.
- Notas: `RELEASE_NOTES.md` y `RELEASE_NOTES_v1.0.48.md`.
- También se incluyó el instalador y manifest de ejemplo versionado en `dist/` para las pruebas contractuales.
- No se creó tag, release, PR ni publicación. El candidato queda local para revisión de SpaceBot.
