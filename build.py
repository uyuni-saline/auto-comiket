"""Create a deterministic public release and test the extracted copy offline."""
import csv
import hashlib
import io
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
NAME = "auto-comiket-public.zip"
# Only these paths can be shipped. Runtime data lives outside the repository.
CORE = """SKILL.md agents/openai.yaml requirements.txt requirements-ocr.txt
assets/audit.html assets/map.html assets/report.html assets/screen.html assets/schema.json
references/Melonbooks巡查.md references/X品书巡查.md references/运行与迁移.md
scripts/comiket.py scripts/audit.py scripts/venue.py scripts/selftest.py scripts/melon-archive.user.js
scripts/melon/catalog.py scripts/melon/covers.py scripts/melon/name.cjs scripts/melon/report.py
scripts/melon/template.html scripts/melon/update.py
scripts/xbook/crossday.py scripts/xbook/days.py scripts/xbook/library.py scripts/xbook/portable.py
scripts/xbook/progress.html scripts/xbook/progress.js scripts/xbook/progress_page.py
scripts/xbook/recognize.py scripts/xbook/reports.py
scripts/xbook/图标/booth-icon.png scripts/xbook/图标/img_icon_circle_on.png
scripts/xbook/图标/img_icon_myhome_on.png scripts/xbook/图标/img_icon_pixiv_on.png
scripts/xbook/图标/img_icon_twitter_on.png scripts/xbook/图标/melonbooks-icon.png""".split()
DOCS = "README.md README.ja.md NOTICE.md LICENSE".split()
DEV = """.gitignore .gitattributes build.py tests/test_release.py
.github/workflows/test.yml .github/workflows/release.yml""".split()


def samples():
    """Entirely fictional fixtures for examples and check. Never import a user export."""
    fields = "合并 摊位 社团 作者 备注 颜色 社团详情 Pixiv X 主页 Melonbooks BOOTH".split()
    rows = []
    bookmarks = ['<!DOCTYPE NETSCAPE-Bookmark-file-1>', '<meta charset="utf-8">',
                 '<title>Offline demo</title>', '<DL><DT><H3>Offline demo</H3><DL>']
    for i, booth in enumerate(["火東ア01a", "水東ア02b", "木西あ03ab"], 1):
        circle, author = f"Demo Circle {i}", f"Demo Artist {i}"
        link = f"https://www.melonbooks.co.jp/circle/index.php?circle_id=00000{i}"
        rows.append([f"{booth} [{circle} ({author})]", booth, circle, author,
                     "OFFLINE_DEMO", f"color-{i}", f"https://classic-webcatalog.circle.ms/Circle/{100+i}",
                     "", "", "", link, ""])
        if i > 1:
            bookmarks.append(f'<DT><H3>Demo {i}</H3><DL><DT><A HREF="{link}">{circle}</A></DL>')
    bookmarks.append("</DL></DL>")
    out = {"assets/input/bookmarks_2000_01_02.html": ("\n".join(bookmarks)+"\n").encode()}
    for day, selection in [(1,rows[:2]), (2,rows[1:])]:
        buf = io.StringIO(newline="")
        csv.writer(buf,lineterminator="\n").writerows([fields,*selection])
        out[f"assets/input/Comike_Info_2000-01-0{day}_00-00-00.csv"] = buf.getvalue().encode("utf-8-sig")
    return out


RELEASE = sorted([*CORE,*DOCS,*samples()])
REPO = sorted([*RELEASE,*DEV])
FORBIDDEN = re.compile(
    r"(?i)(?:[a-z]:[\\/]users[\\/]|/(?:home|Users)/[^/\s]+/|"
    r"-----BEGIN (?:\w+ )?PRIVATE KEY-----|gh[pousr]_[\w]{22,}|github_pat_[\w]{20,}|"
    r"bearer\s+[\w.-]{20,}|(?:auth_token|ct0|sessionid)\s*=\s*[\w%.-]{12,}|"
    r"/Circle/\d{7,}|/status/\d{12,}|data:image/[^;,]+;base64,[A-Za-z0-9+/]{256,})"
)


def check(root):
    fixtures = samples()
    for rel in REPO:
        path = root/rel
        if path.resolve()!=path or not path.is_file():
            raise ValueError(f"Missing or linked path: {rel}")
        raw = path.read_bytes()
        if rel in fixtures and raw != fixtures[rel]:
            raise ValueError(f"Unexpected fixture: {rel}")
        if rel.endswith(".png"):
            if not raw.startswith(b"\x89PNG\r\n\x1a\n") or len(raw)>8192:
                raise ValueError(f"Unexpected icon: {rel}")
        elif FORBIDDEN.search(raw.decode("utf-8-sig")):
            raise ValueError(f"Possible private content: {rel}")


def main():
    if not __debug__:
        raise RuntimeError("Tests require Python assertions")
    check(ROOT)
    if (ROOT/".git").exists():
        tracked=subprocess.check_output(["git","ls-files","-z"],cwd=ROOT)
        names=set(tracked.decode("utf8").strip("\0").split("\0"))
        if names and names!={""} and names!=set(REPO):
            raise ValueError("Check Git manifest: "+repr(names^set(REPO)))
    dest = ROOT/"dist"
    dest.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest) as folder:
        stage = Path(folder)
        archive = stage/NAME
        with zipfile.ZipFile(archive,"w") as z:
            for rel in RELEASE:
                info = zipfile.ZipInfo("auto-comiket/"+rel)
                info.create_system = 3
                info.external_attr = 0o100644 << 16
                z.writestr(info,(ROOT/rel).read_bytes(),compress_type=zipfile.ZIP_DEFLATED,compresslevel=9)
        with zipfile.ZipFile(archive) as z:
            assert z.testzip() is None
            assert z.namelist()==["auto-comiket/"+f for f in RELEASE]
            z.extractall(stage)
        subprocess.run([sys.executable,"-B","-X","utf8",str(ROOT/"tests/test_release.py"),
                        str(stage/"auto-comiket")],cwd=stage,check=True)
        digest = hashlib.sha256(archive.read_bytes()).hexdigest()
        checksum = stage/(NAME+".sha256")
        checksum.write_text(f"{digest}  {NAME}\n",encoding="ascii",newline="\n")
        archive.replace(dest/NAME)
        checksum.replace(dest/checksum.name)
        print("PASS",NAME,len(RELEASE),"files",digest)


if __name__=="__main__":
    main()
