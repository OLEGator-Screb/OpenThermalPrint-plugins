Community plugin submissions.

Open a pull request that adds `community/<id>/` with the artifact and `meta.json`, plus the
updated `index-community.json` produced by `python3 tools/build_index.py`.

Rules:

- The manifest id (protocol packs) or the directory name must be unique and lowercase
  (`a-z0-9_`).
- APK plugins must be signed by the author's own keystore. There is no shared community
  key; the index pins the signing certificate SHA-256 and the app verifies it before
  opening the installer.
- Published versions are immutable: bump the version number instead of replacing a file.
- No obfuscated or closed-source network activity, no ads, no telemetry.
