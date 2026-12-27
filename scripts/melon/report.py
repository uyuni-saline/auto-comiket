import csv
import io
import json
import pathlib
import re
from collections import Counter, defaultdict
from html import escape as esc
from urllib.parse import quote, unquote

import bs4
from catalog import BOOK, TOOLS, excluded_title, label, nf, sha, stamp, winter
from PIL import Image


def join(vals):
    return " | ".join(dict.fromkeys(str(s) for s in vals if s))


def write(f, v):
    t = f.with_suffix(f.suffix + ".part")
    t.write_bytes(v.encode("utf8"))
    t.replace(f)


def dump(f, v):
    write(f, json.dumps(v, ensure_ascii=False, indent=1))


def tsv(f, rows, keys=None):
    buf = io.StringIO(newline="")
    w = csv.DictWriter(buf, fieldnames=keys or (list(rows[0]) if rows else ["商品ID","商品页面","标题","相对路径"]), delimiter="\t")
    w.writeheader()
    w.writerows(rows)
    write(f, "\ufeff" + buf.getvalue())


def link(u, t):
    return (
        '<a target="_blank" rel="noopener noreferrer" href="'
        + esc(u)
        + '">'
        + esc(t)
        + " ↗</a>"
    )


def reason(k, data):
    d = data[k]
    result = label(d)
    if result == "C109":
        if not winter(d["event"]):
            return "活动栏为空，标题标注 C109，发行日在本届展期。"
        if d["date"] not in ("2026/12/29", "2026/12/30", "2026/12/31"):
            return "按活动栏收录，发行日与展期不一致，保留页面原值。"
        return "活动栏为 C109。"
    if "签名版" in result:
        return "旧作签名版，活动栏未列 C109，原作发行早于本届。"
    return "其他活动。" if d["event"] else "无本届发行依据。"


def generate(
    base,
    dest,
    source,
    inputs,
    front,
    products,
    data,
    banned,
    previous,
    images,
    addfiles,
    run,
):
    folder = dest / "记录"
    folder.mkdir(parents=True, exist_ok=True)
    book = base == BOOK
    C = BK = inputs
    byurl = {r["Melonbooks"]: r for r in inputs if r["Melonbooks"]}
    cats = list(dict.fromkeys(r["分类"] for r in inputs)) if book else []
    urls = list(byurl)
    newfile = "本轮新增_" + run + ".tsv"
    addedkeys = {
        k for k, x in images.items() if x["path"] in addfiles and k == x["keep"]
    }
    pref = "" if book else "Melonbooks"
    logname = "书签巡查日志.tsv" if book else "Melonbooks社团日志.tsv"
    htmlname = "Melonbooks书签巡查.html" if book else "Melonbooks日志.html"
    planinfo = {
        k: dict(
            keep=v["keep"],
            why=v["treatment"],
            metrics=v.get("metrics"),
            same_bytes_as=v.get("same_bytes_as", ""),
        )
        for k, v in images.items()
    }
    groups = defaultdict(list)
    for k, d in images.items():
        groups[d["keep"]].append(k)
    news = set(images) - set(previous)
    byid = {}
    tbl = []
    logs = []
    index = []
    cards = []
    stats = defaultdict(Counter)
    catrows = []
    allmeta = {}
    rawlists = {}
    removed = []
    ex = 0
    for u in urls:
        raw = front[u]
        nm = raw.get("name", "")
        note = raw.get("fixnote", "")
        target = raw["url"]
        if raw.get("error"):
            note = raw["error"] + "，本轮未能读取。"
        else:
            assert raw["state"] == "R18 ON" and len(raw["items"]) == int(
                re.search(r"\d+", raw["total"].replace(",", ""))[0]
            )
        if raw.get("pages"):
            note += " 已核对 " + str(len(raw["pages"]) + 1) + " 页。"
        if not raw["items"] and nm:
            note += " 社团页显示作品数为 0。"
        rawlists[u] = raw
        items = {
            k: x
            for k, x in raw["items"].items()
            if k not in banned
            and not excluded_title(data.get(k, {}).get("rawTitle", ""))
        }
        filtered = len(raw["items"]) - len(items)
        ex += filtered
        ids = [k for k in items if k in products]
        first = next(iter(items.values()), dict(title="", url=""))
        saved = [k for k in ids if k in images]
        waiting = [k for k in ids if k not in images and label(data[k]) == "C109"]
        if waiting:
            note += " C109 商品暂未提供正式封面 " + join(waiting)
        kept = list(dict.fromkeys(images[k]["keep"] for k in saved))
        freshids = [k for k in saved if k in news]
        newcovers = [k for k in kept if any(j in news for j in groups[k])]
        signed = [k for k in ids if "签名版" in label(data[k])]
        if book:
            row = byurl[u]
            cat = row["分类"]
            ns = [row["序号"]]
            who = row["书签"]
            name = nm or who
            if (
                nm
                and nf(nm).replace(" ", "").lower()
                not in nf(who).replace(" ", "").lower()
            ):
                note += " 书签名与页面名不同，保留原分类。"
            subtitle = f"#{ns[0]:03}　{cat}"
        else:
            ns = [i for i, r in enumerate(C, 1) if r["Melonbooks"] == u]
            name = nm or C[ns[0] - 1]["社团"]
            who = join(C[i - 1]["作者"] for i in ns)
            cat = join(C[i - 1]["颜色"] for i in ns)
            subtitle = (
                "CSV "
                + join(ns)
                + "　"
                + join(C[i - 1]["摊位"] for i in ns)
                + "　"
                + cat
            )
            if len(ns) > 1:
                note += " 两个摊位共用社团页，按商品发行日区分。"

        def assoc(k):
            if book or len(ns) == 1:
                return ns
            day = {"2026/12/29": "火", "2026/12/30": "水", "2026/12/31": "木"}.get(
                data[k]["date"]
            )
            return ([n for n in ns if C[n - 1]["摊位"][0] == day] or ns)[:1]

        status = (
            "已收录"
            if saved
            else "C109 待封面"
            if waiting
            else "访问异常"
            if not nm
            else "未见本届首发"
            if items
            else "筛选后无商品"
            if filtered
            else "页面未列商品"
        )
        for i, (k, x) in enumerate(items.items(), 1):
            a = (
                dict(书签序号=ns[0], 分类=cat, 社团名=name)
                if book
                else dict(CSV序号=join(ns), 社团=name)
            )
            a.update(
                新着顺=i,
                商品ID=k,
                标题=x["title"],
                商品页面=x["url"],
                核查范围=label(data[k]) if k in ids else "列表筛查",
            )
            if not book:
                for before, after in [
                    ("标题", "商品标题"),
                    ("商品页面", "商品页"),
                    ("核查范围", "检查范围"),
                ]:
                    a[after] = a.pop(before)
            index.append(a)
        for k in ids:
            d = data[k]
            im = images.get(k, {})
            parts = im.get("parts", {})
            assert d["info"] and k not in byid
            if im:
                assert target.split("=")[-1] in d["refids"], (u, k, d["refids"])
            allmeta[k] = d
            ns1 = assoc(k)
            a = (
                dict(
                    书签序号=ns[0],
                    分类=cat,
                    书签路径=row["路径"],
                    书签名称=who,
                    社团名=name,
                )
                if book
                else dict(
                    CSV序号=join(ns1), 摊位及社团=join(C[n - 1]["合并"] for n in ns1)
                )
            )
            a.update(社团页面=target, 商品ID=k, 标题=d["rawTitle"])
            if not book:
                a["社团"] = parts.get("circle", name)
            a["作者"] = parts.get("author", d["info"].get("作家名", ""))
            a["题材" if book else "分类"] = parts.get(
                "genre", d["info"].get("ジャンル", "")
            )
            a.update(
                作品种别=d["info"].get("作品種別", ""),
                活动=d["event"],
                发行日=d["date"],
                发售时间=d["release"],
                判断=label(d),
                依据=reason(k, data),
                商品页面=d["url"],
                封面地址=d["cover"],
                相对路径=im.get("path", ""),
                像素=("%s×%s" % (im["width"], im["height"])) if im else "",
                字节=im.get("size", ""),
                SHA256=im.get("sha", ""),
                同图商品ID=join(
                    j for j, w in images.items() if j != k and w["sha"] == im.get("sha")
                ),
                保留商品ID=im.get("keep", ""),
                排重处理=im.get("treatment", ""),
                原始文件名=im.get("source_path", im.get("path", "")),
                原始SHA256=im.get("source_sha", im.get("sha", "")),
                原始字节=im.get("source_size", im.get("size", "")),
            )
            a["详情核查时间_JST" if book else "核对时间_JST"] = d["time"]
            a["保存时间_JST"] = im.get("time", "")
            a["本轮处理"] = im.get("action", "待正式封面" if k in waiting else "")
            a["新增商品"] = "是" if k in news else "否"
            byid[k] = a
            tbl.append(a)
            if im and im["keep"] != k:
                j = im["keep"]
                metric = planinfo[k]["metrics"]
                removed.append(
                    dict(
                        分类=cat,
                        社团名=name,
                        原商品ID=k,
                        原商品页面=d["url"],
                        原文件=a["原始文件名"],
                        保留商品ID=j,
                        保留商品页面=data[j]["url"],
                        保留文件=im["path"],
                        排重处理=im["treatment"],
                        原文件SHA256=a["原始SHA256"],
                        保留文件SHA256=im["sha"],
                        相对保留文件的平均通道差=round(metric[1], 4) if metric else 0,
                        同字节商品ID=im.get("same_bytes_as", ""),
                    )
                )
        if book:
            logs.append(
                dict(
                    书签序号=ns[0],
                    分类=cat,
                    完整分类路径=row["路径"],
                    书签名称=who,
                    书签链接=u,
                    页面社团名=name,
                    实际访问页面=target,
                    访问时间_JST=raw["time"],
                    列表状态=raw.get("state", ""),
                    排序=raw.get("sort", ""),
                    关键词排除数=filtered,
                    列表商品数=len(items),
                    详情数=len(ids),
                    最新商品=first["title"],
                    最新商品页=first["url"],
                    结果=status,
                    收录商品数=len(saved),
                    封面数=len(kept),
                    归并数=len(saved) - len(kept),
                    收录商品ID=join(saved),
                    旧作签名版ID=join(signed),
                    备注=note,
                    本轮新增商品=len(freshids),
                    本轮新增文件=sum(k in addedkeys for k in kept),
                    新增商品ID=join(freshids),
                )
            )
            stats[cat].update(
                dict(
                    书签数=1,
                    已读社团数=int(bool(nm)),
                    关键词排除数=filtered,
                    列表商品数=len(items),
                    详情数=len(ids),
                    收录社团数=int(bool(saved)),
                    收录商品数=len(saved),
                    封面数=len(kept),
                    归并数=len(saved) - len(kept),
                    旧作签名版数=len(signed),
                    本轮新增商品=len(freshids),
                    本轮新增文件=sum(k in addedkeys for k in kept),
                )
            )
        else:
            for n in ns:
                sub = [k for k in saved if n in assoc(k)]
                rec = C[n - 1]
                logs.append(
                    dict(
                        CSV序号=n,
                        摊位及社团=rec["合并"],
                        原社团链接=u,
                        核实页面=target,
                        页面社团=name,
                        列表状态=raw.get("state", ""),
                        排序=raw.get("sort", ""),
                        关键词排除数=filtered,
                        列表总数=len(items),
                        详情核对数=len(ids),
                        首项=first["title"],
                        首项链接=first["url"],
                        本行收录数=len(sub),
                        收录商品ID=join(sub),
                        旧作签名版ID=join(signed),
                        备注=note,
                        访问时间_JST=raw["time"],
                        颜色=rec["颜色"],
                        本轮新增商品=sum(k in news for k in sub),
                        本轮新增文件=sum(k in addedkeys for k in sub),
                        新增商品ID=join(k for k in sub if k in news),
                        保留封面数=sum(k in kept for k in sub),
                        归并数=sum(k not in kept for k in sub),
                        保留封面商品ID=join(images[k]["keep"] for k in sub),
                    )
                )
        state = "yes" if saved or waiting else "no" if items else "empty"
        badge = str(len(kept)) + " 张" if kept else status
        card = f'<article data-cat="{esc(cat)}" data-state="{state}" data-n="{len(kept)}" data-add="{len(newcovers)}" data-old="{len(signed)}"><header><div><small>{esc(subtitle)}</small><h2>{link(target, name)} <span>{badge}</span></h2><div>{esc(who)}</div></div><div><small>列表 {len(items)} 件　·　核对详情 {len(ids)} 件　·　{raw["time"][11:16]} JST</small>'
        if first["url"]:
            card += "<div>列表首项　" + link(first["url"], first["title"]) + "</div>"
        card += "</div></header>"
        for k in waiting:
            card += '<p class="note">待正式封面　' + link(data[k]["url"], data[k]["rawTitle"]) + '</p>'
        if note:
            card += (
                '<p class="note">'
                + esc(note)
                + (link(u, "原链接") if target != u else "")
                + "</p>"
            )
        if kept:
            card += '<div class="grid">'
        for k in sorted(kept, key=lambda k: k not in newcovers):
            im = images[k]
            d = data[k]
            path = quote(im["path"])
            title = esc(d["rawTitle"])
            badge = (
                "<mark>本轮新增</mark> "
                if k in news
                else "<mark>新增同图版本</mark> "
                if k in newcovers
                else ""
            )
            card += f'<section class="{"added" if k in newcovers else "prior"}"><a class="pic" href="{path}" target="_blank" rel="noopener"><img loading="lazy" alt="{title}" src="{path}"></a><small>{badge}{esc(d["date"])}　{esc(d["info"].get("作品種別", ""))}</small><div>{link(d["url"], d["rawTitle"])}</div><small>{esc(im["parts"]["author"])}　{esc(im["parts"]["genre"])}　#{k}</small>'
            if reason(k, data) != "活动栏为 C109。":
                card += '<div class="note">' + esc(reason(k, data)) + "</div>"
            siblings = [j for j in groups[k] if j != k]
            if siblings:
                card += (
                    '<details class="related"><summary>同封面另有 '
                    + str(len(siblings))
                    + " 件商品</summary>"
                )
                for j in siblings:
                    card += (
                        "<p>"
                        + ("<mark>新增</mark> " if j in news else "")
                        + link(data[j]["url"], data[j]["rawTitle"])
                        + f" <small>#{j}　{esc(data[j]['date'])}　{esc(images[j]['parts']['author'])}</small></p>"
                    )
                card += "</details>"
            card += "</section>"
        if kept:
            card += "</div>"
        if signed:
            card += (
                '<details class="older"><summary>另列旧作签名版 '
                + str(len(signed))
                + " 件</summary>"
                + "".join(
                    "<p>"
                    + esc(data[j]["date"])
                    + " "
                    + link(data[j]["url"], data[j]["rawTitle"])
                    + "</p>"
                    for j in signed
                )
                + "</details>"
            )
        cards.append(card + "</article>")
    hit = [x for x in tbl if x["相对路径"]]
    unique = [x for x in hit if x["保留商品ID"] == x["商品ID"]]
    diff = [x for x in hit if x["商品ID"] in news]
    assert (
        len(hit) == len(images)
        and len(groups) == len(unique)
        and len(diff) == len(news)
    )
    assert sum(x["本轮新增商品"] for x in logs) == len(diff)
    assert sum(x["本轮新增文件"] for x in logs) == len(addfiles)
    assert sum(x["收录商品数" if book else "本行收录数"] for x in logs) == len(hit)
    if book:
        for c in cats:
            catrows.append(
                dict(
                    分类=c,
                    书签路径=next(x["路径"] for x in BK if x["分类"] == c),
                    **stats[c],
                    不同图片数=len({x["SHA256"] for x in hit if x["分类"] == c}),
                )
            )
        assert sum(r["封面数"] for r in catrows) == len(unique)
    else:
        logs.sort(key=lambda v: v["CSV序号"])
    keys = cats if book else list(dict.fromkeys(row["颜色"] for row in logs))
    counts = Counter(r["分类" if book else "颜色"] for r in logs)
    summary = dict(
        filtered=ex,
        total=len(urls),
        read=sum(bool(front[u].get("name")) for u in urls),
        cats=len(keys),
        works=len(index),
        details=len(tbl),
        hit=len({x["社团页面"] for x in hit}),
        products=len(hit),
        pending=sum(r["本轮处理"]=="待正式封面" for r in tbl),
        covers=len(unique),
        removed=len(removed),
        unique=len({x["SHA256"] for x in hit}),
        old=sum("签名版" in x["判断"] for x in tbl),
        explicit=sum(winter(x["活动"]) for x in hit),
        added=len(diff),
        files=len(addfiles),
        local=sum(v["action"] == "本地复用" for v in images.values()),
        newmerged=sum(images[k]["action"] == "归并同图" for k in news),
        source=source.name,
        rows=len(logs),
        updated=stamp(),
    )
    if not book:
        summary.update(
            circles=len(urls),
            listings=len(index),
            found=summary["hit"],
            signed=summary["old"],
        )
    print(summary, flush=True)
    template = (TOOLS / "template.html").read_text("utf-8-sig")
    intro = template.split("<body>")[0].replace(
        "</style>",
        "mark{border-radius:5px;background:#ffefbf;color:#884909;font-weight:600;padding:2px 6px}.newonly .prior,.newonly .older{display:none}article[hidden]{display:none}.update{font-size:15px;margin:10px 0 14px}article header{overflow-wrap:anywhere}</style>",
    )
    category = "书签分类" if book else "标记颜色"
    if not book:
        intro = intro.replace("书签巡查", "CSV 商品巡查")
    links = [
        newfile,
        logname,
        pref + "商品核查.tsv",
        pref + "封面明细.tsv",
        "记录/列表索引.tsv",
    ]
    if book:
        links += ["分类汇总.tsv"]
    if removed:
        links += ["排重记录.tsv"]
    anchor = "".join(
        '<a href="' + x + '">' + x.split("/")[-1].split(".")[0] + "</a>" for x in links
    )
    important = "书签巡查与商品封面" if book else "CSV 商品封面与社团日志"
    note = (
        "按书签直接上级分类保存。"
        if book
        else f"当前 CSV 有 {len(logs)} 条社团链接。共用页面的摊位按商品发行日匹配。"
    )
    pg = (
        intro
        + f'''<body><main><div class="top">MELONBOOKS　/　COMIC MARKET 109　/　{stamp()[:10]} JST</div>
<h1>{important}</h1><div class="stats"><span><b>{len(urls)}</b>个社团链接</span><span><b>{summary["read"]}</b>个可读取</span><span><b>{summary["hit"]}</b>个有本届商品</span><span><b>{len(hit)}</b>件商品</span><span><b>{len(unique)}</b>个封面文件</span></div>
<div class="update"><mark>新增 {len(news)} 件商品</mark>　新增 {len(addfiles)} 个封面文件，其中 {summary["local"]} 个从本地复用。另有 {summary["newmerged"]} 件商品共用同图。</div>
<div class="links">{anchor}</div>
<div>另有 {summary["pending"]} 件 C109 商品待正式封面，已保留详情和链接，不计入上方归档数。</div>
<small>点击图片查看本地封面，点击标题打开商品页。含成人向商品，可隐藏图片。</small>
<details><summary>核查范围、例外与命名规则</summary><p>{esc(summary["source"])}　{note}</p>
<p>已在 R18 ON 状态核对可访问社团的所有列表页。排除 {ex} 条合购项目后共 {len(index)} 条，读取 {len(tbl)} 件商品详情，覆盖首项、近期编号、活动关键词、预约及新增项目。未逐件打开较早的其他商品。访问异常单列。</p>
<p>{summary["explicit"]} 件商品由活动栏确认，其余依据本届标题与发行日判断。另列 {summary["old"]} 件标题标注 C109 的旧作签名版。明细保留商品活动、发行日和访问时间。</p>
<p>按 Melon Archive 的主图与命名规则保存。每轮刷新商品信息，按商品号和封面地址复用本地图片，再按社团、分类及全尺寸像素差异排重。当前共 {summary["unique"]} 种文件内容，{len(removed)} 件商品归并到同图记录。</p></details>
<nav><select aria-label="{category}"><option value="">全部{category}</option>'''
    )
    pg += (
        "".join(
            f'<option value="{esc(k)}">{esc(k)} · {counts[k]}</option>' for k in keys
        )
        + "</select>"
    )
    pg += (
        template[template.index('<button data-mode="all"') :]
        .replace("@@cards@@", "".join(cards))
        .replace("bookmarks_2026_12_22.html", esc(summary["source"]))
        .replace(
            '<button data-mode="yes">',
            '<button data-mode="added">本轮新增</button><button data-mode="yes">',
        )
        .replace(
            "document.body.classList.toggle('signed',",
            "document.body.classList.toggle('newonly',mode==='added');document.body.classList.toggle('signed',",
        )
        .replace(
            "mode==='all'||mode===a.dataset.state",
            "mode==='all'||(mode==='added'&&+a.dataset.add>0)||mode===a.dataset.state",
        )
        .replace(
            "pics+=mode==='signed'?old:cnt",
            "pics+=mode==='signed'?old:mode==='added'?+a.dataset.add:cnt",
        )
    )
    doc = bs4.BeautifulSoup(pg, "lxml")
    assert (
        len(doc.select("article")) == len(urls)
        and len(doc.select("img")) == len(unique)
        and "@@" not in pg
    )
    assert all(not excluded_title(a["标题"]) for a in tbl)
    assert {unquote(a["src"]) for a in doc.select("img")} == {
        x["path"] for x in images.values()
    }
    assert {data[k]["url"] for k in images} <= {
        a["href"] for a in doc.select("a[href]")
    }
    for k, x in images.items():
        f = addfiles.get(x["path"], base / x["path"])
        assert x["size"] == f.stat().st_size and sha(f) == x["sha"]
        with Image.open(f) as im:
            im.load()
            assert im.size == (x["width"], x["height"])
        if book:
            assert (
                pathlib.PurePosixPath(x["path"]).parent.name
                == byurl[next(u for u in urls if k in front[u]["items"])]["分类"]
            )
    tsv(dest / logname, logs)
    tsv(dest / (pref + "商品核查.tsv"), tbl)
    tsv(dest / (pref + "封面明细.tsv"), unique, list(tbl[0]) if tbl else None)
    tsv(folder / "列表索引.tsv", index)
    tsv(dest / newfile, diff, list(tbl[0]) if tbl else None)
    tsv(
        dest / "排重记录.tsv",
        removed,
        "分类 社团名 原商品ID 原商品页面 原文件 保留商品ID 保留商品页面 保留文件 排重处理 原文件SHA256 保留文件SHA256 相对保留文件的平均通道差 同字节商品ID".split(),
    )
    if book:
        tsv(dest / "分类汇总.tsv", catrows)
        dump(
            folder / "fixed.json",
            {
                u: v
                for u, v in rawlists.items()
                if v.get("fixnote") or v.get("error") or v.get("pages")
            },
        )
        dump(
            folder / "pages.json", {u: v for u, v in rawlists.items() if v.get("pages")}
        )
    dump(folder / "circles.json", rawlists)
    dump(folder / "details.json", allmeta)
    dump(folder / "images.json", images)
    dump(folder / "dedup-plan.json", planinfo)
    dump(folder / "summary.json", summary)
    write(dest / htmlname, pg)
