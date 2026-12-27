"""C109 Melonbooks refresh. Run from any working directory, with or without a source selector."""

import argparse
import datetime
import hashlib
import re
import shutil
import tempfile
import zipfile
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from urllib.parse import unquote

import bs4
import catalog as cat
import covers
import report


def mapped(fn, keys):
    result = {}
    with ThreadPoolExecutor(max_workers=4) as workers:
        tasks = {workers.submit(fn, k): k for k in keys}
        for i, f in enumerate(as_completed(tasks), 1):
            key = tasks[f]
            try:
                result[key] = f.result()
            except Exception as exc:
                for t in tasks:
                    t.cancel()
                raise RuntimeError(f"访问失败，未发布不完整的结果 {key}") from exc
            if i % 25 == 0 or i == len(keys):
                print(f"{i}/{len(keys)}", flush=True)
    return result


def metadata(base, name):
    return cat.readjson(base / "记录" / (name + ".json"))


def scan(inputs, replay):
    urls = list(
        dict.fromkeys(
            r["Melonbooks"]
            for _, rows in inputs.values()
            for r in rows
            if r["Melonbooks"]
        )
    )
    prior = {}
    cached = {}
    for base in inputs:
        prior.update(metadata(base, "circles"))
        cached.update(metadata(base, "details"))
    if replay:
        pages = {u: prior[u] for u in urls}
    else:
        first = next(
            (prior[u]["url"] for u in urls if prior.get(u, {}).get("name")), urls[0]
        )
        cat.prepare(cat.canonical(first))
        pages = mapped(lambda u: cat.full(u, prior), urls)
    banned = {
        k
        for d in pages.values()
        for k, x in d["items"].items()
        if cat.excluded_title(x["title"]) or cat.excluded_title(x["line"])
    }
    candidates = {}
    for u in urls:
        page = pages[u]
        if page.get("mismatch"):
            raise ValueError((u, page["mismatch"]))
        if page.get("error") and prior.get(u, {}).get("items"):
            raise RuntimeError("原有社团无法读取，保留上版归档 " + u)
        first = True
        for k, x in page["items"].items():
            if k in banned:
                continue
            if (
                first
                or k in cached
                or int(k) >= 3850000
                or cat.winter(x["title"])
                or re.search(r"予約|12/(?:29|30|31)|冬コミ|2026年12月下旬", x["line"])
                or (u in prior and k not in prior[u]["items"])
            ):
                candidates[k] = (x["url"], page["url"])
            first = False
    # Refresh candidate metadata even for IDs currently sharing a local cover.
    if replay:
        data = {k: cached[k] for k in candidates if k in cached}
    else:
        data = mapped(lambda k: cat.detail(*candidates[k]), candidates)
    for k, r in data.items():
        if not r.get("rawTitle") or not r.get("info"):
            raise ValueError("详情解析不完整 " + k)
        if cat.excluded_title(r["rawTitle"]):
            banned.add(k)
    return pages, data, banned


def check(base, dest, files):
    book = base == cat.BOOK
    title = "Melonbooks书签巡查.html" if book else "Melonbooks日志.html"
    summary = metadata(dest, "summary")
    index = metadata(dest, "images")
    details = metadata(dest, "details")
    groups = defaultdict(list)
    for k, r in index.items():
        h = r["keep"]
        kept = index[h]
        assert (
            kept["keep"] == h and kept["path"] == r["path"] and kept["sha"] == r["sha"]
        )
        assert not cat.excluded_title(details[k]["rawTitle"])
        groups[h].append(k)
    paths = {v["path"] for v in index.values()}
    assert (
        len(paths) == len(groups) == summary["covers"]
        and len(index) == summary["products"]
    )
    doc = bs4.BeautifulSoup((dest / title).read_text("utf8"), "lxml")
    assert {unquote(x["src"]) for x in doc.select("img")} == paths
    assert {details[k]["url"] for k in index} == {
        a["href"] for a in doc.select('section a[href^="https://"]')
    }
    assert len(doc.select(".related p")) == len(index) - len(groups)
    assert all(
        (dest / unquote(a["href"])).is_file()
        for a in doc.select("a[href]")
        if not a["href"].startswith("https:") and not a.get("class") == ["pic"]
    )
    for k in groups:
        r = index[k]
        f = files.get(r["path"], covers.safe(base, r["path"]))
        assert cat.sha(f) == r["sha"]
        group_images = [
            j
            for j in groups
            if j != k
            and index[j]["parts"]["circle"] == r["parts"]["circle"]
            and Path(index[j]["path"]).parent == Path(r["path"]).parent
        ]
        if group_images:
            # Compare only files within the same catalog circle.
            for j in group_images:
                if k >= j or not (
                    set(details[k]["refids"]) & set(details[j]["refids"])
                ):
                    continue
                target = index[j]
                p = files.get(target["path"], base / target["path"])
                assert covers.Picture(f).compare(covers.Picture(p)) is None, (k, j)
    sheet = cat.table(dest / ("商品核查.tsv" if book else "Melonbooks商品核查.tsv"))
    assert {x["商品ID"] for x in sheet if x["相对路径"]} == set(index)
    assert all(
        x["商品页面"] == details[x["商品ID"]]["url"]
        and x["标题"] == details[x["商品ID"]]["rawTitle"]
        for x in sheet
    )
    assert len(sheet) == len(details)
    return summary


def build(base, src, rows, front, data, banned, lib, dest, run):
    previous = metadata(base, "images")
    book = base == cat.BOOK
    locations = {}
    for row in rows:
        u = row["Melonbooks"]
        if not u:
            continue
        for k in front[u]["items"]:
            if k in banned or k not in data or cat.label(data[k]) != "C109":
                continue
            target = front[u]["url"]
            assert target.split("=")[-1] in data[k]["refids"], (k, target)
            if k not in lib.byid and (not data[k]["cover"] or re.search(
                r"now[_-]?printing|image=(?:&|$)|/ogp_logo_melon_", data[k]["cover"], re.I
            )):
                continue  # 无正式封面，保留详情与来源，下次继续检查。
            locations.setdefault(k, (row["分类"] if book else "封面", target))
    records = {k: data[k] for k in locations}
    images, files = covers.reconcile(base, previous, records, locations, lib)
    report.generate(
        base,
        dest,
        src,
        rows,
        front,
        set(data),
        data,
        banned,
        previous,
        images,
        files,
        run,
    )
    history = cat.readjson(base / "记录" / "历史图片索引.json", {})
    olddetails = metadata(base, "details")
    live = {r["path"] for r in images.values()}
    retired = {}
    for k, item in previous.items():
        path = covers.safe(base, item["path"])
        if item["path"] not in live and path.is_file():
            assert item["sha"] == cat.sha(path)
            retired[path] = item["sha"]
        if k not in images:
            rel = (
                item["path"]
                if item["path"] in live
                else "记录/历史封面/" + item["sha"] + path.suffix
            )
            history[k] = dict(path=rel, sha=item["sha"], cover=olddetails[k]["cover"])
    for x in history.values():
        f = base / x["path"]
        if f in retired:
            x["path"] = "记录/历史封面/" + x["sha"] + f.suffix
    report.dump(dest / "记录" / "历史图片索引.json", history)
    check(base, dest, files)
    return files, retired


def commit(base, dest, files, retired, run):
    """Verify a reversible snapshot before replacing metadata or retiring managed files."""
    outputs = [p.relative_to(dest) for p in dest.rglob("*") if p.is_file()]
    assert base.resolve() == base
    for rel in outputs:
        assert (base / rel).resolve() == base / rel
    backup = base / "记录" / "更新备份" / f"{run}.zip"
    backup.parent.mkdir(exist_ok=True)
    hashes = {
        rel.as_posix(): cat.sha(base / rel) for rel in outputs if (base / rel).is_file()
    }
    with zipfile.ZipFile(backup, "x", compression=zipfile.ZIP_DEFLATED) as z:
        for name in hashes:
            z.write(base / name, name)
    with zipfile.ZipFile(backup) as z:
        assert z.testzip() is None
        assert all(
            hashlib.sha256(z.read(name)).hexdigest() == s for name, s in hashes.items()
        )
    oldfiles = {}
    for f, s in retired.items():
        assert cat.sha(f) == s and f.resolve() == f and f.parent.parent == base
        target = base / "记录" / "历史封面" / (s + f.suffix)
        assert target.resolve() == target
        target.parent.mkdir(exist_ok=True)
        if not target.exists():
            with target.open("xb") as out:
                out.write(f.read_bytes())
        assert cat.sha(target) == s
        oldfiles[f] = target
    created = []
    try:
        for rel, src in files.items():
            f = covers.safe(base, rel)
            f.parent.mkdir(exist_ok=True)
            with f.open("xb") as out:
                created.append(f)
                out.write(src.read_bytes())
            assert cat.sha(f) == cat.sha(src)
        for rel in outputs:
            target = base / rel
            if target.exists():
                assert cat.sha(target) == hashes[rel.as_posix()]
            else:
                created.append(target)
            (dest / rel).replace(target)
        check(base, base, {})
        for f, s in retired.items():
            assert cat.sha(oldfiles[f]) == s == cat.sha(f)
            f.unlink()
    except BaseException:
        for f, copy in oldfiles.items():
            if not f.exists():
                shutil.copyfile(copy, f)
        with zipfile.ZipFile(backup) as z:
            for name in hashes:
                target = base / name
                if not target.exists() or cat.sha(target) != hashes[name]:
                    target.write_bytes(z.read(name))
        for f in created:
            if f.exists() and f.resolve() == f and f.is_relative_to(base):
                f.unlink()
        raise


def run_update(bases, replay=False):
    inputs = {base: cat.inputs(base) for base in bases}
    from portable import init_melon
    init_melon(bases,replay)
    for base, (src, rows) in inputs.items():
        print(base.name, src.name, len(rows), "条", flush=True)
    run = datetime.datetime.now(
        datetime.timezone(datetime.timedelta(hours=9))
    ).strftime("%Y%m%d_%H%M%S_%f")
    pages, data, banned = scan(inputs, replay)

    def offline(_):
        raise RuntimeError("离线演练缺少存档图，未访问网络")

    with tempfile.TemporaryDirectory(prefix=".melon-", dir=cat.ROOT) as temp:
        lib = covers.Library(
            Path(temp), list(cat.SITES.values()), offline if replay else covers.fetch
        )
        jobs = []
        for base, (src, rows) in inputs.items():
            dest = Path(temp) / base.name
            files, retired = build(base, src, rows, pages, data, banned, lib, dest, run)
            print(base.name, "新增文件", len(files), "转入历史", len(retired))
            jobs.append((base, dest, files, retired, run))
        print("实际下载", lib.count, "张")
        if replay:
            print("离线演练完成，原归档未修改。")
            return
        # Both sources can reuse the other's physical cover even if it is retired during commit.
        for _, _, files, _, _ in jobs:
            for rel, src in files.items():
                if not src.is_relative_to(Path(temp)):
                    copy = Path(temp) / cat.sha(src)
                    if not copy.exists():
                        shutil.copyfile(src, copy)
                    files[rel] = copy
        for job in jobs:
            commit(*job)
        print("已更新并完成排重。")
    # 仅在线发布成功后更新汇总页。离线回放已在上方返回。
    import subprocess
    import sys
    from portable import sync_progress
    sync_progress()


def main():
    if not __debug__:
        raise RuntimeError("请使用未关闭校验的 Python 环境")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "source", nargs="?", choices=["both", "csv", "bookmarks"], default="both"
    )
    parser.add_argument(
        "--replay", action="store_true", help="本地回放，禁止下载和发布"
    )
    args = parser.parse_args()
    bases = (
        list(cat.SITES.values()) if args.source == "both" else [cat.SITES[args.source]]
    )
    run_update(bases, args.replay)


if __name__ == "__main__":
    main()
