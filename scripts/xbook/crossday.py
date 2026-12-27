"""CSV 查询品书前运行 prepare，生成核查记录后运行 publish。只读主库。"""
import argparse
import csv
import io
import re
import sqlite3
from collections import defaultdict, Counter
from html import escape as h, unescape
from pathlib import Path
from urllib.parse import quote
from days import clean, days, LABEL, GUIDE, WEEK

PROJECT = Path.cwd().resolve()
ROOT = PROJECT / "C109_01_X品书与商品原图"
INPUTS = PROJECT / "C109_00_输入资料"
DATABASE = PROJECT / "C109_04_场刊数据库与CSV核对" / "场刊数据库"
if (PROJECT/"webcatalog109.db").is_file():
    DATABASE = PROJECT
BOTH, CIRCLE, AUTHOR = "社团与作者均同名", "仅社团同名", "仅作者同名"
SQL = """SELECT e.WCId, c.day, a.simpleName, b.name, c.spaceNo, c.spaceNoSub,
                c.circleName, c.penName, e.twitterURL
FROM ComiketCircleWC c JOIN ComiketCircleExtend e USING(comiketNo,id)
JOIN ComiketBlockWC b ON b.comiketNo=c.comiketNo AND b.id=c.blockId
JOIN ComiketAreaWC a ON a.comiketNo=c.comiketNo AND a.id=b.areaId
WHERE c.comiketNo=109 ORDER BY c.day,c.blockId,c.spaceNo,c.spaceNoSub"""


def csv_sources():
    """按文件名时间排序。兼容根目录投放，同名时采用根目录的新副本。"""
    sources = {
        f.name: f for folder in (INPUTS / "摊位清单", PROJECT)
        for f in folder.glob("Comike_Info_*.csv")
        if f.is_file() and re.fullmatch(r"Comike_Info_\d{4}-\d\d-\d\d_\d\d-\d\d-\d\d\.csv", f.name)
    }
    if not sources:
        raise FileNotFoundError("请将 Comike_Info CSV 放入 C109_00_输入资料/摊位清单")
    return [sources[k] for k in sorted(sources)]


def read(f):
    with f.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream, delimiter="," if f.suffix==".csv" else "\t"))


def tsv(rows, fields=None):
    s = io.StringIO(newline="")
    w = csv.DictWriter(s, fieldnames=fields or list(rows[0]), delimiter="\t")
    w.writeheader()
    w.writerows(rows)
    return "\ufeff"+s.getvalue()


def name(s):
    v = clean(s).casefold()
    return "" if v in {"?", "-", "不明", "なし", "未記入", "未填写"} else v


def account(url):
    m = re.search(r"(?:twitter|x)\.com/(\w+)", url or "", re.I)
    return m[1].lower() if m else ""


def load_db(path):
    con = sqlite3.connect(path.as_uri()+"?mode=ro", uri=True)
    try:
        dates = con.execute("SELECT id,year,month,day FROM ComiketDateWC WHERE comiketNo=109 ORDER BY id").fetchall()
        if dates != [(d,2026,12,28+d) for d in LABEL]:
            raise ValueError("数据库与 C109 开展日不符")
        by_id, index, grouped = {}, defaultdict(list), {}
        for wc,d,area,block,num,side,c,a,x in con.execute(SQL):
            code = f"{WEEK[d-1]}{area}{block}{num:02}"
            key = (code,c,a)
            if key not in grouped:
                group = dict(base=code,day=d,c=c or "",a=a or "",ids=[],sides="",handles=set())
                grouped[key] = group
                for k in ("c","a"):
                    if name(group[k]):
                        index[k,name(group[k])].append(group)
            g = grouped[key]
            g["ids"].append(str(wc))
            g["sides"] += "ab"[side]
            if account(x):
                g["handles"].add(account(x))
            by_id[str(wc)] = g
        if len(by_id) != con.execute("SELECT count(*) FROM ComiketCircleWC WHERE comiketNo=109").fetchone()[0]:
            raise ValueError("主库 WCId 缺失或重复")
        for g in grouped.values():
            g["booth"] = g["base"]+g["sides"]
        return by_id,index
    finally:
        con.close()


def lookup(row, by_id, index):
    """CSV 与本摊场刊名称并查。只比较不同日期。空名字不参加匹配。"""
    wc = re.search(r"/Circle/(\d+)",row["社团详情"])[1]
    src = by_id[wc]
    if days(row["摊位"]) != {src["day"]} or clean(row["摊位"]).rstrip("ab") != clean(src["base"]):
        raise ValueError(f"CSV 与 WCId {wc} 的日期或摊位不符，请核实 {row['合并']}")
    keys = {k: {name(row[field]),name(src[k])}-{""} for k,field in (("c","社团"),("a","作者"))}
    peers = {g["ids"][0]:g for k in keys for v in keys[k] for g in index[k,v] if g["day"]!=src["day"]}
    src_x = src["handles"] | ({account(row["X"])}-{""})
    found = []
    for g in peers.values():
        c,a = [name(g[k]) in keys[k] for k in ("c","a")]
        kind = BOTH if c and a else CIRCLE if c else AUTHOR
        rel = "账号相同" if src_x & g["handles"] else "账号不同" if src_x and g["handles"] else "账号不全"
        loose = any(g[k].strip() not in {row[f].strip(),src[k].strip()}
                    for k,f,match in (("c","社团",c),("a","作者",a)) if match)
        found.append({"CSV摊位":row["合并"],"WCId":wc,"目标日":LABEL[src["day"]],"命中类型":kind,
                      "名称比较":"规范化后相同" if loose else "原文相同","其他参展日":LABEL[g["day"]],
                      "其他摊位":g["booth"],"其他社团":g["c"],"其他作者":g["a"],"账号比对":rel,
                      "目标X":" ".join(sorted(src_x)),"其他X":" ".join(sorted(g["handles"])),
                      "其他WCId":" ".join(g["ids"]),"其他场刊详情":"https://classic-webcatalog.circle.ms/Circle/"+g["ids"][0]})
    found.sort(key=lambda v:(v["命中类型"]!=BOTH,v["账号比对"]!="账号相同",v["其他参展日"],v["其他摊位"]))
    return wc,found


def txt(z):
    return (f'{z["命中类型"]} · {z["名称比较"]} · {z["账号比对"]}　{z["其他参展日"]} '
            f'{z["其他摊位"]} [{z["其他社团"]} ({z["其他作者"] or "未填"})]')


def summary(items):
    return " | ".join(txt(z) for z in items)


def identify_images(live=None, ocr=None):
    file = ROOT/"记录/当前表/品书摊位核查.tsv"
    if not file.exists():
        return {}
    current = {z["相对路径"]:z for z in (read(ROOT/"记录/当前表/原图明细.tsv") if live is None else live) if z["分类"]=="品书"}
    images = defaultdict(list)
    for m in (read(file) if ocr is None else ocr):
        r = current.get(m.get("相对路径") or m["文件名"])
        if r and m["SHA256"]==r["SHA256"] and m.get("日别核查") in ("参展日不同","多日含目标日"):
            images[r["摊位社团作者"]].append(m)
    return images


def img_note(ms):
    return " | ".join(f'{m["文件名"]} · {m["日别核查"]} · {m["图内日期"]}' for m in ms)


def imglinks(ms):
    out = []
    for kind in ("参展日不同","多日含目标日"):
        group = [m for m in ms if m["日别核查"]==kind]
        if not group:
            continue
        links = "　".join(f'<a href="{quote(m.get("相对路径") or m["文件名"])}" title="{h(m["文件名"])}" target="_blank">图 {h(m["文件名"].rsplit("-",1)[1].split(".")[0])}</a>' for m in group)
        out.append(f'<div><strong>{kind}</strong>　{links}　{h(" / ".join(dict.fromkeys(m["图内日期"] for m in group)))}</div>')
    return "".join(out)


def warning_html(row,items,ms):
    out = '<div style="background:#fff4df;color:#754408;border-left:4px solid #d38125;padding:10px;margin:8px 0;overflow-wrap:anywhere">'
    if items:
        out += f'<b>跨日同名警告</b>　目标 {h(items[0]["目标日"])}'
        for z in items:
            out += f'<div>{h(txt(z))}　<a href="{h(z["其他场刊详情"])}" target="_blank" rel="noopener">场刊 ↗</a></div>'
    return out + imglinks(ms) + '</div>'


def report(src,good,images,n):
    counts = Counter(z["命中类型"] for row,hits in good for z in hits)
    total = sum(counts.values())
    same = sum(any(i["命中类型"]==BOTH for i in hits) for _,hits in good)
    out = f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>C109 · 跨日同名警告</title><style>body{{background:#f3f6f5;color:#183736;font:15px/1.7 "Microsoft YaHei",sans-serif;max-width:1060px;margin:26px auto;padding:0 14px}}
article{{background:white;margin:14px 0;border:1px solid #d4e1dc;border-radius:10px;padding:14px}}a{{color:#086368}}h2{{margin:0;font-size:18px}}small{{color:#526664}}input,select{{padding:9px;font:inherit;border-radius:6px;border:1px solid #adc1bf;max-width:100%}}nav{{display:flex;flex-wrap:wrap;gap:8px;align-items:center}}</style>
<small>C109　/　{h(src.name)}　/　webcatalog109.db</small><h1>跨日同名警告</h1>
<p>{GUIDE}</p>
<p>清单 {n} 个摊位中有 <b>{len(good)} 个</b>在其他参展日找到同名记录，其中 {same} 个社团与作者均同名。
按清单摊位分别统计，共 {total} 条对应关系，双方都在清单时各提示一次。</p>
<p>社团与作者均同名 {counts[BOTH]} 条　·　仅社团同名 {counts[CIRCLE]} 条　·　仅作者同名 {counts[AUTHOR]} 条</p>
<p>全库查找，含未收藏的摊位。同日同桌同社团同作者的 a、b 合并。名称统一全半角、大小写和空格，忽略空值和问号。同名可能是不同的人，核对标注日期、摊位和账号后再归档。图中列出多个日期且包含目标日时保留提示。</p>
<p><a href="记录/当前表/跨日同名警告.tsv">导出对应明细</a>　<a href="记录/当前表/品书查询清单.tsv">全部查询清单</a>　<a href="核查记录.html">核查记录</a>　<a href="品书摊位筛查.html">图片日别核查</a></p>
<nav><select aria-label="匹配条件"><option value="">全部警告</option><option>{BOTH}</option><option>{CIRCLE}</option><option>{AUTHOR}</option><option>账号相同</option><option>参展日不同</option></select><input type="search" placeholder="摊位、社团、作者、账号"><span id="num"></span></nav>"""
    def priority(pair):
        row,hits = pair
        return (not any(m["日别核查"]=="参展日不同" for m in images.get(row["合并"],[])),
                not any(z["命中类型"]==BOTH for z in hits),not any(z["账号比对"]=="账号相同" for z in hits))
    for row,hits in sorted(good,key=priority):
        ms = images.get(row["合并"],[])
        handles = "　".join(dict.fromkeys("@"+v for z in hits for v in (z["目标X"]+" "+z["其他X"]).split()))
        out += (f'<article id="wc{hits[0]["WCId"]}"><h2>{h(row["合并"])}</h2>'
                +warning_html(row,hits,ms)+f'<small>相关账号　{h(handles) or "未填"}</small></article>')
    return out + """<script>
const q=document.querySelector('input'),kind=document.querySelector('select'),norm=t=>t.normalize('NFKC').toLowerCase().replace(/\\s/g,'');
function filter(){let n=0;for(let card of document.querySelectorAll('article')){card.hidden=!card.innerText.includes(kind.value)||!norm(card.textContent).includes(norm(q.value));if(!card.hidden)n++}document.querySelector('#num').textContent=n+' 个摊位'}
q.oninput=kind.onchange=filter;filter()</script></html>"""


def merge(source, rows, lookup_by_id, images, n):
    """只替换本工具生成的标记，保留已有页面与历史条目。"""
    def mark(s):
        return '<!--day-check-->'+s+'<!--/day-check-->'
    source = re.sub('<!--day-check-->.*?<!--/day-check-->', '', source, flags=re.S)
    source = source.replace("cross:!!r.querySelector('.crossday'),","")
    sections = re.findall(r"<article\b.*?</article>",source,re.S)
    if len(sections)!=len(rows) or not set(lookup_by_id).issubset({r["WCId"] for r in rows}):
        raise ValueError("请先按最新 CSV 发布全部摊位的核查记录")
    if any(a not in source for a in ("</h1>", "</button>", "keep={all:true,", "</header><div>")):
        raise ValueError("核查页模板已变更，请检查插入位置")
    top = (f'<p><a href="../C109_品书收集进度.html">品书收集进度</a>　<a href="跨日同名警告.html"><b>跨日同名警告　{n} 个摊位</b></a>　'
           '<a href="品书摊位筛查.html">品书图片日别核查</a>　<a href="记录/当前表/跨日同名警告.tsv">对应明细</a>'
           f'<br>{GUIDE}<br>仅统计最新 CSV。跨日同名需要核对，不自动合并账号或归属。</p>')
    source = source.replace("</h1>","</h1>"+mark(top),1)
    source = source.replace("</button>","</button>"+mark(f'<button value="cross">跨日警告 {n}</button>'),1)
    source = source.replace("keep={all:true,","keep={all:true,cross:!!r.querySelector('.crossday'),",1)
    seq = iter(rows)
    def patch(m):
        row = next(seq)
        title = row["摊位社团作者"]
        header = unescape(re.sub("<[^>]+>","",m[0].split("</header>")[0]))
        if not header.startswith(title.split()[0]):
            raise ValueError("核查页和 TSV 的摊位顺序不一致 "+title)
        hits = lookup_by_id.get(row["WCId"],[])
        if hits and hits[0]["CSV摊位"]!=title:
            raise ValueError("清单版本不一致 "+title)
        ms = images.get(title,[])
        row["目标参展日"] = LABEL[WEEK.index(title[0])+1]
        row["跨日同名警告"] = summary(hits)
        row["图内参展日提示"] = img_note(ms)
        if not (hits or ms):
            return m[0]
        notice = ('<span class="crossday"></span>' if hits else '')+warning_html(row,hits,ms)
        return m[0].replace("</header><div>","</header><div>"+mark(notice),1)
    return re.sub(r"<article\b.*?</article>",patch,source,flags=re.S)


def run(publish,batch=None):
    import library as lib
    from reports import refresh
    src = csv_sources()[-1]
    targets = read(src)
    by_id,index = load_db(DATABASE/"webcatalog109.db")
    results, queue, good, detail = {}, [], [], []
    by_wc={re.search(r"/Circle/(\d+)",r["社团详情"])[1]:r for r in targets}
    if len(by_wc)!=len(targets):
        raise ValueError("CSV WCId 重复")
    for row in targets:
        lookup(row,by_id,index)
    from portable import initialize, worklist
    initialize(ROOT)
    if publish:
        state=lib.sort_archive(ROOT,by_wc,batch or [])
        archive,move=state[:2]
        images=identify_images(state[-1],state[3])
    else:
        refs=lib.Index(ROOT,read(ROOT/"记录/当前表/原图明细.tsv")+lib.existing(ROOT,lib.RECYCLE),
                       lib.existing(ROOT,"记录/当前表/品书排重记录.tsv"),lib.existing(ROOT,lib.ALIAS))
        archive={lib.INDEX:tsv(refs.entries,lib.MEDIA_FIELDS)}
        move=[]
        images=identify_images()
    ids = {re.search(r'/Circle/(\d+)',r['社团详情'])[1] for r in targets}
    for row in targets:
        wc,hits = lookup(row,by_id,index)
        if wc in results:
            raise ValueError("CSV WCId 重复 "+wc)
        results[wc] = hits
        if hits:
            good.append((row,hits))
        for z in hits:
            detail.append({**z,"另摊在CSV":"是" if any(v in ids for v in z["其他WCId"].split()) else "否"})
        queue.append({**row,"WCId":wc,"目标参展日":LABEL[by_id[wc]["day"]],
                      "跨日同名警告":summary(hits),"图内参展日提示":img_note(images.get(row["合并"],[]))})
    fields = "CSV摊位 WCId 目标日 命中类型 名称比较 其他参展日 其他摊位 其他社团 其他作者 账号比对 目标X 其他X 其他WCId 其他场刊详情 另摊在CSV".split()
    outputs = {"跨日同名警告.html":report(src,good,images,len(targets)),
               "记录/当前表/跨日同名警告.tsv":tsv(detail,fields), "记录/当前表/品书查询清单.tsv":tsv(queue)}
    if publish:
        page,rows=refresh(ROOT,by_wc,src.name,state,{r["WCId"]:r for r in queue})
        outputs["核查记录.html"] = merge(page,rows,results,images,len(good))
        outputs["记录/当前表/逐摊核查.tsv"] = tsv(rows)
    outputs["记录/当前表/账号查询清单.tsv"]=worklist(ROOT,queue,rows if publish else read(ROOT/"记录/当前表/逐摊核查.tsv"))
    lib.commit(ROOT,{**archive,**outputs},move)
    if publish:
        from progress_page import generate
        generate()
    print(src.name, len(targets), "摊位",len(good),"跨日警告",len(detail),"对应",Counter(z["命中类型"] for z in detail))


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode",choices=["prepare","publish"])
    parser.add_argument("--media",type=Path,help="登录巡查确认的商品价目表及其同帖图片 JSON 列表")
    args=parser.parse_args()
    if args.media and args.mode!="publish":
        parser.error("--media 仅用于 publish")
    if args.media:
        import json
        candidates=json.loads(args.media.read_text("utf-8-sig"))
        if not isinstance(candidates,list):
            parser.error("候选文件须为 JSON 数组")
    else:
        candidates=[]
    run(args.mode=="publish",candidates)
