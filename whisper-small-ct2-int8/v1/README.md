# whisper-small, CTranslate2 int8 (split for plain git)

OpenAI Whisper **small** converted for [faster-whisper](https://github.com/SYSTRAN/faster-whisper) with

```bash
ct2-transformers-converter --model openai/whisper-small --output_dir whisper-small-ct2-int8 \
  --quantization int8 --copy_files tokenizer.json preprocessor_config.json
```

`model.bin` is split into parts under 50 MB (`split -b 45m`) and committed as plain files (no Git LFS, no
release assets), so it can be fetched where only github.com is reachable. Rebuild and check:

```bash
git clone --depth 1 --filter=blob:none --sparse https://github.com/nhathm/nve-resources.git && cd nve-resources && git sparse-checkout set whisper-small-ct2-int8/v1
cd whisper-small-ct2-int8/v1
cat model.bin.part-* > model.bin
shasum -a 256 -c SHA256SUMS        # or: sha256sum -c SHA256SUMS
```

Then `WhisperModel("<this folder>", compute_type="int8")`. Used by nve-studio (newbie edition) as a
fallback when Hugging Face is blocked. Licence: MIT (OpenAI weights, SYSTRAN tooling), see LICENSE.
