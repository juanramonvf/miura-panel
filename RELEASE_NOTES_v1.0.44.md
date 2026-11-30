# Miura Panel v1.0.44

## Cambios

- Acepta una única variante de unit local-update observada en instalaciones legacy y normaliza el comando al worker allowlisted con hardening actual; conserva `After=network-online.target` y `TimeoutStartSec=1500`, pero no conserva `ProtectHome=false`.
- Valida el unit y alias heredados antes de crear backup o modificar payload; verifica el archivo de backup antes de avanzar el puntero `latest`.
- El backup/rollback conserva únicamente el symlink legacy exacto `miura-panel-uninstall -> uninstall-server-dashboard.sh`, comprueba que su destino permanezca idéntico y rechaza traversal, enlaces externos, hardlinks y nodos especiales.
- El servidor web ya no cambia su directorio de trabajo al árbol que se sustituye durante el upgrade; los estáticos usan `WEB_DIR` absoluto, evitando `os.getcwd()` sobre un CWD eliminado.
- Un upgrade repara el árbol web aunque `version.json` ya declare 1.0.43 y falten archivos del despliegue parcial.

## Compatibilidad

- El perfil de unit no endurecido es el texto literal aportado por el titular durante el incidente; no se afirma que sea el contenido byte-exact de un installer publicado v1.0.34. El instalador solo acepta ese perfil observado completo, lo migra a la plantilla endurecida y mantiene rechazo de variantes desconocidas.
- El alias legacy exacto se acepta solo con target relativo basename permitido, ownership/permisos y directorios seguros; rollback compara target actual con el backup antes de mutar.
- La actualización preparada no modifica releases publicadas. La prueba exacta de upgrade desde v1.0.34 sigue pendiente de un artefacto auténtico; los upgrades verificables desde installers v1.0.35–v1.0.43 son cobertura separada.
- La publicación, feed estable/versionado y sincronización Pages corresponden al workflow oficial existente; este candidato no se ha publicado.
