# nve-resources

Large files for [nve-studio](https://github.com/nhathm/video-editor-studio-standard) that are not shipped
inside nve itself: models first, other resources later. Plain git only (no LFS, no release assets), every
file under 50 MB (bigger files are split), so it can be fetched where only github.com is reachable.

- One folder per resource and version: `<resource>/v<N>/`, each with its own LICENSE and README.
- A published version is never changed; a new one goes next to it (`v2`). nve pins the version and the
  SHA-256 of every file in its own `resources.json`.
- Fetch only what you need:

```bash
git clone --depth 1 --filter=blob:none --sparse https://github.com/nhathm/nve-resources.git
cd nve-resources && git sparse-checkout set whisper-small-ct2-int8/v1
```

| Resource | Version | Size | Licence |
|---|---|---|---|
| `whisper-small-ct2-int8` | v1 | 248 MB (6 parts) | MIT (OpenAI weights, SYSTRAN tooling) |
