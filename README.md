# OpenThermalPrint plugins

Plugin catalog repository for [OpenThermalPrint](../OpenThermalPrint). It contains a static
index that the app reads from **Plugins → Plugin catalog**.

Two trust tiers live side by side:

| Tier | Index file | Who adds entries |
|---|---|---|
| Official | `index-official.json` | maintained by the OpenThermalPrint developer |
| Community | `index-community.json` | merged from pull requests |

The app fetches `<base-url>/index-official.json` and `<base-url>/index-community.json`,
verifies every downloaded artifact against `size` and `sha256` from the index, and only
then installs it. Release builds use HTTPS; debug builds may use a local HTTP server.

## Entry kinds

- `protocol_pack` — declarative ZIP printer profile (`*.zip`), data only.
  The archive's `manifest.json` provides `id`, `name`, `version`, `author`, `description`.
- `apk_plugin` — separate Android plugin application (`*.apk`).
  APK entries additionally record `package` and `signerSha256` (SHA-256 of the signing
  certificate, as printed by `apksigner verify --print-certs`).

## Layout

```text
index-official.json
index-community.json
official/<id>/...
community/<id>/...
tools/build_index.py
```

Each entry directory must contain exactly one artifact:

```text
# protocol pack
official/my_pack/my_pack-1.0.0.zip     # manifest.json inside, id must equal the directory name
official/my_pack/meta.json             # optional: {"minAppVersion": "1.0.2"}

# APK plugin
official/my_plugin/my_plugin-1.0.0.apk
official/my_plugin/meta.json           # required: name, description, author, minAppVersion, sdkVersion
```

## Adding or updating an entry

The easiest way is the
[Submit a plugin](https://github.com/OLEGator-Screb/OpenThermalPrint-plugins/issues/new?template=submit-plugin.yml)
issue form, also linked from the **Propose a plugin** button on the **Plugins** tab in the
app. Fill in the metadata and attach the `.zip` protocol pack or `.apk` plugin (plus an
optional preview). A maintainer reviews the submission and publishes it through a pull
request. Please never attach keystores, private keys or passwords.

Prefer to open the pull request yourself? Create `<tier>/<id>/` and follow these steps:

1. Put the artifact in `<tier>/<id>/` (never overwrite a published version;
   bump the version and add a new file).
2. For APK plugins write `meta.json` (it is catalog display metadata; version, package name
   and signer fingerprint are read from the APK itself).
3. Run the index generator:

   ```bash
   python3 tools/build_index.py
   ```

   It needs `aapt2` and `apksigner` from Android build-tools. They are located via
   `ANDROID_HOME`, `ANDROID_SDK_ROOT`, `~/Android/Sdk`, or the `APKSIGNER` / `AAPT2`
   environment variables. The script rewrites `index-official.json` and
   `index-community.json`; `generatedAt` only changes when items change.
4. Commit the artifact and both index files.

## Signing policy

There is **no shared community signing key**. Each community APK plugin author signs their
own builds with their own keystore. The community index pins the SHA-256 of that signing
certificate (`signerSha256`). The app checks the downloaded APK's package name and signer
certificate against the index and refuses to open the installer on a mismatch. Updates to
an installed plugin must use the same signing key, as Android requires.

Protocol packs and labels are data only and cannot run code.

## Local development

```bash
python3 -m http.server 8000 --bind 0.0.0.0
```

The app uses this repository's raw GitHub URL as its default plugin catalog source:
`https://raw.githubusercontent.com/OLEGator-Screb/OpenThermalPrint-plugins/main/`.
Both debug and release builds can combine several plugin sources, edited in
**Settings → Catalog sources → Plugins catalog sources**. To test local changes, add
`http://10.0.2.2:8000/` (Android emulator → host), the computer's LAN address on a
phone, or `http://127.0.0.1:8000/` with `adb reverse tcp:8000 tcp:8000` as an additional
source. Debug builds allow cleartext HTTP; release builds require HTTPS. Sources are
merged in order, so the first source wins duplicate plugin ids.

## Index format (schema 1)

```json
{
  "schema": 1,
  "tier": "official",
  "generatedAt": "2026-12-20T00:00:00Z",
  "items": [
    {
      "id": "flashtoy_ypl",
      "kind": "apk_plugin",
      "name": "FlashToy YPL test plugin",
      "version": "1.0.0-test",
      "author": "OpenThermalPrint",
      "description": "…",
      "package": "app.openthermalprint.flashtoyyplplugin",
      "sdkVersion": 1,
      "minAppVersion": "1.0.2",
      "size": 832282,
      "sha256": "…",
      "url": "official/flashtoy_ypl/flashtoy_ypl-1.0.0-test.apk",
      "signerSha256": "…"
    }
  ]
}
```

`url` is relative to the repository root (the index base URL). The app rejects indexes
with absolute URLs, `..` path segments, bad SHA-256 values, duplicate ids, unknown kinds,
or APK entries without `package` and `signerSha256`.
