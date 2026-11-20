import json
import os

from openai import APIError, OpenAI
from pydantic import BaseModel, ValidationError

from .schemas import Context, now
from .tools import Tool, ToolError, key


class Interpretation(BaseModel):
    intent: str
    changes: Context


class Interpreter:
    def __init__(self):
        api_key = os.getenv("GMS_API_KEY", "").strip() or os.getenv("GMS_KEY", "").strip() or key("GMS_API_KEY")
        self.client = OpenAI(
            api_key=api_key,
            base_url="https://gms.ssafy.io/gmsapi/api.anthropic.com/v1",
            default_headers={"x-api-key": api_key},
            timeout=9,
            max_retries=0,
        )
        self.model = "claude-haiku-5-5"

    def interpret(self, message: str, context: Context) -> Interpretation:
        definition = {
            "type": "function",
            "function": {
                "name": "read_request",
                "description": "사용자의 의도와 이번 메시지에서 새로 제시하거나 변경한 조건을 반환합니다.",
                "parameters": Interpretation.model_json_schema(),
            },
        }
        calls = self.call(
            "한국 공공물품 대여 요청을 분류한다. intent는 plan, greeting, help 중 하나다. "
            "changes에는 명시한 조건만 넣는다. 기존 값을 채우거나 추측하지 않는다. "
            "날짜와 상대 표현은 현재 서울 시각 기준이며, 시각에 +09:00을 넣는다. "
            "이용자를 대신해 받는 가족은 family, 생활지원사는 care_worker다. "
            "사용자가 허용하지 않은 탐색 지역을 추가하지 않는다.",
            {"now": now().isoformat(), "latest_conditions": context.model_dump(mode="json", exclude_none=True),
             "request": message},
            [definition],
        )
        if len(calls) != 1 or calls[0].function.name != "read_request":
            raise ToolError("LLM_RESPONSE_INVALID", "요청 조건을 읽지 못했습니다. 입력 폼을 이용해 주세요.")
        try:
            result = Interpretation.model_validate_json(calls[0].function.arguments)
        except ValidationError:
            raise ToolError("LLM_RESPONSE_INVALID", "요청 조건을 읽지 못했습니다. 입력 폼을 이용해 주세요.") from None
        if result.intent not in {"plan", "greeting", "help"}:
            raise ToolError("LLM_RESPONSE_INVALID", "요청 의도를 확인할 수 없습니다.")
        return result

    def select_tools(self, context: Context, tools: list[Tool]) -> list[str]:
        calls = self.call(
            "사용자 조건을 해결할 데 필요한 도구를 설명과 입력 스키마를 보고 선택한다. "
            "먼저 지역과 물품으로 후보 목록을 찾고 출발지를 확인한다. "
            "상세 조회와 경로는 후보 결과를 받은 후에 처리한다. 실행 인자는 서버가 검증 후 채운다.",
            context.model_dump(mode="json", exclude_none=True),
            [tool.definition() for tool in tools],
        )
        allowed = {tool.name for tool in tools}
        return list(dict.fromkeys(call.function.name for call in calls if call.function.name in allowed))

    def call(self, system: str, payload: dict, tools: list[dict]):
        try:
            result = self.client.chat.completions.create(
                model=self.model,
                messages=[{"role": "system", "content": system}, {"role": "user", "content": json.dumps(payload, ensure_ascii=False)}],
                tools=tools, tool_choice="required",
            )
        except APIError as exc:
            status = getattr(exc, "status_code", None)
            if status in {401, 403}:
                raise ToolError("LLM_AUTH_ERROR", "GMS 키와 모델 접근 권한을 확인해 주세요.") from None
            raise ToolError("LLM_UNAVAILABLE", "GMS 모델에 연결할 수 없습니다. 입력 폼을 이용해 주세요.") from None
        if not result.choices or not result.choices[0].message.tool_calls:
            raise ToolError("LLM_RESPONSE_INVALID", "GMS 모델이 실행 도구를 선택하지 않았습니다.")
        return [call for call in result.choices[0].message.tool_calls if call.type == "function"]
