# Melonbooks 双库

按要求更新一套时只选 csv 或 bookmarks。两套同时更新时使用 both，共用社团列表、候选详情和下载索引。两边各自保留实体文件与独立报告。脚本使用 Python 请求站点与 Node.js 加载随包的 melon-archive.user.js 命名函数，无需将用户脚本安装到浏览器。

## 运行

线上入口会向网站提交年龄确认并检查 R18 ON。只有取得当前环境中有效的成年及授权确认后，才能使用以下命令。缺少授权时可先运行 check 或对已有归档回放。年龄确认和登录凭据不随包迁移。

```sh
python -B -u -X utf8 scripts/comiket.py --root ../comiket-demo melon both --age-confirmed
python -B -u -X utf8 scripts/comiket.py --root ../comiket-demo melon csv --age-confirmed
python -B -u -X utf8 scripts/comiket.py --root ../comiket-demo melon bookmarks --age-confirmed
```

离线回放要求有完整本地归档且输入对应已有列表。不会联网或发布。首次可用 selftest.py 验证。线上发布后若具备主库和 CSV，会同步生成或更新 C109_品书收集进度.html。--replay 不更新进度页。

```sh
python -B -X utf8 scripts/comiket.py --root ../comiket-demo melon both --replay
```

- CSV 使用 Melonbooks 列，多个摊位共用同一社团页时根据发行日关联并保留各摊位记录。书签使用 Netscape HTML 的社团链接和直接上级分类建目录，保留完整分类路径。只解析 circle/index.php 的 circle_id。若同一链接同时出现多个路径，先核实归类，本版报告按唯一社团 URL 建立索引。
- 每轮重新读取社团列表，包括分页与最新商品，核对件数、R18 状态。重新读取列表首项、上次详情、近期编号、展期或预约线索和已知社团新增项的详情。老商品仍更新列表信息。排除列表标题、列表文字或详情标题含「まとめ買い」的商品，覆盖「過去作まとめ買い」。活动栏标 C109 时收录，缺活动栏须标题明确且发行日在 2026/12/29–31。旧刊签名版和证据不足的项目分列。
- 只取主图。空地址、空 image 参数、站点标志或 Now Printing 占位要保留详情和商品链接，标记待正式封面，后续重查。优先按商品 ID 或已知主图地址复用已核验文件。新地址无法预判内容，首次下载后仍需全量排重。
- 同社团同分类内先比较 SHA-256。非透明且同尺寸图才比较 72×96 缩略图、原图、最大差与局部差，阈值分别为小于 0.5、小于 1.3、小于 50、不超过 12。组内每对均满足，优先高质量、普通版本。合并只作用于封面，所有被归并商品仍列独立 ID、网址、标题和日期。
- 访问异常单列，404 不当作没有新作，改址须核实社团与作者。解析失败或页数不足先诊断，避免覆盖完整旧库。更新前的已管理元数据在 记录/更新备份，退出活动目录的已管理封面在 记录/历史封面。不得清理用户的其他文件。多库分别提交，中断时先检查各库 summary.json 的发布时间再决定重跑范围。

## 验收

CSV 报告位于 C109_02_Melonbooks_CSV商品封面/Melonbooks日志.html，书签报告位于 C109_03_Melonbooks_书签分类封面/Melonbooks书签巡查.html。对比商品核查、封面明细、社团日志、排重记录、本轮新增及书签分类汇总。核对本地路径、SHA-256 和每个共图商品的链接。区分新增商品、实际下载数、本地复用、归并数和最终新增文件数。待正式封面单列。
