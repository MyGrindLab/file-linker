# Changelog

All notable changes to this project. Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versions follow [SemVer](https://semver.org/).

Every `/feature` and `/fix` run adds **one line** under `[Unreleased]` before the PR is opened — short, user-facing, and written for someone reading the release notes, not the diff. Implementation detail belongs in the PR's agent trace.

## [Unreleased]

### Added
- Terms of Service and Privacy Policy pages; uploading and registering now require accepting the Terms, and each upload is recorded with who sent it ([#51](https://github.com/MyGrindLab/file-linker/pull/51), KAN-74)
- "Report this file" on every shared file page, for illegal, sexual or harmful content ([#51](https://github.com/MyGrindLab/file-linker/pull/51), KAN-74)
- Upload audio, Office documents, archives, more image and video types, and text and code files; audio plays in the viewer, and executables and scripts are still refused ([#50](https://github.com/MyGrindLab/file-linker/pull/50), KAN-73)
- Downloads can be resumed and seeked (HTTP range requests) ([#43](https://github.com/MyGrindLab/file-linker/pull/43), KAN-51)
- CI runs backend (ruff, pytest via uv) and frontend (Vitest, build) checks on every push to a pull request, Dependabot's included; first frontend tests
- Kubernetes deployment on a 2-node cluster, reconciled from Git by Argo CD
- Merging to `master` now builds an immutable image and deploys it automatically
- API to list your uploaded files and replace their contents, change or remove their password, or delete them, keeping the same share link ([#2](https://github.com/MyGrindLab/file-linker/pull/2), KAN-1)
<!-- - New capability, one line, with the PR and Jira key: `Health endpoint at /healthz ([#12](...), PROJ-123)` -->
- File management section at `/files` for viewing, replacing, password-protecting and deleting your uploaded files ([#3](https://github.com/MyGrindLab/file-linker/pull/3), KAN-2)

### Changed
- Local development stores files in SeaweedFS instead of MinIO, which no longer publishes images ([#48](https://github.com/MyGrindLab/file-linker/pull/48), KAN-72)
- Images are only built and deployed after lint, type-check and tests pass, and the root `Makefile` has working targets to start, stop and build each component ([#38](https://github.com/MyGrindLab/file-linker/pull/38), KAN-46, KAN-47)

### Fixed
- `make up` works on a new computer again: local MinIO now uses Chainguard's image, because MinIO removed its own ([#47](https://github.com/MyGrindLab/file-linker/pull/47), KAN-46)
- Files can no longer be downloaded straight from storage, skipping their password or expiry ([#43](https://github.com/MyGrindLab/file-linker/pull/43), KAN-43)
- A storage outage is reported as one instead of as "file not found" ([#43](https://github.com/MyGrindLab/file-linker/pull/43), KAN-50)
- Large uploads and downloads no longer fill the server's memory ([#43](https://github.com/MyGrindLab/file-linker/pull/43), KAN-51)
- Expired files are always removed from storage, even after a storage outage ([#43](https://github.com/MyGrindLab/file-linker/pull/43), KAN-52)
- You can request a new email verification code, and codes now last an hour instead of a minute ([#42](https://github.com/MyGrindLab/file-linker/pull/42), KAN-44)
- Mistyping your current password on Settings shows an error instead of logging you out ([#42](https://github.com/MyGrindLab/file-linker/pull/42), KAN-49)
- Email addresses are validated and no longer case-sensitive, and one address can't hold two accounts ([#42](https://github.com/MyGrindLab/file-linker/pull/42), KAN-55)
- Google and GitHub sign-in only opens an existing account when the provider has verified the email, can't be started by another site, and no longer puts the login token in the URL ([#42](https://github.com/MyGrindLab/file-linker/pull/42), KAN-42, KAN-53)
- Repeated wrong passwords and codes are locked out, for accounts and for protected files ([#42](https://github.com/MyGrindLab/file-linker/pull/42), KAN-45)
- The backend refuses to start with missing or default secrets ([#42](https://github.com/MyGrindLab/file-linker/pull/42), KAN-56)
- You can't end up paying for two subscriptions, and canceling stops all billing ([#44](https://github.com/MyGrindLab/file-linker/pull/44), KAN-48)
- Stopping `make logs` no longer stops other programs started from the same script ([#46](https://github.com/MyGrindLab/file-linker/pull/46), KAN-46)
- The landing page loads much faster: the app is compressed, cached, and split so each page downloads only what it needs ([#45](https://github.com/MyGrindLab/file-linker/pull/45), KAN-67)
- Unknown share links now return "not found" instead of a server error, and expired links stop serving files right away instead of waiting for cleanup ([#2](https://github.com/MyGrindLab/file-linker/pull/2), KAN-1)
- Uploaded HTML and XML files can no longer run scripts on the app's site; shared files are served as plain text with browser protections ([#6](https://github.com/MyGrindLab/file-linker/pull/6), KAN-41)
<!-- - The bug as the user experienced it, not the patch: `Login no longer crashes on an empty email ([#13](...), PROJ-124)` -->
