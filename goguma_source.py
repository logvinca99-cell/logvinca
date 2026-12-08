"""소싱: 1688 검색어 만들기와 검색 탭 열기.

- goguma_keywords.json 사전으로 '품목 + 규격 + 접미어'를 조합한다
- 한국어로 적어도 사전으로 중국어로 바꾼다 (시드비즈 11호 → 米珠 11号)
- 같은 선택에서 스마트스토어용 한국어 상품명·추가 키워드도 만든다
- 1688 사이트를 긁어 오지 않는다. 검색 탭만 간격을 두고 열고, 저장은 Fatkun으로 한다
"""

import itertools
import json
import re
import time
import urllib.parse
import webbrowser

KEYWORDS_FILE = "goguma_keywords.json"


def load_dict(path=KEYWORDS_FILE):
    with open(path, encoding="utf-8") as f:
        d = json.load(f)
    d.setdefault("품목", {})
    d.setdefault("규격", [])
    d.setdefault("접미어", [])
    d.setdefault("색상", [])
    return d


def pairs(d):
    """사전 전체의 (중국어, 한국어) 짝."""
    out = [tuple(p[:2]) for group in d["품목"].values() for p in group]
    out += [tuple(p[:2]) for p in d["접미어"]] + [tuple(p[:2]) for p in d["색상"]]
    return out


def ko_to_zh(text, d):
    """한국어 검색어를 중국어로. 사전에 있는 긴 말부터 바꾸고, 11호·8/0은 11号·8号로."""
    s = text.strip()
    s = re.sub(r"(\d+)\s*/\s*0", r"\1号", s)      # 8/0 → 8号
    s = re.sub(r"(\d+)\s*호", r"\1号", s)          # 11호 → 11号
    ko2zh = {}
    for zh, ko in pairs(d):
        ko2zh.setdefault(ko, zh)                    # 같은 한국어가 여럿이면 앞의 것
    for ko in sorted(ko2zh, key=len, reverse=True):
        if ko and ko in s:
            s = s.replace(ko, f" {ko2zh[ko]} ")
    return re.sub(r"\s+", " ", s).strip()


def zh_to_ko(text, d):
    """중국어 검색어를 한국어 상품명 단어로(사전에 없는 말·접미어는 버림, 규격은 남김)."""
    zh2ko = {}
    for zh, ko in pairs(d):
        zh2ko.setdefault(zh, ko)
    # 접미어(色卡·一件代发 …)는 1688 검색용이라 상품명에는 넣지 않음
    no_name = {p[0] for p in d["접미어"]}
    words = []
    rest = text
    for zh in sorted(zh2ko, key=len, reverse=True):
        if zh in rest:
            if zh not in no_name:
                words.append((text.find(zh), zh2ko[zh]))
            rest = rest.replace(zh, " ")
    for m in re.finditer(r"\d+(?:\.\d+)?\s*(?:mm|cm|号)", text):
        words.append((m.start(), m.group().replace("号", "호")))
    out = []
    for _, w in sorted(words):
        for part in w.split():
            if part not in out:
                out.append(part)
    return out


def combine(items, specs, suffixes, max_suffix=2):
    """품목 × 규격 × 접미어(0~max_suffix개) 조합 검색어. 규격·접미어는 비어 있어도 됨."""
    items = [x for x in items if x] or [""]
    specs = [x for x in specs if x] or [""]
    suf_sets = [()]
    for k in range(1, max_suffix + 1):
        suf_sets += list(itertools.combinations([x for x in suffixes if x], k))
    if len(suf_sets) > 1:
        suf_sets = suf_sets[1:]  # 접미어를 골랐으면 접미어 없는 검색은 빼기
    out = []
    for it, sp, sf in itertools.product(items, specs, suf_sets):
        q = " ".join(x for x in (sp, it, *sf) if x)
        if q and q not in out:
            out.append(q)
    return out


def url_1688(query):
    """1688 검색 주소. 1688은 검색어를 GBK로 받는다."""
    try:
        q = urllib.parse.quote(query.encode("gbk"))
    except UnicodeEncodeError:
        q = urllib.parse.quote(query)
    return f"https://s.1688.com/selloffer/offer_search.htm?keywords={q}"


def url_taobao(query):
    return "https://s.taobao.com/search?q=" + urllib.parse.quote(query)


def open_tabs(urls, per_round=5, gap=2.0, round_gap=20.0, stop=None, opener=webbrowser.open_new_tab,
              sleep=time.sleep, on_open=None):
    """검색 탭을 간격을 두고 연다. per_round개마다 round_gap초 쉰다(캡차 방지)."""
    for i, u in enumerate(urls):
        if stop and stop.is_set():
            return i
        if i:
            sleep(round_gap if i % per_round == 0 else gap)
        opener(u)
        if on_open:
            on_open(i + 1, u)
    return len(urls)


def suggest_names(queries, d):
    """검색어들로 스마트스토어 기본 상품명(공통 단어)과 추가 키워드(나머지)를 만든다."""
    lists = [zh_to_ko(q, d) for q in queries]
    lists = [x for x in lists if x]
    if not lists:
        return "", []
    common = [w for w in lists[0] if all(w in other for other in lists[1:])]
    extra = []
    for lst in lists:
        for w in lst:
            if w not in common and w not in extra:
                extra.append(w)
    # 공통 단어가 규격(0.8mm 등)뿐이면 가장 많이 나온 품목 단어를 기본 상품명에 넣음
    is_spec = lambda w: re.fullmatch(r"\d+(?:\.\d+)?(?:mm|cm|호)", w)
    base = list(common)
    if not [w for w in base if not is_spec(w)]:
        cnt = {}
        for lst in lists:
            for w in lst:
                if not is_spec(w):
                    cnt[w] = cnt.get(w, 0) + 1
        if cnt:
            base.append(max(cnt, key=cnt.get))
    extra = [w for w in extra if w not in base]
    return " ".join(base), extra
