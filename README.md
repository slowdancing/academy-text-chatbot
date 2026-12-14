# 학습 안내문 챗봇 (academy-text-chatbot)

수학 학원 선생님이 학부모에게 보내는 주간 학습 안내문을 만드는 앱입니다.
학생 정보를 입력하면 정해진 서식으로 안내문을 조립하고, Gemini가 학부모 코멘트를 작성합니다.
코멘트는 LLM 평가자의 검수를 거치고, 채팅으로 수정할 수 있습니다.

## 해결하려는 문제

실제 사용자(선생님)의 피드백: **"생성된 코멘트들이 서로 너무 비슷하고, 예시 코멘트를 거의 그대로 베낀다."**

## 주요 기능

### 1. 코멘트 다양화
- 예시 코멘트는 말투·형식 참고용으로만 쓰고, 문장·첫 문장·마무리 문장을 베끼지 않도록 프롬프트에 명시
- 예시 14개 중 요청마다 4개를 무작위로 뽑아 순서를 섞어 제공
- 앱이 최근 코멘트(학생별 5개 + 전체 5개)를 저장해 `recent_comments`로 전송 → 같은 표현 반복 금지
- 생성 temperature 1.2

### 2. LLM 평가 피드백 루프 (LLM-as-judge)
- 생성된 코멘트를 평가자 역할의 Gemini가 다시 검사해 JSON으로 반환
  - `similarity_to_recent`, `copied_from_examples`, `tone_appropriate`, `content_faithful`, `score`, `feedback`
- 문자열 유사도도 함께 계산 (2-gram Jaccard, 문장 단위 `difflib`), 0.6 초과 시 "너무 비슷함"
- 점수 7 미만 · 너무 비슷함 · 베낌 · 말투 부적절 · 사실 왜곡 → 피드백을 붙여 재생성 (최대 3회, 가장 좋은 결과 반환)

### 3. 채팅형 수정
- 수정 요청을 채팅으로 입력 (오른쪽: 선생님 요청, 왼쪽: AI 수정본)
- 대화 기록 전체를 서버로 보내 이전 요청까지 유지하면서 수정
- 수정본도 평가자가 말투·사실 충실도를 검사

## 구성

| 영역 | 스택 |
| --- | --- |
| 앱 | Flutter (Android APK) |
| 서버 | FastAPI (Python), Render 배포 |
| 모델 | Gemini 2.5 Flash / Flash-Lite |

```
lib/
  config.dart                          백엔드 주소 (API_BASE_URL)
  models/                              StudentInfo, ChatMessage
  screens/report_screen.dart           입력 폼 + 채팅 수정 화면
  services/report_api.dart             백엔드 호출
  services/comment_history_store.dart  최근 코멘트 저장 (shared_preferences)
  utils/report_builder.dart            안내문 서식 조립
backend/
  main.py           FastAPI 앱 (/, /generate-comment, /chat_revise)
  schemas.py        요청 스키마
  ai_comment.py     프롬프트 + 생성·평가·재생성 루프
  judge.py          LLM 평가자 + 문자열 유사도
  llm.py            Gemini 호출 래퍼
  test_mock_llm.py  가짜 Gemini 테스트
```

## API

| 메서드 | 경로 | 설명 |
| --- | --- | --- |
| GET | `/` | 헬스 체크 |
| POST | `/generate-comment` | 학생 정보 + `recent_comments` → `{comment, evaluation}` |
| POST | `/chat_revise` | 학생 정보 + 현재 코멘트 + 대화 기록 → `{comment, evaluation}` |

`/chat_revise` 요청 예시:

```json
{
  "student_info": { "student_name": "홍길동", "grade": "중2" },
  "current_comment": "현재 코멘트",
  "history": [
    { "role": "user", "content": "도형 부분을 더 강조해줘" },
    { "role": "assistant", "content": "(1차 수정본)" },
    { "role": "user", "content": "마지막 문장을 짧게" }
  ]
}
```

## 실행

### 서버 (로컬)

```bash
cd backend
pip install -r requirements.txt
cp .env.example .env    # GEMINI_API_KEY 입력
uvicorn main:app --reload
```

| 환경 변수 | 기본값 | 설명 |
| --- | --- | --- |
| `GEMINI_API_KEY` | (필수) | Gemini API 키 |
| `JUDGE_ENABLED` | `true` | `false`면 평가 루프 없이 한 번만 생성 |

### 앱

```bash
flutter pub get
flutter run
flutter build apk --release   # build/app/outputs/flutter-apk/app-release.apk
```

다른 서버를 쓰려면 `--dart-define=API_BASE_URL=<주소>`를 붙입니다.

### 테스트 (API 키 불필요)

```bash
cd backend
pip install -r requirements.txt httpx
python test_mock_llm.py
```
