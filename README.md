# claude-workshop — 키움증권 AI 매매 시스템

키움증권 REST API/WebSocket을 이용해 HTS 조건검색 신호를 실시간으로 수집하고,
Claude Code CLI를 서브프로세스로 호출해 종목별 매수 여부를 AI가 판단하는
자동매매 시스템입니다. 진입(entry) 판단은 AI(quant-trader 서브에이전트)가
맡고, 청산(exit) 판단은 손절·시간제한·트레일링 스탑 규칙을 코드로 고정한
Position Guard가 전담합니다 — "언제 살지"는 AI에게, "언제 팔지"는 결정론적
규칙에 맡겨 매매 판단의 재현성과 리스크 관리를 분리한 구조입니다.

거래 기록은 Supabase(Postgres)에 적재되고, `web/` 아래의 Next.js 대시보드로
당일 신호·보유 포지션·손익 현황을 조회할 수 있습니다. 신호 발생, 진입/청산
체결, 시스템 헬스체크는 Slack으로 알림됩니다.

## 주요 기능

- **조건검색 실시간 신호 수집** (`condition/`) — 키움 조건검색 WebSocket에
  접속해 등록된 조건식의 종목 편입 이벤트를 실시간으로 수신합니다. 연결이
  끊기면 지수 백오프로 자동 재연결합니다.
- **AI 진입 판단** (`agents/entry.py` + `.claude/agents/quant-trader.md`) —
  신호가 들어오면 Claude Code CLI를 `--agent=quant-trader`로 호출해 호가창,
  분봉, 수급 등 실시간 데이터를 근거로 매수 여부를 판단합니다. 이 에이전트는
  매도 관련 MCP 도구는 화이트리스트에서 제외되어 있어 진입 판단에만 관여하고,
  확신이 없으면 무조건 패스하도록 설계되어 있습니다.
- **코드 기반 청산(Position Guard)** (`trading/position_guard.py`) — 외부
  의존성 없는 순수 함수로 손절 → 시간 제한 → 트레일링 스탑 순서로 매 5초마다
  청산 여부를 판단합니다.
- **분할매수/분할매도 전략** (`trading/tranche.py`, `main.py`) — 1차
  매수(tranche1) 후 눌림/모멘텀 조건 충족 시 2차 매수(tranche2)로 나눠 진입하고,
  매도도 퀵타겟(소량, 낮은 목표가)과 메인타겟(전략 목표가) 두 건으로 나눠
  주문합니다.
- **조건식(HTS) 자연어 설계 에이전트** (`.claude/agents/condition-searcher.md`) —
  "오늘 10% 이상 급등한 양봉 종목"처럼 자연어로 요청하면 키움 HTS 조건검색
  개별조건 문서를 근거로 정확한 조건식 JSON을 생성합니다.
- **Slack 알림** (`notifier/slack.py`) — 신호 포착, 매수/스킵, 청산, 시스템
  헬스체크를 채널로 전송합니다. 알림 전송이 실패해도 매매 루프에는 영향을
  주지 않는 best-effort 방식입니다.
- **거래 기록 및 웹 대시보드** (`db.py`, `web/`) — 신호·매매·일별 요약을
  Supabase에 기록하고, Next.js 대시보드에서 오늘의 신호 수, 보유 포지션,
  일일 손익, 최근 매매 내역을 확인할 수 있습니다.
- **매매 상세 캔들차트** (`web/src/app/trades/[id]/`) — 매매 건을 클릭하면
  진입일 1분봉을 키움 REST API(`lib/kiwoom.ts`)에서 직접 조회해
  `lightweight-charts`로 렌더링하고, 매수/매도 마커와 목표가·손절가
  수평선, 손익 요약, 전략 파라미터, 매도 주문 내역을 함께 보여줍니다.

## 기술 스택

**백엔드**
- Python 3.11+, asyncio
- `httpx` — 키움증권 REST API 호출
- `websockets` — 키움증권 조건검색 실시간 WebSocket
- `supabase` / `psycopg2-binary` — 거래 기록 저장(Supabase Postgres)
- `slack-sdk` — Slack 알림
- Claude Code CLI(subprocess) — AI 진입 판단(`quant-trader` 서브에이전트)
- 패키지 관리: `uv` (`pyproject.toml` + `uv.lock`)

**웹 대시보드** (`web/`)
- Next.js 16 (App Router, Turbopack) + React 19 + TypeScript
- Tailwind CSS v4
- `postgres` (postgres.js) — Supabase Postgres 직접 조회 (Session Pooler)
- `lightweight-charts` — 손익 차트

## 설치 방법

### 백엔드

```bash
# 의존성 설치 (uv 필요)
uv sync

# 환경변수 설정
cp .env.example .env
# .env를 열어 키움 앱키/시크릿키/계좌번호, Slack 토큰, Supabase 키 등을 채워 넣습니다.
```

> ⚠️ 저장소에 커밋된 `.env.example`과 `.mcp.json`에는 실제 값처럼 보이는
> 키움 앱키/시크릿키/계좌번호와 Supabase 액세스 토큰이 그대로 들어 있습니다.
> 둘 다 `.gitignore`에 없어 커밋 대상입니다. 실제 발급된 키라면 즉시
> 재발급/폐기하고, 두 파일은 플레이스홀더 값으로 교체한 뒤 커밋하는 것을
> 권장합니다. 루트의 `supabase access token.txt` 파일도 이름상 실제 토큰이
> 담겨 있을 가능성이 높은데 아직 `.gitignore`에 없어 커밋될 수 있으니,
> 커밋하기 전에 내용을 확인하고 `.gitignore`에 추가하거나 삭제하세요.

모의투자로 시작하려면 `KIWOOM_USE_MOCK=true`로 두면 `config.BASE_URL`이
자동으로 모의투자 API를 가리킵니다.

### 웹 대시보드

```bash
cd web
npm install
cp .env.local.example .env.local
# .env.local에 Supabase Session Pooler DATABASE_URL을 채워 넣습니다.
```

## 사용법

```bash
# 매매 시스템 실행
uv run python main.py

# 웹 대시보드 실행 (web/ 디렉터리에서)
npm run dev
```

`main.py`는 조건검색 WebSocket 수신 루프, Position Guard 루프(5초 간격),
헬스체크 루프를 동시에 실행하며, 셋 중 하나가 예외로 죽으면 세션 전체를
지수 백오프로 재시작합니다. `SIGINT`/`SIGTERM`을 받으면 안전하게 종료 절차를
수행합니다(조건검색 구독 해제, 일별 요약 집계 등).

## 프로젝트 구조

```
claude-workshop/
├── agents/          Claude Code CLI subprocess 호출, AI 진입 판단
│   └── entry.py       quant-trader 서브에이전트 호출 + 결과 파싱
├── condition/       조건검색 (WebSocket 실시간 수신)
│   └── client.py      키움 조건검색 WebSocket 클라이언트(자동 재연결)
├── market/          키움증권 REST API 호출, 시세/토큰 조회
├── trading/         주문 실행, 포지션 관리, Position Guard
│   ├── position_guard.py  손절/시간제한/트레일링 청산 판단(순수 함수)
│   ├── orders.py          매수/매도/취소 주문 실행
│   └── tranche.py         분할매수/매도 수량 계산
├── notifier/        Slack 알림 전송
├── db.py            Supabase 기반 거래 기록 저장소
├── config.py        .env 로드, 조건식별 전략 파라미터(STRATEGY_MAP)
├── main.py           QuantTradingSystem 오케스트레이터(엔트리포인트)
├── migrations/      Supabase(Postgres) 스키마 마이그레이션
├── .claude/agents/  Claude Code 커스텀 서브에이전트 정의
│   ├── quant-trader.md       AI 진입 판단 에이전트 페르소나/규칙
│   └── condition-searcher.md HTS 조건식 자연어 설계 에이전트
└── web/             Next.js 매매 현황 대시보드
    └── src/
        ├── app/
        │   └── trades/[id]/  매매 상세 페이지 (캔들차트)
        ├── components/
        │   └── charts/         CandlestickChart (lightweight-charts)
        ├── lib/
        │   ├── db.ts            Supabase Postgres 연결(postgres.js)
        │   └── kiwoom.ts         키움 REST 클라이언트, 토큰 공유 캐시
        └── queries/
            ├── trades.ts         매매 목록/상세 조회
            └── candles.ts        진입일 1분봉 조회
```

## 라이선스

별도의 라이선스 파일이 없습니다.
