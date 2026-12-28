## Resumen

<!-- Qué cambia y por qué. Mantén el alcance acotado a un problema. -->

## Issue relacionado

<!-- Opcional: enlaza el issue (por ejemplo, Closes #123). -->

## Tipo de cambio

- [ ] Corrección de error
- [ ] Prueba de regresión
- [ ] Documentación
- [ ] Empaquetado / release / CI
- [ ] Mejora funcional

## Pruebas y validación

Indica el comando exacto y el resultado real (OK / fallos / skips). **No marques como ejecutadas pruebas que no has ejecutado**; indica lo omitido y por qué (por ejemplo, `nosuid`, falta de `node` o de root).

| Comando | Resultado real |
|---|---|
|  |  |
|  |  |

## Seguridad y compatibilidad

- [ ] No modifica `version.json` ni `installedAtLoad` de `index.html` salvo que sea una release autorizada.
- [ ] No incluye secretos, tokens, contraseñas, claves privadas, cookies, rutas privadas ni datos personales en código, tests, documentación o logs.
- [ ] No amplía privilegios/sudoers/`ReadWritePaths` ni elimina `NoNewPrivileges`, allowlist, HTTPS estricto o verificación SHA-256 sin justificación y tests específicos.
- [ ] Sin cambios de payload: no aplica. Si toca el payload, he actualizado las tres listas (`FILES` en `build-installer.sh`, `ALLOWED` en `scripts/release/package_release.py` y `EXPECTED_PAYLOAD` en `tests/test_release_artifacts.py`) y he verificado instalador ≤ 2 MiB.
- [ ] He añadido test de regresión para el bug corregido (o explico por qué no procede).
- [ ] He actualizado `CHANGELOG.md` bajo `## Unreleased` y la documentación en `docs/` si el cambio lo requiere.

> Recordatorio: no hagas `push` de tags ni publiques releases desde este PR. La creación de tags y releases inmutables corresponde solo al mantenedor mediante el flujo oficial.
