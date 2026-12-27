# Auto Comiket

[日本語](README.ja.md) · [运行与迁移](references/运行与迁移.md) · [X 品书核查](references/X品书巡查.md) · [Melonbooks](references/Melonbooks巡查.md)

从 Comike_Info 摊位清单和本地场刊生成离线会场地图，整理 X 上的品书与 Melonbooks 商品封面，在一张进度页里查看哪些摊位还缺主要品书。可以作为 Python 命令行工具运行，也可以作为 Codex Skill 安装。

当前实现适用于 **C109，2026 年 12 月 29 日至 31 日**。它会检查场刊日期和表结构。使用其他届次前请阅读迁移说明。

## 五分钟离线试跑

准备 Python 3.12 和 Node.js 24。从仓库根目录或解压后的 `auto-comiket` 目录运行。建议使用独立的 Python 虚拟环境。

```sh
python -m pip install -r requirements.txt
python -B -X utf8 scripts/selftest.py
python -B -X utf8 scripts/comiket.py --root ../comiket-demo examples
python -B -X utf8 scripts/comiket.py --root ../comiket-demo check
```

自测使用临时文件、合成图片和模拟商品页。示例目录会得到两版虚构 CSV 和一份书签。检查结果应显示最新 CSV 和书签各两条链接。缺少场刊库的提示属于预期结果。示例编号只用于离线检查，请勿用于在线查询。

作为 Codex Skill 使用时，将目录放到 `~/.codex/skills/auto-comiket/`，确保 `SKILL.md` 位于这一层。使用时指定工作目录、届次和所需任务。

## 使用自己的清单

创建一个位于工具目录外的工作目录，例如 `../comiket-work`。按需要提供以下文件。程序按文件名日期选择最新输入。

| 文件 | 用途 |
| --- | --- |
| `Comike_Info_YYYY-MM-DD_HH-MM-SS.csv` | 摊位、颜色、WCId 详情链接、作者、备注与平台链接 |
| `bookmarks_YYYY_MM_DD.html` | Netscape 格式的 Melonbooks 社团书签 |
| `webcatalog109.db` | 本地只读场刊主库，核对、地图、X 和进度页使用 |
| `webcatalog109Image1.db` | 场刊图与地图底图，生成地图时必需 |

```sh
python -B -X utf8 scripts/comiket.py --root ../comiket-work check
python -B -X utf8 scripts/comiket.py --root ../comiket-work audit
python -B -X utf8 scripts/comiket.py --root ../comiket-work map
python -B -X utf8 scripts/comiket.py --root ../comiket-work prepare
```

| 任务 | 生成的 HTML | 使用方式 |
| --- | --- | --- |
| 场刊核对 | 数据库分析与核对 | 按日期或异常筛选，展开场刊图及字段对照 |
| 会场地图 | C109_会场地图 | 切换展馆、颜色和标签，搜索作者并定位摊位 |
| X 核查 | 跨日同名警告、核查记录、品书摊位筛查 | 区分同名摊位，追溯原帖，复核图片日别 |
| 商品归档 | Melonbooks日志、Melonbooks书签巡查 | 分别按标记颜色和书签分类浏览，同封面保留各商品链接 |
| 收集进度 | C109_品书收集进度 | 只把目标日主要品书计入完成，按条件筛选并导出 TSV |

### X 品书

`prepare` 只生成本地查询清单和跨日警告。请在自己的登录环境逐摊核实原帖，按[候选与访问记录格式](references/X品书巡查.md)准备 JSON。处理新图片前安装 OCR 依赖。首次使用 OCR 可能需要准备模型。

```sh
python -m pip install -r requirements-ocr.txt
python -B -X utf8 scripts/comiket.py --root ../comiket-work publish --media candidates.json --visits visits.json
python -B -X utf8 scripts/comiket.py --root ../comiket-work progress
```

JSON 相对路径基于工作目录。无新增时使用空数组。保留访问受限或未核实状态。只在其他日期参展的图片单独回收，日期不明的图片留待复核。

### Melonbooks

只做商品巡查时无需场刊库。支持 `csv`、`bookmarks`、`both` 三种范围。线上入口涉及年龄确认，详见[访问条件与命令](references/Melonbooks巡查.md)。已有完整商品归档时可离线回放。

```sh
python -B -X utf8 scripts/comiket.py --root ../comiket-work melon both --replay
```

## 测试与发布

源码仓库中运行 `python -B -X utf8 build.py`。构建脚本按文件清单生成 ZIP，在解压副本上检查八个页面、内部链接、分类、回收及排重。通过后写入 `dist/auto-comiket-public.zip` 和 SHA-256 校验文件。下载运行包的用户可以直接执行 `scripts/selftest.py`。

GitHub Actions 在 Windows 和 Linux 上运行离线测试。推送形如 `v1.0.0` 的版本标签时，发布流程会重新构建、核对摘要并创建 GitHub Release。

## 数据与许可

请使用自己有权访问和处理的资料。工作目录可能包含真实关注列表、访问记录和图片。地图与进度页即使是单个 HTML 也会内嵌数据。请将它们与凭据、数据库和原图一起保存在仓库之外。

本项目为独立工具。原创代码和文档采用 [MIT](LICENSE)，第三方素材及标识见 [NOTICE](NOTICE.md)。
