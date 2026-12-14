"""[기능 2] 생성된 코멘트를 평가하는 모듈 (LLM-as-judge + 값싼 문자열 유사도).

평가는 두 갈래로 한다.
1) 문자열 유사도 (파이썬 표준 라이브러리, API 호출 없음)
   - 새 코멘트 vs 최근 코멘트 / 예시 코멘트 전체가 얼마나 겹치는지 (2글자 조각 Jaccard)
   - 새 코멘트의 문장 중 예시·최근 코멘트 문장을 거의 그대로 베낀 것이 있는지 (difflib)
2) LLM 평가자 (Gemini를 '검수자' 역할로 한 번 더 호출, JSON으로만 답하게 함)
   - 최근 코멘트와 비슷한 정도, 예시 베끼기, 말투, 사실 충실도, 종합 점수, 피드백

둘 중 하나라도 기준에 못 미치면 '불합격'으로 보고, 피드백을 붙여 다시 생성한다
(재생성 반복문은 ai_comment.py에 있다).
"""

import json
import os
import re
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from typing import List, Optional

import llm

# ---- 합격 기준 (발표 때 설명하기 쉽도록 상수로 모아 둠) ----
LEXICAL_SIMILARITY_THRESHOLD = 0.6  # 전체 코멘트 2글자 조각 겹침 비율이 이보다 크면 '너무 비슷함'
COPIED_SENTENCE_THRESHOLD = 0.85    # 문장 하나가 이 비율 이상 같으면 '베낀 문장'
MIN_SENTENCE_CHARS = 12             # 너무 짧은 문장("지도하겠습니다")은 베끼기 검사에서 제외
MIN_JUDGE_SCORE = 7                 # LLM 종합 점수가 이보다 낮으면 불합격
MAX_JUDGE_SIMILARITY = 7            # LLM이 본 '최근 코멘트와 비슷한 정도'가 이 이상이면 불합격


def judge_enabled() -> bool:
    """환경변수 JUDGE_ENABLED=false 로 평가 루프 전체를 끌 수 있다 (기본: 켜짐)."""
    value = os.getenv("JUDGE_ENABLED", "true").strip().lower()
    return value not in ("0", "false", "no", "off")


# ---------------------------------------------------------------------------
# 1) 문자열 유사도
# ---------------------------------------------------------------------------

def _normalize(text: str) -> str:
    """공백과 문장부호를 지워서 글자만 남긴다. (한글은 '글자'로 취급되어 남는다)"""
    return re.sub(r"[\W_]+", "", text)


def bigram_jaccard(a: str, b: str) -> float:
    """두 글의 '2글자 조각' 집합이 얼마나 겹치는지 (0.0 ~ 1.0).

    예) "실력향상" → {"실력", "력향", "향상"}
    겹치는 조각 수 / 전체 조각 수. 이름만 바꾸고 문장을 그대로 쓰면 1.0에 가까워진다.
    """
    a, b = _normalize(a), _normalize(b)
    grams_a = {a[i:i + 2] for i in range(len(a) - 1)}
    grams_b = {b[i:i + 2] for i in range(len(b) - 1)}

    if not grams_a or not grams_b:
        return 0.0

    return len(grams_a & grams_b) / len(grams_a | grams_b)


def split_sentences(text: str) -> List[str]:
    """마침표·물음표·느낌표·줄바꿈 기준으로 문장을 나눈다."""
    parts = re.split(r"[.!?\n]+", text)
    return [p.strip(" -") for p in parts if p.strip(" -")]


def find_copied_sentences(
    comment: str,
    references: List[str],
    allowed_sources: List[str],
) -> List[str]:
    """comment의 문장 중 references(예시·최근 코멘트)의 문장을 거의 그대로 쓴 것을 찾는다.

    allowed_sources: 선생님이 직접 입력한 내용(초반 내용, 보완점, 지도 계획).
    선생님 입력에서 온 문장은 정당하므로, 그와 비슷한 문장은 베끼기로 보지 않는다.
    """
    reference_sentences = [s for ref in references for s in split_sentences(ref)]
    allowed_sentences = [s for src in allowed_sources for s in split_sentences(src)]

    copied = []

    for sentence in split_sentences(comment):
        norm = _normalize(sentence)

        if len(norm) < MIN_SENTENCE_CHARS:
            continue

        # 선생님 입력을 다듬은 문장이면 통과
        if any(
            SequenceMatcher(None, norm, _normalize(src)).ratio() >= 0.6
            for src in allowed_sentences
        ):
            continue

        if any(
            SequenceMatcher(None, norm, _normalize(ref)).ratio() >= COPIED_SENTENCE_THRESHOLD
            for ref in reference_sentences
        ):
            copied.append(sentence)

    return copied


# ---------------------------------------------------------------------------
# 2) LLM 평가자
# ---------------------------------------------------------------------------

JUDGE_SYSTEM_PROMPT = """너는 수학 학원이 학부모에게 보내는 문자 코멘트를 검수하는 평가자다.
주어진 기준으로 코멘트를 엄격하게 평가하고, 반드시 JSON 객체 하나만 출력한다.
JSON 밖에 다른 글, 설명, 마크다운 코드블록을 쓰지 않는다."""

JUDGE_JSON_FORMAT = """{
  "similarity_to_recent": 0~10 정수 (최근 코멘트와 문장·시작 표현·핵심 표현이 겹치는 정도. 최근 코멘트가 없으면 0),
  "copied_from_examples": true/false (예시 코멘트의 문장이나 시작 표현을 거의 그대로 가져왔으면 true),
  "tone_appropriate": true/false (선생님이 학부모에게 보내는 정중하고 따뜻한 존댓말 문자 말투이면 true),
  "content_faithful": true/false (학생 정보에 있는 사실만 썼으면 true. 정보에 없는 점수·단원·교재·행동·사건을 지어냈으면 false),
  "score": 0~10 정수 (종합 점수),
  "feedback": "다시 쓸 때 고칠 점을 한국어로 1~2문장"
}"""


def _to_bool(value, default: bool) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        if value.strip().lower() in ("true", "yes", "1"):
            return True
        if value.strip().lower() in ("false", "no", "0"):
            return False
    return default


def _to_score(value) -> Optional[float]:
    try:
        return max(0.0, min(10.0, float(value)))
    except (TypeError, ValueError):
        return None


def parse_judge_json(text: str) -> Optional[dict]:
    """평가자 응답에서 JSON을 꺼낸다. 깨진 JSON이면 None을 돌려준다.

    ```json ... ``` 로 감싸거나 앞뒤에 말을 붙여도 처음 '{'부터 마지막 '}'까지를 읽는다.
    빠진 필드는 '통과' 쪽 기본값으로 채운다 (평가 실패로 코멘트를 버리지 않기 위해).
    """
    match = re.search(r"\{.*\}", text or "", re.DOTALL)

    if not match:
        return None

    try:
        raw = json.loads(match.group(0))
    except json.JSONDecodeError:
        return None

    if not isinstance(raw, dict):
        return None

    return {
        "similarity_to_recent": _to_score(raw.get("similarity_to_recent")) or 0.0,
        "copied_from_examples": _to_bool(raw.get("copied_from_examples"), False),
        "tone_appropriate": _to_bool(raw.get("tone_appropriate"), True),
        "content_faithful": _to_bool(raw.get("content_faithful"), True),
        "score": _to_score(raw.get("score")),
        "feedback": str(raw.get("feedback") or "").strip(),
    }


def _numbered(texts: List[str], label: str) -> str:
    if not texts:
        return "(없음)"
    return "\n\n".join(f"[{label} {i + 1}]\n{t}" for i, t in enumerate(texts))


def build_judge_prompt(
    comment: str,
    student_info_text: str,
    mode: str,
    recent_comments: List[str],
    examples: List[str],
    teacher_requests: List[str],
) -> str:
    """평가자에게 줄 프롬프트. mode="generate"(새로 생성) / "revise"(채팅 수정)."""
    if mode == "revise":
        # 수정본은 선생님이 직접 요청한 결과이므로 유사도·예시 베끼기는 보지 않는다.
        # 선생님이 채팅으로 알려준 내용은 '사실'로 인정한다.
        return f"""다음은 선생님의 수정 요청을 반영해 고쳐 쓴 학부모 문자 코멘트다.
말투(tone_appropriate)와 사실 충실도(content_faithful)만 평가하라.
similarity_to_recent는 0, copied_from_examples는 false로 두어라.

학생 정보:
{student_info_text}

선생님이 채팅으로 요청한 내용 (여기 나온 사실도 사용해도 된다):
{_numbered(teacher_requests, "요청")}

평가할 코멘트:
{comment}

평가 기준:
- 일반적인 격려나 "앞으로 지도하겠다" 같은 다짐은 지어낸 사실로 보지 않는다.
- 구체적인 점수, 단원, 교재, 학생 행동, 사건이 학생 정보나 선생님 요청에 없으면 content_faithful=false.

아래 형식의 JSON만 출력하라:
{JUDGE_JSON_FORMAT}"""

    return f"""다음은 AI가 새로 작성한 학부모 문자 코멘트다. 기준에 따라 평가하라.

학생 정보:
{student_info_text}

이 학원이 최근에 보낸 코멘트 (새 코멘트는 이것들과 달라야 한다):
{_numbered(recent_comments, "최근")}

작성자에게 말투 참고용으로 준 예시 코멘트 (문장을 베끼면 안 된다):
{_numbered(examples, "예시")}

평가할 코멘트:
{comment}

평가 기준:
- 최근 코멘트와 같은 문장, 같은 시작 표현, 같은 마무리 문장, 같은 핵심 표현을 쓸수록 similarity_to_recent가 높다.
- 예시 코멘트의 문장을 이름만 바꿔 쓰거나 거의 그대로 쓰면 copied_from_examples=true.
- 일반적인 격려나 "앞으로 지도하겠다" 같은 다짐은 지어낸 사실로 보지 않는다.
- 구체적인 점수, 단원, 교재, 학생 행동, 사건이 학생 정보에 없으면 content_faithful=false.
- score는 위 항목과 자연스러움을 모두 고려한 종합 점수다.

아래 형식의 JSON만 출력하라:
{JUDGE_JSON_FORMAT}"""


def call_judge(prompt: str) -> Optional[dict]:
    """평가자 LLM을 호출한다. 호출 실패나 JSON 파싱 실패 시 None (= 평가 생략, 코멘트 통과)."""
    try:
        text = llm.generate_text(
            prompt,
            system_instruction=JUDGE_SYSTEM_PROMPT,
            temperature=0.0,  # 평가는 일관되게
            json_output=True,
            models=llm.JUDGE_MODELS,
        )
    except Exception as e:
        print(f"JUDGE ERROR | {repr(e)}")
        return None

    parsed = parse_judge_json(text)

    if parsed is None:
        print(f"JUDGE PARSE ERROR | raw={text[:200]!r}")

    return parsed


# ---------------------------------------------------------------------------
# 3) 종합 판정
# ---------------------------------------------------------------------------

@dataclass
class Evaluation:
    passed: bool
    reasons: List[str] = field(default_factory=list)  # 불합격 이유 (한국어)
    feedback: str = ""                                 # LLM 평가자의 피드백
    score: Optional[float] = None
    judge: Optional[dict] = None                       # LLM 평가 원본 (실패 시 None)
    max_similarity_recent: float = 0.0
    max_similarity_examples: float = 0.0
    copied_sentences: List[str] = field(default_factory=list)

    def retry_feedback(self) -> str:
        """다음 생성 프롬프트에 붙일 피드백 문장."""
        lines = [f"- {r}" for r in self.reasons]
        if self.feedback:
            lines.append(f"- 검수자 의견: {self.feedback}")
        for sentence in self.copied_sentences:
            lines.append(f"- 이 문장은 쓰지 말 것: {sentence}")
        return "\n".join(lines)

    def rank_key(self):
        """여러 시도 중 '가장 좋은 것'을 고르는 기준: 합격 > 점수 높음 > 유사도 낮음."""
        similarity = max(self.max_similarity_recent, self.max_similarity_examples)
        return (self.passed, self.score if self.score is not None else 0.0, -similarity)

    def to_dict(self) -> dict:
        return {
            "passed": self.passed,
            "score": self.score,
            "feedback": self.feedback,
            "reasons": self.reasons,
            "judge": self.judge,
            "lexical": {
                "max_similarity_recent": round(self.max_similarity_recent, 3),
                "max_similarity_examples": round(self.max_similarity_examples, 3),
                "copied_sentences": self.copied_sentences,
                "threshold": LEXICAL_SIMILARITY_THRESHOLD,
            },
        }


def evaluate_generated(
    comment: str,
    student_info_text: str,
    teacher_inputs: List[str],
    recent_comments: List[str],
    shown_examples: List[str],
    all_examples: List[str],
    use_llm_judge: bool = True,
) -> Evaluation:
    """새로 생성한 코멘트를 평가한다 (유사도 + 베끼기 + 말투 + 사실 충실도)."""
    reasons = []

    # --- 문자열 유사도 (항상 계산; API 호출 없음) ---
    sim_recent = max((bigram_jaccard(comment, r) for r in recent_comments), default=0.0)
    sim_examples = max((bigram_jaccard(comment, e) for e in all_examples), default=0.0)
    copied = find_copied_sentences(comment, all_examples + recent_comments, teacher_inputs)

    if sim_recent > LEXICAL_SIMILARITY_THRESHOLD:
        reasons.append(f"최근 코멘트와 표현이 너무 비슷함 (문자열 유사도 {sim_recent:.2f})")
    if sim_examples > LEXICAL_SIMILARITY_THRESHOLD:
        reasons.append(f"예시 코멘트와 표현이 너무 비슷함 (문자열 유사도 {sim_examples:.2f})")
    if copied:
        reasons.append(f"예시·최근 코멘트의 문장을 거의 그대로 쓴 문장이 {len(copied)}개 있음")

    # --- LLM 평가 ---
    judge = None
    if use_llm_judge:
        judge = call_judge(
            build_judge_prompt(
                comment, student_info_text, "generate",
                recent_comments, shown_examples, teacher_requests=[],
            )
        )

    # judge가 None(호출/파싱 실패)이면 LLM 기준은 건너뛴다 = 코멘트를 받아들인다.
    if judge is not None:
        if judge["score"] is not None and judge["score"] < MIN_JUDGE_SCORE:
            reasons.append(f"종합 점수가 낮음 ({judge['score']:.0f}/10)")
        if recent_comments and judge["similarity_to_recent"] >= MAX_JUDGE_SIMILARITY:
            reasons.append(f"검수자가 보기에 최근 코멘트와 비슷함 ({judge['similarity_to_recent']:.0f}/10)")
        if judge["copied_from_examples"]:
            reasons.append("검수자가 보기에 예시 코멘트를 베낌")
        if not judge["tone_appropriate"]:
            reasons.append("학부모에게 보내는 정중하고 따뜻한 말투가 아님")
        if not judge["content_faithful"]:
            reasons.append("학생 정보에 없는 사실을 지어냄")

    return Evaluation(
        passed=not reasons,
        reasons=reasons,
        feedback=judge["feedback"] if judge else "",
        score=judge["score"] if judge else None,
        judge=judge,
        max_similarity_recent=sim_recent,
        max_similarity_examples=sim_examples,
        copied_sentences=copied,
    )


def evaluate_revision(
    comment: str,
    student_info_text: str,
    teacher_requests: List[str],
) -> Evaluation:
    """채팅 수정본을 평가한다 (말투 + 사실 충실도만, 유사도는 보지 않음)."""
    judge = call_judge(
        build_judge_prompt(
            comment, student_info_text, "revise",
            recent_comments=[], examples=[], teacher_requests=teacher_requests,
        )
    )

    reasons = []
    if judge is not None:
        if not judge["tone_appropriate"]:
            reasons.append("학부모에게 보내는 정중하고 따뜻한 말투가 아님")
        if not judge["content_faithful"]:
            reasons.append("학생 정보나 선생님 요청에 없는 사실을 지어냄")

    return Evaluation(
        passed=not reasons,
        reasons=reasons,
        feedback=judge["feedback"] if judge else "",
        score=judge["score"] if judge else None,
        judge=judge,
    )
