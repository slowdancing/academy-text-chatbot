"""학부모 코멘트 생성 / 채팅 수정 로직.

흐름 요약
- [기능 1] 다양성: 예시는 '말투 참고용'으로만, 요청마다 일부만 무작위로 뽑아 순서도 섞는다.
  최근 코멘트를 받아 "이것들과 겹치지 말 것"을 지시하고, temperature를 높여 표현을 다양하게.
- [기능 2] 평가 루프: 생성 → 평가(judge.py) → 불합격이면 피드백을 붙여 다시 생성.
  최대 3번(재시도 2번) 시도하고 그중 가장 좋은 결과를 돌려준다.
- [기능 3] 채팅 수정: 지금 코멘트 + 대화 기록 전체를 보고 '마지막 요청'을 반영해 고친다.
  이전 요청들도 계속 지키도록 지시한다. 수정본도 평가(말투·사실 충실도)한다.
"""

import random
from typing import List, Optional, Tuple

import judge
import llm
from schemas import ChatMessage, StudentInfo

# ---- 설정값 ----
MAX_ATTEMPTS = 3              # 최초 1번 + 재시도 2번
NUM_EXAMPLES_PER_REQUEST = 4  # 요청마다 예시 몇 개를 보여 줄지
MAX_RECENT_COMMENTS = 8       # 프롬프트에 넣을 최근 코멘트 최대 개수 (앞에서부터 = 앱이 중요한 것부터 보냄)
MAX_CHAT_MESSAGES = 20        # 프롬프트에 넣을 채팅 메시지 최대 개수 (너무 길어지는 것 방지)
GENERATE_TEMPERATURE = 1.2    # 새로 쓸 때: 높게 → 표현 다양 (Gemini 기본값 1.0)
REVISE_TEMPERATURE = 0.7      # 고칠 때: 낮게 → 요청한 부분만 차분히 수정


# 선생님이 실제로 보냈던 코멘트들. 말투·길이·흐름 참고용이며, 문장을 베끼면 안 된다.
# (내용은 원문 그대로 보존. 맞춤법 오류는 프롬프트에서 따라 하지 말라고 지시한다.)
EXAMPLE_COMMENTS = [
    """-이번 월말평가는 응용단계로 월말평가를 실시하였습니다
은호의 꾸준한 학습과 노력으로 사고력문제들은 잘풀어 내고 있습니다
C단계문제들도 잘 풀고 있으며
식쓰는 지도와 함께 글씨지도도 꾸준히 하고 있습니다
5학년 2학기 선행이들어 가고 있으며 2학기 개념들을 잘 습득하여 빠른속도로 문제를 풀어가고 있습니다
2학기 선행하면서  사고력이요한  C 단계문제를 무리없이  진행할 예정입니다
정학한 개념정리와 그 개념이 사고력 문제푸는데 이어질수 있도록 지도하겠습니다.""",
    """-이번 월말평가는 응용단계로 월말평가를 실시하였습니다
하윤이의 꾸준한 학습과 노력으로 사과력문제들은 잘풀어 내고 있습니다
문제푸는 속도도 빨라지고 속도에 따른 오답은 없습니다
5학년 2학기 선행이들어 가고 있으며 2학기 개념들을 잘 습득하여 빠른속도로 문제를 풀어가고 있습니다
2학기 선행하면서  사고력이요한  C 단계문제를 무리없이  진행할 예정입니다
정학한 개념정리와 그 개념이 사고력 문제푸는데 이어질수 있도록 지도하겠습니다.""",
    """-이번 월말평가는 응용단계로 월말평가를 실시하였습니다
효원이의 꾸준한 학습과 노력으로 사고력문제들을 잘풀어 내고 있습니다
문제푸는 속도도 빨라지고 있고 속도에 따른 오답은 없습니다
6단원 도형파트는 어려워 하고 있지만 기본문제는 무리없이 풀고 있으며 응용문제들도 80%풀어내고 있습니다
도형의 개념에 대해 다시 설명하였고 저에게도 설명하게 하였습니다
정학한 개념정리와 그 개념이 사고력 문제푸는데 이어질수 있도록 지도하겠습니다.""",
    """-이번 월말평가는 응용단계로 월말평가를 실시하였습니다
소온이의 꾸준한 학습과 노력으로 사과력문제들은 잘풀어 내고 있습니다
문제푸는 속도도 빨라지고 속도에 따른 오답은 없습니다
5학년 2학기 선행이들어 가고 있으며 2학기 개념들을 잘 습득하여 빠른속도로 문제를 풀어가고 있습니다
2학기 선행하면서  사고력이요한  C 단계문제를 무리없이  진행할 예정입니다
정학한 개념정리와 그 개념이 사고력 문제푸는데 이어질수 있도록 지도하겠습니다.""",
    """-이번 월말평가는 응용단계로 월말평가를 실시하였습니다
재윤이의 꾸준하고 성실한 공부 습관으로 실력이 점점 향상되고 있습니다
사고력이  향상되어 문제 의도를 잘 파악하여 응용문제들도 잘풀어 냅니다
숨은 실력을 더 꺼내서 문제에 잘 적용할수 있도록 계속 지도 하겠습니다.""",
    """-이번 월말평가는 응용단계로 월말평가를 실시하였고 시원이는 3.4단원 모두 만점을 받았습니다
시원이는 개념이해도가 빠르고 정확하게 문제도 잘풀어냅니다
사고력이 필요한 문제들도 잘풀어나가고 있습니다
최상위 교재와
5학년 2학기 선행들어 가고 있으며 2학기 개념들을 잘 습득하여 빠른속도로 문제를 풀어가고 있습니다
선행은 기본연산교재를 병행하지만 시원이는 연산부분이 따로 필요치 않은걸로 판단되어 병행하지 않았습니다
필요시 추가로 학습할 계획입니다
정학한 개념정리와 그 개념이 사고력 문제푸는데 이어질수 있도록 지도하겠습니다.""",
    """-이번 월말평가는 응용단계로 월말평가를 실시하였습니다
예준이는 3단원 만점을 받았습니다
예준이의 꾸준한 학습과 노력으로 사과력문제들은 잘풀어 내고 있고 실력이 결과로 나오고 있습니다
5학년 2학기 선행이들어 가고 있으며 2학기 개념들을 잘 습득하여 빠른속도로 문제를 풀어가고 있습니다
2학기 선행하면서 최상위를 무리없이 천천히 진행할 예정입니다
정학한 개념정리와 그 개념이 사고력 문제푸는데 이어질수 있도록 지도하겠습니다.""",
    """-이번 월말평가는 응용단계로 월말평가를 실시하였습니다
정우의 꾸준하고 성실한 공부 습관으로 실력이 점점 향상되고 있습니다
사고력이  향상되어 문제 의도를 잘 파악하여 응용문제들도 잘풀어 냅니다
글씨가 너무 작고 흐릿하여 글씨 지도를 이제 본격적으로 할예정입니다
집에서도 습관들일수 있도록 글씨지도 부탁드립니다.""",
    """-이번 월말평가는 응용단계로 월말평가를 실시하였습니다
건우는 3단원 만점을 받았습니다
꾸준하고 성실한 공부 습관으로 좋은 결과가 나왔습니다
4단원 오답의 경우도 숫자를 잘못적어 틀린오답들 입니다
문제푸는 데 있어 집중도를 높여 문제를 정확히 보고 풀수있도록 지도 하겠습니다
글씨가 너무 커서 글씨 지도도 함깨하고 있습니다
집에서도 습관들일수 있도록 글씨지도 부탁드리며
만점에 대한 칭찬과 격려 부탁드립니다.""",
    """-이번 월말평가는 응용단계로 월말평가를 실시하였습니다
리우는 꾸준한 학습과 노력으로 사과력문제들은 잘풀어 내고 있습니다
문제푸는 속도도 빨라지고 속도에 따른 오답은 없습니다
5학년 2학기 선행이들어 가고 있으며 2학기 개념들을 잘 습득하여 빠른속도로 문제를 풀어가고 있습니다
2학기 선행하면서 최상위를 무리없이 천천히 진행할 예정입니다
정학한 개념정리와 그 개념이 사고력 문제푸는데 이어질수 있도록 지도하겠습니다.""",
    """- 이번 월말평가는 응용단계로 월말평가를 실시하였습니다
4단원 도형의이동문제도 문제를 제대로 읽지않아 틀린문제들이 대부분이고 혼자 다 고쳐냈습니다
디딤돌 응용서도 오답 많이 없이 잘풀어오고 수업시간에도 3장은 여유롭게 풀고 갑니다
윤슬이 실력이 많이 향상되었습니다
칭찬과 격력 많이 부탁드립니다.""",
    """-이번 월말평가는 응용단계로 월말평가를 실시하였습니다 아깝게도 계산실수로 오답이 나왔습니다
종혁이는 응용교재 풀이를 함에있어 처음접하는 문제들을 고민하고 풀어냄으로 사고력이 많이 향상되었습니다
글씨와 풀이과정도 안정적으로 되어가고 있습니다
2학기선행과 더불어 1학기 쎈C 단계 사고력 문제를 접하여 조금 더 응용력과 사고력을 끌어내 볼 계획입니다
저번 상담주신 내용 참고하여 무리하지 않게 진행할 예정이고
앞으로도 글씨랑 공부하는 습관이 잘 자리 잡아갈수 있도록 지도하겠습니다.""",
    """- 이번 월말평가는 응용단계로 월말평가를 실시하였고 지호는 4단원 만점을 받았습니다
지호가 어려워 하던 도형의 이동단원을 아주 정확하게 잘풀었습니다
지호는 문제를 정확이 읽지 않아 오답이 나옵니다
문제를 소리내서 읽도록 지도하고 있고 서술형 문제들은 집에서도 소리내서 읽도록 지도 부탁드립니다
쎈C단계 문제풀이는  사고력이 많이 필요하여 다양한 응용문제로 사고력을 더 키운후 2학기 선행과 함께 진행할 예정입니다.""",
    """-이번 월말평가는 빠른시간  잘 풀었습니다
꾸준한 학습으로 응용서 마무리가 되면 실력이 더 향상될수 있을거라 생각됩니다
응용서도 역시 도형의 이동 단원에서 오답과 모르는 문제들이 많이 나오고 있는 상황입니다
4단원은 다양한문제 풀이로 다시 학습할 예정입니다
꾸준한 학습 이어갈수 있도록 지도하겠습니다.""",
]


# 새로 쓸 때와 고칠 때 모두 지키는 공통 작성 규칙
WRITING_RULES = """작성 규칙:
- 출력은 코멘트 본문만 작성할 것 (제목, 번호, 따옴표, 마크다운 기호 금지)
- 4~6문장으로 작성할 것
- 학원 선생님이 학부모에게 문자 보내는 느낌의 정중하고 따뜻한 존댓말로 쓸 것
- 너무 AI처럼 과장된 표현을 쓰지 말 것 ("매우 훌륭합니다", "탁월합니다", "놀라운 성과입니다" 등 금지)
- 보완점은 부드럽게 말하되 숨기지 말 것
- 학생 정보에 없는 사실(점수, 단원, 교재, 학생의 행동, 사건)을 지어내지 말 것"""


def _clean(texts: List[str]) -> List[str]:
    """빈 문자열과 중복을 제거한다 (순서 유지)."""
    seen = set()
    result = []
    for t in texts:
        t = (t or "").strip()
        if t and t not in seen:
            seen.add(t)
            result.append(t)
    return result


def format_student_info(data: StudentInfo) -> str:
    """학생 정보를 프롬프트용 텍스트로 만든다. (생성·수정·평가 프롬프트가 함께 쓴다)"""
    # 단원 이름이 비어 있는 평가 칸(앱에서 비워 둔 칸)은 빼서 모델이 헷갈리지 않게 한다.
    test_summary = "\n".join(
        f"  - {r.unit}: {r.total}문항 중 {r.correct}개 정답"
        for r in data.test_results
        if r.unit.strip()
    ) or "  - (이번에는 평가 없음)"

    units_summary = "\n".join(
        f"  - {unit}" for unit in data.units if unit.strip()
    ) or "  - (없음)"

    return f"""- 이름: {data.student_name}
- 학년: {data.grade}
- 주차: {data.week}
- 출결: {data.attendance}
- 학습 교재: {data.books}
- 학습 단원:
{units_summary}
- 수업 태도: {data.attitude}
- 과제 제출률: {data.homework_submit}
- 과제 완성도: {data.homework_quality}
- 평가 결과:
{test_summary}
- AI가 참고해야 할 초반 내용: {data.reference_note}
- 보완이 필요한 부분: {data.weak_points}
- 향후 지도 계획: {data.plan}"""


def sample_examples(k: int = NUM_EXAMPLES_PER_REQUEST) -> List[str]:
    """[기능 1] 예시 중 k개를 무작위로 뽑는다. random.sample은 순서도 섞어서 돌려준다.

    매번 같은 예시를 같은 순서로 보여 주면 모델이 그 문장을 따라 쓰기 쉽다.
    """
    return random.sample(EXAMPLE_COMMENTS, k=min(k, len(EXAMPLE_COMMENTS)))


# ---------------------------------------------------------------------------
# [기능 1] 새 코멘트 생성 프롬프트
# ---------------------------------------------------------------------------

def build_prompt(
    data: StudentInfo,
    examples: List[str],
    recent_comments: List[str],
    retry_feedback: str = "",
    previous_attempt: str = "",
) -> str:
    examples_text = "\n\n".join(
        f"[참고 예시 {i + 1}]\n{ex}" for i, ex in enumerate(examples)
    )

    prompt = f"""너는 초등 수학 학원 선생님이다.
학부모에게 보낼 학습 안내 문자에 들어갈 코멘트를 작성해라.

아래 예시들은 이 학원의 말투, 길이, 문장 흐름만 보여 주는 '참고 자료'다.
예시 사용 규칙:
- 예시의 문장, 첫 문장(시작 표현), 마무리 문장, 특징적인 표현을 그대로 또는 이름만 바꿔 쓰지 말 것
- 예시의 학생 이름, 점수, 단원, 교재, 사건은 이번 학생과 무관하므로 가져오지 말 것
- 예시의 맞춤법 오류는 따라 하지 말 것
- 이번 학생 정보에 맞는 새로운 문장을 직접 만들 것

{examples_text}

{WRITING_RULES}
- 첫 문장은 "AI가 참고해야 할 초반 내용"을 바탕으로 쓰되, 그대로 복사하지 말고 학부모 문자 말투로 다듬을 것
  (초반 내용이 비어 있으면 평가 결과나 이번 수업 내용으로 시작할 것)
- 대략 초반 평가 내용 → 잘하고 있는 점 → 보완할 부분 → 앞으로의 지도 계획 순서로 쓸 것
- 마지막 문장은 앞으로의 지도 다짐으로 끝내되, 매번 같은 문장으로 끝내지 말고 이 학생에 맞게 표현을 바꿀 것

학생 정보:
{format_student_info(data)}
"""

    if recent_comments:
        recent_text = "\n\n".join(
            f"[최근 코멘트 {i + 1}]\n{c}" for i, c in enumerate(recent_comments)
        )
        prompt += f"""
아래는 최근에 이미 보낸 코멘트들이다. 학부모들이 비교해 보면 복사한 것처럼 보이지 않게 써야 한다.
- 이 코멘트들의 문장, 첫 문장의 시작 표현, 마무리 문장, 핵심 표현(예: "꾸준한 학습과 노력으로")을 반복하지 말 것
- 다른 어휘와 다른 문장 구조를 사용할 것

{recent_text}
"""

    if retry_feedback:
        # [기능 2] 평가에서 떨어진 경우, 평가 피드백을 붙여 다시 쓰게 한다.
        prompt += f"""
방금 쓴 코멘트가 검수에서 통과하지 못했다. 아래 피드백을 반영해 처음부터 새로 써라.
검수 피드백:
{retry_feedback}

통과하지 못한 이전 코멘트 (이것과도 다르게 쓸 것):
{previous_attempt}
"""

    return prompt


# ---------------------------------------------------------------------------
# [기능 3] 채팅 수정 프롬프트
# ---------------------------------------------------------------------------

def build_chat_revision_prompt(
    data: StudentInfo,
    current_comment: str,
    history: List[ChatMessage],
    retry_feedback: str = "",
) -> str:
    # 대화 기록을 "선생님: ... / AI 수정본: ..." 형식의 대본으로 만든다.
    recent_history = history[-MAX_CHAT_MESSAGES:]
    earlier = recent_history[:-1]
    latest_request = recent_history[-1].content.strip()

    transcript = "\n\n".join(
        f"선생님 요청: {m.content.strip()}" if m.role == "user"
        else f"AI 수정본:\n{m.content.strip()}"
        for m in earlier
    ) or "(이전 대화 없음)"

    prompt = f"""너는 초등 수학 학원 선생님을 돕는 비서다.
선생님과 대화하면서 학부모에게 보낼 문자 코멘트를 고쳐 쓰는 중이다.

학생 정보:
{format_student_info(data)}

지금까지의 대화 (오래된 순):
{transcript}

현재 코멘트 (이것을 고친다):
{current_comment}

이번 수정 요청:
{latest_request}

수정 규칙:
- "이번 수정 요청"을 반영해 현재 코멘트를 고칠 것
- 앞선 대화에서 선생님이 요청했던 사항(강조할 내용, 말투, 길이 등)도 계속 지킬 것
- 앞선 요청과 이번 요청이 충돌하면 이번 요청을 따를 것
- 요청과 무관한 내용, 말투, 문장 순서는 최대한 유지할 것
- 선생님이 요청에서 새로 알려 준 사실은 써도 되지만, 그 밖의 사실은 지어내지 말 것
- 수정된 코멘트 본문만 출력하고, 설명이나 변경 내역은 쓰지 말 것

{WRITING_RULES}
"""

    if retry_feedback:
        prompt += f"""
방금 고친 코멘트가 검수에서 통과하지 못했다. 아래 피드백도 반영해서 다시 고쳐라.
검수 피드백:
{retry_feedback}
"""

    return prompt


# ---------------------------------------------------------------------------
# 생성 + 평가 반복문
# ---------------------------------------------------------------------------

def _evaluation_summary(
    best_eval: "judge.Evaluation", attempts_log: List[dict], judge_on: bool
) -> dict:
    """API 응답에 담을 평가 메타데이터 (시도 횟수, 최종 점수, 피드백 등)."""
    summary = best_eval.to_dict()
    summary.update({
        "judge_enabled": judge_on,
        "attempts": len(attempts_log),
        "attempt_log": attempts_log,
    })
    return summary


def generate_ai_comment(
    data: StudentInfo, recent_comments: Optional[List[str]] = None
) -> Tuple[str, dict]:
    """[기능 1 + 2] 새 코멘트를 만들고, 평가해서 불합격이면 최대 2번 다시 만든다.

    돌려주는 값: (가장 좋은 코멘트, 평가 메타데이터)
    """
    recent = _clean(recent_comments or [])[:MAX_RECENT_COMMENTS]
    examples = sample_examples()
    judge_on = judge.judge_enabled()

    teacher_inputs = [data.reference_note, data.weak_points, data.plan]
    student_info_text = format_student_info(data)

    attempts = []       # (코멘트, 평가) 목록
    attempts_log = []   # 응답에 담을 시도별 요약
    feedback = ""
    previous = ""

    # 평가를 끄면 한 번만 생성한다 (예전 동작과 같음).
    max_attempts = MAX_ATTEMPTS if judge_on else 1

    for attempt in range(1, max_attempts + 1):
        prompt = build_prompt(data, examples, recent, feedback, previous)
        comment = llm.generate_text(prompt, temperature=GENERATE_TEMPERATURE)

        evaluation = judge.evaluate_generated(
            comment,
            student_info_text,
            teacher_inputs,
            recent,
            shown_examples=examples,
            all_examples=EXAMPLE_COMMENTS,
            use_llm_judge=judge_on,
        )
        attempts.append((comment, evaluation))
        attempts_log.append({
            "attempt": attempt,
            "passed": evaluation.passed,
            "score": evaluation.score,
            "reasons": evaluation.reasons,
        })
        print(f"GENERATE | attempt={attempt} | passed={evaluation.passed} | reasons={evaluation.reasons}")

        if evaluation.passed:
            break

        # 다음 시도에 쓸 피드백 준비
        feedback = evaluation.retry_feedback()
        previous = comment

    # 합격한 것이 있으면 그것을, 없으면 점수가 가장 높은 것을 고른다.
    best_comment, best_eval = max(attempts, key=lambda pair: pair[1].rank_key())
    return best_comment, _evaluation_summary(best_eval, attempts_log, judge_on)


def revise_comment_with_chat(
    data: StudentInfo,
    current_comment: str,
    history: List[ChatMessage],
) -> Tuple[str, dict]:
    """[기능 3] 채팅 기록을 바탕으로 코멘트를 고친다. 수정본도 말투·사실 충실도를 평가한다."""
    if not history or history[-1].role != "user" or not history[-1].content.strip():
        raise ValueError("history의 마지막 메시지는 비어 있지 않은 수정 요청(role=user)이어야 합니다.")

    judge_on = judge.judge_enabled()
    student_info_text = format_student_info(data)
    # 선생님이 채팅으로 알려 준 내용은 평가 때 '사실'로 인정한다.
    teacher_requests = [m.content for m in history if m.role == "user"]

    attempts = []
    attempts_log = []
    feedback = ""
    max_attempts = MAX_ATTEMPTS if judge_on else 1

    for attempt in range(1, max_attempts + 1):
        prompt = build_chat_revision_prompt(data, current_comment, history, feedback)
        revised = llm.generate_text(prompt, temperature=REVISE_TEMPERATURE)

        if judge_on:
            evaluation = judge.evaluate_revision(revised, student_info_text, teacher_requests)
        else:
            evaluation = judge.Evaluation(passed=True)  # 평가 끔 → 그대로 통과
        attempts.append((revised, evaluation))
        attempts_log.append({
            "attempt": attempt,
            "passed": evaluation.passed,
            "score": evaluation.score,
            "reasons": evaluation.reasons,
        })
        print(f"REVISE | attempt={attempt} | passed={evaluation.passed} | reasons={evaluation.reasons}")

        if evaluation.passed:
            break

        feedback = evaluation.retry_feedback()

    best_comment, best_eval = max(attempts, key=lambda pair: pair[1].rank_key())
    return best_comment, _evaluation_summary(best_eval, attempts_log, judge_on)
