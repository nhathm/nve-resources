# whisper-large-v3-turbo, CTranslate2 int8 (split for plain git)

OpenAI Whisper **large-v3-turbo** converted for [faster-whisper](https://github.com/SYSTRAN/faster-whisper) with

```bash
ct2-transformers-converter --model openai/whisper-large-v3-turbo --output_dir whisper-large-v3-turbo-ct2-int8 \
  --quantization int8 --copy_files tokenizer.json preprocessor_config.json
```

Source revision `openai/whisper-large-v3-turbo@41f01f3fe87f28c78e2fbf8b568835947dd65ed9`, converted with
CTranslate2 4.9.2 and transformers 5.26.0. `model.bin` (814 MB) is split into 18 parts under 50 MB
(`split -b 45m`) and committed as plain files (no Git LFS, no release assets), so it can be fetched where only
github.com is reachable (claude.ai Free). Rebuild and check:

```bash
git clone --depth 1 --filter=blob:none --sparse https://github.com/nhathm/nve-resources.git && cd nve-resources && git sparse-checkout set whisper-large-v3-turbo-ct2-int8/v1
cd whisper-large-v3-turbo-ct2-int8/v1
cat model.bin.part-* > model.bin
shasum -a 256 -c SHA256SUMS        # or: sha256sum -c SHA256SUMS
```

Then `WhisperModel("<this folder>", compute_type="int8")` (about 1.5 GB of memory). Used by nve-studio as its
main offline transcript model: on noisy Vietnamese phone recordings it gets about 4 % of the words wrong where
whisper-small gets 45-49 % wrong. Licence: MIT (OpenAI weights, SYSTRAN tooling), see LICENSE.
