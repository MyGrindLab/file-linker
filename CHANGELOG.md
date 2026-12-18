# Changelog

All notable changes to this project. Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versions follow [SemVer](https://semver.org/).

Every `/feature` and `/fix` run adds **one line** under `[Unreleased]` before the PR is opened — short, user-facing, and written for someone reading the release notes, not the diff. Implementation detail belongs in the PR's agent trace.

## [Unreleased]

### Added
- CI runs backend (ruff, pytest via uv) and frontend (Vitest, build) checks on every push to a pull request, Dependabot's included; first frontend tests
- Kubernetes deployment on a 2-node cluster, reconciled from Git by Argo CD
- Merging to `master` now builds an immutable image and deploys it automatically
- API to list your uploaded files and replace their contents, change or remove their password, or delete them, keeping the same share link ([#2](https://github.com/MyGrindLab/file-linker/pull/2), KAN-1)
<!-- - New capability, one line, with the PR and Jira key: `Health endpoint at /healthz ([#12](...), PROJ-123)` -->
- File management section at `/files` for viewing, replacing, password-protecting and deleting your uploaded files ([#3](https://github.com/MyGrindLab/file-linker/pull/3), KAN-2)

### Changed

### Fixed
- You can request a new email verification code, and codes now last an hour instead of a minute ([#PR](https://github.com/MyGrindLab/file-linker/pull/PR), KAN-44)
- Mistyping your current password on Settings shows an error instead of logging you out ([#PR](https://github.com/MyGrindLab/file-linker/pull/PR), KAN-49)
- Email addresses are validated and no longer case-sensitive, and one address can't hold two accounts ([#PR](https://github.com/MyGrindLab/file-linker/pull/PR), KAN-55)
- Google and GitHub sign-in only opens an existing account when the provider has verified the email, can't be started by another site, and no longer puts the login token in the URL ([#PR](https://github.com/MyGrindLab/file-linker/pull/PR), KAN-42, KAN-53)
- Repeated wrong passwords and codes are locked out, for accounts and for protected files ([#PR](https://github.com/MyGrindLab/file-linker/pull/PR), KAN-45)
- The backend refuses to start with missing or default secrets ([#PR](https://github.com/MyGrindLab/file-linker/pull/PR), KAN-56)
- Unknown share links now return "not found" instead of a server error, and expired links stop serving files right away instead of waiting for cleanup ([#2](https://github.com/MyGrindLab/file-linker/pull/2), KAN-1)
- Uploaded HTML and XML files can no longer run scripts on the app's site; shared files are served as plain text with browser protections ([#6](https://github.com/MyGrindLab/file-linker/pull/6), KAN-41)
<!-- - The bug as the user experienced it, not the patch: `Login no longer crashes on an empty email ([#13](...), PROJ-124)` -->
