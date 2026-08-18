# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## 프로젝트 이름

claude-workshop (키움증권 AI 매매 시스템)

## 목적

키움증권 REST API를 활용한 AI 주식 자동매매 시스템.

## 핵심 아키텍처

- `QuantTradingSystem` 오케스트레이터가 전체 흐름을 관리한다.
- Claude Code CLI를 subprocess로 호출하여 AI 진입 판단(entry)을 수행한다.
- Position Guard가 코드 기반으로 청산 판단(exit)을 수행한다 — 손절/익절/시간제한/트레일링스탑.
- 분할 매수/매도 전략(Split Buy/Sell)을 사용한다.
- 데이터 모델은 frozen dataclass(불변 데이터)로 다룬다.

## 기술 스택

Python 3.11+, asyncio, 키움증권 REST API, WebSocket, Supabase, Slack.

## 디렉토리 구조

```
agents/          Claude Code CLI subprocess 호출, AI 진입 판단
market/          키움증권 REST API 호출, 시세 조회
trading/         주문 실행, 포지션 관리, Position Guard
condition/       조건 검색 (WebSocket 실시간 수신)
notifier/        Slack 알림 전송
.claude/agents/  Claude Code agent 정의 파일
```

## 설정

`config.py`가 `.env`를 로드해 모듈 수준 상수로 노출한다 (`import config` 후
`config.APP_KEY`, `config.TRADE_AMOUNT` 처럼 접근). 조건식별 전략 파라미터는
`config.STRATEGY_MAP`에 하드코딩된 dict로 관리하며, 미등록 조건식은
`config.get_condition_strategy()`가 기본 전략(`_DEFAULT_STRATEGY`)을 반환한다.

키를 새로 발급받으면 `.env.example`을 `.env`로 복사하고 값을 채운다. 모의투자는
`KIWOOM_USE_MOCK=true`로 두면 `config.BASE_URL`이 자동으로 mock API를 가리킨다.

## 실행 방법

```
uv run python main.py
```
