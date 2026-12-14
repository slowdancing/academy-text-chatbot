# 학습 안내문 생성기 (academy-text-generator)

수학 학원에서 학부모에게 보내는 주간 학습 안내문을 자동으로 만들어 주는 도구입니다.
선생님이 폼에 한 주 학습 내용을 입력하면, 정해진 서식의 안내문 문자를 만들어 주고
Gemini가 학원 말투에 맞춘 코멘트를 대신 써 줍니다.

```
※[학원명] 7월 3주차학습안내※

           ♡홍길동(중2)♡
*출결상황
  -전체 출석
*학습과정
  -쎈 수학 2-1
        연립방정식 활용
        일차함수와 그래프
*과제
  -제출완료  완성도 상
*수업태도 - 집중도 높음
*월말평가정답
  -연립방정식 : 20문항중 18개

-이번 주 길동이는 ... (AI가 작성한 코멘트)
```

## 구성

| 영역 | 스택 | 설명 |
| --- | --- | --- |
| 앱 | Flutter (Dart) | 입력 폼 + 안내문 생성 화면 |
| 서버 | FastAPI (Python), Render 배포 | Gemini 호출해 학부모 코멘트 작성 |

서버는 Render에 배포되어 상시 떠 있으므로, 앱을 쓰는 쪽에서 백엔드를 따로 실행할 필요는 없습니다.

동작 순서는 이렇습니다.

1. 선생님이 앱에서 학생 정보(출결·교재/단원·과제·평가 점수·특이사항)를 입력합니다.
2. **문자 생성** 버튼 → `buildFinalReport()`가 입력값을 안내문 서식으로 조립합니다. (서버 호출 없음)
3. **AI 코멘트 생성** 버튼 → 같은 입력값을 백엔드 `POST /generate-comment`로 보내고,
   돌아온 코멘트를 코멘트 칸에 채운 뒤 안내문을 다시 만듭니다.

## 폴더 구조

```
lib/
  main.dart                    앱 진입점
  config.dart                  백엔드 주소 (API_BASE_URL)
  models/                      StudentInfo, ChatMessage
  screens/report_screen.dart   입력 폼 + 수정 채팅 화면 (모든 폼 상태 보유)
  services/report_api.dart     백엔드 호출 (1회 재시도, 타임아웃 120초)
  services/comment_history_store.dart  최근 생성 코멘트 저장 (shared_preferences)
  utils/report_builder.dart    안내문 문자열 조립 (서식 수정은 여기)
backend/
  main.py                      FastAPI 앱 (/, /generate-comment, /chat_revise)
  schemas.py                   요청 스키마 (StudentInfo / ReportInput / ChatReviseInput)
  ai_comment.py                프롬프트 생성 + 생성·평가 반복 (말투 수정은 여기)
  judge.py                     LLM 평가자 + 문자열 유사도
  llm.py                       Gemini 호출 래퍼
  test_mock_llm.py             API 키 없이 돌리는 테스트 (가짜 Gemini)
  requirements.txt
```

## 실행 방법

**백엔드는 이미 Render에 배포되어 상시 동작 중입니다.** 앱만 실행하면 AI 코멘트까지 바로
쓸 수 있고, `uvicorn`을 따로 띄울 필요가 없습니다.

```bash
flutter pub get
flutter run
```

앱은 기본적으로 배포된 백엔드(`https://academy-text-generator-api.onrender.com`)를 바라봅니다.
주소는 [config.dart](lib/config.dart)의 `apiBaseUrl`이며, 빌드할 때
`--dart-define=API_BASE_URL=...`로 바꿀 수 있습니다.

> **첫 요청이 느린 이유**
> Render 무료 플랜이라 15분간 요청이 없으면 인스턴스가 잠듭니다. 그 뒤 첫 "AI 코멘트 생성"은
> 서버가 깨어나는 시간(대략 50초)만큼 기다려야 합니다. 앱은 요청당 60초 타임아웃에 1회
> 재시도하므로([report_api.dart](lib/services/report_api.dart#L50-L63)) 보통은 그 안에
> 응답이 오지만, 오랜만에 켰을 때 한 번 실패하고 두 번째에 되는 건 정상입니다.
> 두 번째 요청부터는 바로 응답합니다.

### 백엔드를 로컬에서 띄우는 경우

프롬프트나 API를 고칠 때만 필요합니다.

```bash
cd backend
pip install -r requirements.txt
cp .env.example .env      # .env를 열어 GEMINI_API_KEY 입력
uvicorn main:app --reload # http://127.0.0.1:8000
```

`GEMINI_API_KEY`가 없으면 `ai_comment.py`가 import 시점에 바로 에러를 냅니다.
키는 [Google AI Studio](https://aistudio.google.com/apikey)에서 발급받습니다.
앱을 로컬 서버에 붙이려면 `flutter run --dart-define=API_BASE_URL=http://10.0.2.2:8000`
(안드로이드 에뮬레이터 기준. 데스크톱/웹은 `http://127.0.0.1:8000`)으로 실행하세요.

### 배포

백엔드는 Render의 웹 서비스로 올라가 있습니다. `GEMINI_API_KEY`는 Render 대시보드의
Environment에 등록된 값을 쓰며, 로컬 `backend/.env`와는 별개입니다. 따라서 키를 교체할 때는
양쪽을 모두 바꿔야 합니다. 배포 설정(자동 배포 여부, 빌드/시작 명령)은 Render 대시보드에서
확인하세요.

## API

### `GET /`

헬스 체크. `{"message": "academy text generator backend is running"}`

### `POST /generate-comment`

요청 (`ReportInput`):

```json
{
  "student_name": "홍길동",
  "grade": "중2",
  "week": "3주차",
  "attendance": "전체 출석",
  "books": "쎈 수학 2-1",
  "units": ["연립방정식 활용"],
  "homework_submit": "성실",
  "homework_quality": "상",
  "attitude": "집중도 높음",
  "test_results": [{ "unit": "연립방정식", "total": 20, "correct": 18 }],
  "weak_points": "활용 문제 식 세우기",
  "plan": "다음 주 일차함수 진도",
  "reference_note": "",
  "previous_comment": "",
  "revision_request": ""
}
```

응답: `{"comment": "..."}`

`previous_comment`와 `revision_request`는 선택 필드(기본값 `""`)입니다. 둘 다 비어 있으면
입력값을 바탕으로 코멘트를 새로 씁니다. 두 값이 함께 채워지면 새로 쓰지 않고,
`previous_comment`를 `revision_request`(선생님이 자연어로 적은 수정 지시, 예: "도형 부분을
더 강조해줘")에 맞춰 다듬어 돌려줍니다. 앱의 "수정 요청 반영해 다시 생성" 버튼이 이 방식으로
동작합니다.

코멘트는 `gemini-2.5-flash-lite`로 먼저 시도하고, 실패하면 `gemini-2.5-flash`로
넘어갑니다. 모델당 3회까지 재시도합니다.

## Final project changes (기말 프로젝트 변경 사항)

실제 사용자(선생님)의 불만: **"생성된 코멘트들이 서로 너무 비슷하고, 예시 코멘트를 거의 그대로 베낀다."**
이를 해결하기 위해 세 가지 기능을 추가했습니다. 기존 운영 서버·앱은 그대로 두고, 새 백엔드를
**별도의 Render 서비스**로 띄워 새 APK만 그쪽을 바라보게 합니다.

### 1. 다양성 개선 (코멘트가 서로 비슷한 문제)

- 프롬프트를 다시 써서 예시 코멘트는 **말투·형식 참고용**으로만 쓰고, 문장·첫 문장·마무리 문장을
  베끼지 말라고 명시했습니다. 마무리 문장도 매번 바꾸도록 했습니다.
- 예시 14개 중 **요청마다 4개를 무작위로 뽑고 순서도 섞어서** 보여 줍니다.
- 앱이 최근 생성한 코멘트를 휴대폰에 저장해 두었다가(학생별 최근 5개 + 전체 최근 5개,
  `shared_preferences`) `recent_comments`로 보내면, 모델에게 그 문장·시작 표현·핵심 표현을
  반복하지 말라고 지시합니다.
- 생성 temperature를 1.2로 올렸습니다 (수정은 0.7, 평가는 0.0).

### 2. LLM 평가 피드백 루프 (LLM-as-judge)

- 코멘트를 만든 뒤, 같은 Gemini를 **평가자 역할(다른 system prompt)**로 한 번 더 호출해 JSON으로
  `similarity_to_recent`(0-10), `copied_from_examples`, `tone_appropriate`, `content_faithful`,
  `score`(0-10), `feedback`을 받습니다.
- 파이썬 표준 라이브러리로 **문자열 유사도**도 계산합니다: 2글자 조각 Jaccard(전체 코멘트)와
  `difflib`(문장 단위로 베낀 문장 찾기). 0.6을 넘으면 "너무 비슷함"입니다.
  (참고: 서로 다른 예시끼리는 보통 0.2 안팎, 이름만 바꾼 예시끼리는 0.96)
- 점수 7 미만 / 너무 비슷함 / 베낌 / 말투 부적절 / 사실을 지어냄 → **평가 피드백을 붙여 다시 생성**.
  최대 3번(재시도 2번) 시도하고 가장 좋은 결과를 돌려줍니다.
- 평가자 JSON이 깨지거나 호출이 실패하면 LLM 평가는 건너뛰고 코멘트를 받아들입니다.
- 앱은 코멘트 아래에 `AI 검수 8/10 · 2번 시도` 같은 요약과 피드백을 보여 줍니다.

### 3. 채팅형 수정

- 기존의 "수정 요청" 입력칸 하나를 **채팅 화면**으로 바꿨습니다. 오른쪽 말풍선은 선생님의 수정 요청,
  왼쪽 말풍선은 AI 수정본입니다.
- 앱은 학생 정보, 현재 코멘트, **대화 기록 전체**를 `POST /chat_revise`로 보냅니다. 모델은 마지막
  요청을 반영하면서 앞선 요청(예: "도형 부분 강조")도 계속 지킵니다.
- 가장 최근 수정본이 "학부모 전달 코멘트" 칸에 들어가며, 예전처럼 문자 생성·복사에 쓰입니다.
- 수정본도 평가자가 검사합니다 (말투·사실 충실도만, 유사도는 보지 않음). 선생님이 채팅에서 알려 준
  내용은 사실로 인정합니다.

### API 변경

- `POST /generate-comment` — 요청에 선택 필드 `recent_comments: string[]` 추가. 응답에
  `evaluation`이 추가됩니다 (`attempts`, `score`, `feedback`, `passed`, `reasons`, `judge`,
  `lexical`, `attempt_log`, `judge_enabled`). 예전 앱은 `comment`만 읽으므로 그대로 동작하고,
  `previous_comment` + `revision_request` 방식도 계속 지원합니다 (내부적으로 1턴짜리 채팅 수정으로 처리).
- `POST /chat_revise` (새로 추가)

```json
{
  "student_info": { "student_name": "홍길동", "grade": "중2", "...": "ReportInput과 같은 학생 정보 필드" },
  "current_comment": "지금 화면의 코멘트",
  "history": [
    { "role": "user", "content": "도형 부분을 더 강조해줘" },
    { "role": "assistant", "content": "(1차 수정본)" },
    { "role": "user", "content": "마지막 문장을 짧게" }
  ]
}
```

응답: `{"comment": "수정본", "evaluation": {...}}`. `history`의 마지막 메시지는 `role: "user"`여야 합니다 (아니면 400).

### 환경 변수

| 이름 | 기본값 | 설명 |
| --- | --- | --- |
| `GEMINI_API_KEY` | (필수) | Gemini API 키. 새 서비스에는 **새 키**를 넣습니다. |
| `JUDGE_ENABLED` | `true` | `false`면 평가 루프를 끄고 예전처럼 한 번만 생성합니다. |

평가 루프를 켜면 코멘트 하나에 Gemini 호출이 최소 2번, 최대 6번 일어납니다 (작성 최대 3 + 평가 최대 3,
평가는 `gemini-2.5-flash-lite` 사용). 무료 한도에 걸리면 `JUDGE_ENABLED=false`로 끌 수 있습니다.

### 두 번째 Render 서비스 배포 + 앱 연결

1. 이 브랜치(`final-project`)를 GitHub에 push 합니다. 기존 운영 서비스의 브랜치는 `main` 그대로 둡니다.
2. Render 대시보드 → **New → Web Service** → 같은 저장소 선택 후:
   - Branch: `final-project`
   - Root Directory: `backend`
   - Runtime: Python 3
   - Build Command: `pip install -r requirements.txt`
   - Start Command: `uvicorn main:app --host 0.0.0.0 --port $PORT`
   - Instance Type: Free
3. Environment에 `GEMINI_API_KEY`(새 키)와 `JUDGE_ENABLED=true`를 추가하고 배포합니다.
4. `https://<새-서비스>.onrender.com/` 에 접속해 `{"message": "academy text generator backend is running"}`가 보이면 성공.
5. 새 주소로 APK를 빌드합니다:

```bash
flutter pub get
flutter build apk --release --dart-define=API_BASE_URL=https://<새-서비스>.onrender.com
# 결과: build/app/outputs/flutter-apk/app-release.apk
```

`--dart-define` 없이 빌드하면 기존 운영 서버를 바라봅니다. 그 경우 코멘트 생성은 되지만 예전 서버에는
`/chat_revise`가 없어서 채팅 수정 시 "새 서버 주소(API_BASE_URL)로 빌드했는지 확인해주세요" 안내가 뜹니다.

### 테스트 (API 키 없이)

```bash
cd backend
pip install -r requirements.txt httpx
python test_mock_llm.py
```

가짜 Gemini로 생성 → 평가 → 재생성 반복, 최대 시도 후 최고 결과 선택, 깨진 JSON 처리,
`JUDGE_ENABLED=false`, 채팅 기록 전달, 예전 `revision_request` 호환을 확인합니다.

## 개발 메모

- **안내문 서식**을 바꾸려면 `lib/utils/report_builder.dart`를 수정합니다.
- **AI 코멘트 말투·구조**를 바꾸려면 `backend/ai_comment.py`의 `build_prompt()` 안에 있는
  예시 코멘트와 "작성 규칙" 부분을 수정합니다. 결과 품질에 가장 크게 영향을 주는 곳입니다.
- 폼에 항목을 추가할 때는 세 곳을 함께 맞춰야 합니다:
  `report_screen.dart`의 API 호출 body → `backend/schemas.py`의 `ReportInput` →
  `build_prompt()`.
- CORS는 `http://localhost:*` / `http://127.0.0.1:*`만 허용합니다. 웹으로 배포한다면
  `backend/main.py`의 `allow_origin_regex`에 해당 도메인을 추가해야 합니다.
- 정적 분석: `flutter analyze`
- `test/widget_test.dart`는 아직 Flutter 기본 템플릿이라 현재 상태로는 실패합니다.

## 라이선스

내부용 프로젝트입니다.
