"""X 品书的本地媒体索引、日别判断与归档。旧图按哈希沿用校读，不依赖图片顺序。"""
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from collections import defaultdict
from itertools import combinations
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from urllib.request import urlopen

import numpy as np
from PIL import Image
from days import WEEK, LABEL, days, clean, format_days, compare_day, side_conflict
from crossday import read, tsv
from portable import header

FOLDERS = {"主要":"品书_01_主要", "辅助":"品书_02_辅助", "回收":"回收站"}
RECYCLE = "记录/当前表/品书回收记录.tsv"
ALIAS = "记录/当前表/品书来源复用.tsv"
INDEX = "记录/当前表/品书媒体索引.tsv"
HASH = "SHA256"
PATH = "相对路径"
NAME = "摊位社团作者"
URL = "X原图地址"
POST = "推文链接"
ALIAS_FIELDS = [NAME,POST,"帖内图序",URL,HASH,PATH,"处理"]
DUP_FIELDS = "原文件 保留文件 原始尺寸 保留尺寸 原帖 保留版原帖 原图地址 原SHA256 保留SHA256 缩略图平均绝对差 归并理由".split()
MEDIA_FIELDS = ["媒体ID",URL,POST,"帖内图序","原SHA256","状态",PATH,HASH]


def sha(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()


def within(root, path):
    f = (root / path).resolve()
    if not f.is_relative_to(root.resolve()) or not path:
        raise ValueError(f"越界路径 {path}")
    return f


def media(url):
    u = urlsplit(url)
    m = re.fullmatch(r"/media/([\w-]+)(?:\.(jpg|png|jpeg|webp))?(?::\w+)?",u.path)
    if not m or u.netloc!="pbs.twimg.com" or u.scheme!="https":
        raise ValueError("无效 X 图片地址 "+url)
    fmt = parse_qs(u.query).get("format",[m[2] or "jpg"])[0].lower()
    if fmt not in ("jpg","png","jpeg","webp"):
        raise ValueError(fmt)
    return m[1],f"https://pbs.twimg.com/media/{m[1]}?format={fmt}&name=orig"


def post_key(r):
    match = re.search(r"/status/(\d+)",r.get(POST,""))
    seq = r.get("帖内图序")
    return (match[1],str(seq)) if match and seq else None


def existing(root, file):
    return read(root/file) if (root/file).exists() else []


class Index:
    def __init__(self,root,rows,dups,aliases,validate=True):
        self.by_media,self.by_post,self.by_sha,self.entries = {},{},{},[]
        self.moves = {}
        self.files = {}
        for r in rows:
            path = r[PATH]
            src = within(root,path)
            # 允许已按规则手工移入回收站的原图。须核对完整哈希。
            if r["分类"]=="品书" and not src.exists():
                src = within(root,"回收站/回收_"+Path(path).name)
            if validate and (not src.is_file() or sha(src)!=r[HASH]):
                raise ValueError("原图缺失或 SHA256 不符 "+path)
            self.files[path] = src
            self.add(r,r,r.get("品书子类") or r["分类"])
        for z in dups:
            dest = self.by_sha[z["保留SHA256"]]
            self.add({URL:z["原图地址"],POST:z["原帖"],HASH:z["原SHA256"]},dest,"已归并")
        for f in sorted((root/"记录").glob("*/复用明细.tsv")):
            for z in read(f):
                ref = z.get("复用文件") or z.get(PATH)
                dest = self.by_sha.get(z[HASH]) or next((v for v in rows if v[PATH]==ref),None)
                if dest:
                    self.add(z,dest,"历史复用")
        for z in aliases:
            self.add(z,self.by_sha[z[HASH]],"已复用")

    def add(self,r,dest,state):
        # 本地补录只以文件摘要参与排重，不能虚构 X 媒体 ID 或推文链接。
        mid = media(r[URL])[0] if r[URL] else ""
        if mid:
            self.by_media[mid] = dest
        if post_key(r):
            self.by_post[post_key(r)] = dest
        self.by_sha[r[HASH]] = dest
        if dest.get("品书子类")=="回收":
            state="回收"
        self.entries.append(dict(zip(MEDIA_FIELDS,[mid,r[URL],r[POST],r.get("帖内图序",""),r[HASH],state,dest[PATH],dest[HASH]])))

    def find(self,r):
        mid = media(r[URL])[0] if r.get(URL) else None
        return self.by_media.get(mid) or self.by_post.get(post_key(r)) or self.by_sha.get(r.get("原SHA256") or r.get(HASH))


def prices(lines):
    return sorted(int(p.replace(",","").replace(".","")) for s in lines
        for p in re.findall(r"(?:[¥￥]|(?<!\d)Y)(\d{1,3}[,.]\d{3}|\d{2,5})",clean(s),re.I)) + sorted(
        int(p.replace(",","").replace(".","")) for s in lines
        for p in re.findall(r"(?<!\d)(\d{1,3}[,.]\d{3}|\d{2,5})(?:円|yen)",clean(s),re.I))


def classify(lines):
    text = clean(" ".join(lines))
    if prices(lines) or re.search(r"(?:新刊|頒布|お品書き|無配).{0,25}無料配布",text):
        return "主要","含商品价格或明确的免费颁布信息"
    if re.search("お品書き|おしながき|頒布物",text) and re.search(r"\d[05]00",text):
        return "主要","品书标题及价格数字"
    if len(re.findall(r"^\s*\d{2}\s*$","\n".join(lines),re.M))>40:
        return "辅助","地图或图表，无明确售价"
    return "辅助","未检出明确商品价格，按附图处理"


def analyze(r,lines,number):
    target = WEEK.index(r[NAME][0])+1
    observed = set().union(*(days(l) for l in lines))
    if r.get("参展日"):
        observed = days(r["参展日"])
        if not observed:
            raise ValueError("无法识别校读的参展日")
    day_status = compare_day(target,observed)
    booth = r[NAME].split()[0]
    want = clean(booth[2:]).lower()
    labels = []
    for line in lines:
        s = clean(line).replace("ホール","").replace("ブロック","")
        for m in re.finditer(r"([東西南][1-8]?)?([ぁ-んァ-ヴA-Z])[-ー−]?(\d{2})(ab|a|b)(?![0-9])",s,re.I):
            code = (m[2]+m[3]+m[4]).lower()
            if m[1] or code[:3]==want[:3] or not m[2].isascii():
                labels.append((m[0],code[:3]==want[:3] and not side_conflict(want[3:],code[3:]) and
                               (not m[1] or m[1][0]==booth[1])))
    # 竖排的区块、编号和侧别可能分散在不同文本框。只拼合相符的独立字段。
    tokens={clean(v).lower() for v in lines}
    if (not labels and want[0] in tokens and want[1:3] in tokens and
            want[3:] in tokens and any(re.fullmatch(booth[1]+r"[1-8]?",v) for v in tokens)):
        labels.append((booth[1:],True))
    labels = sorted(dict.fromkeys(labels),key=lambda v:not v[1])
    verdict = ("参展日不同" if day_status=="参展日不同" else
               "摊位不一致" if labels and not labels[0][1] else
               "同图多日含目标日" if len(observed)>1 else "摊位匹配" if labels else "未检出摊位号")
    return {"序号":str(number),"筛查结果":verdict,"文件名摊位":booth,"图内摊位（校读）":labels[0][0] if labels else "",
            "图内其他摊位":" / ".join(k for k,_ in labels[1:]),"说明":r.get("说明",""),"同帖匹配图":"",
            POST:r[POST],"核对方式":"PP-OCRv6"+(" + 日期校读" if r.get("参展日") else ""),HASH:r[HASH],
            "文件名日期":LABEL[target],"图内日期":format_days(observed),"日别核查":day_status}


def signature(path,size=128):
    with Image.open(path) as im:
        im.draft("RGB",(size+42,size+42))
        return np.asarray(im.convert("RGB").resize((size,size),Image.Resampling.LANCZOS),dtype=np.float32)


def equivalent(a,b,oa,ob,la,lb,files):
    # SHA 相同也不可把不同摊位或不同日别的归属合并掉。
    if a[NAME]!=b[NAME] or oa["图内日期"]!=ob["图内日期"] or a["品书子类"]!=b["品书子类"]:
        return False
    if a[HASH]==b[HASH]:
        return True
    if not oa["图内日期"] or not la or not lb:
        return False
    if sorted(prices(la))!=sorted(prices(lb)):
        return False
    def codes(o):
        text=clean(o["图内摊位（校读）"]+" / "+o["图内其他摊位"]).lower()
        return sorted(re.findall(r"[ぁ-んァ-ヴa-z][-ー−]?\d{2}(?:ab|a|b)",text.replace("-","")))
    if any(o["筛查结果"]=="摊位不一致" for o in (oa,ob)):
        return False
    if codes(oa)!=codes(ob):
        return False
    size=lambda r: [int(v) for v in r["尺寸"].split("×")]
    w,h=size(a)
    x,y=size(b)
    if abs(w*y/(x*h)-1)>.01:
        return False
    u,v = (signature(files[r[PATH]],512) for r in (a,b))
    d = np.abs(u-v).mean(axis=2)
    # 除全图差异外限制局部差异，以免吞掉小字、价格或插图更新。
    return bool(d.mean()<8 and d.reshape(32,16,32,16).mean(axis=(1,3)).max()<28 and
                np.corrcoef(u.ravel(),v.ravel())[0,1]>.98)


def ocr_batch(unknown):
    if not unknown:
        return {}
    proc = subprocess.run([sys.executable,"-B","-X","utf8",str(Path(__file__).with_name("recognize.py"))],
                          input=json.dumps({s:str(f) for s,f in unknown.items()}),encoding="utf8",
                          stdout=subprocess.PIPE,check=True)
    return json.loads(proc.stdout)


def fetch(url):
    with urlopen(url,timeout=45) as res:
        data = res.read()
    return data


def ingest(root,batch,targets,rows,idx,dups,aliases,download=fetch):
    """下载前拦截媒体、原帖图序和已知摘要。下载后用内容哈希拦截换址重发。"""
    used = {Path(z[PATH]).name.removeprefix("回收_") for z in rows}
    used.update(z["原文件"] for z in dups)
    used_stems = {Path(v).stem for v in used}
    cache = root/"记录"/"品书收件"
    for user in batch:
        row = dict(user)
        title = targets[str(row["WCId"])]["合并"]
        if re.search(r'[\\/:*?"<>|]',title):
            raise ValueError("文件名含无效字符 "+title)
        row[NAME] = title
        local = row.get("本地文件")
        if local:
            for folder in (root.parent/"C109_00_输入资料"/"C109_品书", root.parent/"C109_品书"):
                src = within(folder,local)
                if (folder.resolve()==folder and src==folder/local and src.parent==folder
                        and src.suffix.lower() in {".png",".jpg",".jpeg",".webp"}
                        and src.is_file() and sha(src)==row.get(HASH)):
                    break
            else:
                raise ValueError("本地补录路径或摘要不符 "+local)
            if row[HASH] in idx.by_sha:
                continue
            mid="local-"+row[HASH]
            row.update({POST:"",URL:"","帖内图序":"","检索方式":"本地补录","发帖日期_日本时间":""})
            account=""
        else:
            mid,row[URL] = media(row[URL])
            link = re.fullmatch(r"https://(?:x|twitter)\.com/(\w+)/status/(\d+)(?:[?#].*)?",row[POST])
            if not link or int(row["帖内图序"])<1:
                raise ValueError("缺少有效原帖或图序")
            account=link[1]
        def reuse(ref):
            if row.get(HASH) and idx.by_sha.get(row[HASH]) is not ref and row[HASH]!=ref[HASH]:
                raise ValueError("候选摘要与索引冲突 "+mid)
            if row[POST]!=ref[POST] or row[URL]!=ref[URL] or row[NAME]!=ref[NAME]:
                z = {**row,PATH:ref[PATH],HASH:ref[HASH],"处理":"复用" if ref.get("品书子类")!="回收" else "回收，不重新收录"}
                alias={k:str(z[k]) for k in ALIAS_FIELDS}
                if alias not in aliases:
                    aliases.append(alias)
                    idx.add(alias,ref,"已复用")
        known=None if local else idx.find(row)
        if known:
            reuse(known)
            continue
        cache.mkdir(exist_ok=True)
        f=cache/(mid+".orig")
        if not f.is_file():
            tmp=f.with_suffix(".part")
            tmp.write_bytes(src.read_bytes() if local else download(row[URL]))
            with Image.open(tmp) as im:
                im.load()
            tmp.replace(f)
        digest=sha(f)
        if row.get(HASH) and digest!=row[HASH]:
            raise ValueError("候选原图校验失败")
        if digest in idx.by_sha:
            reuse(idx.by_sha[digest])
            if f.is_file() and f!=idx.files[idx.by_sha[digest][PATH]]:
                f.unlink()
            continue
        with Image.open(f) as im:
            im.load()
            ext={"JPEG":"jpg","PNG":"png","WEBP":"webp"}[im.format]
            dim="%s×%s"%im.size
        seq=1
        while f"{title}-{seq}" in used_stems:
            seq+=1
        n=f"{title}-{seq}.{ext}"
        used_stems.add(Path(n).stem)
        r={k:str(row.get(k,"")) for k in header(root,"原图明细")}
        r.update({NAME:title,PATH:n,HASH:digest,"分类":"品书","账号":account,"尺寸":dim,
                  "字节数":str(f.stat().st_size),"检索方式":row.get("检索方式","登录 X 巡查"),
                  "参展日":row.get("参展日",""),"品书子类":row.get("品书子类","")})
        rows.append(r)
        idx.files[n]=f
        idx.add(r,r,"新增")


def sort_archive(root,targets,batch):
    rows = read(root/"记录/当前表/原图明细.tsv")
    fields = header(root,"原图明细")
    recycled = existing(root,RECYCLE)
    aliases = existing(root,ALIAS)
    dups = existing(root,"记录/当前表/品书排重记录.tsv")
    idx = Index(root,rows+recycled,dups,aliases)
    before = {r[PATH] for r in rows}
    active = [r for r in rows if r["分类"]=="品书"]
    ingest(root,batch,targets,rows,idx,dups,aliases)
    active = [r for r in rows if r["分类"]=="品书"]
    catalog = read(root/"记录/当前表/品书摊位核查.tsv")
    previous = {(z[HASH],z["文件名摊位"]):z for z in catalog}
    reviewed = {}
    serial = max([int(z["序号"]) for z in catalog]+[0])
    lines = {}
    for f in (root/"记录").glob("摊位OCR_*/逐图识别.json"):
        for obj in json.loads(f.read_text("utf-8-sig")):
            lines[obj["meta"][HASH]]=obj["ocr"]["pp6-1440"]
            z=obj["meta"]
            reviewed[z[HASH],z["文件名摊位"]]=z
    store = root/"记录"/"品书自动识别.json"
    fresh = json.loads(store.read_text("utf8")) if store.exists() else {}
    lines.update(fresh)
    fresh.update(ocr_batch({r[HASH]:idx.files[r[PATH]] for r in active if r[HASH] not in lines}))
    lines.update(fresh)
    records,move,paths,keep,removed,additions = {},[],{},[],[],set()
    for r in active:
        src = r[PATH]
        target = r[NAME].split()[0]
        z=previous.get((r[HASH],target))
        if z is None:
            serial+=1
            if (r[HASH],target) in reviewed and not r.get("参展日"):
                z=dict(reviewed[r[HASH],target],序号=str(serial),同帖匹配图="",推文链接=r[POST])
            else:
                z=analyze(r,lines[r[HASH]],serial)
        status = z["日别核查"]
        if z["图内日期"]:
            status=compare_day(WEEK.index(target[0])+1,days(z["图内日期"]))
            z["日别核查"]=status
        chosen,why=classify(lines[r[HASH]])
        if r.get("品书子类") in ("主要","辅助") and ((r[HASH],target) in previous or src not in before):
            chosen=r["品书子类"]
            why=r.get("分类依据") or "逐图校读"
        if status=="参展日不同":
            chosen="回收"
            why=f'目标 {target}，图内 {z["图内日期"]} {z["图内摊位（校读）"]}。仅对应其他参展日，不计入本摊。'
        r["品书子类"],r["分类依据"]=chosen,why
        records[src]=z
        if chosen=="回收":
            r.update({"分类":"回收","原相对路径":src,"目标日":z["文件名日期"],"图内日期":z["图内日期"],
                      "图内摊位":z["图内摊位（校读）"],"日别核查":status})
            recycled.append(r)
        else:
            keep.append(r)

    # 每轮对所有有效图重算签名和全组合差异，不限新增文件。
    sigs={r[PATH]:signature(idx.files[r[PATH]]) for r in keep}
    keep.sort(key=lambda r:(-int(np.prod(list(map(int,r["尺寸"].split("×"))))),-int(r["字节数"])))
    losers={}
    review=[]
    for a,b in combinations(keep,2):
        u,v=a[PATH],b[PATH]
        delta=float(np.abs(sigs[u]-sigs[v]).mean())
        if delta>=10 or v in losers or u in losers or a[NAME]!=b[NAME]:
            continue
        if not equivalent(a,b,records[u],records[v],lines[a[HASH]],lines[b[HASH]],idx.files):
            review.append({"文件甲":u,"文件乙":v,"平均绝对差":round(delta,3),"说明":"日期、摊位、价格或局部内容不同或证据不足，分别保留"})
            continue
        losers[v]=u
        dups.append(dict(zip(DUP_FIELDS,[Path(v).name,u,b["尺寸"],a["尺寸"],b[POST],a[POST],b[URL],
                        b[HASH],a[HASH],str(round(delta,3)),"同日同摊同版，优先保留清晰原图"])))
        a["归并来源帖"]=" | ".join(dict.fromkeys(filter(None,[*a["归并来源帖"].split(" | "),b[POST]])))
    used=set()
    for r in active:
        src=r[PATH]
        if src in losers:
            removed.append(r)
            dest="记录/品书归并原图/"+r[HASH]+"_"+Path(src).name
        else:
            cat=r["品书子类"]
            name=Path(src).name
            if cat=="回收" and not name.startswith("回收_"):
                name="回收_"+name
            dest=FOLDERS[cat]+"/"+name
            if src not in before and cat!="回收":
                additions.add(dest)
        f=within(root,dest)
        if f in used or (f.exists() and f!=idx.files[src]):
            raise ValueError("目标文件已存在 "+dest)
        used.add(f)
        if idx.files[src]!=f:
            move.append((idx.files[src],f,r[HASH]))
        paths[src]=dest
        r[PATH]=dest
    for v,u in losers.items():
        paths[v]=paths[u]
    def replace_paths(s):
        return " | ".join(dict.fromkeys(paths.get(p,p) for p in s.split(" | ") if p and not paths.get(p,p).startswith("回收站/")))
    live=[r for r in rows if r["分类"]!="回收" and r not in removed]
    menus=[r for r in live if r["分类"]=="品书"]
    by_path={r[PATH]:r for r in live+recycled}
    for z in dups:
        z["保留文件"]=paths.get(z["保留文件"],z["保留文件"])
        w=by_path[z["保留文件"]]
        z.update({"保留SHA256":w[HASH],"保留尺寸":w["尺寸"],"保留版原帖":w[POST]})
    for z in aliases:
        z[PATH]=paths.get(z[PATH],z[PATH])
        z[HASH]=by_path[z[PATH]][HASH]
    for z in review:
        for k in ("文件甲","文件乙"):
            z[k]=paths[z[k]]
    ocr=[]
    classification=[]
    for src,z in records.items():
        r=by_path[paths[src]]
        if src in losers or r["分类"]=="回收":
            continue
        z.update({PATH:r[PATH],"文件名":Path(r[PATH]).name,"品书子类":r["品书子类"],"原图路径":str(root/r[PATH]),
                  "同帖匹配图":replace_paths(z["同帖匹配图"])})
        ocr.append(z)
        classification.append({"子类":r["品书子类"],NAME:r[NAME],PATH:r[PATH],"分类依据":r["分类依据"],
            "图内日期":z["图内日期"],"图内摊位":z["图内摊位（校读）"],"图内其他摊位":z["图内其他摊位"],
            "日别核查":z["日别核查"],POST:r[POST],"尺寸":r["尺寸"],HASH:r[HASH]})
    pending=[z for z in ocr if z["筛查结果"] in ("参展日不同","摊位不一致")]
    def project(items,keys):
        return tsv([{k:r.get(k,"") for k in keys} for r in items],keys)
    rec_fields=fields+["原相对路径","目标日","图内日期","图内摊位","日别核查"]
    outputs={"记录/当前表/原图明细.tsv":project(live,fields),RECYCLE:project(recycled,rec_fields),
             ALIAS:project(aliases,ALIAS_FIELDS),"记录/当前表/品书排重记录.tsv":project(dups,DUP_FIELDS),
             "记录/当前表/品书分类明细.tsv":project(sorted(classification,key=lambda z:z[PATH]),header(root,"品书分类明细")),
             "记录/当前表/品书摊位核查.tsv":project(ocr,header(root,"品书摊位核查")),"记录/当前表/品书摊位待复核.tsv":project(pending,header(root,"品书摊位核查")),
             "记录/当前表/品书近似保留.tsv":project(review,["文件甲","文件乙","平均绝对差","说明"]),
             "记录/品书自动识别.json":json.dumps(fresh,ensure_ascii=False,indent=1)}
    new=Index(root,live+recycled,dups,aliases,validate=False)
    outputs[INDEX]=tsv(new.entries,MEDIA_FIELDS)
    print("品书全量排重",len(sigs)*(len(sigs)-1)//2,"对，本轮归并",len(losers),"张，主要",
          sum(r["品书子类"]=="主要" for r in menus),"辅助",sum(r["品书子类"]=="辅助" for r in menus),"回收站",len(recycled))
    return outputs,move,menus,ocr,recycled,dups,additions,lines,paths,live


def commit(root,outputs,move):
    """先生成和校验再发布。失败时按逆序回滚已移动的图片与表格。"""
    saved={}
    moved=[]
    with tempfile.TemporaryDirectory(prefix="发布-",dir=root/"记录") as tmp:
        stage=Path(tmp)
        for name,text in outputs.items():
            dst=within(root,name)
            raw=text.encode("utf8")
            if dst.is_file() and dst.read_bytes()==raw:
                continue
            f=stage/name
            f.parent.mkdir(exist_ok=True,parents=True)
            f.write_bytes(raw)
        try:
            for src,dst,digest in move:
                if not src.is_relative_to(root) or not dst.is_relative_to(root) or dst.exists() or sha(src)!=digest:
                    raise ValueError("图片路径冲突或文件变动 "+str(dst))
                dst.parent.mkdir(exist_ok=True,parents=True)
                src.rename(dst)
                moved.append((src,dst))
                if sha(dst)!=digest:
                    raise ValueError(str(dst))
            for name in outputs:
                f=stage/name
                if f.is_file():
                    dst=root/name
                    dst.parent.mkdir(exist_ok=True,parents=True)
                    saved[dst]=dst.read_bytes() if dst.exists() else None
                    f.replace(dst)
        except BaseException:
            for dst,data in saved.items():
                if data is None:
                    dst.unlink(missing_ok=True)
                else:
                    dst.write_bytes(data)
            for src,dst in reversed(moved):
                dst.rename(src)
            raise
