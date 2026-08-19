"""자연어 요청을 키움 HTS 조건식 JSON으로 변환하는 모듈.

.claude/agents/condition-searcher.md에 정의된 condition-searcher 서브에이전트를
Claude Code CLI subprocess로 호출한다. 동기 함수이므로 비동기 코드에서 호출할
때는 `asyncio.to_thread(generate_condition, request)`로 감싼다.
"""

from __future__ import annotations

import json
import logging
import re
import subprocess

import config

logger = logging.getLogger(__name__)

AGENT_NAME = "condition-searcher"
TIMEOUT_SEC = 120.0

# condition-searcher.md §8 JSON 출력 형식과 동일한 스키마.
# --json-schema로 CLI에 전달해 구조화된 출력(structured_output)을 강제한다.
CONDITION_JSON_SCHEMA = {
    "type": "object",
    "properties": {
        "condition_name": {"type": "string"},
        "market": {"type": "string"},
        "exchange": {"type": "string"},
        "logic_expression": {"type": "string"},
        "rules": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "id": {"type": "string"},
                    "category": {"type": "string"},
                    "subcategory": {"type": "string"},
                    "indicator": {"type": "string"},
                    "period": {"type": "string"},
                    "params": {"type": "object"},
                    "operator": {"type": "string"},
                    "value": {},
                    "value_range": {},
                    "unit": {},
                    "note": {"type": "string"},
                },
                "required": ["id", "category", "indicator", "operator", "note"],
            },
        },
    },
    "required": ["condition_name", "logic_expression", "rules"],
}


class ConditionGenerationError(RuntimeError):
    pass


def generate_condition(request: str) -> dict:
    """자연어 요청을 조건식 JSON(dict)으로 변환한다.

    Args:
        request: 자연어 조건 요청. 예: "거래량 급증 + 5일선 돌파 종목"

    Returns:
        condition-searcher.md §8 형식을 따르는 dict
        (condition_name, market, exchange, logic_expression, rules).

    Raises:
        ConditionGenerationError: subprocess 실패, 타임아웃, JSON 파싱 실패 시.
    """
    prompt = (
        "다음 요청을 키움증권 HTS 조건식으로 변환해줘. "
        "지침의 §8 JSON 출력 형식에 맞는 JSON만 생성하고, "
        "§11 STRATEGY_MAP 등록 후처리 절차는 이번 호출에서는 진행하지 마.\n\n"
        f"요청: {request}"
    )

    cmd = [
        config.CLAUDE_BIN,
        "-p",
        prompt,
        "--agent",
        AGENT_NAME,
        "--model",
        config.ENTRY_MODEL,
        "--output-format",
        "json",
        "--json-schema",
        json.dumps(CONDITION_JSON_SCHEMA),
        "--tools",
        "",
    ]

    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=TIMEOUT_SEC,
            stdin=subprocess.DEVNULL,
        )
    except subprocess.TimeoutExpired as exc:
        raise ConditionGenerationError(
            f"{AGENT_NAME} 호출이 {TIMEOUT_SEC}초 내에 끝나지 않았습니다"
        ) from exc

    if proc.returncode != 0:
        raise ConditionGenerationError(
            f"{AGENT_NAME} 호출 실패 (exit={proc.returncode}): {proc.stderr.strip()}"
        )

    return _parse_envelope(proc.stdout)


def _parse_envelope(stdout: str) -> dict:
    try:
        envelope = json.loads(stdout)
    except json.JSONDecodeError as exc:
        raise ConditionGenerationError(
            f"CLI 출력이 JSON이 아닙니다: {stdout[:500]}"
        ) from exc

    if envelope.get("is_error"):
        raise ConditionGenerationError(
            f"{AGENT_NAME} 에이전트 오류: {envelope.get('result')}"
        )

    structured = envelope.get("structured_output")
    if isinstance(structured, dict):
        return structured

    return _extract_json(envelope.get("result", ""))


def _extract_json(text: str) -> dict:
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass

    fenced = re.search(r"```json\s*(\{.*?\})\s*```", text, re.DOTALL)
    if fenced:
        try:
            return json.loads(fenced.group(1))
        except json.JSONDecodeError:
            pass

    brace_match = re.search(r"\{.*\}", text, re.DOTALL)
    if brace_match:
        try:
            return json.loads(brace_match.group(0))
        except json.JSONDecodeError:
            pass

    raise ConditionGenerationError(f"응답에서 JSON을 추출하지 못했습니다: {text[:500]}")


if __name__ == "__main__":
    import sys

    sys.stdout.reconfigure(encoding="utf-8")
    logging.basicConfig(level=logging.INFO)
    query = " ".join(sys.argv[1:]) or "거래량 급증 + 5일선 돌파 종목"
    condition = generate_condition(query)
    print(json.dumps(condition, ensure_ascii=False, indent=2))
