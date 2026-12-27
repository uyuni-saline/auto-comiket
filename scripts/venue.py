"""Rebuild the audit and offline map locally from the two C109 catalog databases."""
import base64
import hashlib
import io
import json
import re
import sqlite3
from html import escape as esc
from pathlib import Path
from PIL import Image
from crossday import read, load_db, name, clean, csv_sources, DATABASE

HALL={2:"東１",3:"東２",4:"東３",6:"東７",8:"西２",9:"西１",12:"南２",13:"南１"}
QUERY="""SELECT c.*,e.WCId,e.CirclemsPortalURL,e.twitterURL,e.pixivURL, a.name area, g.name genre,
g.code genreCode,l.xpos,l.ypos,m.name mapName,
l.xpos2,l.ypos2,l.hallId,m.filename FROM ComiketCircleWC c
JOIN ComiketCircleExtend e USING (comiketNo,id)
JOIN ComiketBlockWC b ON b.comiketNo=c.comiketNo AND b.id=c.blockId
JOIN ComiketAreaWC a ON a.comiketNo=c.comiketNo AND a.id=b.areaId
JOIN ComiketLayoutWC l ON l.comiketNo=c.comiketNo AND l.blockId=c.blockId AND l.spaceNo=c.spaceNo
JOIN ComiketMapWC m ON m.comiketNo=l.comiketNo AND l.mapId=m.id
LEFT JOIN ComiketGenreWC g ON g.comiketNo=c.comiketNo AND g.id=c.genreId
WHERE e.WCId=? AND c.comiketNo=109"""


def connect(f):
    con=sqlite3.connect(f.as_uri()+"?mode=ro",uri=True)
    con.row_factory=sqlite3.Row
    return con


def generate(root,draw):
    files=csv_sources()[::-1]
    db=DATABASE/"webcatalog109.db"
    images=DATABASE/"webcatalog109Image1.db"
    if draw and not images.is_file():
        raise FileNotFoundError(images)
    circles,index=load_db(db)
    c=connect(db)
    pic=connect(images) if images.is_file() else None
    assets,maps,items,report,seen={},{},[],[],set()

    def embed(row,key):
        raw=row[key]
        if len(raw)!=row["size"] or hashlib.md5(raw,usedforsecurity=False).digest()!=row["md5"]:
            raise ValueError("图库长度或 MD5 不符")
        h=hashlib.sha256(raw).hexdigest()[:24]
        if h not in assets:
            with Image.open(io.BytesIO(raw)) as im:
                im.load()
                if im.size!=(row["width"],row["height"]):
                    raise ValueError("图库尺寸不符")
                assets[h]="data:"+Image.MIME[im.format]+";base64,"+base64.b64encode(raw).decode()
        return h

    if draw:
        for row in pic.execute("SELECT * FROM ComiketCommonImage WHERE comiketNo=109 AND name LIKE 'LWMP%'"):
            key=row["name"][4:]
            maps[key]=[row["width"],row["height"],embed(row,"image")]
        if set(maps)!={d+m for d in "123" for m in ("E123","E7","W12","S12")}:
            raise ValueError("请核实 3 天 4 馆高清底图")
    for source in files if draw else files[:1]:
        current=source==files[0]
        for line,r in enumerate(read(source),2):
            match=re.search(r"/Circle/(\d+)",r["社团详情"])
            wc=match[1] if match else ""
            group=circles.get(wc)
            errors=[]
            if not group:
                errors.append("未匹配 WCId")
            elif wc in seen:
                if not current:
                    continue
                errors.append("重复 WCId")
            seen.add(wc)
            label=r["摊位"]
            cuts=[]
            members=[]
            color=r["颜色"] if current else "未标记"
            detail=None
            if group:
                if clean(label) not in (clean(group["booth"]),clean(group["base"]+group["sides"][group["ids"].index(wc)])):
                    errors.append("摊位或侧别待核对")
                if name(r["社团"])!=name(group["c"]):
                    errors.append("社团名差异")
                if name(r["作者"])!=name(group["a"]):
                    errors.append("作者名差异")
                members=[v for v in group["ids"] if label.endswith("ab") or v==wc]
                detail=c.execute(QUERY,(wc,)).fetchone()
                if not detail:
                    errors.append("缺少布局")
                if pic:
                    for v in members:
                        main=c.execute("SELECT id FROM ComiketCircleExtend WHERE comiketNo=109 AND WCId=?",(v,)).fetchone()
                        row=pic.execute("SELECT * FROM ComiketCircleImage WHERE comiketNo=109 AND id=?",(main[0],)).fetchone()
                        if row is None or str(row["WCId"])!=v:
                            errors.append("图库关联异常 "+v)
                        else:
                            cuts.append((v,embed(row,"cutImage")))
            report.append((r,wc,group,members,detail,cuts,errors))
            if not draw:
                continue
            if not group or not detail or not cuts or "重复 WCId" in errors or clean(label).rstrip("ab")!=clean(group["base"]):
                raise ValueError(f"请先运行 audit 核实 {wc} {label} {errors}")
            d=detail
            key=str(d["day"])+d["filename"]
            px,py=d["xpos2"]+20,d["ypos2"]+20
            if not (0<=px<maps[key][0] and 0<=py<maps[key][1]):
                raise ValueError("坐标越界 "+wc)
            col=int(color.split("-")[-1]) if color.startswith("color-") else 0
            if col not in range(10):
                raise ValueError("请补充色卡 "+color)
            links={k:r.get(k,"") for k in ("X","Pixiv","主页","Melonbooks","BOOTH")}
            links.update(场刊详情=r["社团详情"],社团门户=d["CirclemsPortalURL"])
            items.append(dict(id=len(items),wc=int(wc),day=d["day"],map=d["filename"],x=px,y=py,col=col,
                booth=label,name=r["社团"] or d["circleName"],author=r["作者"] or d["penName"],kana=d["circleKana"],
                hall=HALL[d["hallId"]],area=d["area"],desc=d["description"],genre=d["genre"],book=d["bookName"],
                page=d["pageNo"],memo=r["备注"],pics=list(dict.fromkeys(key for _,key in cuts)),links=links))
    if not report:
        raise ValueError("CSV 无有效行")
    if not draw:
        from audit import render
        dest,text=render(root,files[0],report,c,pic,assets,index,QUERY,HALL)
    c.close()
    if pic:
        pic.close()
    if draw:
        data=json.dumps(dict(items=items,maps=maps,assets=assets),ensure_ascii=False,separators=(",",":")).replace("<",r"\u003c")
        active=sum(z["col"]!=0 for z in items)
        page=(Path(__file__).resolve().parents[1]/"assets/map.html").read_text("utf8")
        page=page.replace("@@N@@",str(len(items))).replace("@@SOURCE@@",esc(files[0].name)+f"<br>{active} 个标记 · {len(items)-active} 个未标记")
        dest=root/"C109_会场地图.html"
        text=page.replace("@@DATA@@",data)
    temp=dest.with_suffix(".html.part")
    temp.write_bytes(text.encode("utf8"))
    temp.replace(dest)
    print(dest,len(report),"条")
