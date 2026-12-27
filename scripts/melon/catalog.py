"""Read current inputs and Melonbooks pages. No cached detail can suppress a refresh."""

import csv
import datetime
import hashlib
import json
import re
import sys
import threading
import time
import unicodedata
import urllib.parse as ul
from html.parser import HTMLParser
from pathlib import Path

import bs4
import requests

TOOLS = Path(__file__).resolve().parent
ROOT = Path.cwd().resolve()
CSV = ROOT / "C109_02_Melonbooks_CSV商品封面"
BOOK = ROOT / "C109_03_Melonbooks_书签分类封面"
SITES = {"csv": CSV, "bookmarks": BOOK}


def readjson(f, default=None):
    if not f.exists() and default is not None:
        return default
    return json.loads(f.read_text("utf-8-sig"))


def table(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f, delimiter="," if path.suffix == ".csv" else "\t"))


def sha(f):
    return hashlib.sha256(f.read_bytes()).hexdigest()


def canonical(u):
    parsed = ul.urlsplit(u)
    if (
        parsed.hostname not in ("www.melonbooks.co.jp", "melonbooks.co.jp")
        or parsed.path != "/circle/index.php"
    ):
        raise ValueError(u)
    cid = ul.parse_qs(parsed.query)["circle_id"][0]
    if not cid.isdigit():
        raise ValueError(u)
    return "https://www.melonbooks.co.jp/circle/index.php?circle_id=" + cid


def latest(folder, pattern, filename):
    # 从两个投放位置按文件名选最新版本。同名时优先根目录。
    matches = {p.name: p for d in (ROOT / "C109_00_输入资料" / folder, ROOT)
               for p in d.glob(pattern) if p.is_file() and re.fullmatch(filename, p.name)}
    if not matches:
        raise FileNotFoundError(f"请将 {pattern} 放入 C109_00_输入资料/{folder}")
    return matches[max(matches)]


def inputs(base):
    if base == CSV:
        src = latest("摊位清单", "Comike_Info_*.csv", r"Comike_Info_\d{4}-\d\d-\d\d_\d\d-\d\d-\d\d\.csv")
        rows = table(src)
        for i, r in enumerate(rows, 1):
            r["序号"] = i
            if r["Melonbooks"]:
                r["Melonbooks"] = canonical(r["Melonbooks"])
    else:
        src = latest("书签", "bookmarks_*.html", r"bookmarks_\d{4}_\d\d?_\d\d?(?:_\d+)*\.html")
        parser = Marks()
        parser.feed(src.read_text("utf-8-sig"))
        rows = []
        for stack, u, title in parser.items:
            if ul.urlsplit(u).path != "/circle/index.php":
                continue
            cat = stack[-1]
            if (
                not cat
                or re.search(r'[<>:"/\\|?*]', cat)
                or cat in [".", "..", "记录"]
                or cat.endswith((".", " "))
            ):
                raise ValueError(cat)
            rows.append(
                dict(
                    序号=len(rows) + 1,
                    分类=cat,
                    路径="/".join(stack),
                    书签=title,
                    原始链接=u,
                    Melonbooks=canonical(u),
                )
            )
    if not any(x["Melonbooks"] for x in rows):
        raise ValueError(f"无社团链接 {src}")
    return src, rows


def excluded_title(title):
    return "まとめ買い" in nf(title or "")


def label(v):
    if excluded_title(v.get("rawTitle")):
        return "关键词排除"
    if not v.get("info"):
        return "详情待核对"
    if winter(v["event"]) or (
        winter(v["rawTitle"])
        and v["date"] in ("2026/12/29", "2026/12/30", "2026/12/31")
        and not v["event"]
    ):
        return "C109"
    if (
        "サイン本" in v["rawTitle"]
        and winter(v["rawTitle"])
        and v["date"] < "2026/12/01"
    ):
        return "C109标注的旧作签名版"
    if (
        winter(v["rawTitle"])
        or v["date"] in ("2026/12/29", "2026/12/30", "2026/12/31")
        or (not v["event"] and v["clues"])
    ):
        return "待核对"
    return "其他场次或旧作"


local = threading.local()


class Marks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.stack = []
        self.folder = ""
        self.tag = ""
        self.items = []

    def handle_starttag(self, tag, attrs):
        if tag in ("h3", "a"):
            self.tag = tag
            self.value = ""
            self.attrs = dict(attrs)
        if tag == "dl":
            self.stack.append(self.folder)
            self.folder = ""

    def handle_data(self, d):
        if self.tag:
            self.value += d

    def handle_endtag(self, tag):
        if tag == "dl":
            self.stack.pop()
        if tag == "h3":
            self.folder = self.value.strip()
            self.tag = ""
        if tag == "a":
            self.tag = ""
            url = self.attrs.get("href", "")
            if re.match(r"https?://(?:[a-z0-9.-]+\.)?melonbooks\.co\.jp/", url, re.I):
                self.items.append(
                    ([x for x in self.stack if x], url, self.value.strip())
                )


def stamp():
    return datetime.datetime.now(
        datetime.timezone(datetime.timedelta(hours=9))
    ).strftime("%Y-%m-%d %H:%M:%S")


def norm(s):
    return " ".join(s.split())


def text(el):
    return norm(el.get_text(" ", strip=True)) if el else ""


def session():
    s = requests.Session()
    s.headers.update({"User-Agent": "Melon Archive/2.2.1 (personal C109 catalog)"})
    return s


def prepare(first):
    import os
    if os.environ.get("COMIKET_AGE_OK") != "1":
        raise PermissionError("需要本次年龄确认授权。请通过 comiket.py melon 运行。")
    s = session()
    b = bs4.BeautifulSoup(s.get(first + "&adult_auth=1", timeout=20).content, "lxml")
    v = b.find("a", title="はい", string=re.compile("表示する"))
    assert v and v["href"].startswith("/circle/") and "adult_view=1" in v["href"]
    r = s.get(ul.urljoin(first, v["href"]), timeout=20)
    r.raise_for_status()
    assert "R18 ON" in text(bs4.BeautifulSoup(r.content, "lxml"))
    global initial
    initial = s
    local.s = s


def conn():
    if not hasattr(local, "s"):
        local.s = session()
        local.s.cookies.update(initial.cookies)
    return local.s


def get(url, ref=None):
    for turn in range(3):
        time.sleep(0.48 if turn == 0 else 3 * turn)
        try:
            r = conn().get(url, headers={"Referer": ref} if ref else {}, timeout=18)
            if r.status_code in [429, 502, 503, 504] and turn < 2:
                continue
            r.raise_for_status()
            return r
        except requests.RequestException:
            if turn == 2 or (
                getattr(sys.exc_info()[1], "response", None) is not None
                and sys.exc_info()[1].response.status_code == 404
            ):
                raise


def listing(u):
    r = get(u)
    b = bs4.BeautifulSoup(r.content, "lxml")
    state = next(
        (text(x) for x in b.select('a[href*="adult_"]') if "R18" in text(x)), ""
    )
    name = text(b.select_one("h1"))
    total = text(b.select_one("#circle_products_number"))
    sort = (
        text(
            b.select_one("#select_orderby option[selected]")
            or b.select_one("#select_orderby option")
        )
        or "页面默认顺序"
    )
    assert name and state == "R18 ON" and total, (name, total, state)
    items = {}
    for li in b.select(
        '.search-page .item-list li[class*="product_"], #form1 li[class*="product_"]'
    ):
        a = li.select_one('a[href*="product_id="]')
        if not a:
            continue
        href = ul.urljoin(u, a["href"])
        id = ul.parse_qs(ul.urlsplit(href).query).get("product_id", [""])[0]
        if not id.isdigit() or ul.urlsplit(href).netloc != "www.melonbooks.co.jp":
            continue
        ttl = a.get("title") or text(
            li.select_one('a[href*="product_id="]:not(:has(img))')
        )
        items[id] = dict(url=href, title=ttl, line=text(li)[:280])
    return dict(
        name=name,
        total=total,
        sort=sort,
        state=state,
        items=items,
        time=stamp(),
        url=r.url,
        pages=[],
    )


def full(u, prior):
    try:
        d = listing(u)
    except requests.HTTPError as exc:
        if exc.response.status_code != 404:
            raise
        pre = prior.get(u, {})
        if pre.get("url", u) == u:
            return dict(time=stamp(), error="HTTP 404", url=u, items={})
        d = listing(canonical(pre["url"]))
        assert d["name"] == pre["name"]
        d["fixnote"] = "原链接 404，沿用已经核实的现用地址并重新访问。"
    total = int(re.search(r"\d+", d["total"].replace(",", ""))[0])
    for n in range(2, (total + 99) // 100 + 1):
        add = listing(d["url"] + "&pageno=" + str(n))
        assert add["name"] == d["name"] and add["state"] == d["state"]
        d["items"].update(add["items"])
        d["pages"].append(
            dict(url=add["url"], time=add["time"], items=len(add["items"]))
        )
    if len(d["items"]) != total:
        d["mismatch"] = [len(d["items"]), total]
    return d


def nf(x):
    return unicodedata.normalize("NFKC", x)


def winter(x):
    return bool(
        re.search(
            r"コミックマーケット\s*109|(?<![a-zA-Z])C\s*109(?!\d)|コミケ\s*109|冬コミ\s*109",
            nf(x),
            re.I,
        )
    )


def readval(cell, genre):
    if genre:
        vals = [
            re.sub("frm_qes", "?", re.sub("frm_spc", " ", v, flags=re.I), flags=re.I)
            for a in cell.select("a[href]")
            for v in ul.parse_qs(ul.urlsplit(a["href"]).query).get("genre", [])
        ]
        if vals:
            return "、".join(dict.fromkeys(norm(x) for x in vals if norm(x)))
    ls = list(dict.fromkeys(text(a) for a in cell.select("a") if text(a)))
    return "、".join(ls) if ls else text(cell)


def detail(u, ref):
    r = get(u, ref)
    b = bs4.BeautifulSoup(r.content, "lxml")
    ttl = text(b.select_one(".page-header"))
    info = {}
    for tr in b.select(".item-detail .table-wrapper tr"):
        k = text(tr.select_one("th"))
        td = tr.select_one("td")
        if k and td:
            info[k] = readval(td, k in ("ジャンル", "ジャンル/サブジャンル"))

    def img(a):
        if not a:
            return ""
        return next(
            (
                a.get(t)
                for t in ["src", "data-src", "data-original", "data-lazy"]
                if a.get(t)
            ),
            "",
        )

    pic = (
        img(b.select_one(".main_image img"))
        or img(b.select_one(".item-main img"))
        or next(
            (
                img(a)
                for a in b.select("img")
                if "/user_data/packages/resize_image.php?image=" in img(a)
            ),
            "",
        )
    )
    if not pic:
        og = b.select_one('meta[property="og:image"]')
        if og:
            pic = og.get("content", "")
    desc = " ".join(
        text(x) for x in b.select(".item-detail") if not x.select_one(".table-wrapper")
    )
    clues = [
        m[0]
        for m in re.finditer(
            r".{0,28}(?:コミックマーケット\s*109|C109|コミケ109|冬コミ|冬のコミケ).{0,50}",
            nf(desc),
            re.I,
        )
    ][:3]
    cids = list(
        dict.fromkeys(
            c
            for a in b.select('.item-detail .table-wrapper a[href*="circle_id"]')
            for c in ul.parse_qs(ul.urlsplit(a["href"]).query).get("circle_id", [])
        )
    )
    event = info.get("イベント") or info.get("初出イベント", "")
    return dict(
        rawTitle=ttl,
        info=info,
        url=u,
        refids=cids,
        release=text(b.select_one(".item-metas-wrap .product-info__release-date")),
        event=event,
        cover=ul.urljoin(u, pic) if pic else "",
        date=info.get("発行日", ""),
        clues=clues,
        time=stamp(),
        notice="" if info and ttl else text(b.title),
    )
