from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from schemas import ChatMessage, ChatReviseInput, ReportInput
from ai_comment import generate_ai_comment, revise_comment_with_chat

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=r"http://(localhost|127\.0\.0\.1):\d+",
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/")
def health_check():
    return {"message": "academy text generator backend is running"}


@app.post("/generate-comment")
def generate_comment(data: ReportInput):
    """새 코멘트 생성. 응답: {"comment": "...", "evaluation": {...}}

    예전 앱은 "comment"만 읽으므로 "evaluation"이 추가돼도 그대로 동작한다.
    """
    previous_comment = data.previous_comment.strip()
    revision_request = data.revision_request.strip()

    if previous_comment and revision_request:
        # [하위 호환] 예전 앱의 "수정 요청 반영" 버튼 → 대화 1턴짜리 채팅 수정으로 처리
        comment, evaluation = revise_comment_with_chat(
            data,
            current_comment=previous_comment,
            history=[ChatMessage(role="user", content=revision_request)],
        )
    else:
        comment, evaluation = generate_ai_comment(data, data.recent_comments)

    return {"comment": comment, "evaluation": evaluation}


@app.post("/chat_revise")
def chat_revise(data: ChatReviseInput):
    """[기능 3] 채팅형 수정. 응답: {"comment": "수정본", "evaluation": {...}}"""
    if not data.current_comment.strip():
        raise HTTPException(status_code=400, detail="current_comment가 비어 있습니다.")

    # 마지막 메시지가 '이번 수정 요청'이어야 한다.
    if not data.history or data.history[-1].role != "user" or not data.history[-1].content.strip():
        raise HTTPException(
            status_code=400,
            detail="history의 마지막 메시지는 비어 있지 않은 수정 요청(role=user)이어야 합니다.",
        )

    comment, evaluation = revise_comment_with_chat(
        data.student_info, data.current_comment, data.history
    )

    return {"comment": comment, "evaluation": evaluation}
