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
| `whisper-large-v3-turbo-ct2-int8` | v1 | 814 MB (18 parts) | MIT (OpenAI weights, SYSTRAN tooling) |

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
# fix a published file: same id, next pack, curated metadata kept
python3 tools/curate.py add <file> --type bgm --id scissors --replace --license CC-BY-4.0 --source-url ... --attribution "..."
# change curated fields only (no new files): tags, mood, energy, category…
python3 tools/curate.py meta --file changes.json
python3 tools/curate.py meta --noto-api https://googlefonts.github.io/noto-emoji-animation/data/api.json
python3 tools/curate.py meta --sfx-library <nve>/docs/sfx-library/sfx-library.json
```

| Pack | Catalog | Content |
|---|---|---|
| `sfx/v1` | v1 | 105 CC0 sound effects (1.8 MB): Freesound (16 picks, some clipped), Kenney (86 from 4 packs), OpenGameArt (1) |
| `emoji/v1` | v2 | 95 Noto animated emoji (CC BY 4.0) |
| `bgm/v1` | v3 | 57 music tracks (40 Kevin MacLeod CC BY 4.0, 17 Freesound CC0), -14 LUFS |
| `sfx/v2` | v4 | 86 Freesound CC0 sounds, ambience beds at -24 LUFS |
| `bgm/v2` | v5 | `scissors`, `second-coming-no-percussion` re-levelled to -14 LUFS (v1 files were -17.8 / -11.8); v5 also gives every emoji a Noto `category` and tags |
| — | v6 | no new files: every sound effect gets a `concept` (nve's SFX library), used by nve's SFX cues (ADR 055) |

`build` prints the catalog hash to pin in nve. CI runs `check` on every push.
