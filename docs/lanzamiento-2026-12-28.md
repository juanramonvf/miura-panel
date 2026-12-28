# Auditoría y preparación de lanzamiento público — 2026-12-28

## 1. Checkpoint persistente y estado inicial

- **Fecha:** 2026-12-28.
- **Alcance:** solo local. Sin `git push`, sin publicación de releases ni cambios en los ajustes de GitHub. Las operaciones con efectos laterales se limitan a `/tmp/miura-launch-*`, al árbol de trabajo y a commits locales.
- **Rama:** `main`.
- **Commit base (`HEAD`):** `7a90179ee871828d698aef474a4807c978771027` (`docs: add AGENTS.md and CONTEXTO.md project guidance`).
- **`origin/main` local:** `e4f46c771aeb4f8414d96d2c391cac1ed330d125` (tag anotado `v1.0.52`).
- **Árbol inicial:** limpio (`git status --porcelain` vacío).
- **Entorno:** Python 3.13.5, usuario no-root (uid 994), `psutil` 7.0.0, `PyYAML` instalado, `systemd-analyze` 257, `systemctl` presente; sin `node` ni `shellcheck`.
- **Identidad de commits locales:** ya configurada en el repositorio para los commits locales de esta preparación.
- **Nota de reconciliación:** Antes de repetir una fase tras una interrupción, comprobar `git status` y `git log --oneline origin/main..HEAD`: las fases commiteadas no se repiten; solo se limpian directorios temporales `/tmp/miura-launch-*` propios si quedaron a medias.

## 2. Plan de fases y checkpoints

- [ ] **Fase 1:** checkpoint persistente, build reproducible de `v1.0.52` en `dist/` y demo verificada sin root en prefijo temporal.
  - [x] Checkpoint inicial de `docs/lanzamiento-2026-12-28.md` (previo a los efectos laterales).
  - [ ] Verificación de fuentes empaquetables, comprobaciones HTTP públicas, build reproducible, artefactos en `dist/` y prueba demo en ejecución.
- [ ] **Fase 2:** `requirements`, CI y Dependabot; omisión limpia de tests que requieren `node`; ejecución de la suite de tests.
- [ ] **Fase 3:** README ES/EN, `CONTRIBUTING`, `SECURITY`, `CODE_OF_CONDUCT`, `ROADMAP`, plantillas de issues/PR y marca.
- [ ] **Fase 4:** saneado de `AGENTS.md`/`CONTEXTO.md`, auditoría priorizada, materiales de lanzamiento/difusión y verificación final.

## 3. Resultados de ejecución de Fase 1

Pendiente de ejecutar.

## 4. Resultados de fases siguientes

Pendiente (fases 2 a 4).
