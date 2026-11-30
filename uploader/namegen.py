"""상품명 만들기.

모든 상품명은 '정규화한 글자'(띄어쓰기·기호를 빼고 소문자)로 비교한다.
db의 names 표가 이 값에 UNIQUE 제약을 걸어서, 33개 스토어 전체에서 같은 이름이 두 번 나오지 않는다.

AI로 짓기: Claude API로 원본 정보를 보고 새 이름을 여러 개 짓는다. 유료.
(기본 방식인 AI 키워드 조립은 ctxname·ctxkw, 이 모듈은 정규화·이름 검사·AI로 짓기)
"""

import json
import random
import re
import threading

_NORM_RE = re.compile(r"[^0-9a-z가-힣]+")


def normalize(name):
    return _NORM_RE.sub("", str(name or "").lower())


def tokens(name):
    seen, out = set(), []
    for t in str(name or "").split():
        k = t.lower()
        if k not in seen:
            seen.add(k)
            out.append(t)
    return out


def clean(name, max_len=100):
    """공백 정리, 너무 길면 단어 단위로 자름."""
    name = re.sub(r"\s+", " ", str(name or "")).strip()
    if len(name) <= max_len:
        return name
    cut = name[:max_len + 1].rsplit(" ", 1)[0]
    return (cut if cut else name[:max_len]).strip()


def check_name(name, cfg, lex=None):
    """AI·가져온 이름 검사: 같은 단어 반복과 금지 단어. 문제가 없으면 None, 있으면 이유."""
    from . import lexicon as lx
    toks = tokens(name)
    w = lx.repeated_word(toks, lex, lx.MAX_REPEAT)
    if w:
        return f"'{w}' 반복"
    if lex:
        low = name.lower()
        words = {t.lower() for t in toks}
        for b in lex.blocked:
            # 영문 금지 단어(st 등)는 단어 전체가 같을 때만, 한글은 단어 안에 들어 있어도
            hit = (b in words) if b.isascii() else (len(b) >= 2 and b in low)
            if hit:
                return f"금지 단어 '{b}'"
        m = lx.marks_in(name, lex)
        if m:
            return f"상표 단어 '{m[0][0]}'({m[0][1]})"
    return None


# ───────────────────────── AI (Claude API)

AI_SYSTEM = """당신은 네이버 스마트스토어 상품명을 짓는 전문가입니다.
주어진 원본 상품마다 서로 다른 새 상품명을 요청한 개수만큼 만듭니다.

규칙:
- 실제 상품과 맞는 검색 키워드로만 짓습니다. 상품과 상관없는 단어, 과장(최고, 1위, 특가 등), 브랜드 사칭은 넣지 않습니다.
- 원본 상품명과 그대로 같거나 단어 순서만 바꾼 이름은 피하고, 같은 상품의 이름끼리도 앞부분 단어와 구성이 서로 달라야 합니다.
- 띄어쓰기로 키워드를 구분하고, 특수문자는 쓰지 않습니다. 같은 단어는 한 이름 안에서 2번까지만 씁니다 (다른 단어 안에 들어간 경우도 셉니다).
- 브랜드·상표·다른 회사 제품명, '정품'·'스타일'·'호환' 같은 표현은 넣지 않고 일반명사만 씁니다.
- 한 이름은 {max_len}자를 넘지 않되 되도록 {max_len}자에 가깝게 채웁니다.
{guide}"""

AI_SCHEMA = {
    "type": "object",
    "properties": {
        "items": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "key": {"type": "string"},
                    "names": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["key", "names"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["items"],
    "additionalProperties": False,
}


class AiNamer:
    """여러 상품을 한 번에 보내 상품마다 이름 여러 개를 받는다."""

    def __init__(self, cfg):
        import anthropic
        key = (cfg.get("anthropic_api_key") or "").strip()
        if not key:
            raise RuntimeError("설정 → AI 상품명에서 Anthropic API 키를 먼저 넣어 주세요.")
        self.anthropic = anthropic
        self.client = anthropic.Anthropic(api_key=key, max_retries=4)
        self.cfg = cfg
        self.lock = threading.Lock()
        self.usage = {"input": 0, "output": 0, "calls": 0}
        guide = (cfg.get("ai_guide") or "").strip()
        self.system = AI_SYSTEM.format(max_len=int(cfg.get("name_max_len") or 50),
                                       guide=f"\n추가 지침:\n{guide}" if guide else "")

    def name_batch(self, items, per_product):
        """items: [{key, name, category, tags}] → {key: [이름...]}"""
        lines = [{"key": it["key"], "원본상품명": it["name"], "카테고리": it["category"],
                  "참고키워드": it.get("tags", [])[:10]} for it in items]
        prompt = (f"아래 상품마다 새 상품명을 {per_product}개씩 지어 주세요. key는 그대로 돌려주세요.\n\n"
                  + json.dumps(lines, ensure_ascii=False))
        model = self.cfg.get("ai_model") or "claude-opus-5-5"
        kwargs = dict(
            model=model,
            max_tokens=16000,
            system=[{"type": "text", "text": self.system, "cache_control": {"type": "ephemeral"}}],
            messages=[{"role": "user", "content": prompt}],
        )
        # 새 옵션은 extra_body/extra_headers로 보낸다 — 설치된 anthropic 라이브러리가 예전 버전이어도 그대로 전달됨
        extra = {"output_config": {"effort": self.cfg.get("ai_effort") or "low", "format": {"type": "json_schema", "schema": AI_SCHEMA}}}
        headers = {}
        if model in ("claude-opus-5-5", "claude-opus-5", "claude-fable-5-1", "claude-sonnet-5-5"):
            # 안전 분류기가 거절하면 서버가 다른 모델로 다시 시도한다.
            extra["fallbacks"] = "default"
            headers["anthropic-beta"] = "server-side-fallback-2026-07-01"
        resp = self.client.messages.create(**kwargs, extra_body=extra, extra_headers=headers or None)
        with self.lock:
            self.usage["input"] += resp.usage.input_tokens + (resp.usage.cache_read_input_tokens or 0)
            self.usage["output"] += resp.usage.output_tokens
            self.usage["calls"] += 1
        if resp.stop_reason == "refusal":
            raise RuntimeError("AI가 이 묶음의 요청을 거절했습니다.")
        if resp.stop_reason == "max_tokens":
            raise RuntimeError("AI 응답이 너무 길어 잘렸습니다. 설정에서 '한 번에 보낼 상품 수'를 줄이세요.")
        text = next((b.text for b in resp.content if b.type == "text"), "")
        data = json.loads(text)
        return {str(x["key"]): [n for n in x["names"] if isinstance(n, str)] for x in data.get("items", [])}


class FakeAiNamer:
    """시연 모드용: API를 부르지 않고 원본 단어 순서를 돌리고 흔한 단어 하나를 붙여 'AI' 이름을 흉내 낸다."""
    WORDS = ("다용도", "생활용품", "가정용", "사무용", "실내용", "휴대용", "선물용", "인테리어", "정리용품", "편의용품")

    def __init__(self, cfg):
        self.cfg = cfg
        self.usage = {"input": 0, "output": 0, "calls": 0}

    def name_batch(self, items, per_product):
        import time as _t
        _t.sleep(0.3)
        self.usage["calls"] += 1
        out = {}
        for it in items:
            toks = tokens(it["name"])
            rnd = random.Random("ai" + it["key"])
            words = list(self.WORDS)
            rnd.shuffle(words)
            names = []
            for i in range(per_product):
                k = (i + 1) % max(1, len(toks))
                names.append(" ".join(toks[:1] + [words[i % len(words)]] + toks[1:][k:] + toks[1:][:k]))
            out[it["key"]] = names
        return out
