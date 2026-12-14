"""Gemini 호출을 한 곳에 모아 둔 얇은 래퍼.

- 코멘트 작성(writer)과 평가(judge)가 모두 이 함수 하나로 Gemini를 부른다.
- 테스트에서는 `llm.generate_text`만 가짜 함수로 바꿔 끼우면 API 키 없이도
  전체 흐름(생성 → 평가 → 재생성)을 돌려 볼 수 있다.
"""

import os
import time
from typing import List, Optional

from dotenv import load_dotenv

load_dotenv()

# 코멘트 작성용: 품질 좋은 모델 먼저, 실패하면 가벼운 모델로 넘어간다 (기존 동작 유지).
WRITER_MODELS = ["gemini-2.5-flash", "gemini-2.5-flash-lite"]
# 평가용: 빠르고 무료 한도가 넉넉한 lite 모델을 먼저 쓴다.
JUDGE_MODELS = ["gemini-2.5-flash-lite", "gemini-2.5-flash"]

# 모델당 재시도 횟수 (네트워크 오류, 일시적인 429/503 대비)
TRIES_PER_MODEL = 3

_client = None


def _get_client():
    """Gemini 클라이언트를 처음 쓸 때 한 번만 만든다.

    예전에는 import 시점에 키가 없으면 바로 에러를 냈지만, 그러면 키 없이
    테스트를 돌릴 수 없어서 '처음 호출할 때' 검사하도록 바꿨다.
    """
    global _client

    if _client is None:
        api_key = os.getenv("GEMINI_API_KEY")

        if not api_key:
            raise ValueError("GEMINI_API_KEY가 환경변수에 설정되어 있지 않습니다.")

        from google import genai

        _client = genai.Client(api_key=api_key)

    return _client


def generate_text(
    prompt: str,
    *,
    system_instruction: Optional[str] = None,
    temperature: Optional[float] = None,
    json_output: bool = False,
    models: Optional[List[str]] = None,
) -> str:
    """프롬프트를 Gemini에 보내고 응답 텍스트를 돌려준다.

    - temperature: 높을수록 표현이 다양해진다 (Gemini 범위 0.0 ~ 2.0).
    - json_output: True면 JSON 형식으로만 답하도록 요청한다 (평가용).
    """
    from google.genai import types

    config = types.GenerateContentConfig(
        system_instruction=system_instruction,
        temperature=temperature,
        response_mime_type="application/json" if json_output else None,
    )

    last_error = None

    for model in models or WRITER_MODELS:
        for attempt in range(TRIES_PER_MODEL):
            try:
                response = _get_client().models.generate_content(
                    model=model,
                    contents=prompt,
                    config=config,
                )

                if not response.text:
                    raise ValueError("Gemini 응답이 비어 있습니다.")

                return response.text.strip()

            except Exception as e:
                last_error = e
                print(
                    f"GEMINI ERROR | model={model} | attempt={attempt + 1} | error={repr(e)}"
                )
                time.sleep(1.5)

    raise RuntimeError(f"Gemini 호출 실패: {repr(last_error)}")
