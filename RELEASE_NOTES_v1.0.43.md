# Miura Panel v1.0.43

## Cambios

- Añade desinstalador oficial con manifiesto de propiedad SHA-256; por defecto conserva configuración y datos.
- `--purge-data` elimina únicamente directorios de datos Miura allowlisted; configuración y dependencias se conservan.
- Las instalaciones heredadas sin provenance o con archivos modificados se rechazan sin borrado automático.
- La acción admin local de actualización usa socket Unix fijo y verifica la identidad `sep-admin` con `SO_PEERCRED`; no amplía sudoers ni elimina `NoNewPrivileges` del admin HTTPS.
- Se empaqueta un helper root-owned y worker on-demand; el helper tiene capabilities vacías y solo inicia el unit local de actualización.
- Rollback/reinstall rebind del socket de activación tras `daemon-reload`, evitando listeners UNIX stale.
- Se añade una fixture HTTPS opt-in loopback para feed/artefacto/redirect/corte de descarga, con TLS, URL y ownership acotados. No admite destinos arbitrarios y está desactivada por defecto.

## Compatibilidad

- No modifica ni sobrescribe releases anteriores.
- La actualización se distribuye como release inmutable y manifiesto estable mediante GitHub Actions.
