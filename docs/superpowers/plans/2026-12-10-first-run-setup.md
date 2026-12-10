# Plan: asistente de primer arranque

1. Añadir tests RED de TTY wizard/redes, admin HTTPS ACL+status URL+frontend link, aliases del updater, y ausencia de interacción/cambios admin en upgrade.
2. Implementar preguntas solo en fresh --normal interactivo, validar CIDR permitidos y mantener modo no interactivo con defaults. Ejecutar setup admin opcional antes de concluir.
3. Restringir admin HTTPS por la allowlist y publicar status/link HTTPS con URL configurada; imprimir direcciones de acceso.
4. Instalar updater bajo ambos nombres con ownership y uninstall coherentes; actualizar documentación de instalación.
5. Ejecutar pruebas focalizadas y suite completa, build oficial, bash -n, diff checks.
6. Transferir el build al Programador VM y probar con su systemd nativo instalación limpia, login, administración de servidores y actualización web, upgrade con configuración/credenciales preservadas y uninstall. No tocar otras máquinas o servicios.
7. Si las puertas E2E pasan, versionar, publicar release mediante el publisher gestionado, sincronizar la web y verificar manifest, instalador y checksum público.
