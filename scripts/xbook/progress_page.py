"""用当前场刊、CSV 和三套归档生成可单独携带的 C109 进度页。只读图库。"""
import base64
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timezone, timedelta
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
import sqlite3
import tempfile
from urllib.parse import parse_qs, quote, urlsplit

from PIL import Image, ImageOps
from crossday import PROJECT, ROOT, DATABASE, csv_sources, load_db, lookup, read, txt

HERE = Path(__file__).resolve().parent
TABLE = ROOT / "记录/当前表"
DEST = PROJECT / "C109_品书收集进度.html"
MELON = PROJECT / "C109_02_Melonbooks_CSV商品封面"
BOOK = PROJECT / "C109_03_Melonbooks_书签分类封面"
SERVICES = dict(zip(("社团详情", "X", "Pixiv", "主页", "Melonbooks", "BOOTH"),
                    ("img_icon_circle_on", "img_icon_twitter_on", "img_icon_pixiv_on",
                     "img_icon_myhome_on", "melonbooks-icon", "booth-icon")))


def local(path):
    return quote(path.resolve().relative_to(PROJECT).as_posix())


def circle(url):
    return parse_qs(urlsplit(url).query).get("circle_id", [""])[0]


def covers():
    """CSV 归属按摊位，书签按明确的社团 ID。保留所有商品链接。"""
    groups = defaultdict(list)
    redirects = {}
    log = MELON / "Melonbooks社团日志.tsv"
    if log.exists():
        for r in read(log):
            if circle(r["核实页面"]):
                redirects[r["摊位及社团"], circle(r["原社团链接"])] = circle(r["核实页面"])
    for base, source in [(MELON, "Melonbooks商品核查.tsv"), (BOOK, "商品核查.tsv")]:
        if not (base / source).exists():
            continue
        for r in read(base / source):
            if r["判断"] != "C109" or "まとめ買い" in r["标题"]:
                continue
            key = r["摊位及社团"] if base == MELON else circle(r["社团页面"])
            if key:
                groups[base, key].append(r)

    def collect(event, media):
        name = event["合并"]
        orig = circle(event["Melonbooks"])
        ids = {orig, redirects.get((name, orig), "")} - {""}
        products = {}
        for base, key in [(MELON, name)] + [(BOOK, i) for i in sorted(ids)]:
            for r in groups[base, key]:
                pid = r["商品ID"]
                z = products.setdefault(pid, dict(id=pid, title=r["标题"], date=r["发行日"],
                                                  url=r["商品页面"], sources=[], img="", file=""))
                label = "CSV" if base == MELON else "书签 · " + r["书签路径"]
                if label not in z["sources"]:
                    z["sources"].append(label)
                if not z["img"] and r["相对路径"]:
                    z["img"], z["file"] = media.add(base, r, 680)
        return list(products.values())
    return collect


def preview(job):
    path, digest, size = job
    raw = path.read_bytes()
    if digest and sha256(raw).hexdigest() != digest.lower():
        raise ValueError("图片校验不符 " + str(path))
    with Image.open(BytesIO(raw)) as src:
        src.thumbnail((size, size), Image.Resampling.LANCZOS)
        out = BytesIO()
        ImageOps.exif_transpose(src).convert("RGB").save(out, "WEBP", quality=84, method=2)
    return "data:image/webp;base64," + base64.b64encode(out.getvalue()).decode()


class Media:
    def __init__(self):
        self.jobs = {}
        self.images = {}

    def add(self, base, r, size):
        path = (base / r["相对路径"]).resolve()
        if not path.is_relative_to(base) or not path.is_file():
            raise ValueError("归档文件不可用 " + str(path))
        digest = r["SHA256"]
        key = digest or local(path)
        if key not in self.jobs or self.jobs[key][2] < size:
            self.jobs[key] = (path, digest, size)
        return key, local(path)

    def cuts(self, ids):
        uri = (DATABASE / "webcatalog109Image1.db").as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True)) as con:
            con.execute("PRAGMA query_only=ON")
            for wc, pk in ids.items():
                result = con.execute("SELECT cutImage FROM ComiketCircleImage "
                                     "WHERE comiketNo=109 AND id=? AND WCId=?", (pk, wc)).fetchone()
                if result and result[0]:
                    with Image.open(BytesIO(result[0])) as im:
                        mime = Image.MIME[im.format]
                    self.images[wc] = "data:" + mime + ";base64," + base64.b64encode(result[0]).decode()

    def encode(self):
        with ThreadPoolExecutor(max_workers=4) as pool:
            self.images.update(zip(self.jobs, pool.map(preview, self.jobs.values())))
        return self.images


def archive(media):
    photos = defaultdict(list)
    if not (TABLE/"原图明细.tsv").is_file():
        return photos
    checks = {z["相对路径"]: z for z in read(TABLE / "品书摊位核查.tsv")}
    for file in ("原图明细", "品书回收记录"):
        if file=="品书回收记录" and not (TABLE/"品书回收记录.tsv").exists():
            continue
        for r in read(TABLE / (file + ".tsv")):
            if r["分类"] not in ("品书", "回收"):
                continue
            if file == "品书回收记录":
                item = dict(kind="回收", check="错日回收", date=r["图内日期"], booth=r["图内摊位"],
                            note=r["分类依据"], img="", file=local(ROOT / r["相对路径"]))
            else:
                z = checks[r["相对路径"]]
                if z["SHA256"] != r["SHA256"] or z["日别核查"] == "参展日不同":
                    raise ValueError("请先重新发布核查表 " + r["相对路径"])
                kind = r["品书子类"]
                img, link = media.add(ROOT, r, 1600 if kind == "主要" else 960)
                item = dict(kind=kind, check=z["筛查结果"], date=z["图内日期"],
                            booth=z["图内摊位（校读）"], note=z["说明"], img=img, file=link)
            item.update(name=Path(r["相对路径"]).name, post=r["推文链接"],
                        other=list(filter(None, r["归并来源帖"].split(" | "))))
            photos[r["摊位社团作者"]].append(item)
    return photos


def build():
    sources = csv_sources()
    all_csv = {}
    for src in sources:
        active = {}
        for e in read(src):
            wc = re.search(r"/Circle/(\d+)", e["社团详情"])[1]
            if wc in active:
                raise ValueError("重复 WCId " + wc)
            active[wc] = e
        all_csv.update(active)
    past = {r["WCId"]: r for r in read(TABLE / "逐摊核查.tsv")} if (TABLE/"逐摊核查.tsv").exists() else {}
    by_id, index = load_db(DATABASE / "webcatalog109.db")
    media = Media()
    items = archive(media)
    products = covers()
    rows = []
    for wc in dict.fromkeys([*active, *past]):
        prev = past.get(wc, {})
        e = all_csv.get(wc)
        if not e:
            g = by_id[wc]
            e = dict.fromkeys(SERVICES, "")
            e.update(合并=prev["摊位社团作者"], 摊位=g["booth"], 社团=g["c"], 作者=g["a"],
                     备注="", X=prev["X主页"], 社团详情="https://classic-webcatalog.circle.ms/Circle/" + wc)
        _, hits = lookup(e, by_id, index)
        name = e["合并"]
        if prev and name != prev["摊位社团作者"]:
            raise ValueError("需要复核归属 " + name)
        photos = sorted(items[name], key=lambda p: (["主要", "辅助", "回收"].index(p["kind"]), p["name"]))
        main = sum(p["kind"] == "主要" for p in photos)
        if main != int(prev.get("主要品书图数") or 0):
            raise ValueError("请检查主要品书数量 " + name)
        rows.append(dict(wc=wc, name=name, booth=e["摊位"], day=by_id[wc]["day"],
                         hall=by_id[wc]["base"][1], circle=e["社团"], author=e["作者"],
                         color=e["颜色"] if wc in active else "未标记", current=wc in active,
                         links=[e[k] or (prev.get("X主页", "") if k == "X" else "") for k in SERVICES],
                         note=e["备注"], main=main, photos=photos, products=products(e, media),
                         warnings=[[txt(h), h["其他场刊详情"]] for h in hits],
                         access=prev.get("主页状态", "尚未核查"), checked=prev.get("主页检查时间_日本时间", "")))
    with closing(sqlite3.connect((DATABASE / "webcatalog109.db").as_uri() + "?mode=ro", uri=True)) as db:
        ids = dict(db.execute("SELECT CAST(WCId AS TEXT),id FROM ComiketCircleExtend WHERE comiketNo=109"))
    if (DATABASE/"webcatalog109Image1.db").is_file():
        media.cuts({r["wc"]: ids[r["wc"]] for r in rows})
    icons = {k: "data:image/png;base64," + base64.b64encode((HERE / "图标" / (v + ".png")).read_bytes()).decode()
             for k, v in SERVICES.items()}
    return dict(rows=rows, pics=media.encode(), icons=icons, source=sources[-1].name,
                time=datetime.now(timezone(timedelta(hours=9))).strftime("%Y-%m-%d %H:%M JST"))


def generate():
    data = build()
    template = (HERE / "progress.html").read_text("utf8")
    if template.count("__DATA__") != 1 or template.count("__SCRIPT__") != 1:
        raise ValueError("模板缺少数据位置")
    template = template.replace("__SCRIPT__", (HERE / "progress.js").read_text("utf8"))
    from urllib.parse import unquote
    template = re.sub(r'<a target="_blank" href="([^"]+\.html)">[^<]*</a>',
                      lambda m:m[0] if (PROJECT/unquote(m[1])).is_file() else "", template)
    script = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    with tempfile.TemporaryDirectory(dir=PROJECT, prefix=".progress-") as tmp:
        stage = Path(tmp) / DEST.name
        stage.write_text(template.replace("__DATA__", script), encoding="utf8")
        stage.replace(DEST)
    current = [r for r in data["rows"] if r["current"]]
    print(DEST.name, sum(bool(r["main"]) for r in current), "/", len(current), "已收集",
          len(data["rows"]) - len(current), "历史摊位", len(data["pics"]), "张内嵌预览")


if __name__ == "__main__":
    generate()
