# Miura Panel v1.0.48 candidate

- Restaura el estado de versión en la cabecera incluso cuando falla/no está configurado el feed; muestra estado desconocido en vez de ocultar el indicador.
- Ofrece «Nueva versión disponible · Actualizar» solo si el feed es válido y su SemVer es superior a la instalada; muestra «Miura Panel al día» si el feed confirma que no hay una versión superior.
- La comprobación manual y el inicio de actualización conservan los controles HTTPS, sesión autenticada y CSRF existentes.
- El seguimiento observa el estado real de la unidad systemd y la versión servida, bloquea doble inicio, confirma reconexión sin recarga completa y comunica causa/código y resultado verificable del rollback a nivel de versión.

Artefacto candidato local para revisión. No publicado.
