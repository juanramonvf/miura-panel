# Runbook de upgrade y recuperación a Miura Panel v1.0.44

Ámbito: instalación existente en un host Miura Panel. v1.0.44 es candidato hasta que SpaceBot coordine la publicación; no descargues ni ejecutes este candidato desde ubicaciones no oficiales. No se usó el installer original v1.0.34: no hay binario/fuente auténtica verificable. La reproducción de regresiones usa un root-prefix aislado en la VM existente de Programador y los metadatos exactos aportados por el titular desde el backup real: version.json 1.0.34, unit local-update literal, symlink relativo `miura-panel-uninstall -> uninstall-server-dashboard.sh` y destino existente. También se reproduce el efecto del kernel/Python al borrar el directorio de trabajo de un proceso; no se copian backups completos, credenciales ni datos privados. Una fixture separada parte de version.json 1.0.43 con árbol web incompleto y verifica recuperación mediante upgrade a 1.0.44. Esto es una reproducción basada en una instalación/backup real, no una prueba con el installer original v1.0.34 ni una reproducción integral del runtime de z83f-103.

## 1. Preflight de solo lectura

En la ventana de mantenimiento, confirma host, versión, servicios y rutas exactas antes de escribir:

```sh
cat /var/www/server-dashboard/version.json
systemctl status server-dashboard-web.service server-dashboard-collector.timer --no-pager
systemctl cat server-dashboard-admin-local-update.service
stat -c '%F %U:%G %a links=%h %n' /etc/systemd/system/server-dashboard-admin-local-update.service
readlink /usr/local/sbin/miura-panel-uninstall || true
stat -c '%F %U:%G %a links=%h %n' /usr/local/sbin/uninstall-server-dashboard.sh 2>/dev/null || true
```

No sigas si el host/ruta/versión no son los esperados, el unit no es regular root-owned modo 0644 con un solo link, hay directorios padre inseguros, o aparece un ExecStart/directiva no reconocida. Para el perfil unit observado en el incidente solo se acepta el texto literal registrado en el CHECKPOINT; esto documenta el contenido aportado por el titular, no prueba que proceda byte por byte del installer v1.0.34. Se migra a ExecStart fijo Python/updater, `ProtectHome=true`, UMask y restricciones actuales; `TimeoutStartSec=1500` se conserva.

## 2. Copia preventiva y candidato oficial

Antes de instalar, crea una copia privada fuera de rutas administradas que incluya configuración, data/history, unit, alias y destino. Registra bytes/SHA-256, tipo, UID/GID, modo y readlink literal. No sigas el alias ni ejecutes su destino.

Usa únicamente el paquete de una publicación inmutable oficial ya verificada por el coordinador. En una carpeta de trabajo, verifica los sidecars antes de ejecutar:

```sh
sha256sum -c install-spanish-empire-panel-v1.0.44.sh.sha256
sha256sum -c miura-panel-update-manifest.json.sha256
sudo bash ./install-spanish-empire-panel-v1.0.44.sh --upgrade
```

Conserva la ruta de copia que imprima el instalador. No borres ni renombres backups ni muevas `latest` manualmente.

## 3. Readback tras upgrade

Comprueba que version.json declara 1.0.44; el unit es regular root-owned modo 0644, con ExecStart exacto y `ProtectHome=true`; configuración, data e historial mantienen los valores esperados; el alias solo cambia conforme a la migración documentada; el target legacy no se ejecutó y mantiene hash/metadata; servicios están en el mismo estado esperado. Guarda SHA-256 del backup y del estado observado. Si algo difiere, detente y preserva logs/copia; no lances otro upgrade.

## 4. Recuperación desde la copia de esta ejecución

Primero inspecciona la ruta exacta de backup que imprimió la ejecución fallida y confirma que está dentro de `/var/backups/server-dashboard`, que `panel-backup.tar.gz` es regular, y que su hash coincide con el registrado. El rollback oficial valida miembros antes de extraer; ante rechazo no alteres el archivo ni intentes extraerlo manualmente.

Solo si el backup y el estado actual corresponden inequívocamente a esa ejecución, solicita/aplica recuperación usando la ruta exacta (no un `latest` ambiguo):

```sh
sudo bash ./install-spanish-empire-panel-v1.0.44.sh --rollback /var/backups/server-dashboard/<directorio-exacto-de-esta-ejecucion>
```

Después verifica versión anterior, hashes y metadata de configuración/data/history/unit, alias y target, y estado de servicios. Si el target legacy, unit o cualquier ruta cambió desde la copia, el rollback debe fallar intacto: no fuerces, no sobrescribas archivos cambiados, no ejecutes scripts legacy ni elimines backups. Conserva ambos estados para reconciliación.

## 5. Evidencia y límites

En Programador, la matriz focal usa root-prefix aislado y reproduce los metadatos exactos aportados del backup real (version marker 1.0.34, unit literal y symlink literal); el instalador histórico no se reconstruyó ni se ejecutó. El proceso CWD se reproduce por separado con un proceso Python cuyo directorio de trabajo se renombra y elimina: antes de la corrección `os.getcwd()` devuelve `FileNotFoundError`; la versión nueva sirve desde `WEB_DIR` absoluto sin hacer `chdir`. La prueba de recuperación parte de una instalación fixture con `version.json=1.0.43` y archivos del árbol web ausentes y verifica que el upgrade restaura los archivos requeridos y declara 1.0.44.

La suite completa del panel en Programador terminó con 132 tests OK y 11 skips. Los skips requieren UID 0/cuentas de servicio o un systemd aislado y no se consideran pruebas realizadas. La reproducción no es una ejecución integral sobre z83f-103; no se copiaron credenciales, datos privados ni el backup completo. No se modificaron z83f-103 ni Oracle.
