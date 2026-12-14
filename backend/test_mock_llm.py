"""API 키 없이 돌리는 테스트: Gemini 호출(llm.generate_text)을 가짜 함수로 바꿔 끼운다.

실행:  cd backend && pip install httpx && python test_mock_llm.py
       (TestClient에 httpx가 필요하다. pytest가 있으면 `pytest test_mock_llm.py`도 가능)

확인하는 것
- [기능 1] 예시를 무작위로 일부만 보여 주는지, 최근 코멘트가 프롬프트에 들어가는지, temperature
- [기능 2] 평가에서 떨어지면 피드백을 붙여 다시 생성하는지 (최대 3번), 가장 좋은 결과를 고르는지,
           평가자 JSON이 깨지면 그냥 통과시키는지, JUDGE_ENABLED=false면 한 번만 생성하는지
- [기능 3] /chat_revise가 대화 기록 전체를 프롬프트에 넣는지, 수정본도 평가하는지
- 예전 앱의 previous_comment / revision_request 방식이 계속 동작하는지
"""

import json
import os

from fastapi.testclient import TestClient

import ai_comment
import judge
import llm
from main import app


class FakeLLM:
    """미리 정해 둔 답을 순서대로 돌려주는 가짜 Gemini.

    writer_replies: 코멘트 작성 호출에 돌려줄 답들
    judge_replies:  평가 호출(system_instruction이 평가자 프롬프트)에 돌려줄 답들
    호출될 때마다 프롬프트와 옵션을 기록해 두어, 테스트에서 내용을 검사할 수 있다.
    """

    def __init__(self, writer_replies, judge_replies=()):
        self.writer_replies = list(writer_replies)
        self.judge_replies = list(judge_replies)
        self.writer_calls = []
        self.judge_calls = []

    def __call__(self, prompt, *, system_instruction=None, temperature=None,
                 json_output=False, models=None):
        call = {"prompt": prompt, "temperature": temperature, "json_output": json_output}
        if system_instruction == judge.JUDGE_SYSTEM_PROMPT:
            self.judge_calls.append(call)
            return self.judge_replies.pop(0)
        self.writer_calls.append(call)
        return self.writer_replies.pop(0)


def install(fake):
    llm.generate_text = fake
    return fake


def judge_json(score=9, similarity=1, copied=False, tone=True, faithful=True, feedback="좋습니다."):
    return json.dumps({
        "similarity_to_recent": similarity,
        "copied_from_examples": copied,
        "tone_appropriate": tone,
        "content_faithful": faithful,
        "score": score,
        "feedback": feedback,
    }, ensure_ascii=False)


STUDENT = {
    "student_name": "강다영",
    "grade": "초4",
    "week": "4주차",
    "attendance": "결석(x)",
    "books": "4-1 라이트쎈",
    "units": ["4.평면도형의 이동", "5.막대그래프"],
    "homework_submit": "100%",
    "homework_quality": "80%",
    "attitude": "좋음",
    "test_results": [
        {"unit": "5단원", "total": 20, "correct": 18},
        {"unit": "", "total": 0, "correct": 0},
    ],
    "weak_points": "도형의 이동 단원에서 오답이 많음",
    "plan": "4단원은 다양한 문제 풀이로 다시 학습할 예정",
    "reference_note": "이번 월말평가는 빠른 시간 안에 잘 풀었습니다",
}

GOOD_COMMENT = (
    "다영이는 이번 평가를 짧은 시간 안에 차분하게 마쳤습니다.\n"
    "막대그래프 단원은 20문항 중 18문항을 맞히며 안정적인 이해를 보여 주었습니다.\n"
    "다만 평면도형의 이동 단원에서는 아직 헷갈려 하는 문제가 보입니다.\n"
    "4단원은 여러 유형의 문제로 한 번 더 다지며 자신감을 키워 가겠습니다."
)
GOOD_COMMENT_2 = (
    "평가 문제를 서두르지 않고 빠르게 풀어낸 점이 인상적이었습니다.\n"
    "과제도 빠짐없이 제출하며 성실하게 수업에 참여하고 있습니다.\n"
    "도형을 돌리고 뒤집는 문제는 조금 더 연습이 필요해 보입니다.\n"
    "다양한 문제로 4단원을 다시 살펴보며 차근차근 채워 가겠습니다."
)
# 예시 코멘트 10번을 이름만 바꿔 거의 그대로 베낀 코멘트 → 문자열 유사도에서 걸려야 한다.
COPIED_COMMENT = ai_comment.EXAMPLE_COMMENTS[9].replace("리우", "다영")


client = TestClient(app)


def setup_function(_=None):
    os.environ["JUDGE_ENABLED"] = "true"


# ---------------------------------------------------------------------------
# [기능 1] 다양성
# ---------------------------------------------------------------------------

def test_prompt_uses_sampled_examples_recent_comments_and_high_temperature():
    setup_function()
    fake = install(FakeLLM([GOOD_COMMENT], [judge_json()]))
    recent = ["지난달 코멘트입니다. 꾸준한 학습과 노력으로 실력이 늘고 있습니다."]

    res = client.post("/generate-comment", json={**STUDENT, "recent_comments": recent})
    assert res.status_code == 200, res.text

    prompt = fake.writer_calls[0]["prompt"]
    assert prompt.count("[참고 예시 ") == ai_comment.NUM_EXAMPLES_PER_REQUEST
    assert "문장, 첫 문장(시작 표현)" in prompt          # 베끼지 말라는 지시
    assert recent[0] in prompt                          # 최근 코멘트가 들어감
    assert "반복하지 말 것" in prompt
    assert fake.writer_calls[0]["temperature"] == ai_comment.GENERATE_TEMPERATURE
    assert " : 0문항" not in prompt and ": 0문항" not in prompt  # 빈 평가 칸은 빠짐


def test_examples_are_randomly_sampled():
    picks = {tuple(ai_comment.sample_examples()) for _ in range(20)}
    assert len(picks) > 1, "요청마다 다른 예시 조합이 뽑혀야 한다"


# ---------------------------------------------------------------------------
# [기능 2] 평가 루프
# ---------------------------------------------------------------------------

def test_lexical_similarity():
    assert judge.bigram_jaccard(COPIED_COMMENT, ai_comment.EXAMPLE_COMMENTS[9]) > 0.6
    assert judge.bigram_jaccard(GOOD_COMMENT, ai_comment.EXAMPLE_COMMENTS[9]) < 0.3


def test_retry_loop_regenerates_with_feedback_and_stops_when_passed():
    setup_function()
    # 1번째: 예시를 베낌(문자열 유사도로 탈락)  2번째: 평가자 점수 5점(탈락)  3번째: 합격
    fake = install(FakeLLM(
        [COPIED_COMMENT, GOOD_COMMENT_2, GOOD_COMMENT],
        [judge_json(score=9), judge_json(score=5, feedback="보완점을 더 구체적으로 써 주세요."), judge_json(score=9)],
    ))

    res = client.post("/generate-comment", json=STUDENT)
    body = res.json()
    ev = body["evaluation"]

    assert body["comment"] == GOOD_COMMENT
    assert ev["attempts"] == 3 and ev["passed"] is True and ev["score"] == 9
    assert [a["passed"] for a in ev["attempt_log"]] == [False, False, True]
    assert len(fake.writer_calls) == 3

    # 2번째 프롬프트에는 1번째 시도의 불합격 이유와 베낀 문장이 들어가야 한다.
    second_prompt = fake.writer_calls[1]["prompt"]
    assert "검수 피드백" in second_prompt
    assert "예시 코멘트와 표현이 너무 비슷함" in second_prompt
    assert "이 문장은 쓰지 말 것" in second_prompt
    # 3번째 프롬프트에는 2번째 시도의 평가자 피드백이 들어가야 한다.
    assert "보완점을 더 구체적으로 써 주세요." in fake.writer_calls[2]["prompt"]


def test_retry_loop_returns_best_attempt_after_max_attempts():
    setup_function()
    fake = install(FakeLLM(
        ["첫 번째 코멘트입니다. 평가를 잘 마쳤습니다.", GOOD_COMMENT, "세 번째 코멘트입니다. 앞으로도 지도하겠습니다."],
        [judge_json(score=4), judge_json(score=6), judge_json(score=5)],
    ))

    body = client.post("/generate-comment", json=STUDENT).json()

    assert len(fake.writer_calls) == ai_comment.MAX_ATTEMPTS  # 최대 3번에서 멈춤
    assert body["evaluation"]["attempts"] == 3
    assert body["evaluation"]["passed"] is False
    assert body["comment"] == GOOD_COMMENT                   # 가장 점수가 높은(6점) 시도
    assert body["evaluation"]["score"] == 6


def test_too_similar_to_recent_comment_triggers_retry():
    setup_function()
    recent = [GOOD_COMMENT]
    fake = install(FakeLLM([GOOD_COMMENT, GOOD_COMMENT_2], [judge_json(), judge_json()]))

    body = client.post("/generate-comment", json={**STUDENT, "recent_comments": recent}).json()

    assert body["comment"] == GOOD_COMMENT_2
    assert body["evaluation"]["attempts"] == 2
    assert "최근 코멘트와 표현이 너무 비슷함" in body["evaluation"]["attempt_log"][0]["reasons"][0]


def test_malformed_judge_json_is_accepted():
    setup_function()
    fake = install(FakeLLM([GOOD_COMMENT], ["죄송하지만 평가할 수 없습니다 {깨진 json"]))

    body = client.post("/generate-comment", json=STUDENT).json()

    assert body["comment"] == GOOD_COMMENT
    assert body["evaluation"]["attempts"] == 1
    assert body["evaluation"]["passed"] is True
    assert body["evaluation"]["judge"] is None
    assert len(fake.judge_calls) == 1


def test_judge_json_in_code_fence_with_string_values_is_parsed():
    parsed = judge.parse_judge_json(
        '```json\n{"score": "8", "tone_appropriate": "false", "feedback": "말투를 부드럽게"}\n```'
    )
    assert parsed["score"] == 8.0
    assert parsed["tone_appropriate"] is False
    assert parsed["content_faithful"] is True  # 빠진 값은 통과 쪽 기본값


def test_judge_can_be_disabled_with_env_flag():
    os.environ["JUDGE_ENABLED"] = "false"
    try:
        fake = install(FakeLLM([COPIED_COMMENT]))  # 평가 호출이 오면 pop에서 에러가 난다
        body = client.post("/generate-comment", json=STUDENT).json()
        assert body["comment"] == COPIED_COMMENT
        assert body["evaluation"]["judge_enabled"] is False
        assert body["evaluation"]["attempts"] == 1
        assert fake.judge_calls == []
    finally:
        setup_function()


# ---------------------------------------------------------------------------
# [기능 3] 채팅 수정
# ---------------------------------------------------------------------------

def test_chat_revise_uses_full_history_and_latest_request():
    setup_function()
    revised_v2 = GOOD_COMMENT.replace("자신감을 키워 가겠습니다", "꼼꼼하게 지도하겠습니다")
    fake = install(FakeLLM([revised_v2], [judge_json(score=9)]))

    history = [
        {"role": "user", "content": "도형 부분을 더 강조해줘"},
        {"role": "assistant", "content": GOOD_COMMENT},
        {"role": "user", "content": "마지막 문장을 조금 더 짧게 해줘"},
    ]
    res = client.post("/chat_revise", json={
        "student_info": STUDENT,
        "current_comment": GOOD_COMMENT,
        "history": history,
    })
    assert res.status_code == 200, res.text
    assert res.json()["comment"] == revised_v2

    prompt = fake.writer_calls[0]["prompt"]
    assert "선생님 요청: 도형 부분을 더 강조해줘" in prompt          # 이전 요청 유지
    assert "AI 수정본:" in prompt                                  # 이전 수정본
    assert "이번 수정 요청:\n마지막 문장을 조금 더 짧게 해줘" in prompt  # 최신 요청
    assert "앞선 대화에서 선생님이 요청했던 사항" in prompt
    assert fake.writer_calls[0]["temperature"] == ai_comment.REVISE_TEMPERATURE

    # 수정본 평가는 말투·사실 충실도만 (최근 코멘트/예시 비교 없음), 선생님 요청은 사실로 인정
    judge_prompt = fake.judge_calls[0]["prompt"]
    assert "말투(tone_appropriate)와 사실 충실도(content_faithful)만" in judge_prompt
    assert "마지막 문장을 조금 더 짧게 해줘" in judge_prompt


def test_chat_revise_retries_when_tone_is_bad():
    setup_function()
    rude = "다영이 도형 못함. 집에서 알아서 시키세요."
    fake = install(FakeLLM(
        [rude, GOOD_COMMENT],
        [judge_json(tone=False, score=2, feedback="정중한 존댓말로 써 주세요."), judge_json()],
    ))

    body = client.post("/chat_revise", json={
        "student_info": STUDENT,
        "current_comment": GOOD_COMMENT_2,
        "history": [{"role": "user", "content": "더 짧게"}],
    }).json()

    assert body["comment"] == GOOD_COMMENT
    assert body["evaluation"]["attempts"] == 2
    assert "정중한 존댓말로 써 주세요." in fake.writer_calls[1]["prompt"]


def test_chat_revise_rejects_history_not_ending_with_user():
    setup_function()
    install(FakeLLM([]))
    res = client.post("/chat_revise", json={
        "student_info": STUDENT,
        "current_comment": GOOD_COMMENT,
        "history": [{"role": "assistant", "content": GOOD_COMMENT}],
    })
    assert res.status_code == 400


def test_legacy_revision_request_still_works():
    """예전 APK가 보내는 previous_comment + revision_request 요청도 그대로 동작해야 한다."""
    setup_function()
    fake = install(FakeLLM([GOOD_COMMENT_2], [judge_json()]))

    body = client.post("/generate-comment", json={
        **STUDENT,
        "previous_comment": GOOD_COMMENT,
        "revision_request": "좀 더 부드럽게 써줘",
    }).json()

    assert body["comment"] == GOOD_COMMENT_2
    assert "이번 수정 요청:\n좀 더 부드럽게 써줘" in fake.writer_calls[0]["prompt"]


if __name__ == "__main__":
    tests = [(name, fn) for name, fn in list(globals().items()) if name.startswith("test_") and callable(fn)]
    for name, fn in tests:
        fn()
        print(f"PASS  {name}")
    print(f"\n{len(tests)}개 테스트 모두 통과")
