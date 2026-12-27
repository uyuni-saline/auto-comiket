"""Offline, isolated checks. All data and generated pictures are synthetic."""
import os
import sys
import csv
import json
import sqlite3
import tempfile
from pathlib import Path
from unittest.mock import patch
from PIL import Image

HERE=Path(__file__).resolve().parent
sys.path[:0]=[str(HERE/"xbook"),str(HERE/"melon")]


def test(root):
    (root/'webcatalog109.db').touch()
    import catalog as cat
    import update, covers, crossday as x, library, days
    assert all(days.days(v)=={i} for i,values in enumerate(
        (["火","12/29","1日目"],["水","12月30日","二日目"],["木","12.31","3日目"]),1) for v in values)
    assert not days.side_conflict("ab","a")
    assert not days.days("木製 水着 夏木洋")
    csvfile=root/"Comike_Info_2026-12-01_00-00-00.csv"
    url="https://www.melonbooks.co.jp/circle/index.php?circle_id=111"
    row=dict(合并="火東ア01a [Sample (Test)]",摊位="火東ア01a",社团="Sample",作者="Test",备注="",颜色="color-1",社团详情="https://classic-webcatalog.circle.ms/Circle/101",Pixiv="",X="https://x.com/example",主页="",Melonbooks=url,BOOTH="")
    with csvfile.open("w",encoding="utf-8-sig",newline="") as f:
        w=csv.DictWriter(f,fieldnames=list(row))
        w.writeheader()
        w.writerow(row)
    (root/"bookmarks_2026_12_01.html").write_text(f'<DL><DT><H3>测试分类</H3><DL><DT><A HREF="{url}">Sample</A></DL></DL>',"utf8")
    db=sqlite3.connect(root/"webcatalog109.db")
    db.executescript("""
    CREATE TABLE ComiketDateWC (comiketNo,id,year,month,day);
    INSERT INTO ComiketDateWC VALUES (109,1,2026,12,29),(109,2,2026,12,30),(109,3,2026,12,31);
    CREATE TABLE ComiketCircleWC (comiketNo,id,day,blockId,spaceNo,spaceNoSub,circleName,penName);
    INSERT INTO ComiketCircleWC VALUES (109,1,1,1,1,0,'Sample','Test'),(109,2,2,1,2,1,'Sample','Test');
    CREATE TABLE ComiketCircleExtend(comiketNo,id,WCId INTEGER,twitterURL);
    INSERT INTO ComiketCircleExtend VALUES (109,1,101,''),(109,2,102,'');
    CREATE TABLE ComiketBlockWC(comiketNo,id,areaId,name);
    INSERT INTO ComiketBlockWC VALUES(109,1,1,'ア');
    CREATE TABLE ComiketAreaWC(comiketNo,id,simpleName);
    INSERT INTO ComiketAreaWC VALUES (109,1,'東');
    """)
    db.close()
    x.run(False)
    assert not (root/"C109_品书收集进度.html").exists()
    table=x.ROOT/"记录/当前表"
    assert x.read(table/"跨日同名警告.tsv")[0]["其他摊位"]=="水東ア02b"
    visits=root/"visits.json"
    visits.write_text(json.dumps({"101":{"主页状态":"已读取","主页检查时间_日本时间":"2026-12-10 12:00"}}),"utf8")
    os.environ["COMIKET_ROUND"]="1"
    os.environ["COMIKET_VISITS"]=str(visits)
    x.run(True,[])
    cache=x.ROOT/"记录/品书收件"
    cache.mkdir(exist_ok=True)
    sample=[]
    ocr={}
    for n,(color,txt) in enumerate([("red",["1日目","東ア01a","¥500"]),("green",["地図"]),("blue",["2日目","水東ア02b","¥1000"])],1):
        f=cache/f"demo{n}.orig"
        Image.new("RGB",(160,200),color).save(f,"PNG")
        ocr[library.sha(f)]=txt
        sample.append({"WCId":"101","推文链接":"https://x.com/example/status/100","帖内图序":n,"X原图地址":f"https://pbs.twimg.com/media/demo{n}?format=png&name=orig","发帖日期_日本时间":"2026-12-10","说明":"示例"})
    with patch.object(library,"ocr_batch",side_effect=lambda z:{k:ocr[k] for k in z}),patch.object(library,"urlopen",side_effect=AssertionError("unexpected network")):
        for i in range(2):
            x.run(True,sample)
            assert sorted(v["品书子类"] for v in x.read(table/"原图明细.tsv"))==["主要","辅助"]
            assert len(x.read(table/"品书回收记录.tsv"))==1
            rec=x.read(table/"逐摊核查.tsv")[0]
            assert rec["主页状态"]=="已读取" and int(rec["新增品书图"])==(2 if not i else 0)
    from io import BytesIO
    raw=BytesIO()
    Image.new("RGB",(160,200),"blue").save(raw,"JPEG")
    items={}
    details={}
    for i,title in enumerate(["C109 Test","C109 Test 特典","C109 過去作まとめ買い","C109 pending"],start=1):
        k=str(9900000+i)
        link="https://www.melonbooks.co.jp/detail/detail.php?product_id="+k
        items[k]=dict(url=link,title=title,line=title)
        details[link]=dict(rawTitle=title,url=link,info={"サークル名":"Sample","作家名":"Test","作品種別":"同人誌","ジャンル":"Illustration"},refids=["111"],release="",event="C109",cover="https://melonbooks.akamaized.net/resize_image.php?image="+("test.jpg" if i!=4 else ""),date="2026/12/29",clues=[],time=cat.stamp())
    page=dict(url=url,name="Sample",state="R18 ON",sort="默认",total="作品数:4",items=items,time=cat.stamp())
    with patch.object(cat,"prepare"),patch.object(cat,"full",return_value=page),patch.object(cat,"detail",side_effect=lambda u,r:details[u]) as refresh,patch.object(covers,"fetch",return_value=raw.getvalue()) as download:
        update.run_update([cat.CSV,cat.BOOK])
        assert download.call_count==1 and refresh.call_count==3
        for base in [cat.CSV,cat.BOOK]:
            summary=update.metadata(base,"summary")
            assert [summary[k] for k in ("products","covers","removed","filtered","pending")]==[2,1,1,1,1]
        progress=root/"C109_品书收集进度.html"
        saved=progress.read_bytes()
        data=json.loads(progress.read_text("utf8").split('type="application/json">')[1].split("</script>")[0])
        result=data["rows"][0]
        assert result["main"]==1 and len(result["photos"])==3 and len(result["products"])==3
        assert result["access"]=="已读取" and len(data["icons"])==6 and len(data["pics"])==3
        assert len({v["url"] for v in result["products"]})==3
        assert len({v["img"] for v in result["products"] if v["img"]})==1
        assert x.read(table/"品书收集进度.tsv")[0]["主页状态"]=="已读取"
        assert not list(x.ROOT.glob("*.tsv"))
        assert len(list((x.ROOT/"记录/巡查批次表").glob("*.tsv")))==6
        update.run_update([cat.CSV,cat.BOOK],replay=True)
        assert progress.read_bytes()==saved
        assert download.call_count==1
    print("PASS · X 空库、跨日、回收、复用、分类、两库排重、待封面、合购过滤和离线回放")


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("请开启 Python 断言")
    old=Path.cwd()
    with tempfile.TemporaryDirectory() as temp:
        try:
            os.chdir(temp)
            test(Path.cwd())
        finally:
            os.chdir(old)
