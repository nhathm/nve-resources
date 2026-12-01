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

## Asset library (`assets/`, nve ADR 054)

Sound effects, music, fonts and emoji that nve reads through the `nve.assets/1` catalog
(`schema/nve.assets-1.schema.json`, a copy of nve's `core/nve/schema/assets.schema.json`).

- `assets/catalog/v<N>.json`: the catalog. Each version is immutable; nve pins one by its SHA-256 in `resources.json`.
- `assets/<type>/v<N>/`: pack folders. A pack listed by a published catalog is never changed; fixes go into the next
  version.
- Only licences that allow redistribution (CC0, CC BY, OFL, Apache-2.0, MIT). Every asset records its source and, for
  CC BY, the credit line nve prints with each video. Summary: [LICENSES.md](LICENSES.md) (generated).

Adding assets (needs ffmpeg, Python with `jsonschema numpy fonttools`):

```bash
python3 tools/curate.py add <file-or-url> --type sfx --id whoosh-air-1 --license CC0-1.0 \
    --source-url https://... --author "..." --roles transition --intensity 2
# --clip 12.0-13.5 keeps only that part of a long recording (fades added at mid-file cuts)
python3 tools/curate.py build --pack sfx/v1
python3 tools/curate.py check
```

| Pack | Catalog | Content |
|---|---|---|
| `sfx/v1` | v1 | 105 CC0 sound effects (1.8 MB): Freesound (16 picks, some clipped), Kenney (86 from 4 packs), OpenGameArt (1) |

`build` prints the catalog hash to pin in nve. CI runs `check` on every push.
