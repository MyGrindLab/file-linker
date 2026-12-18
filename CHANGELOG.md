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
- Images are only built and deployed after lint, type-check and tests pass, and the root `Makefile` has working targets to start, stop and build each component ([#38](https://github.com/MyGrindLab/file-linker/pull/38), KAN-46, KAN-47)

### Fixed
- You can't end up paying for two subscriptions, and canceling stops all billing ([#44](https://github.com/MyGrindLab/file-linker/pull/44), KAN-48)
- Stopping `make logs` no longer stops other programs started from the same script ([#46](https://github.com/MyGrindLab/file-linker/pull/46), KAN-46)
- The landing page loads much faster: the app is compressed, cached, and split so each page downloads only what it needs ([#45](https://github.com/MyGrindLab/file-linker/pull/45), KAN-67)
- Unknown share links now return "not found" instead of a server error, and expired links stop serving files right away instead of waiting for cleanup ([#2](https://github.com/MyGrindLab/file-linker/pull/2), KAN-1)
- Uploaded HTML and XML files can no longer run scripts on the app's site; shared files are served as plain text with browser protections ([#6](https://github.com/MyGrindLab/file-linker/pull/6), KAN-41)
<!-- - The bug as the user experienced it, not the patch: `Login no longer crashes on an empty email ([#13](...), PROJ-124)` -->
