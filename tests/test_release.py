"""No real catalogs, credentials, websites, OCR models or archive snapshots required."""
import hashlib
import io
import json
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlsplit, unquote

from bs4 import BeautifulSoup
from PIL import Image


def fixture(root):
    # Extend the two fictional cross-day rows created by the runtime self-test.
    with sqlite3.connect(root/"webcatalog109.db") as db:
        db.executescript("""
        ALTER TABLE ComiketAreaWC ADD COLUMN name TEXT DEFAULT 'Demo area';
        ALTER TABLE ComiketCircleExtend ADD COLUMN CirclemsPortalURL TEXT DEFAULT '';
        ALTER TABLE ComiketCircleExtend ADD COLUMN pixivURL TEXT DEFAULT '';
        ALTER TABLE ComiketCircleWC ADD COLUMN genreId INTEGER DEFAULT 1;
        ALTER TABLE ComiketCircleWC ADD COLUMN cutIndex INTEGER DEFAULT 1;
        ALTER TABLE ComiketCircleWC ADD COLUMN pageNo INTEGER DEFAULT 1;
        ALTER TABLE ComiketCircleWC ADD COLUMN circleKana TEXT DEFAULT 'Demo';
        ALTER TABLE ComiketCircleWC ADD COLUMN bookName TEXT DEFAULT 'Test book';
        ALTER TABLE ComiketCircleWC ADD COLUMN description TEXT DEFAULT 'Synthetic fixture';
        ALTER TABLE ComiketCircleWC ADD COLUMN url TEXT DEFAULT '';
        ALTER TABLE ComiketCircleWC ADD COLUMN mailAddr TEXT DEFAULT '';
        ALTER TABLE ComiketCircleWC ADD COLUMN circlems TEXT DEFAULT '';
        CREATE TABLE ComiketGenreWC(comiketNo,id,name,code);
        INSERT INTO ComiketGenreWC VALUES(109,1,'Demo',1);
        CREATE TABLE ComiketLayoutWC(comiketNo,blockId,spaceNo,mapId,hallId,xpos,ypos,xpos2,ypos2);
        INSERT INTO ComiketLayoutWC VALUES(109,1,1,1,2,32,32,64,64),(109,1,2,1,2,64,64,128,128);
        CREATE TABLE ComiketMapWC(comiketNo,id,name,filename);
        INSERT INTO ComiketMapWC VALUES(109,1,'Demo','E123');
        CREATE TABLE ComiketInfoWC(comiketNo);
        CREATE TABLE ComiketMappingWC(comiketNo);
        CREATE TABLE ComiketFloorWC(comiketNo);
        """)
    db.close()

    def png(w,h,color):
        stream=io.BytesIO()
        Image.new("RGB",(w,h),color).save(stream,"PNG")
        raw=stream.getvalue()
        return w,h,len(raw),hashlib.md5(raw,usedforsecurity=False).digest(),raw

    with sqlite3.connect(root/"webcatalog109Image1.db") as db:
        db.executescript("""
        CREATE TABLE ComiketCommonImage(comiketNo,name,width,height,size,md5,image);
        CREATE TABLE ComiketCircleImage(comiketNo,id,WCId INTEGER,width,height,size,md5,cutImage);
        """)
        for d in "123":
            for area in ("E123","E7","W12","S12"):
                db.execute("INSERT INTO ComiketCommonImage VALUES(109,?,?,?,?,?,?)",
                           ("LWMP"+d+area,*png(320,320,"white")))
        db.execute("INSERT INTO ComiketCircleImage VALUES(109,1,101,?,?,?,?,?)",png(211,300,"purple"))
    db.close()


def test(pkg):
    sys.path.insert(0,str(pkg/"scripts"))
    import selftest
    old=Path.cwd()
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp).resolve()
        demo=root/"example"
        work=root/"offline sample"
        work.mkdir()

        def run(folder,*args):
            subprocess.run([sys.executable,"-B","-X","utf8",str(pkg/"scripts/comiket.py"),
                            "--root",str(folder),*args],cwd=root,check=True)

        run(demo,"examples")
        checked=subprocess.run([sys.executable,"-B","-X","utf8",str(pkg/"scripts/comiket.py"),
                                "--root",str(demo),"check"],cwd=root,check=True,
                               stdout=subprocess.PIPE,encoding="utf8").stdout
        assert "Comike_Info_2000-01-02_" in checked and checked.count("2 个社团链接")==2
        assert "bookmarks_2000_01_02.html" in checked
        assert len(list(demo.iterdir()))==3
        try:
            os.chdir(work)
            selftest.test(work)
        finally:
            os.chdir(old)
        fixture(work)
        for command in ("audit","map","progress"):
            run(work,command)
        pages={p.name:p for p in work.glob("C109_0*/*.html")}
        pages.update({p.name:p for p in work.glob("C109_*.html")})
        assert set(pages)=={"数据库分析与核对.html","C109_会场地图.html","C109_品书收集进度.html",
                            "核查记录.html","跨日同名警告.html","品书摊位筛查.html",
                            "Melonbooks日志.html","Melonbooks书签巡查.html"}
        for name,f in pages.items():
            text=f.read_text("utf8")
            assert not re.search(r"@@[A-Z]+@@|__SCRIPT__|__DATA__",text),name
            dom=BeautifulSoup(text,"lxml")
            assert dom.select_one("style") and dom.select_one("script"),name
            for el in dom.select("a[href],img[src],img[data-src]"):
                url=urlsplit(el.get("href") or el.get("src") or el.get("data-src",""))
                if not url.scheme and url.path:
                    target=(f.parent/unquote(url.path)).resolve()
                    assert target.is_relative_to(work) and target.is_file(),(name,url.path)
            if name=="数据库分析与核对.html":
                assert len(dom.select("details.record"))==1 and dom.select_one(".pics img")["src"].startswith("data:")
            if name=="C109_会场地图.html":
                data=json.loads(dom.select_one("#data").string)
                assert len(data["maps"])==12 and data["items"][0]["x"]==84
            if name=="C109_品书收集进度.html":
                data=json.loads(dom.select_one("#data").string)
                assert data["pics"]["101"].startswith("data:image/")
                assert data["rows"][0]["main"]==1 and len(data["rows"][0]["products"])==3
        print("PASS: eight standalone reports and local links")


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("Tests require assertions")
    test(Path(sys.argv[1]).resolve() if len(sys.argv)>1 else Path(__file__).resolve().parents[1])
