from typing import List, Literal

from pydantic import BaseModel, Field


class TestResult(BaseModel):
    unit: str
    total: int
    correct: int


class StudentInfo(BaseModel):
    """선생님이 앱 폼에 입력하는 학생 정보 (코멘트의 '사실' 재료)."""

    student_name: str
    grade: str
    week: str
    attendance: str
    books: str
    units: List[str]
    homework_submit: str
    homework_quality: str
    attitude: str
    test_results: List[TestResult]
    weak_points: str
    plan: str
    reference_note: str = ""


class ReportInput(StudentInfo):
    """POST /generate-comment 요청 본문. JSON 모양은 예전과 같다(평평한 구조)."""

    # [하위 호환] 아래 두 값이 함께 채워지면, 코멘트를 새로 쓰지 않고 previous_comment를
    # revision_request(선생님이 자연어로 적은 수정 지시)에 맞춰 다듬는다.
    # 새 앱은 /chat_revise를 쓰지만, 예전 앱(APK)도 계속 동작하도록 남겨 둔다.
    previous_comment: str = ""
    revision_request: str = ""

    # [기능 1] 이 학생(또는 최근 다른 학생)에게 최근에 보낸 코멘트들.
    # 모델이 이 문장·시작 표현·핵심 표현을 반복하지 않도록 프롬프트에 넣는다.
    # 예전 앱은 이 필드를 보내지 않으므로 기본값은 빈 리스트.
    recent_comments: List[str] = Field(default_factory=list)


class ChatMessage(BaseModel):
    """수정 채팅의 메시지 하나.

    - role="user": 선생님의 수정 요청
    - role="assistant": 그 요청을 반영해 AI가 돌려준 코멘트 수정본
    """

    role: Literal["user", "assistant"]
    content: str


class ChatReviseInput(BaseModel):
    """POST /chat_revise 요청 본문."""

    student_info: StudentInfo
    # 지금 화면에 보이는 코멘트 (선생님이 직접 고쳤다면 고친 버전)
    current_comment: str
    # 지금까지의 대화 전체 (오래된 순). 마지막 메시지가 이번 수정 요청(user)이어야 한다.
    history: List[ChatMessage]
