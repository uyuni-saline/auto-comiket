"""Bootstrap only a new archive. Never rebuild missing state over existing files."""
import csv
import datetime as dt
import json
import os
import re
from html import escape
from pathlib import Path

ASSETS = Path(__file__).resolve().parents[2] / "assets"


def header(root, name):
    with (root / "记录/当前表" / (name + ".tsv")).open(encoding="utf-8-sig", newline="") as f:
        return next(csv.reader(f, delimiter="\t"))


def initialize(root):
    schemas = json.loads((ASSETS / "schema.json").read_text("utf8"))
    templates = {"核查记录.html":"report.html", "品书摊位筛查.html":"screen.html"}
    table = root / "记录/当前表"
    required = [table / (k+".tsv") for k in schemas] + [root / k for k in templates]
    if all(f.is_file() for f in required):
        (root/"记录").mkdir(exist_ok=True)
        return
    if not table.exists() and all((root/(k+".tsv")).is_file() for k in schemas) and all((root/k).is_file() for k in templates):
        # 旧包首次升级，复制已知索引，保留旧表和历史批次。
        import shutil
        table.mkdir(parents=True)
        for key in [*schemas,"品书回收记录","品书来源复用","品书排重记录","品书媒体索引","品书摊位待复核","品书近似保留","跨日同名警告","品书查询清单","账号查询清单"]:
            old=root/(key+".tsv")
            if old.is_file():
                shutil.copyfile(old,table/old.name)
        return
    if root.exists() and any(t.is_file() for t in root.rglob("*")):
        raise ValueError(f"已有文件但缺少索引或报表，先恢复元数据或换空目录 {root}")
    for key in ["记录/当前表","品书_01_主要","品书_02_辅助","回收站","新刊与单品"]:
        (root/key).mkdir(parents=True,exist_ok=True)
    for name, fields in schemas.items():
        (table/(name+".tsv")).write_text("\t".join(fields)+"\n","utf-8-sig")
    for file, template in templates.items():
        (root/file).write_bytes((ASSETS/template).read_bytes())


def page_source(root,filename,template):
    """历史卡片继续参与核查，样式和交互随包升级。"""
    page=(root/filename).read_text("utf-8-sig")
    shell=(ASSETS/template).read_text("utf8")
    if template=="screen.html" and 'href="品书摊位核查.tsv"' in page:
        cards="".join(re.findall(r"<article\b.*?</article>",page,re.S))
        return shell.replace("</main>",cards+"</main>",1)
    page=re.sub(r'href="([^"/]+\.tsv)"',r'href="记录/当前表/\1"',page)
    for tag in ("style","script"):
        pattern=f"<{tag}>.*?</{tag}>"
        block=re.search(pattern,shell,re.S)[0]
        page=re.sub(pattern,lambda _:block,page,count=1,flags=re.S)
    return page


def annotate(root,page,rows,state,targets):
    from crossday import tsv
    if not os.getenv("COMIKET_ROUND"):
        return page
    name = os.getenv("COMIKET_VISITS")
    visits = json.loads(Path(name).read_text("utf-8-sig")) if name else {}
    if not isinstance(visits,dict) or set(visits)-targets.keys():
        raise ValueError("访问记录应为本轮 WCId 到访问状态对象的映射")
    stamp = dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).strftime("%Y%m%d_%H%M%S_%f")
    cards = iter(rows)
    def patch(m):
        row=next(cards)
        wc=row["WCId"]
        card=m[0]
        if wc not in targets:
            return card
        if not name:
            return card
        rec=visits.get(wc,{})
        status=rec.get("主页状态") or "未核实"
        when=rec.get("主页检查时间_日本时间","")
        note=rec.get("备注","")
        if status=="已读取" and not when:
            raise ValueError("已读取的摊位请记录实际访问时间 "+wc)
        row.update(主页状态=status,主页检查时间_日本时间=when,本轮账号状态=rec.get("本轮账号状态",""),备注=note)
        if not int(row["主要品书图数"]) and not int(row["其他商品图数"] or 0):
            row["结果"]="可见范围未见品书" if status=="已读取" else "主页未能核实"
            card=re.sub(r'data-state="[^"]*"',f'data-state="{row["结果"]}"',card,count=1)
            card=re.sub(r'<em>.*?</em>',f'<em>{row["结果"]}</em>',card,count=1)
        row["本轮结果"]="新增品书图" if int(row["新增品书图"]) else ("未见新增品书" if status=="已读取" else status)
        card=re.sub(r'data-access="[^"]*"',lambda _:f'data-access="{escape(status)}"',card,count=1)
        card=re.sub(r'<small>[^<]*</small>(?=</header>)',"",card)
        msg=escape(" · ".join(filter(None,[row["本轮账号状态"] or status,when,note])))
        return card.replace("</header>",f"<small>{msg}</small></header>",1)
    page=re.sub(r"<article\b.*?</article>",patch,page,flags=re.S)
    outputs=state[0]
    log=f"记录/巡查批次表/主页巡查_{stamp}.tsv"
    new=f"记录/巡查批次表/本轮新增_{stamp}.tsv"
    outputs[log]=tsv([r for r in rows if r["WCId"] in targets])
    fields=header(root,"原图明细")
    outputs[new]=tsv([{k:r.get(k,"") for k in fields} for r in state[2] if r["相对路径"] in state[6]],fields)
    total=sum(r["主页状态"]=="已读取" for r in rows if r["WCId"] in targets)
    msg=f'<p id="round">{stamp[:8]} JST　主页已读 {total}/{len(targets)}　新增 {len(state[6])} 张　<a href="{log}">逐摊记录</a>　<a href="{new}">新增明细</a></p>'
    if not name:
        msg=msg.replace(f"主页已读 {total}/{len(targets)}","未提供本轮访问记录，沿用既有状态")
    if '<p id="round">' not in page:
        page=re.sub(r'<p>本轮按最新 CSV.*?</p>',"",page,flags=re.S)
        page=page.replace(">本轮新增</a>",">历史新增</a>").replace(">本轮逐摊巡查</a>",">历史逐摊巡查</a>")
        return page.replace("<nav>",msg+"<nav>",1)
    return re.sub(r'<p id="round">.*?</p>',lambda _:msg,page,flags=re.S)


def worklist(root,queue,rows):
    from crossday import tsv
    prior={r["WCId"]:r for r in rows}
    targets=[]
    for r in queue:
        old=prior.get(r["WCId"],{})
        candidates=re.findall(r"(?:twitter|x)\.com/(\w+)", r["X"]+" "+r["备注"], re.I)
        candidates+=re.findall(r"@(\w+)",old.get("本轮账号状态",""))
        handles={}
        for u in candidates:
            if u.lower() not in {"i","search","intent","home","share","hashtag"}:
                handles.setdefault(u.lower(),u)
        for u in (list(handles.values()) or [""]):
            targets.append(dict(WCId=r["WCId"],摊位=r["合并"],目标参展日=r["目标参展日"],
                主要品书图数=old.get("主要品书图数") or "0",待核实主页="https://x.com/"+u if u else "",
                跨日同名警告=r["跨日同名警告"]))
    return tsv(targets)

def init_melon(bases,replay):
    for base in bases:
        folder=base/"记录"
        if replay and not (folder/"summary.json").is_file():
            raise ValueError("空库无法回放。请先执行授权的在线巡查。")
        if not (folder/"images.json").exists():
            if base.exists() and any(t.is_file() for t in base.rglob("*")):
                raise ValueError(f"目录已有文件但无索引，请先核实 {base}")
            folder.mkdir(parents=True,exist_ok=True)
            for name in ("circles","details","images"):
                (folder/(name+".json")).write_text("{}","utf8")


def sync_progress():
    import crossday
    try:
        crossday.csv_sources()
        if not (crossday.DATABASE/"webcatalog109.db").is_file():
            raise FileNotFoundError
    except FileNotFoundError:
        print("商品页已发布。未提供 CSV 或主库，跳过进度页。")
        return
    from progress_page import generate
    generate()
