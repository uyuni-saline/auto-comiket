"""将整理后的元数据和原有 X 巡查页面合并，保留历史来源、说明和其他商品。"""
from collections import Counter, defaultdict
from html import escape as esc
from pathlib import Path
from urllib.parse import quote,unquote
import re
from crossday import read, tsv
import os
import portable
from library import NAME, PATH, POST, HASH, RECYCLE, existing

def group(rows,key):
    out=defaultdict(list)
    for row in rows:
        out[row[key]].append(row)
    return out


def join(items):
    return " | ".join(dict.fromkeys(i for i in items if i))


def screening(root,ocr,recycled,lines,paths):
    src=portable.page_source(root,"品书摊位筛查.html","screen.html")
    old={int(re.search('id="i([0-9]+)"',s)[1]):s for s in re.findall(r"<article\b.*?</article>",src,re.S)}
    counts=Counter(z["日别核查"] for z in ocr)
    cats=["参展日不同","摊位不一致","仅侧别简写或省略","未检出摊位号","同图多日含目标日","摊位匹配","摊位差异已确认"]
    cards=[]
    nums=Counter()
    for z in sorted(ocr,key=lambda z:cats.index(z["筛查结果"])):
        k=cats.index(z["筛查结果"])
        nums[str(k)]+=1
        n=int(z["序号"])
        link=quote(z[PATH])
        # 校读改变筛查结论、日别或摊位时，旧卡片及筛选属性也需要更新。
        cached=old.get(n,"")
        if (esc(z["文件名"]) in cached and f'data-k="{k}"' in cached
                and f'data-day="{z["日别核查"]}"' in cached
                and all(esc(z[key] or "未检出") in cached
                        for key in ("图内摊位（校读）","图内日期","核对方式"))):
            card=old[n]
            for prev,dest in paths.items():
                if prev!=dest:
                    card=card.replace(quote(prev),quote(dest))
            card=re.sub(r"(#\d+ · )(主要|辅助)",lambda m:m[1]+z["品书子类"],card)
        else:
            card=(f'<article data-k="{k}" data-day="{z["日别核查"]}" id="i{n}"><div class="head">'
                  f'<b>{z["筛查结果"]}</b><a href="{link}" target="_blank">{esc(z["文件名"])}</a>'
                  f'<small>#{n:03} · {z["品书子类"]} · {esc(z["核对方式"])}</small></div><div class="info">')
            for kname in ("文件名摊位","文件名日期","图内摊位（校读）","图内日期","日别核查"):
                card+=f'<div><span>{kname}</span><b>{esc(z[kname] or "未检出")}</b></div>'
            card+='</div>'
            if z[POST]:
                card+=f'<a target="_blank" rel="noopener" href="{esc(z[POST])}">查看原帖 ↗</a>'
            else:
                card+='<small>本地补录 · 无原帖链接</small>'
            card+=f'<details class="show"><summary>展开原图</summary><img class="preview" loading="lazy" data-src="{link}"></details>'
            card+='<details><summary>OCR 原文</summary><pre>'+esc('\n'.join(lines[z[HASH]]))+'</pre></details></article>'
        if k==6:
            card=re.sub(r'<!--confirmed-->.*?<!--/confirmed-->','',card,flags=re.S)
            note='<!--confirmed--><p>'+esc(z["说明"])+'</p><!--/confirmed-->'
            card=card.replace('</article>',note+'</article>')
        cards.append(card)
    nums.update({"unknown":counts["未检出日期"],"all":len(ocr),"review":nums["0"]+nums["1"]})
    header=src.split("</nav>")[0]
    if nums["6"] and 'data-mode="6"' not in header:
        anchor='<button type="button" data-mode="all">'
        header=header.replace(anchor,f'<button type="button" data-mode="6">{cats[6]} 0</button>'+anchor,1)
    header=re.sub(r'(<button [^>]*data-mode="(\w+)"[^>]*>[^<]*? )\d+',lambda m:m[1]+str(nums[m[2]]),header)
    header=re.sub(r"(<h1>品书摊位筛查</h1>\s*<p>).*?<br>",lambda m:m[1]+
        f'在库 {len(ocr)} 张，日期相符 {counts["参展日相符"]} 张，多日含目标日 {counts["多日含目标日"]} 张，'
        f'未检出日期 {counts["未检出日期"]} 张，参展日不同 {counts["参展日不同"]} 张。'
        f'<a href="{RECYCLE}">回收记录 {len(recycled)} 张</a>（不计入在库）。<br>',header,count=1,flags=re.S)
    header=re.sub("仅简写或省略侧别的 [0-9]+ 张图",f'仅简写或省略侧别的 {nums["2"]} 张图',header)
    header=header.replace("Windows 日语 OCR 与 PP-OCRv6 各识别一次","历史图沿用已校读结果，新图使用 PP-OCRv6")
    tools=src.split("</nav>",1)[1].split("<article",1)[0].split("</main>",1)[0]
    end=src[src.index("</main>"):]
    end=re.sub('let mode="(all|review)"','let mode="'+('review' if nums["review"] else 'all')+'"',end)
    return header+"</nav>"+tools+"".join(cards)+end


def section(items,added):
    first=items[0]
    flags=("added" if added else "prior")+" menu"
    if any(r["品书子类"]=="主要" for r in items):
        flags+=" haspri"
    if any(r["品书子类"]=="辅助" for r in items):
        flags+=" hasaux"
    title=esc(first["发帖日期_日本时间"][5:] or "原帖")
    s=f'<section class="{flags}">'
    if first[POST]:
        s+=f'<a target="_blank" rel="noopener noreferrer" href="{esc(first[POST])}">{title} · 品书 ↗</a>'
    else:
        s+='<b>本地补录 · 品书</b>'
    if added:
        s+=' <mark>新增</mark>'
    s+=" "+esc(first["说明"])+'<div class="photos">'
    for r in items:
        css="primary" if r["品书子类"]=="主要" else "extra"
        url=quote(r[PATH])
        s+=(f'<a class="{css}" title="{esc(r["分类依据"])}" href="{url}" target="_blank" rel="noopener">'
            f'<img loading="lazy" alt="{esc(Path(r[PATH]).name)}" src="{url}"><span>{r["品书子类"]} · {r["尺寸"]}</span></a>')
    s+='</div>'
    for url in dict.fromkeys(u for r in items for u in r["归并来源帖"].split(" | ") if u):
        s+=f'<small class="merged">同版归并　<a href="{esc(url)}" target="_blank" rel="noopener">另一个来源帖 ↗</a></small>'
    return s+'</section>'


def refresh(root,targets,srcname,result,queue):
    outputs,move,menus,ocr,recycled,dups,added,lines,paths,live=result
    outputs["品书摊位筛查.html"]=screening(root,ocr,recycled,lines,paths)
    by_name=group(menus,NAME)
    all_by_name=group(live,NAME)
    bin_by_name=group(recycled,NAME)
    rows=read(root/"记录/当前表/逐摊核查.tsv")
    page=portable.page_source(root,"核查记录.html","report.html")
    page=re.sub('<!--day-check-->.*?<!--/day-check-->','',page,flags=re.S)
    raw=re.findall(r"<article\b.*?</article>",page,re.S)
    if len(raw)!=len(rows):
        raise ValueError("逐摊表与主报告条数不同")
    pairs={}
    for z,card in zip(rows,raw):
        if not card.split('<header><b>')[-1].startswith(z[NAME].split()[0]+' '):
            raise ValueError('核查页与清单顺序不符 '+z[NAME])
        pairs[z["WCId"]]=(z,card)
    # Comiket 色卡，与 comiket-automation 的 COMIKET_COLOR_SPECS 一致。
    palette={
        "color-1":"#F19857",  # 1-橙色
        "color-2":"#EB40F7",  # 2-品红色
        "color-3":"#FEF64E",  # 3-黄色
        "color-4":"#4FB157",  # 4-绿色
        "color-5":"#4BB3F9",  # 5-天蓝色
        "color-6":"#935898",  # 6-紫色
        "color-7":"#001DF6",  # 7-蓝色
        "color-8":"#72F94A",  # 8-亮绿色
        "color-9":"#EC381E",  # 9-红色
    }
    for wc,csv in targets.items():
        if wc not in pairs:
            z=dict.fromkeys(portable.header(root,"逐摊核查"),"")
            z.update({NAME:csv["合并"],"X主页":csv["X"],"WCId":wc,"主页状态":"未核实","结果":"主页未能核实","其他商品图数":"0","清单来源":"新增"})
            card=('<article data-state="" data-col="" data-access="未核实" data-m="0" data-g="0" data-nm="0" data-new="0">'
                  f'<header><b>{esc(csv["摊位"])} <span class="tag"></span></b><strong>{esc(csv["社团"])}</strong><span>{esc(csv["作者"])}</span>'
                  f'<div><a href="{esc(csv["X"]) if csv["X"].startswith(("https://","http://")) else "#"}" target="_blank" rel="noopener">X 主页 ↗</a></div></header><div><em></em></div></article>')
            pairs[wc]=z,card
    rows=[]
    cards=[]
    for wc in dict.fromkeys([*targets,*pairs]):
        z,card=pairs[wc]
        title=z[NAME]
        if wc in targets and targets[wc]["合并"]!=title:
            raise ValueError("同一 WCId 的摊位名变更，需核查历史归属 "+title)
        col=targets[wc]["颜色"] if wc in targets else "未标记"
        z["颜色"]=col
        if wc in queue:
            for field in ("目标参展日","跨日同名警告","图内参展日提示"):
                z[field]=queue[wc][field]
        z["序号"]=str(len(rows)+1)
        items=by_name[title]
        z["品书图数"]=str(len(items))
        main=sum(i["品书子类"]=="主要" for i in items)
        z["主要品书图数"]=str(main)
        z["辅助品书图数"]=str(len(items)-main)
        z["文件"]=join(v[PATH] for v in all_by_name[title])
        z["推文链接"]=join([*z["推文链接"].split(" | "),*(v[POST] for v in items)])
        if main:
            z["结果"]="品书"
        elif z["结果"]=="品书":
            z["结果"]="新刊与单品" if int(z["其他商品图数"] or 0) else "可见范围未见品书"
        if added or os.getenv("COMIKET_ROUND"):
            z["新增来源"]=""
            current=[v for v in items if v[PATH] in added]
            z["新增品书图"]=str(len(current))
            z["新增文件"]=join(v[PATH] for v in current)
            if current:
                z["本轮结果"]="新增品书"
                z["新增来源"]=join(v[POST]for v in current)
        for field in ("新增文件","12月22日_新增文件"):
            z[field]=join(paths.get(v,v) for v in z.get(field,"").split(" | ") if not paths.get(v,v).startswith("回收站/"))
        newpaths=set(z["新增文件"].split(" | "))
        count=sum(v[PATH] in newpaths for v in items)
        z["新增品书图"]=str(count)
        z["回收图片"]=join(v[PATH] for v in bin_by_name[title])
        card=re.sub(r'<section class="[^"]*\bmenu\b.*?</section>',"",card,flags=re.S)
        card=re.sub(r'<!--file-bin-->.*?<!--/file-bin-->',"",card,flags=re.S)
        card=re.sub(r'<span class="tag"[^>]*>.*?</span>',f'<span class="tag" style="--t:{palette.get(col,"#B7C1CC")}">{esc(col)}</span>',card,count=1)
        for key,value in [("col",col),("state",z["结果"]),("m",len(items)),("nm",count),("primary",main)]:
            if f'data-{key}="' in card:
                card=re.sub(f'data-{key}="[^"]*"',f'data-{key}="{esc(str(value))}"',card,count=1)
            else:
                card=card.replace('<article ',f'<article data-{key}="{esc(str(value))}" ',1)
        card=re.sub(r'<em>.*?</em>(?: <mark>新增品书 \d+ 张</mark>)?',f'<em>{esc(z["结果"])}</em>'+ (f' <mark>新增品书 {count} 张</mark>' if count else ''),card,count=1)
        if main:
            card=card.replace('</em>  可见范围未见品书','</em>')
        block=""
        for b in bin_by_name[title]:
            block+=f'<!--file-bin--><aside><a href="{quote(b[PATH])}" target="_blank">已回收 · 原帖图 {esc(b["帖内图序"])}</a>　{esc(b["分类依据"])}</aside><!--/file-bin-->'
        for group_items in group(items,POST).values():
            block+=section(group_items,any(v[PATH] in newpaths for v in group_items))
        cards.append(card.replace("</div></article>",block+"</div></article>"))
        rows.append(z)
    page=page[:page.index("<article" if raw else "<footer>")]+"".join(cards)+page[page.index("<footer>"):]
    page=portable.annotate(root,page,rows,result,targets)
    n=sum(int(v["主要品书图数"])>0 for v in rows if v["WCId"] in targets)
    missing=len(targets)-n
    total=sum(int(v["主要品书图数"])>0 for v in rows)
    nmain=sum(v["品书子类"]=="主要" for v in menus)
    na=len(menus)-nmain
    cnt=sum(int(v["新增品书图"])>0 for v in rows)
    current=[r for r in rows if r["WCId"] in targets]
    progress=[]
    for r in current:
        progress.append({**{k:r[k] for k in ("WCId","摊位社团作者","颜色","目标参展日")},
                         "收集状态":"已有主要品书" if int(r["主要品书图数"]) else "缺少主要品书",
                         **{k:r[k] for k in ("主要品书图数","辅助品书图数","X主页","主页状态","主页检查时间_日本时间","跨日同名警告")},
                         "品书文件":join(z[PATH] for z in by_name[r[NAME]])})
    outputs["记录/当前表/品书收集进度.tsv"]=tsv(progress)
    outputs["记录/当前表/缺少主要品书.tsv"]=tsv([r for r in progress if not int(r["主要品书图数"])],list(progress[0]))
    groups=[]
    for day,items in group(progress,"目标参展日").items():
        hits=sum(int(r["主要品书图数"])>0 for r in items)
        groups.append(f'{esc(day)}　{hits}/{len(items)}（缺 {len(items)-hits}）')
    head=(f'<div>最新清单 {len(targets)} 个摊位　<strong>{n} 个已有主要品书</strong>　{missing} 个仍缺主要品书　另保留 {len(rows)-len(targets)} 个未标记摊位</div>'
          f'<p><b>已收集 {n/len(targets):.1%}</b>　<a href="记录/当前表/品书收集进度.tsv">逐摊进度</a>　<a href="记录/当前表/缺少主要品书.tsv">缺少主要品书清单</a><br>{"　 · 　".join(sorted(groups))}</p>'
          f'<p>含历史共 {total} 个摊位有主要品书，品书 {len(menus)} 张（主要 {nmain} · 辅助 {na}） · 新刊与单品 {len(live)-len(menus)} 张　'
          f'<a href="{RECYCLE}">已回收 {len(recycled)} 张</a>　<a href="记录/当前表/品书近似保留.tsv">近似图复核</a></p>\n')
    page=re.sub('<div>最新清单 .*?(?=<a href="记录/当前表/品书分类明细.tsv")',lambda m:head,page,count=1,flags=re.S)
    for key,label in [('newmenu',f'新增品书 {cnt}'),('pri',f'主要 {nmain} 张'),('aux',f'辅助 {na} 张'),('missing',f'仍缺主要品书 {missing}')]:
        page=re.sub(f'<button value="{key}">.*?</button>',f'<button value="{key}">{label}</button>',page,count=1)
    page=page.replace("&&+d.m===0","&&+d.primary===0")
    colors=Counter(z["颜色"]for z in rows)
    options='<option value="">全部颜色</option>'+''.join(f'<option value="{esc(c)}">{esc(c)} · {colors[c]}</option>' for c in sorted(colors))
    page=re.sub('(<select [^>]*>).*?</select>',lambda m:m[1]+options+'</select>',page,count=1)
    page=re.sub('<footer>.*?</footer>',f'<footer>来源表　{esc(srcname)}　·　另保留 {len(rows)-len(targets)} 个历史摊位</footer>',page)
    page=page.replace('仍缺品书按是否存有品书图统计','仍缺品书按是否有目标日主要品书统计').replace('核查范围与例外','历史核查范围与例外' if '历史核查范围与例外' not in page else '核查范围与例外')
    page=re.sub("已归并 [0-9]+ 张低分辨率图",f"已归并 {len(dups)} 张低分辨率图",page)
    return page,rows
