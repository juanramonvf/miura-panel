# Upgrade and rollback hardening — development audit

Status: development-only candidate; not released or deployed. The version remains the current stable source version until a separately authorized release.

## Findings and implemented safeguards

- The historical updater alias `miura-panel-update` may be a symlink to `spanish-empire-panel-update`. The installer now accepts only that exact relative symlink, only when its referent is a regular single-link executable with the expected owner and safe mode, and when each parent directory is not writable by group/other. Absolute, traversal, missing, chained, hard-linked, writable, or unknown targets fail before installation mutation.
- Upgrade preflight preserves a single explicit `DASHBOARD_ALLOWED_NETWORKS` value without widening it. When the allowlist is absent, only a verifiable loopback-only old listener can be accepted. A non-loopback, duplicate, malformed, or otherwise unknown old policy aborts before backup pointer/config/payload mutation and instructs the operator to set the exact previously authorized CIDRs; it must not infer the broad CGNAT/Tailscale range.
- The rollback snapshot captures the config, admin authentication/cert/key state, preferences, admin SSH target/key/known-host state, managed service/timer definitions, legacy and current collector units, and their enabled/active (or root-prefix wants-link) state. Snapshot metadata and hashes are sealed and verified; secret-bearing files are archived privately. Restore rejects unsafe paths, link types, archive contents, changed hashes, ownership, or modes before replacing the declared paths. Legacy `server-dashboard-collect.timer` and current `server-dashboard-collector.timer` states are represented independently.
- Build/package payload allowlists include the rollback helper. Generated installer/package checks run only in temporary directories, not `dist/` or `artifacts/`.

## Release fixture provenance and Madrid v1.0.34 reproduction

Tests use authentic, checksum-verified published v1.0.35, v1.0.36, v1.0.39, v1.0.43 and v1.0.48 installer artifacts present in `dist/`. No test changes only `version.json` to impersonate an older installed release. The historical v1.0.34 updater source commit is available in Git, but no original v1.0.34 installer artifact/tag was found in the repository or searched local backups; the historical updater source is not an install artifact. Nested Madrid installer backups found in the deployed-state archive reach v1.0.30, not v1.0.34.

A private, SHA-verified deployed-state archive does contain the actual deployed `/var/www/server-dashboard/version.json` reporting v1.0.34, the panel tree/data, `/etc/server-dashboard.conf`, preferences, deployed helper files, and legacy systemd units/wants. It is a selected-path snapshot, not an installer or a full host image: it omits the dedicated admin authentication/certificate and SSH state directories; a read-only status check found the admin units inactive and the normal web service and legacy collector timer active. The archive has three absolute systemd wants symlinks. Do not unpack or run an installer over it in a normal host root: those absolute links could resolve outside a plain root-prefix. Exact filesystem reconstruction requires a disposable, architecture-matched Ubuntu rootfs/chroot or systemd container; preserve the archive's symlink semantics only inside that boundary, and obtain the omitted secret paths separately only if full admin-state reproduction is required. The private snapshot remains outside the repository and CI. Do not label a reconstruction as the original installer.

## Verification design

- Native CI matrix: x86_64 `ubuntu-24.04` and ARM64 `ubuntu-24.04-arm`; package validation and the same release/install/rollback suite run on both architectures.
- Root-prefix tests cover install, upgrade, explicit ACL preservation, fail-closed missing ACL, secret-bearing state, permissions/owners, updater symlink validation, backup integrity, automatic/manual rollback, and legacy/current timer state.
- Integration harness creates a private temporary directory and ephemeral TLS and SSH keys; it supervises HTTPS and OpenSSH with transient systemd units, binds both listeners exclusively to loopback, verifies TLS certificate validation and strict SSH host-key pinning, then stops the units and deletes the credentials.
- The integration harness refuses to replace mocks for systemd. It must run on a host with a live systemd system manager and `openssh-server`, OpenSSL, curl, and OpenSSH client installed.

No production files, services, network policy, release tag, release manifest, or stable branch are modified by this development work.

## Executed verification (2026-12-18)

- Built the un-published v1.0.48 candidate package in a temporary directory; SHA-256: `a9e557e7502bdb307c3c1443192f90e36fa705b5620558f89900a73af26116ab`.
- Full generated-package regression suite on the exact candidate: 171 passed, 11 skipped.
- Real x86_64 system integration passed on a running systemd host: actual demo HTTP entry point under a transient systemd unit, certificate-validated HTTPS, and OpenSSH public-key authentication with `StrictHostKeyChecking=yes` and an exact ephemeral host-key pin. All listeners were loopback-only and transient units/keys were cleaned up.
- Static checks passed: Python compilation, shell syntax, workflow YAML parsing, and `git diff --check`.
- The native GitHub Actions x86_64/ARM64 matrix is configured but has not run yet; it requires the reviewed development branch to be pushed. This candidate remains unpublished and undeployed.

## Follow-up verification and blockers (2026-12-18)

### Rollback hardening fix found by skipped tests

The 11 permission/identity tests are intentionally skipped by an unprivileged unittest run: eight web-permission cases need root plus the service groups and setpriv, one admin-status case needs two effective identities, one updater-link case needs chown, and one admin-identity case needs a live systemd manager and the local sep-admin account. These checks cover security boundaries and rollback reliability and must not be counted as optional coverage.

Running the root-required checks against the generated package exposed a real rollback ordering defect. The rollback path hardened the restored service units before upgrade_state.restore put the legacy unit files back, which silently discarded SupplementaryGroups, ProtectSystem, ProtectHome, ReadWritePaths, and collector restrictions. The installer now reapplies only the required web/collector restrictions after snapshot restoration, using regular-file/single-link checks, an inode recheck, and atomic replacement. No unit outside Miura is changed. Historical root-prefix fixtures now set the old root:www-data config ownership that the published installers use on a real host; the admin-status test distinguishes pre-activation and post-activation status documents.

Verification on the exact locally generated package (still labeled v1.0.48 because source version.json remains 1.0.48):

- Installer SHA-256: f8ced1cdd20d613087ce2de48a51850c114daa3003385910c8ac3e8c83b28804.
- Unprivileged regression run: 171 passed, 11 skipped for the prerequisites above.
- Privileged follow-up: all 10 root-only permission/owner regressions passed; the remaining real sep-admin identity/systemd sandbox test passed using the already-present account without altering it.
- Real x86_64 system integration passed: Miura HTTP under transient systemd, certificate-validated TLS and OpenSSH with StrictHostKeyChecking=yes and an exact ephemeral host-key pin. Listener scope and credentials were temporary/loopback-only and cleaned up.
- YAML, shell syntax and Python compilation checks passed.
- The native ARM64 image is available, but this host has no QEMU/binfmt support (exec format error running ARM64). A private static ARM64 Ubuntu 24.04 rootfs plus selected-path Madrid snapshot was prepared outside the repository; it was not booted or executed. It is an isolated reproduction of captured deployed state, not an original v1.0.34 installer or a full image of the Madrid host. Admin authentication/cert/key state was absent from the source snapshot. Provenance and limits are recorded beside that private fixture; no private snapshot data is in the product checkout.

### Version label

The final temporary regression package was explicitly generated with package_release.py 1.0.48, matching the unchanged source version.json; it was written under /tmp, not dist/ or artifacts/. It is a test package, not a v1.0.49 release candidate. An earlier unpublished v1.0.49 candidate belonged to a different commit/worktree; no published v1.0.49 tag/release was found in the prior checks. No version number was changed or reused, and no stable manifest/tag/release was touched.

### Managed publisher and native CI status

The current Gateway publisher readiness check recognizes this checkout as a qualified worktree, but returns `target=unsupported` and `write=unknown`; it does not admit a publication request. The managed GitHub identity is configured but marked stale, with credential availability reported and repository grants unknown. No direct Git push or alternate publishing path was used. Therefore the native GitHub Actions matrix has not run. The previously recorded historical publisher receipt contains only the generic error `GitHub publication failed` with a base-ref/history diagnostic; its retained record does not identify whether the failed substep was GitHub base-ref lookup, fetch/materialization, or ancestry verification, and its detailed logs are no longer available. Do not infer a single historical cause from that generic receipt or retry the old request.

The development branch contains two local commits and is clean, but is not pushed. CI/release workflows were reviewed: the development branch invokes validation only; release publishing remains guarded by release-tag or separately gated manual dispatch. The CI workflow now includes this development branch and the validation workflow runs a native x86_64/ARM64 matrix with isolated privileged regressions. The release workflow was narrowly updated to include the rollback helper in immutable-tag recovery verification and select the x86_64 artifact for its existing release asset step; its publishing triggers and gates were not broadened. No stable manifest/tag/release was changed. The remaining publication blocker is Gateway publisher admission for this worktree/target; do not bypass it with raw Git push or weaken identity/repository checks.
