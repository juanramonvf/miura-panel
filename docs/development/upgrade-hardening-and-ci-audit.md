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
