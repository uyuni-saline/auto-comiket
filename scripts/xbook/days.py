"""C109 开展日。只从有日期语境的文字提取日别，不能把作者名里的水或木当作日期。"""
import re
import unicodedata

WEEK = "火水木"
LABEL = {d: f"12/{28+d}（{WEEK[d-1]}）· {d}日目" for d in range(1, 4)}
GUIDE = "　".join(LABEL.values())


def clean(text):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text or ""))


def days(text):
    s = clean(text)
    # 忽略商品内页注明的旧届发行日。允许 C109 后面直接跟日期。
    s = re.sub(r"(?i)c(?:omicmarket|omiket)?109", "", s)
    if re.search(r"(?i)c(?:omicmarket|omiket)?10[0-8](?!\d)", s):
        return set()
    s = re.sub(r"20(?!26)\d\d[年./-]12[月./-](?:29|30|31)日?(?:[（(【]?[火水木][）)】]?)?", "", s)
    result = {int(v)-28 for v in re.findall(r"(?<!\d)12[月./′-](29|30|31)", s)}
    # 并列日可能只写一次月份或「日目」。星期须独立出现，避免匹配人名。
    for pair in re.findall(r"(?<!\d)12[月./′-]((?:29|30|31)(?:日?[・、,&+](?:29|30|31))+)",s):
        result.update(int(v)-28 for v in re.findall("29|30|31",pair))
    for pair in re.findall(r"(?<!\d)([123](?:[・、,&+][123])+)日目",s):
        result.update(int(v) for v in re.findall("[123]",pair))
    for pair in re.findall(r"(?:^|[【(])([火水木](?:[・、,&+][火水木])+)(?=$|[】)東西南])",s):
        result.update(WEEK.index(v)+1 for v in re.findall("[火水木]",pair))
    for a, b in re.findall(r"(?i)([123一二三])日目|day([123])(?!\d)", s):
        result.add("一二三".index(a)+1 if a in ("一", "二", "三") else int(a or b))
    for m in re.finditer(r"[火水木]", s):
        l, r = s[:m.start()], s[m.end():]
        if (not l and not r or l.endswith(("(", "【", "[", "日目")) or
                r.startswith(("曜日", "曜", "東", "西", "南", ")", "】", "]")) or
                re.search(r"12[月./-](29|30|31)日?$", l)):
            result.add(WEEK.index(m[0])+1)
    for m in re.finditer(r"(?i)(?:dec[.,_-]?([23]\d)|([23]\d)[.,_-]?dec)", s):
        d = int(m[1] or m[2])-28
        if d in LABEL:
            result.add(d)
    return result


def format_days(values):
    return " / ".join(LABEL[d] for d in sorted(values))


def compare_day(target, observed):
    if not observed:
        return "未检出日期"
    if target not in observed:
        return "参展日不同"
    return "多日含目标日" if len(observed) > 1 else "参展日相符"


def side_conflict(expected, observed):
    return bool(expected and observed and set(expected).isdisjoint(observed))
