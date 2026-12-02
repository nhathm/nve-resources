#!/usr/bin/env python3
"""Curate the asset library of this repo into the nve.assets/1 format (nve ADR 054). nve only reads the result.

    python3 tools/curate.py add <file-or-url> --type sfx --id whoosh-air-1 --license CC0-1.0 \\
        --source-url https://... --author "..." [--title ...] [--tags a,b] [--roles transition] [--intensity 2] \\
        [--mood vui,chill] [--tempo medium] [--attribution "..."] [--alias old-name] [--family "Be Vietnam Pro"] \\
        [--clip 12.0-13.5]   # sfx/bgm: keep only this part of a long source file (seconds)
    python3 tools/curate.py build --pack sfx/v1      # process the inbox items of that type into a new pack
    python3 tools/curate.py check                    # what CI runs: schema, hashes, licences, stray files
    python3 tools/curate.py meta --file changes.json # new catalog with curated fields changed, files untouched
    python3 tools/curate.py meta --noto-api <api.json or URL>   # emoji category + tags from Noto's api.json
    python3 tools/curate.py meta --sfx-library <nve>/docs/sfx-library/sfx-library.json   # sfx concept
    python3 tools/curate.py add <file> --replace ...  # a fixed file for a published id, built into the next pack

Rules (ADR 047): only licences in tools/repo.json enter git; every asset records its source, and CC BY ones their
credit line. Downloads wait in tools/.inbox/ (git-ignored) until `build`. A pack folder that a committed catalog
already lists is closed: new or fixed assets go into the next one (sfx/v2), never over a published file.

`build` per type:
    sfx   trim silence at both ends, peak to -1 dBFS, 48 kHz stereo AAC .m4a; measures duration, loudness, attack_ms
          (--bed: no trim, -24 LUFS / -3 dBTP, for ambience and walla)
    bgm   loudness to -14 LUFS (true peak -1; gain + limiter at 192 kHz, corrected until it lands), 48 kHz stereo AAC 128k .m4a; measures duration, loudness, bpm
          (when --bpm was not given)
    font  copies the .ttf files of a folder; refuses a family without full Vietnamese coverage (needs fontTools)
    emoji copies a Lottie JSON after checking it parses as one (id = codepoint; --name from the emoji's tag)
Then writes assets/catalog/v<N+1>.json (all earlier assets + the new ones), validates it against
schema/nve.assets-1.schema.json, regenerates LICENSES.md and prints the hash to pin in nve's resources.json.
Needs ffmpeg/ffprobe on PATH for audio, numpy for attack_ms, jsonschema for validation.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import re
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "assets"
CATALOGS = ASSETS / "catalog"
INBOX = ROOT / "tools" / ".inbox"
SCHEMA = ROOT / "schema" / "nve.assets-1.schema.json"
REPO = json.loads((ROOT / "tools" / "repo.json").read_text(encoding="utf-8"))
LICENSE_URLS = {
    "CC0-1.0": "https://creativecommons.org/publicdomain/zero/1.0/",
    "CC-BY-4.0": "https://creativecommons.org/licenses/by/4.0/",
    "CC-BY-3.0": "https://creativecommons.org/licenses/by/3.0/",
    "OFL-1.1": "https://openfontlicense.org",
    "Apache-2.0": "https://www.apache.org/licenses/LICENSE-2.0",
    "MIT": "https://opensource.org/license/mit",
}
# Every letter Vietnamese needs, lower and upper case (base vowels with all five tone marks, đ, ơ, ư, ă, â, ê, ô).
VI = "aăâeêioôơuưyAĂÂEÊIOÔƠUƯYđĐ" + "àáảãạằắẳẵặầấẩẫậèéẻẽẹềếểễệìíỉĩịòóỏõọồốổỗộờớởỡợùúủũụừứửữựỳýỷỹỵ"
VI += VI[26:].upper()
ID_RX = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")   # fonts use the family name without spaces: font/BeVietnamPro


def die(msg: str) -> None:
    sys.exit(f"curate: {msg}")


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def run(args: list[str]) -> str:
    r = subprocess.run(args, capture_output=True, text=True)
    if r.returncode != 0:
        die(f"{args[0]} failed: {(r.stderr or r.stdout).strip()[-300:]}")
    return r.stdout + r.stderr


# ---- catalogs ----

def catalog_versions() -> list[int]:
    return sorted(int(p.stem[1:]) for p in CATALOGS.glob("v*.json") if p.stem[1:].isdigit())


def latest() -> dict:
    v = catalog_versions()
    if not v:
        return {"schema": "nve.assets/1", "source": REPO["source"], "tier": REPO["tier"], "version": 0, "assets": {}}
    return json.loads((CATALOGS / f"v{v[-1]}.json").read_text(encoding="utf-8"))


def closed_packs() -> set[str]:
    out = set()
    for v in catalog_versions():
        out |= {a["pack"] for a in json.loads((CATALOGS / f"v{v}.json").read_text(encoding="utf-8"))["assets"].values()}
    return out


def validate(data: dict) -> list[str]:
    try:
        import jsonschema
    except ImportError:
        die("pip install jsonschema")
    v = jsonschema.Draft202012Validator(json.loads(SCHEMA.read_text(encoding="utf-8")))
    errs = [f"{'/'.join(map(str, e.path)) or '(root)'}: {e.message}" for e in v.iter_errors(data)]
    allowed = set(REPO["licenses_allowed"])
    errs += [f"{aid}: licence {a['license']['id']} not allowed in this repo"
             for aid, a in data.get("assets", {}).items() if a["license"]["id"] not in allowed]
    return errs


# ---- add ----

def cmd_add(a: argparse.Namespace) -> None:
    if a.license not in REPO["licenses_allowed"]:
        die(f"licence {a.license} is not allowed here (ADR 047): {', '.join(REPO['licenses_allowed'])}")
    if a.license.startswith("CC-BY") and not a.attribution:
        die("a CC BY asset needs --attribution (the credit line the licence asks for)")
    clip = None
    if a.clip:
        m = re.match(r"^(\d+(?:\.\d+)?)-(\d+(?:\.\d+)?)$", a.clip)
        if not m or float(m.group(1)) >= float(m.group(2)) or a.type not in ("sfx", "bgm"):
            die("--clip is START-END in seconds (START < END), for sfx/bgm only")
        clip = [float(m.group(1)), float(m.group(2))]
    if not ID_RX.match(a.id):
        die("--id: letters, digits, '.', '_' or '-' (sfx/bgm/emoji lowercase; fonts: family without spaces)")
    aid = f"{a.type}/{a.id}"
    if aid in latest()["assets"] and not a.replace:
        die(f"{aid} is already published: --replace puts a fixed file in the next pack under the same id, "
            "or use a new id (and --alias)")
    if a.replace and aid not in latest()["assets"]:
        die(f"--replace: {aid} is not published")
    INBOX.mkdir(parents=True, exist_ok=True)
    src = a.input
    if re.match(r"^https?://", src):
        name = re.sub(r"[^\w.-]", "_", src.rsplit("/", 1)[-1].split("?")[0]) or "download"
        dest = INBOX / f"{a.type}--{a.id}--{name}"
        req = urllib.request.Request(src, headers={"User-Agent": "nve-resources curate"})
        with urllib.request.urlopen(req, timeout=120) as r, open(dest, "wb") as f:
            shutil.copyfileobj(r, f)
    else:
        p = Path(src).expanduser()
        if not p.exists():
            die(f"{p} not found")
        dest = INBOX / f"{a.type}--{a.id}--{p.name}"
        (shutil.copytree if p.is_dir() else shutil.copy2)(p, dest)
    meta = {"id": a.id, "type": a.type, "input": dest.name,
            "license": {"id": a.license, "url": LICENSE_URLS[a.license]},
            "source": {k: v for k, v in {"url": a.source_url, "author": a.author, "title": a.title,
                                         "retrieved": dt.date.today().isoformat()}.items() if v},
            "attribution": a.attribution or None}
    if clip:
        meta["clip"] = clip   # the catalog records it in source.title, e.g. "Bell ding (2.0-3.1 s)"
        title = meta["source"].get("title") or Path(src).name
        meta["source"]["title"] = f"{title} ({clip[0]:g}-{clip[1]:g} s)"
    for key in ("tags", "roles", "mood", "alias"):
        val = getattr(a, key)
        if val:
            meta["aliases" if key == "alias" else key] = [x.strip() for x in val.split(",") if x.strip()]
    for key in ("intensity", "tempo", "family", "codepoint", "role", "energy", "bpm", "name", "category", "concept"):
        if getattr(a, key, None) is not None:
            meta[key] = getattr(a, key)
    if a.type == "bgm" and not a.replace:
        meta["loopable"], meta["vocals"] = a.loopable, a.vocals
    if a.replace:
        meta["replace"] = True   # build keeps the published metadata; fields given here win
    if a.bed:
        if a.type != "sfx":
            die("--bed is for sfx (ambience and walla beds)")
        meta["bed"] = True
    (INBOX / f"{a.type}--{a.id}.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"queued {aid} ({dest.name}); run: python3 tools/curate.py build --pack {'fonts' if a.type == 'font' else a.type}/vN")


# ---- build ----

def _probe_duration(p: Path) -> float:
    out = run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)])
    return round(float(out.strip().splitlines()[0]), 3)


def _loudness(p: Path) -> dict:
    out = run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(p), "-af", "ebur128=peak=true", "-f", "null", "-"])
    lufs = re.findall(r"I:\s+(-?[\d.]+|-inf) LUFS", out)
    peak = re.findall(r"Peak:\s+(-?[\d.]+|-inf) dBFS", out)
    res = {}
    if lufs and lufs[-1] != "-inf" and float(lufs[-1]) > -70:
        res["lufs"] = float(lufs[-1])     # absent for sounds too short to gate
    if peak and peak[-1] != "-inf":
        res["peak_db"] = float(peak[-1])
    return res


def _max_volume(p: Path) -> float:
    out = run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(p), "-af", "volumedetect", "-f", "null", "-"])
    m = re.search(r"max_volume:\s+(-?[\d.]+) dB", out)
    return float(m.group(1)) if m else 0.0


def _attack_ms(p: Path) -> float:
    """Time from the file start to the loudest 10 ms window: where a sound's hit is, so `at` can land on it."""
    import numpy as np
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(p), "-ac", "1", "-ar", "48000", "-f", "f32le", "-"],
                         capture_output=True, check=True).stdout
    x = np.abs(np.frombuffer(raw, dtype=np.float32))
    if not len(x):
        return 0.0
    win = 480
    env = np.convolve(x, np.ones(win) / win, mode="same")
    return round(float(np.argmax(env)) / 48.0, 1)


def _audio(src: Path, dst: Path, kind: str, clip: list[float] | None = None, bed: bool = False) -> None:
    tmp = dst.with_suffix(".tmp.wav")
    cut = ["-ss", f"{clip[0]}", "-to", f"{clip[1]}"] if clip else []
    fade = ""
    if clip:   # a cut inside a sound would click: short fade-in after a mid-file start, longer fade-out before a mid-file end
        length = min(clip[1], _probe_duration(src)) - clip[0]
        if clip[0] > 0:
            fade += "afade=t=in:d=0.01,"
        if clip[1] < _probe_duration(src) - 0.01:
            d = round(min(0.3, length * 0.15), 3)
            fade += f"afade=t=out:st={length - d:.3f}:d={d},"
    if kind == "sfx" and not bed:
        trim = fade + ("silenceremove=start_periods=1:start_threshold=-50dB:start_silence=0.005,areverse,"
                "silenceremove=start_periods=1:start_threshold=-50dB:start_silence=0.02,areverse")
        run(["ffmpeg", "-y", "-v", "error", *cut, "-i", str(src), "-af", trim, "-ar", "48000", "-ac", "2", str(tmp)])
        gain = -1.0 - _max_volume(tmp)
        af = f"volume={gain:.2f}dB"
    else:
        run(["ffmpeg", "-y", "-v", "error", *cut, "-i", str(src), *(["-af", fade.rstrip(",")] if fade else []),
             "-ar", "48000", "-ac", "2", str(tmp)])
    rate = "192k" if kind == "sfx" else "128k"   # music sits under a voice: 128k AAC is transparent enough there
    enc = lambda f: run(["ffmpeg", "-y", "-v", "error", "-i", str(tmp), "-af", f, "-ar", "48000", "-ac", "2",
                         "-c:a", "aac", "-b:a", rate, "-map_metadata", "-1", str(dst)])
    if kind == "sfx" and not bed:
        enc(af)
        for _ in range(4):   # AAC can overshoot bright transients (a bell went from -1 to 0 dBFS): lower the gain
            over = _max_volume(dst) + 1.0
            if over <= 0.3:
                break
            gain -= over + 0.5
            enc(f"volume={gain:.2f}dB")
    else:
        _level(tmp, dst, enc, target=-24.0 if bed else -14.0, ceiling=-3.0 if bed else -1.0)
    tmp.unlink()


def _level(tmp: Path, dst: Path, enc, target: float, ceiling: float) -> None:
    """Music and beds: integrated loudness to `target` LUFS, true peak under `ceiling` dBTP.

    A linear gain plus a brickwall limiter, corrected from what the encoded file measures. One-pass loudnorm missed
    on wide-range masters (a quiet harpsichord piece came out at -17.8 LUFS, a piece with 14.6 LU of range at -11.8),
    and a plain gain cut to meet the peak loses up to 6 LU.
    """
    gain = target - _loudness(tmp).get("lufs", target)
    lim = 10 ** ((ceiling - 1.0) / 20)   # limiter ceiling 1 dB under the target: AAC adds inter-sample overshoot
    for _ in range(12):   # limit at 192 kHz so it also catches the peaks between samples
        enc(f"aresample=192000,volume={gain:.2f}dB,alimiter=limit={lim:.4f}:attack=1:release=50:level=0:latency=1,"
            "aresample=48000")
        got = _loudness(dst)
        miss, over = target - got.get("lufs", target), got.get("peak_db", -99.0) - ceiling
        if abs(miss) <= 0.5 and over <= 0.3:
            return
        gain += miss          # the limiter eats loudness on peaky tracks: push the gain until the level lands
        if over > 0.3:
            lim *= 10 ** (-(over + 0.2) / 20)
    die(f"{dst.name}: could not reach {target} LUFS / {ceiling} dBTP (last {got})")


def _font(src: Path, dst_dir: Path, family: str) -> dict:
    try:
        from fontTools.ttLib import TTFont
    except ImportError:
        die("pip install fonttools (needed to check Vietnamese coverage)")
    files = sorted(src.glob("*.ttf")) if src.is_dir() else [src]
    if not files:
        die(f"{src}: no .ttf files")
    out = {}
    for f in files:
        cmap = TTFont(f).getBestCmap() or {}
        missing = [c for c in VI if ord(c) not in cmap]
        if missing:
            die(f"{f.name}: no Vietnamese coverage (missing {''.join(missing[:12])}…)")
        dst_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(f, dst_dir / f.name)
        key = "variable" if "[" in f.name else f.stem.split("-", 1)[-1]
        out[key if key not in out else f.stem] = dst_dir / f.name
    lic = next(iter(src.glob("OFL.txt")), None) if src.is_dir() else None
    if lic:
        shutil.copy2(lic, dst_dir / "OFL.txt")
        out["license"] = dst_dir / "OFL.txt"
    return out


def cmd_build(a: argparse.Namespace) -> None:
    pack = a.pack.strip("/")
    m = re.match(r"^(sfx|bgm|font|emoji)s?/v\d+$", pack)
    if not m:
        die("--pack is <type>/v<N>, e.g. sfx/v1, bgm/v1, fonts/v1, emoji/v1")
    typ = m.group(1)
    if pack in closed_packs():
        die(f"{pack} is listed by a published catalog: it is closed, use the next version")
    # queue entries are <type>--<id>.json; the downloads beside them are <type>--<id>--<name> (a Lottie is .json too)
    items = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(INBOX.glob(f"{typ}--*.json"))
             if p.name.count("--") == 1]
    if not items:
        die(f"nothing in tools/.inbox for type {typ}")
    cat = latest()
    new = dict(cat["assets"])
    for it in items:
        aid = f"{typ}/{it['id']}"
        src = INBOX / it["input"]
        entry = {"type": typ, "pack": pack, "license": it["license"], "source": it["source"],
                 "attribution": it["attribution"]}
        if it.get("replace"):   # same id, fixed file: keep what was curated by hand, re-measure the rest below
            old = {k: v for k, v in cat["assets"][aid].items() if k not in MEASURED}
            entry = {**old, **{k: v for k, v in entry.items() if k != "source"}, "pack": pack,
                     "source": {**old["source"], **{k: v for k, v in it["source"].items() if k != "retrieved"}}}
        for k in ("tags", "roles", "mood", "aliases", "intensity", "tempo", "energy", "role", "codepoint", "bpm",
                  "loopable", "vocals", "name", "category", "concept"):
            if k in it:
                entry[k] = it[k]
        if typ in ("sfx", "bgm"):
            dst = ASSETS / pack / f"{it['id']}.m4a"
            dst.parent.mkdir(parents=True, exist_ok=True)
            _audio(src, dst, typ, it.get("clip"), bed=it.get("bed", False))
            files = {"main": dst}
            entry["duration"] = _probe_duration(dst)
            entry["loudness"] = _loudness(dst)
            if typ == "sfx":
                entry["attack_ms"] = _attack_ms(dst)
            if typ == "bgm":
                entry["title"] = it["source"].get("title", it["id"])
                if "bpm" not in entry:
                    entry["bpm"] = _bpm(dst)
                if "tempo" not in entry and entry["bpm"]:
                    b = entry["bpm"]
                    entry["tempo"] = "slow" if b < 90 else "medium" if b < 110 else "medium-fast" if b < 130 else "fast"
        elif typ == "font":
            family = it.get("family") or die(f"{aid}: --family is required for a font")
            files = _font(src, ASSETS / pack / family.replace(" ", ""), family)
            entry.update({"family": family, "vietnamese": True, "role": it.get("role", "title")})
        else:
            data = json.loads(src.read_text(encoding="utf-8"))
            if not isinstance(data, dict) or "layers" not in data:
                die(f"{src.name}: not a Lottie JSON")
            dst = ASSETS / pack / f"{it['id']}.json"
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            files = {"main": dst}
            entry.update({"format": "lottie", "codepoint": it.get("codepoint") or it["id"]})
        entry["files"] = {k: {"path": p.relative_to(ASSETS).as_posix(), "sha256": sha256(p), "bytes": p.stat().st_size}
                          for k, p in files.items()}
        new[aid] = entry
        print(f"built {aid}: {', '.join(f['path'] for f in entry['files'].values())}")
    write_catalog(cat, new)
    for it in items:
        (INBOX / f"{typ}--{it['id']}.json").unlink()


MEASURED = ("files", "duration", "loudness", "attack_ms")   # build measures these again for a replaced file
EDITABLE = {"title", "tags", "aliases", "deprecated", "roles", "intensity", "bpm", "tempo", "mood", "energy",
            "loopable", "vocals", "role", "name", "category", "concept"}
NOTO_CATEGORIES = {"Smileys and emotions": "smileys", "People": "people", "Animals and nature": "animals-nature",
                   "Food and drink": "food-drink", "Activities and events": "activities",
                   "Travel and places": "travel-places", "Objects": "objects", "Symbols": "symbols", "Flags": "flags"}


def cmd_meta(a: argparse.Namespace) -> None:
    """New catalog with curated fields changed on published assets; files and packs stay as they are."""
    cat = latest()
    new = json.loads(json.dumps(cat["assets"]))
    changes: dict[str, dict] = {}
    if a.file:
        changes = json.loads(Path(a.file).read_text(encoding="utf-8"))
    if a.noto_api:
        src = a.noto_api
        raw = (urllib.request.urlopen(src, timeout=60).read() if re.match(r"^https?://", src)
               else Path(src).read_bytes())
        icons = {i["codepoint"]: i for i in json.loads(raw)["icons"]}
        for aid, x in new.items():
            ic = icons.get(x.get("codepoint", "")) if x["type"] == "emoji" else None
            if not ic:
                continue
            tags = [t.strip(":").replace("_", "-") for t in ic.get("tags", [])]
            ch = changes.setdefault(aid, {})
            ch.setdefault("category", NOTO_CATEGORIES.get((ic.get("categories") or [""])[0]))
            ch.setdefault("tags", list(dict.fromkeys(x.get("tags", []) + tags)))
    if a.sfx_library:   # nve's docs/sfx-library/sfx-library.json: each concept lists its catalog sounds
        lib = json.loads(Path(a.sfx_library).read_text(encoding="utf-8"))
        for e in lib["entries"]:
            for x in e.get("assets", []):
                if x["id"] in new:
                    changes.setdefault(x["id"], {}).setdefault("concept", e["id"])
    for aid, ch in changes.items():
        if aid not in new:
            die(f"meta: {aid} is not published")
        bad = set(ch) - EDITABLE
        if bad:
            die(f"meta: {aid}: {', '.join(sorted(bad))} cannot change here (files, licence and source need a new "
                "pack: add --replace)")
        for k, v in ch.items():
            if v is None:
                new[aid].pop(k, None)
            else:
                new[aid][k] = v
    diff = [aid for aid in new if new[aid] != cat["assets"][aid]]
    if not diff:
        die("meta: nothing changes")
    print(f"meta: {len(diff)} asset(s) changed")
    write_catalog(cat, new)


def write_catalog(old: dict, assets: dict) -> None:
    packs: dict[str, dict] = {}
    for a in assets.values():
        s = packs.setdefault(a["pack"], {"bytes": 0, "files": 0})
        for f in a["files"].values():
            s["bytes"] += f.get("bytes", 0)
            s["files"] += 1
    cat = {"schema": "nve.assets/1", "source": REPO["source"], "tier": REPO["tier"], "version": old["version"] + 1,
           "generated": dt.date.today().isoformat(), "licenses_allowed": REPO["licenses_allowed"],
           "packs": dict(sorted(packs.items())), "assets": dict(sorted(assets.items()))}
    errs = validate(cat)
    if errs:
        die("catalog invalid:\n  " + "\n  ".join(errs[:20]))
    CATALOGS.mkdir(parents=True, exist_ok=True)
    out = CATALOGS / f"v{cat['version']}.json"
    out.write_text(json.dumps(cat, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    write_licenses(cat)
    print(f"wrote {out.relative_to(ROOT)}\npin in nve resources.json: \"catalog\": \"assets/catalog/{out.name}\", "
          f"\"sha256\": \"{sha256(out)}\"")


def write_licenses(cat: dict) -> None:
    lines = ["# Licences", "", f"Generated by `tools/curate.py` from `assets/catalog/v{cat['version']}.json`. "
             "Every asset here may be redistributed under the licence named.", "",
             "| Asset | Licence | Source | Credit line |", "|---|---|---|---|"]
    for aid, a in cat["assets"].items():
        src = a["source"].get("author") or ""
        url = a["source"]["url"]
        lines.append(f"| `{aid}` | {a['license']['id']} | [{src or url}]({url}) | {a['attribution'] or '—'} |")
    (ROOT / "LICENSES.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


# ---- check (CI) ----

def cmd_check(_: argparse.Namespace) -> None:
    errs: list[str] = []
    referenced: set[str] = set()
    for v in catalog_versions():
        f = CATALOGS / f"v{v}.json"
        cat = json.loads(f.read_text(encoding="utf-8"))
        if cat.get("version") != v:
            errs.append(f"{f.name}: version field is {cat.get('version')}")
        errs += [f"{f.name}: {e}" for e in validate(cat)]
        names: dict[str, str] = {}   # a name (id or alias) must point at one asset per type, or lookup is ambiguous
        for aid, a in cat["assets"].items():
            typ, name = aid.split("/", 1)
            for n in [name] + a.get("aliases", []):
                other = names.setdefault(f"{typ}/{n}", aid)
                if other != aid:
                    errs.append(f"{f.name}: {typ}/{n} names both {other} and {aid}")
        for aid, a in cat["assets"].items():
            for fe in a["files"].values():
                p = ASSETS / fe["path"]
                referenced.add(fe["path"])
                if not p.exists():
                    errs.append(f"{f.name}: {aid}: {fe['path']} missing")
                elif sha256(p) != fe["sha256"]:
                    errs.append(f"{f.name}: {aid}: {fe['path']} changed after publishing")
    if ASSETS.exists():
        for p in ASSETS.rglob("*"):
            rel = p.relative_to(ASSETS).as_posix()
            if p.is_file() and not rel.startswith("catalog/") and rel not in referenced:
                errs.append(f"{rel}: not in any catalog")
    if errs:
        die(f"{len(errs)} problem(s):\n  " + "\n  ".join(errs[:50]))
    n = catalog_versions()
    print(f"ok: {len(n)} catalog version(s), {len(referenced)} file(s)")


def _bpm(p: Path) -> float:
    """Tempo estimate for music without a published bpm: autocorrelation of the spectral-flux onset envelope,
    60-190 bpm, weighted towards 120 (the usual octave-error guard). Rounded to 1 bpm. Checked on 23 incompetech
    pieces with a published bpm: 15 within 3 bpm, most misses an octave off on slow, sparse pieces; so pass
    --bpm when the source publishes one."""
    import numpy as np
    sr, n, hop = 22050, 1024, 512
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(p), "-ac", "1", "-ar", str(sr), "-f", "f32le", "-"],
                         capture_output=True, check=True).stdout
    x = np.frombuffer(raw, dtype=np.float32)
    frames = (len(x) - n) // hop
    if frames < 64:
        return 0.0
    idx = np.arange(n)[None, :] + hop * np.arange(frames)[:, None]
    mag = np.log1p(np.abs(np.fft.rfft(x[idx] * np.hanning(n), axis=1)))
    flux = np.maximum(np.diff(mag, axis=0), 0).sum(axis=1)
    flux -= flux.mean()
    ac = np.correlate(flux, flux, mode="full")[len(flux) - 1:]
    fps = sr / hop
    lags = np.arange(int(fps * 60 / 190), int(fps * 60 / 60) + 1)
    bpms = 60 * fps / lags
    score = ac[lags] * np.exp(-0.5 * (np.log2(bpms / 120) / 0.5) ** 2)
    return float(round(bpms[int(np.argmax(score))]))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("add")
    p.add_argument("input")
    p.add_argument("--type", required=True, choices=["sfx", "bgm", "font", "emoji"])
    p.add_argument("--id", required=True)
    p.add_argument("--license", required=True, choices=sorted(LICENSE_URLS))
    p.add_argument("--source-url", required=True)
    p.add_argument("--author")
    p.add_argument("--title")
    p.add_argument("--attribution")
    p.add_argument("--tags")
    p.add_argument("--roles")
    p.add_argument("--mood")
    p.add_argument("--alias")
    p.add_argument("--intensity", type=int, choices=[1, 2, 3])
    p.add_argument("--energy", type=int, choices=[1, 2, 3])
    p.add_argument("--tempo", choices=["slow", "medium", "medium-fast", "fast"])
    p.add_argument("--family")
    p.add_argument("--role", choices=["title", "caption", "fun", "elegant", "handwritten"])
    p.add_argument("--codepoint")
    p.add_argument("--clip", help="START-END seconds: keep only this part (sfx/bgm)")
    p.add_argument("--bpm", type=float, help="bgm: published tempo; measured at build when absent")
    p.add_argument("--loopable", action="store_true", help="bgm: the file loops seamlessly")
    p.add_argument("--vocals", action="store_true", help="bgm: has sung or spoken vocals")
    p.add_argument("--name", help="emoji: short name, e.g. joy")
    p.add_argument("--concept", help="sfx: concept id of nve's SFX library (whoosh, pop, boom…)")
    p.add_argument("--category", help="emoji: smileys, people, animals-nature, food-drink, activities, "
                                       "travel-places, objects, symbols or flags")
    p.add_argument("--replace", action="store_true",
                   help="republish a published id with a fixed file in the next pack (keeps its metadata)")
    p.add_argument("--bed", action="store_true",
                   help="sfx: a continuous bed (ambience, walla): keep silences, loudness to -24 LUFS instead of peak -1")
    p = sub.add_parser("build")
    p.add_argument("--pack", required=True)
    p = sub.add_parser("meta", help="change curated fields (tags, mood, category…) of published assets")
    p.add_argument("--file", help="JSON {\"<type>/<id>\": {\"field\": value or null}}")
    p.add_argument("--noto-api", help="emoji: fill category and tags from Noto's api.json (file or URL)")
    p.add_argument("--sfx-library", help="sfx: fill concept from nve's docs/sfx-library/sfx-library.json")
    sub.add_parser("check")
    a = ap.parse_args()
    {"add": cmd_add, "build": cmd_build, "meta": cmd_meta, "check": cmd_check}[a.cmd](a)


if __name__ == "__main__":
    main()
