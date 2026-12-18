# Security and Sharing

This is a LAN appliance, not a public internet service. Keep Python bound to
loopback; use an SSH tunnel or [HTTPS](LAN_ACCESS.md).
Do not forward router ports to the application.

An [explicit trusted-LAN HTTP option](LAN_ACCESS.md#optional-http-on-a-trusted-lan)
avoids certificate installation on clients but sends passwords, session cookies,
and uploads unencrypted. An attacker able to intercept traffic can also modify
responses or steal a session to act as the signed-in user; the risk is not limited
to reading the password. Being on the same network does not automatically grant
that ability, but a compromised device or network equipment can create it.
Use HTTP only on a network whose users and devices you trust, with firewall
restrictions and guest isolation. Keep Python on loopback behind Caddy; HTTPS
remains the recommended option.

The [temporary web-access window](WEB_ACCESS.md) reduces how long the
application is available. It does not encrypt HTTP or close Caddy's listening
ports. Previously issued session cookies are not necessarily invalidated by a
service restart, and audio or other data already received by a browser cannot
be recalled by stopping the service. Do not treat a timeout as credential rotation.

## What Belongs in Git

| Publishable | Keep local and private |
|-------------|------------------------|
| Source, tests, dependency files, generic docs | `.web.env`, passwords, password hashes, session secrets |
| Synthetic examples under `examples/` | SSH/private keys, certificates with private keys, databases |
| Reviewed hardware diagrams and cases | `music/`, personal `mappings.cfg`, `.library-metadata.json`, its lock/backups, `.runtime/`, logs |
| Generic VS Code task template | Customized `.vscode/`, deployment addresses and settings |

The new shutdown unit is unprivileged and uses a narrow poweroff-only sudo rule.
**Existing root-run units are not changed automatically:** migrate them using
[Shutdown migration](SHUTDOWN_MIGRATION.md) before enabling LAN access. A broad
existing `NOPASSWD: ALL` rule defeats that separation and must be reviewed.

`.gitignore` helps prevent accidental additions; it is not access control and
does not remove files from past commits. Ignore personal `AGENTS.md` through
`.git/info/exclude`. Do not force-add ignored private files.

Generate web secrets on each target with `scripts/configure_web.py`, rather
than committing sample credentials. `.web.env` must be owned by the service user
with mode `600`. It is sourced as shell configuration: edit only trusted values.
Application deployment excludes configuration, audio, mappings, and folder
metadata independently of Git ignore rules. Back up metadata privately along
with mappings; see [Deployment](DEPLOYMENT.md#2-back-up-and-stop-services).

## Before Committing or Sharing

1. Inspect `git status --short` and `git diff --cached`; stage explicit paths.
2. Check that settings, audio, keys, databases, logs, and backups are absent.
3. Scan working files and reachable Git history for secrets. CI runs Gitleaks,
   but a passing scan is not a complete application security audit.
4. Review screenshots **and image metadata**. Remove IP addresses, local settings,
   personal filenames, credentials, identifiers, and location/device metadata
   before publishing or committing images.
5. Verify author/committer identities; Git publishes their names and email
   addresses with commits. Use the intended repository-local identity.

## If Something Was Already Exposed

Do not post the value in an issue, log, or chat. Revoke/rotate exposed credentials
first, then remove them from current files and discuss history cleanup. Making
a repository private or moving it does not invalidate copied credentials or
remove existing clones/forks. A history rewrite requires coordinated approval.

A previous review found a personal mapping file, a private network address, and
local paths in historical revisions. Replacing current examples does not erase
older revisions or remove copies held elsewhere. A scan cannot cover unavailable
remote refs, forks, GitHub settings, OS vulnerabilities, or a penetration test.

Validate dependency changes on the Pi before production deployment.
Hardware-free tests do not test ARM64 package installation, and dependency
advisory monitoring is not yet in CI.

For remediation, follow [GitHub's sensitive-data guidance](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/removing-sensitive-data-from-a-repository).
Report vulnerabilities privately to the maintainer through an available private
contact channel; do not include secrets in public issues.
