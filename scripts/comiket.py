"""Portable C109 entry point. Inputs and archives live in --root."""
import argparse
import os
import json
import shutil
import sys
from pathlib import Path

HERE=Path(__file__).resolve().parent
ASSETS=HERE.parent/"assets"


def main():
    if not __debug__:
        raise RuntimeError("使用未关闭断言的 Python 环境")
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--root",type=Path,default=Path.cwd())
    cmd=ap.add_subparsers(dest="command",required=True)
    cmd.add_parser("examples",help="将输入样例复制到空目录")
    cmd.add_parser("check",help="离线检查输入，不联网")
    cmd.add_parser("audit",help="CSV 与场刊核对")
    cmd.add_parser("map",help="生成单文件离线地图")
    cmd.add_parser("progress",help="从现有归档重新生成离线进度页")
    cmd.add_parser("prepare",help="本地准备 X 查询清单")
    xp=cmd.add_parser("publish",help="整理 X 归档并更新报告")
    xp.add_argument("--media",type=Path,help="当轮 JSON 数组，空数组表示没有新增候选")
    xp.add_argument("--visits",type=Path,help="按 WCId 记录实际访问状态")
    mp=cmd.add_parser("melon",help="Melonbooks 商品巡查")
    mp.add_argument("source",nargs="?",choices=["both","csv","bookmarks"],default="both")
    mp.add_argument("--replay",action="store_true")
    mp.add_argument("--age-confirmed",action="store_true",help="仅在用户已成年且授权本次年龄确认时使用")
    args=ap.parse_args()
    root=args.root.resolve()
    if root.is_relative_to(HERE.parent):
        ap.error("请在技能目录外指定工作目录 --root")
    job=args.command
    if job=="examples":
        if root.exists() and any(root.iterdir()):
            ap.error("examples 需要一个空目录")
        shutil.copytree(ASSETS/"input",root,dirs_exist_ok=True)
        print("已复制输入示例",root)
        return
    if not root.is_dir():
        ap.error("工作目录不存在")
    for key in ["COMIKET_VISITS","COMIKET_ROUND","COMIKET_AGE_OK"]:
        os.environ.pop(key,None)
    os.chdir(root)
    sys.path[:0]=[str(HERE/"xbook"),str(HERE/"melon")]
    import crossday
    if job in ("check","melon"):
        import catalog
        if job=="check":
            for base in catalog.SITES.values():
                try:
                    f,rows=catalog.inputs(base)
                except (ValueError,FileNotFoundError) as e:
                    print("输入缺失或不合规",base.name,e)
                    continue
                print(f.name,len(rows),"条",len({r["Melonbooks"] for r in rows if r["Melonbooks"]}),"个社团链接")
            for f in ("webcatalog109.db","webcatalog109Image1.db"):
                print(f,"可用" if (crossday.DATABASE/f).is_file() else "未提供")
            print("Node.js",shutil.which("node") or "缺失")
            return
        if not args.replay and not args.age_confirmed:
            ap.error("线上入口会提交年龄确认。需取得成年用户本次授权后传入 --age-confirmed。")
        if not args.replay:
            selected=list(catalog.SITES.values()) if args.source=="both" else [catalog.SITES[args.source]]
            for site in selected:
                src,_=catalog.inputs(site)
                if src.name.startswith(("Comike_Info_2000-01-","bookmarks_2000_01_")) or "OFFLINE_DEMO" in src.read_text("utf-8-sig"):
                    ap.error("示例只用于离线检查。请在独立目录提供自己的输入。")
        if args.age_confirmed:
            os.environ["COMIKET_AGE_OK"]="1"
        import update
        bases=list(catalog.SITES.values()) if args.source=="both" else [catalog.SITES[args.source]]
        update.run_update(bases,args.replay)
        return
    if not (crossday.DATABASE/"webcatalog109.db").is_file():
        ap.error("请在工作目录提供 C109 主库 webcatalog109.db。可先用 check 检查输入。")
    if job in ("map","audit"):
        import venue
        venue.generate(root,job=="map")
        return
    if job=="progress":
        import progress_page
        progress_page.generate()
        return
    batch=[]
    if job=="publish":
        if args.visits:
            if not args.visits.is_file():
                ap.error("访问记录文件缺失")
            os.environ["COMIKET_VISITS"]=str(args.visits.resolve())
        if args.media or args.visits:
            os.environ["COMIKET_ROUND"]="1"
        if args.media:
            batch=json.loads(args.media.read_text("utf-8-sig"))
            if not isinstance(batch,list):
                ap.error("媒体文件应是 JSON 数组")
    crossday.run(job=="publish",batch)


if __name__=="__main__":
    main()
