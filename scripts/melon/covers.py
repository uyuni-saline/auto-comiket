"""Physical files are deduplicated independently of the catalog rows that refer to them."""

import io
import json
import re
import subprocess
from collections import defaultdict
from pathlib import Path

import catalog as cat
import numpy as np
from PIL import Image, ImageChops, ImageStat


def key(url):
    if not url:
        return None
    parts = cat.ul.urlsplit(url)
    return cat.ul.parse_qs(parts.query).get("image", [url])[0]


def fetch(record):
    url = record["cover"]
    if (
        not url.startswith("https://")
        or cat.ul.urlsplit(url).hostname
        not in {"melonbooks.akamaized.net", "www.melonbooks.co.jp"}
        or re.search("now[_-]?printing|image=(?:&|$)", url, re.I)
    ):
        raise ValueError("未取得正式主图 " + record["url"])
    response = cat.get(url, record["url"])
    with Image.open(io.BytesIO(response.content)) as im:
        im.load()
        assert (
            min(im.size) > 100
            and Image.MIME[im.format]
            == response.headers["Content-Type"].split(";")[0].strip()
        )
    return response.content


def safe(base, rel):
    p = base / rel
    assert (
        not Path(rel).is_absolute()
        and p.resolve().parent.parent == base
        and p.resolve() == p
    )
    assert p.parent != base / "记录" and p.suffix.lower() in {
        ".jpg",
        ".jpeg",
        ".png",
        ".webp",
        ".gif",
    }
    return p


class Library:
    """Share reads across the two scans, never links between their output files."""

    def __init__(self, temp, selected, download=fetch):
        self.temp = temp
        self.download = download
        self.count = 0
        self.byid = {}
        self.byurl = {}
        self.files = {}
        self.new = set()
        for base in selected:
            if not (base/"记录/images.json").exists():
                continue
            old = cat.readjson(base / "记录" / "images.json")
            details = cat.readjson(base / "记录" / "details.json")
            for k, x in old.items():
                f = safe(base, x["path"])
                if not f.exists():
                    continue
                if f not in self.files:
                    self.files[f] = cat.sha(f)
                if self.files[f] != x["sha"]:
                    raise ValueError(f"已有文件校验失败 {f}")
                self.byid[(base, k)] = f
                self.byid.setdefault(k, f)
                for url in [details.get(k, {}).get("cover"), x.get("cover")]:
                    if key(url):
                        self.byurl.setdefault(key(url), f)
            history = cat.readjson(base / "记录" / "历史图片索引.json", {})
            for k, x in history.items():
                f = base / x["path"]
                if (
                    f.is_file()
                    and f.resolve().is_relative_to(base / "记录" / "历史封面")
                    and cat.sha(f) == x["sha"]
                ):
                    self.byid.setdefault(k, f)
                    if x.get("cover"):
                        self.byurl.setdefault(key(x["cover"]), f)

    def source(self, base, k, v):
        token = key(v["cover"])
        f = self.byid.get((base, k)) or self.byid.get(k) or self.byurl.get(token)
        if not f:
            assert k.isdigit()
            body = self.download(v)
            f = self.temp / (k + ".img")
            with f.open("xb") as out:
                out.write(body)
            self.count += 1
            self.new.add(f)
        self.byid.setdefault(k, f)
        if token:
            self.byurl.setdefault(token, f)
        return f


def names(records):
    if not records:
        return []
    result = subprocess.check_output(
        ["node", str(cat.TOOLS / "name.cjs")],
        input=json.dumps(records, ensure_ascii=False).encode(),
    )
    return json.loads(result)


class Picture:
    def __init__(self, f):
        self.f = f
        with Image.open(f) as im:
            im.load()
            self.size = im.size
            self.q = (
                sum(map(sum, im.quantization.values()))
                if getattr(im, "quantization", None)
                else 0
            )
            self.thumb = np.asarray(
                im.convert("RGBA").resize((72, 96), Image.Resampling.LANCZOS),
                dtype=np.float32,
            )
            self.alpha = "A" in im.getbands() or "transparency" in im.info
            if not self.alpha:
                self.thumb = np.asarray(
                    im.convert("RGB").resize((72, 96), Image.Resampling.LANCZOS),
                    dtype=np.float32,
                )
            self.info = dict(
                sha=cat.sha(f),
                width=im.width,
                height=im.height,
                mime=Image.MIME[im.format],
                size=f.stat().st_size,
            )

    def compare(self, other):
        if self.info["sha"] == other.info["sha"]:
            return [0, 0, 0, 0]
        if self.size != other.size or self.alpha or other.alpha:
            return None
        mini = float(np.abs(self.thumb - other.thumb).mean())
        if mini >= 0.5:
            return None
        with Image.open(self.f) as a, Image.open(other.f) as b:
            diff = ImageChops.difference(a.convert("RGB"), b.convert("RGB"))
            mean = sum(ImageStat.Stat(diff).mean) / 3
            maximum = max(m for _, m in diff.getextrema())
            patch = max(
                m
                for _, m in diff.resize(
                    tuple(max(1, x // 12) for x in self.size), Image.Resampling.BOX
                ).getextrema()
            )
        if mean < 1.3 and maximum < 50 and patch <= 12:
            return [mini, mean, maximum, patch]
        return None


def reconcile(base, previous, records, location, library):
    """location maps product ID to (destination folder, canonical circle URL)."""
    sources = {k: library.source(base, k, d) for k, d in records.items()}
    pics = {f: Picture(f) for f in set(sources.values())}
    labels = dict(
        zip(
            records,
            names(
                [
                    dict(d, mime=pics[sources[k]].info["mime"])
                    for k, d in records.items()
                ]
            ),
            strict=True,
        )
    )
    priorplan = cat.readjson(base / "记录" / "dedup-plan.json", {})
    buckets = defaultdict(list)
    for k in records:
        buckets[location[k]].append(k)

    def rank(k):
        name = labels[k]
        title = name["parts"]["title"]
        p = pics[sources[k]]
        # Previously merged products refer to a retained file, not separate physical candidates.
        alias = previous.get(k, {}).get("keep", k)
        return (
            p.q,
            alias != k
            and alias in records
            and sources[alias] == sources[k]
            and location[alias] == location[k],
            "まとめ買い" in title,
            "セット" in title,
            "サイン本" in title,
            "特典" in title or "オンデマンド" in title,
            len(name["stem"]),
            -p.info["size"],
            k,
        )

    outputs = {}
    images = {}
    handled = set()
    for (folder, circle), ids in buckets.items():
        groups = []
        for k in sorted(ids, key=rank):
            pic = pics[sources[k]]
            for group in groups:
                if all(pic.compare(pics[sources[j]]) is not None for j in group):
                    group.append(k)
                    break
            else:
                groups.append([k])
        for group in groups:
            h = group[0]
            file = sources[h]
            p = pics[file]
            name = labels[h]
            old = previous.get(h, {})
            existing = next(
                (
                    sources[j]
                    for j in group
                    if sources[j].parent == base / folder
                    and pics[sources[j]].info["sha"] == p.info["sha"]
                ),
                None,
            )
            if existing:
                dest = existing
            else:
                dest = safe(base, Path(folder) / (name["stem"] + "." + name["ext"]))
                if dest in handled or dest.exists():
                    dest = dest.with_name(name["stem"] + " [" + h + "]." + name["ext"])
                if dest.exists() and cat.sha(dest) != p.info["sha"]:
                    raise FileExistsError(dest)
                if not dest.exists():
                    outputs[dest.relative_to(base).as_posix()] = file
            assert dest not in handled
            handled.add(dest)
            rel = dest.relative_to(base).as_posix()
            seen = {}
            for k in group:
                src = sources[k]
                orig = pics[src]
                prior = previous.get(k, {})
                legacy = (
                    prior.get("keep") == h
                    and k != h
                    and prior.get("sha") == p.info["sha"]
                )
                how = (
                    "保留"
                    if k == h
                    else "字节相同"
                    if orig.info["sha"] in seen
                    else "同图不同压缩"
                )
                metric = None if k == h else orig.compare(p)
                if legacy:
                    how = prior["treatment"]
                    metric = priorplan.get(k, {}).get("metrics") or metric
                action = (
                    "归并同图"
                    if k != h
                    else "原有"
                    if existing
                    else "新下载"
                    if src in library.new
                    else "本地复用"
                )
                original = prior.get(
                    "source_path",
                    prior.get(
                        "path",
                        folder + "/" + labels[k]["stem"] + "." + labels[k]["ext"],
                    ),
                )
                row = dict(
                    **p.info,
                    path=rel,
                    stem=dest.stem,
                    ext=dest.suffix[1:],
                    parts=labels[k]["parts"],
                    keep=h,
                    treatment=how,
                    action=action,
                    cover=records[k]["cover"],
                    time=old.get("time", cat.stamp()) if existing else cat.stamp(),
                    source_path=original,
                    source_stem=Path(original).stem,
                    source_sha=prior.get("source_sha", orig.info["sha"]),
                    source_size=prior.get("source_size", orig.info["size"]),
                    metrics=metric,
                )
                if legacy and prior.get("same_bytes_as"):
                    row["same_bytes_as"] = prior["same_bytes_as"]
                elif how == "字节相同" and orig.info["sha"] in seen:
                    row["same_bytes_as"] = seen[orig.info["sha"]]
                images[k] = row
                seen.setdefault(orig.info["sha"], k)
    return images, outputs
