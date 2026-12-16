# Security and Sharing

This is a LAN appliance, not a public internet service. Keep Python bound to
loopback; use an SSH tunnel or [HTTPS](WEB_UI.md#6-optional-https-for-computers-and-ipads).
Do not forward router ports to the application.

## What Belongs in Git

| Publishable | Keep local and private |
|-------------|------------------------|
| Source, tests, dependency files, generic docs | `.web.env`, passwords, password hashes, session secrets |
| Synthetic examples under `examples/` | SSH/private keys, certificates with private keys, databases |
| Reviewed hardware diagrams and cases | `music/`, personal `mappings.cfg`, `.runtime/`, logs, backups |
| Generic VS Code task template | Customized `.vscode/`, deployment addresses and settings |

`.gitignore` helps prevent accidental additions; it is not access control and
does not remove files from past commits. Ignore personal `AGENTS.md` through
`.git/info/exclude`. Do not force-add ignored private files.

Generate web secrets on each target with `scripts/configure_web.py`, rather
than committing sample credentials. `.web.env` must be owned by the service user
with mode `600`. It is sourced as shell configuration: edit only trusted values.
Application deployment excludes configuration, audio, and mappings independently
of Git ignore rules.

## Before Committing or Sharing

1. Inspect `git status --short` and `git diff --cached`; stage explicit paths.
2. Check that settings, audio, keys, databases, logs, and backups are absent.
3. Scan working files and reachable Git history for secrets. CI runs Gitleaks,
   but a passing scan is not a complete application security audit.
4. Review screenshots **and image metadata**. Remove IP addresses, local settings,
   personal filenames, credentials, identifiers, and location/device metadata
   before publishing or committing images.
5. Verify author/committer identities; use the intended repository-local identity.

## If Something Was Already Exposed

Do not post the value in an issue, log, or chat. Revoke/rotate exposed credentials
first, then remove them from current files and discuss history cleanup. Making
a repository private or moving it does not invalidate copied credentials or
remove existing clones/forks. A history rewrite requires coordinated approval.

The local review found no credential matches in the working publishable files
or the two pre-existing local commits. Historical documentation contained a
private address and personal card examples; replacing current examples does
not erase those older revisions. Existing image metadata has been stripped in
the current tree. This review does not cover unavailable remote refs, forks,
GitHub settings, OS vulnerabilities, or a penetration test.

The dependency review flagged the previous `setuptools` pin; it is now pinned
to `84.1.0`, which cleared the queried advisories. Validate the updated runtime
on the Pi before production deployment. Hardware-free tests do not test ARM64
package installation, and dependency advisory monitoring is not yet in CI.

For remediation, follow [GitHub's sensitive-data guidance](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/removing-sensitive-data-from-a-repository).
Report vulnerabilities privately to the maintainer through an available private
contact channel; do not include secrets in public issues.
