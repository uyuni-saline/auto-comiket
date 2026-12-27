"""C109 逐摊核对与离线报告。"""
from collections import Counter, defaultdict
from html import escape as h
from pathlib import Path
import re
from crossday import account, clean, name, tsv

TABLES = {
    "ComiketCircleWC":"社团、读音、笔名、书名、简介、主页、邮箱、场刊页码、图位及摊位信息",
    "ComiketCircleExtend":"公开编号 WCId、Twitter / X、Pixiv、Circle.ms 门户",
    "ComiketInfoWC":"届次、名称与版面参数", "ComiketDateWC":"日期和星期",
    "ComiketGenreWC":"分类代码、分类名和日期编号", "ComiketMapWC":"展馆图名和尺寸",
    "ComiketAreaWC":"展区、简称与地图范围", "ComiketBlockWC":"区块及所属展区",
    "ComiketLayoutWC":"桌号、坐标、方向、地图和展馆", "ComiketFloorWC":"每日各馆地图",
    "ComiketMappingWC":"日期、地图、展区、楼层和区块的对应关系",
}
SEP=" / "


def link(s):
    v=h(s)
    if re.fullmatch(r'https?://[^\s/@]+(?:[/?#][^\s]*)?',s,re.I):
        return f'<a href="{v}" target="_blank" rel="noreferrer">{v}</a>'
    return v or "—"


def compare(a,b):
    if not a and not b:
        return "均空"
    if a==b:
        return "一致"
    if not a:
        return "库内可补"
    if not b:
        return "库内空白"
    return "仅末尾斜杠" if a.rstrip("/")==b.rstrip("/") else "不同"


def place(g,wc):
    return g["base"]+g["sides"][g["ids"].index(wc)]


def record(n,entry,db,assets,index,query,halls):
    r,wc,g,members,detail,cuts,errors=entry
    d=defaultdict(str,dict(detail) if detail else {})
    parts=[v for v in (db.execute(query,(x,)).fetchone() for x in members) if v]
    booth=(g["booth"] if len(members)>1 else place(g,wc)) if g else ""
    author=g["a"] if g else ""
    circle=g["c"] if g else ""
    expected=f'{booth} [{circle} ({author or "？"})]'
    hints=[s for s in errors if s!="作者名差异"]
    tags=[]
    def note(tag,msg):
        tags.append(tag)
        hints.append(msg)
    acheck="一致" if r["作者"]==author else "署名不同"
    if not author and clean(r["作者"])=="?":
        acheck="CSV 问号，库内空白"
    if not author or acheck!="一致":
        note("author","作者署名不同" if author else "作者为空")
    merged="一致" if expected==r["合并"] else ("宽度或空格差异" if clean(expected)==clean(r["合并"]) else "署名不同")
    x=account(r["X"])
    twitter=account(d["twitterURL"])
    if x and x==twitter:
        xcheck="专栏一致"
    elif x and x==account(d["url"]):
        xcheck="主页一致"
        note("homepage","仅主页有 X")
    elif twitter:
        xcheck="账号不同" if x else "库内可补"
        hints.append("X "+xcheck)
    else:
        xcheck="对应记录未列出"
        note("missing","库内缺 X")
    pix=compare(r["Pixiv"],d["pixivURL"])
    home=compare(r["主页"],d["url"])
    if pix=="库内可补":
        note("pix","可补 Pixiv")
    if any(re.match(r"^(?:https?://)?[^/]+@",s) for s in (r["主页"],d["url"])):
        home="格式异常"
        note("bad","主页疑为邮箱")
    if account(r["备注"]) and account(r["备注"])!=x:
        note("memo","备注与 X 账号不同")
    others=[]
    for peer in index["c",name(circle)]:
        if peer["c"]!=circle:
            continue
        for other in peer["ids"]:
            if other in members:
                continue
            otherx=account(db.execute("SELECT twitterURL FROM ComiketCircleExtend WHERE comiketNo=109 AND WCId=?",(other,)).fetchone()[0])
            relation="无 X" if not otherx else "同 X" if x==otherx else "X 不同"
            others.append(f'{place(peer,other)} ({peer["a"] or "？"}，{relation}，{other})')
    if others:
        note("other","另有同名记录")
    if d["bookName"]:
        tags.append("book")
    if d["description"]:
        tags.append("desc")
    if len(members)>1:
        tags.append("ab")
        if wc!=members[0]:
            hints.append("链接指向 b 位")
    if hints:
        tags.insert(0,"note")
    tags.sort(key="note author pix missing homepage bad memo other book desc ab".split().index)
    ids=SEP.join(str(p["id"]) for p in parts)
    positions=SEP.join(str(p["cutIndex"]) for p in parts)
    pics={k:place(g,v)+" · "+v for v,k in cuts}
    row={"序号":n,"核对提示":" · ".join(hints),**r,
         "详情WCId":wc,"链接定位":place(g,wc) if g else "","对应WCId（按摊位顺序）":SEP.join(members),
         "库内id（按摊位顺序）":ids,"库内摊位":booth,"库内社团":circle,"库内作者":author,
         "作者核对":acheck,"合并核对（空署名用？）":merged,"X核对":xcheck,"库内twitterURL":d["twitterURL"],
         "Pixiv核对":pix,"库内Pixiv":d["pixivURL"],"主页核对":home,"库内主页":d["url"],
         "日期":f'2026-12-{28+g["day"]}' if g else "","展馆":halls.get(d["hallId"],""),
         "区域":d["area"],"地图":d["mapName"],"坐标X":d["xpos"],"坐标Y":d["ypos"],
         "高清X":d["xpos2"],"高清Y":d["ypos2"],"场刊页":d["pageNo"],"图位":positions,
         "分类代码":d["genreCode"],"分类":d["genre"],"社团读音":d["circleKana"],"书名":d["bookName"],
         "简介":d["description"],"库内详情":d["circlems"],"社团门户":d["CirclemsPortalURL"],
         "其他同名记录（未合并）":SEP.join(others),"图像记录数":len(cuts),"不同图像数":len(pics)}
    pictures=""
    for key,label in pics.items():
        title="a / b 同图" if len(cuts)>len(pics) else h(label)
        pictures+=f'<figure><img loading="lazy" width="211" height="300" src="{assets[key]}" alt="{title}"><figcaption>{title}</figcaption></figure>'
    values=[("摊位",booth),("社团",circle),("作者",author),("X",d["twitterURL"]),("Pixiv",d["pixivURL"]),("主页",d["url"]),("社团详情",d["circlems"])]
    cells="".join(f'<tr><td>{k}</td><td>{link(r[k])}</td><td>{link(v)}</td></tr>' for k,v in values)
    extra="".join(f'<p><b>{k}</b>　{link(row[k])}</p>' for k in ("合并","备注","颜色","Melonbooks","BOOTH","其他同名记录（未合并）") if row[k])
    book=f'<p><strong>书名</strong>　{h(row["书名"])}</p>' if row["书名"] else ""
    desc=f'<p>{h(row["简介"])}</p>' if row["简介"] else ""
    v={k:h(str(val)) for k,val in row.items()}
    html=f'''<details class="record" data-tags="{" ".join(tags)}" data-day="{v["摊位"][:1]}">
 <summary class="line"><b>{v["摊位"]}</b><span>{v["社团"]}</span><i>{v["作者"]}</i><i>{v["展馆"]} · {h(wc)}</i><em>{v["核对提示"] or "<strong>已核对</strong>"}</em></summary>
 <div class="body"><div><div class="pics">{pictures}</div>
 <p>{v["日期"]}　{v["区域"]}　{v["地图"]}<br>地图坐标 ({v["坐标X"]}, {v["坐标Y"]})<br>第 {v["场刊页"]} 页　图位 {positions}<br>{v["分类代码"]}　{v["分类"]}</p>
 <p>读音　{v["社团读音"]}</p>{book}{desc}</div><div><p>链接定位 <b>{v["链接定位"]}</b>　对应 WCId {v["对应WCId（按摊位顺序）"]}<br>库内 id　{ids}</p>
 <table><tr><th>字段</th><th>CSV</th><th>数据库</th></tr>{cells}</table><p>社团门户　{link(row["社团门户"])}</p>{extra}</div></div></details>'''
    return row,html


def summary(rows,db,pic):
    total=len(rows)
    linked=sum(bool(z["链接定位"]) for z in rows if "重复 WCId" not in z["核对提示"])
    counts=Counter(z["日期"] for z in rows)
    doubles=sum(z["库内摊位"].endswith("ab") for z in rows)
    days="　·　".join(f'12 月 {d} 日 {counts[f"2026-12-{d}"]} 条' for d in (29,30,31))
    def tally(key):
        return "，".join(f"{k} {n} 条" for k,n in Counter(z[key] for z in rows).items())
    def present(key):
        return sum(bool(z[key]) for z in rows)
    def match(key):
        return sum(z[key]==z["库内"+key] for z in rows)
    fields=[
        ("社团详情","WCId / circlems",f"{linked} 条唯一命中。按公开编号关联。"),
        ("摊位","day、blockId、spaceNo、spaceNoSub",f'{match("摊位")} 条一致。0 表示 a，1 表示 b。'),
        ("社团","circleName",f'{match("社团")} 条逐字一致，{present("其他同名记录（未合并）")} 条另有同名记录。'),
        ("作者","penName",tally("作者核对")),("合并","拼接摊位、社团、作者",tally("合并核对（空署名用？）")),
        ("X","twitterURL、url",tally("X核对")),("Pixiv","pixivURL",tally("Pixiv核对")),("主页","url",tally("主页核对")),
        ("备注、颜色","memo、CSV 标记",f'{present("备注")} 条备注，{present("颜色")} 条颜色，保留 CSV 原值。'),
        ("Melonbooks、BOOTH","无专栏",f'{present("Melonbooks")} 个 Melonbooks、{present("BOOTH")} 个 BOOTH 非空值。')]
    table="".join(f'<tr><td>{a}</td><td>{b}</td><td>{c}</td></tr>' for a,b,c in fields)
    tables={t:db.execute(f'SELECT count(*) FROM {t}').fetchone()[0] for t in TABLES}
    structure="".join(f'<tr><td>{t}</td><td>{n:,}</td><td>{TABLES[t]}</td></tr>' for t,n in tables.items())
    names=db.execute("SELECT count(DISTINCT circleName) FROM ComiketCircleWC WHERE comiketNo=109").fetchone()[0]
    cols=["penName","twitterURL","description","pixivURL","url","mailAddr","bookName"]
    sums=db.execute("SELECT "+",".join(f"sum(length({k})>0)" for k in cols)+" FROM ComiketCircleWC JOIN ComiketCircleExtend USING(comiketNo,id) WHERE comiketNo=109").fetchone()
    coverage="、".join(f"{k} {n:,} 条" for k,n in zip(["笔名","X","简介","Pixiv","主页","邮箱","书名"],sums))
    images="未提供图库，本次仅核对主库。"
    if pic:
        n,common=pic.execute("SELECT count(*),(SELECT count(*) FROM ComiketCommonImage) FROM ComiketCircleImage").fetchone()
        verified=sum(z["图像记录数"] for z in rows)
        shown=sum(z["不同图像数"] for z in rows)
        images=f'<b>ComiketCircleImage</b> 包含 {n:,} 条场刊图。<b>ComiketCommonImage</b> 包含 {common} 张公共图。</p><p>本次 {verified} 张图通过 WCId、大小、MD5、解码和尺寸校验。每摊相同图合并展示，共 {shown} 张。'
    clues="　".join(h(z["摊位"]+" "+z["备注"]) for z in rows if z["作者核对"]=="CSV 问号，库内空白")
    return f'''<p><b>{linked} / {total} 条</b>详情编号唯一命中。{doubles} 个双摊位，共对应 {sum(bool(z["链接定位"]) for z in rows)+doubles} 条场刊记录。</p>
<p>{days}</p></header>
<details class="summary" open><summary>CSV 的 12 列能从数据库还原多少？</summary>
<section><table><thead><tr><th>CSV 字段</th><th>对应字段</th><th>核对结果</th></tr></thead><tbody>{table}</tbody></table></section>
<p><b>未知署名</b>　{clues or "无"}。备注仅作线索。</p></details>
<details class="summary"><summary>数据库结构、有效字段与匹配依据</summary>
<p>SQLite 只读核对。主库有 {tables["ComiketCircleWC"]:,} 条分摊位记录，涉及 {names:,} 种社团名。同名可能来自不同社团。</p>
<h2>主库 · webcatalog109.db</h2><section><table><tr><th>表</th><th>行数</th><th>用途</th></tr>{structure}</table></section>
<p>主库非空字段　{coverage}。</p><p>本次 CSV 对应 {present("简介")} 条简介、{present("书名")} 条书名。场刊书名不能用于判定有无新刊。</p>
<h2>图库 · webcatalog109Image1.db</h2><p>{images}</p>
<h2>如何复核</h2><ol><li>按社团详情中的 WCId 定位，再用 (comiketNo, id) 关联主库和图库。</li>
<li>按日期、展区、区块、桌号和侧别重建摊位。仅 CSV 指定 ab 且同桌、同名、同作者时合并，单侧按 WCId 定位。</li>
<li>其他同名记录单列，不凭相邻编号推断另一侧。</li><li>对照 twitterURL 与主页账号，忽略域名和大小写差异。未联网检查链接时效。</li></ol></details>
<h2>逐条核对</h2><p class="muted">点击社团展开原值、场刊图和简介。提示包含信息缺失、同名和匹配差异。 <a href="逐条核对.tsv">逐条核对 TSV</a></p>'''


def render(root,source,entries,db,pic,assets,index,query,halls):
    folder=root/"C109_04_场刊数据库与CSV核对"
    folder.mkdir(exist_ok=True)
    rows,cards=zip(*(record(i,e,db,assets,index,query,halls) for i,e in enumerate(entries,1)))
    template=(Path(__file__).resolve().parents[1]/"assets/audit.html").read_text("utf8")
    foot="来源　"+h(source.name)+"　·　webcatalog109.db"+("　·　webcatalog109Image1.db" if pic else "")+"<br>本地离线核对。访问外部链接需要联网。"
    values=dict(SUMMARY=summary(rows,db,pic),ROWS="\n".join(cards),COUNT=f"{len(rows)} / {len(rows)}",FOOT=foot)
    page=re.sub(r'@@(\w+)@@',lambda m:values[m[1]],template)
    tmp=folder/"逐条核对.tsv.part"
    tmp.write_bytes(tsv(rows).encode("utf8"))
    tmp.replace(folder/"逐条核对.tsv")
    return folder/"数据库分析与核对.html",page
