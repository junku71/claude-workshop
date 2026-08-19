-- claude-workshop 초기 스키마
-- HTS 조건식 마스터, 신호, 매매(분할매도 대응), 일별 요약, 키움 토큰 공유 캐시

create extension if not exists pgcrypto;

-- 1. HTS 조건식 마스터
create table if not exists hts_conditions (
    id serial primary key,
    name text unique not null,
    style text,
    target_pct numeric,
    stop_pct numeric,
    max_hold_min integer,
    created_at timestamptz default now()
);

-- 2. HTS 조건식 신호
create table if not exists signals (
    id uuid primary key default gen_random_uuid(),
    stock_code varchar not null,
    stock_name varchar,
    condition_id integer references hts_conditions(id),
    condition_name varchar not null,
    signal_price integer,
    signal_change_pct numeric,
    volume bigint,
    signal_time timestamptz not null,
    ai_action varchar,
    ai_summary text,
    ai_model varchar,
    ai_latency_ms integer,
    created_at timestamptz default now()
);

-- 3. 체결된 매수 주문
create table if not exists trades (
    id uuid primary key default gen_random_uuid(),
    signal_id uuid references signals(id),
    stock_code varchar not null,
    stock_name varchar,
    entry_price integer not null,
    quantity integer not null,
    entry_time timestamptz not null,
    condition_id integer references hts_conditions(id),
    strategy_json jsonb,
    exchange varchar default 'KRX',
    exit_price integer,
    exit_time timestamptz,
    exit_reason varchar,
    pnl_amount integer,
    pnl_pct numeric,
    created_at timestamptz default now()
);

-- 4. 매도 주문 (분할매도 대응, trade당 여러 건)
create table if not exists sell_orders (
    id uuid primary key default gen_random_uuid(),
    trade_id uuid references trades(id),
    order_no varchar not null,
    quantity integer not null,
    target_price integer not null,
    created_at timestamptz default now()
);

-- 5. 일별 요약
create table if not exists daily_summaries (
    id uuid primary key default gen_random_uuid(),
    date date unique not null,
    total_signals integer default 0,
    total_trades integer default 0,
    win_count integer default 0,
    loss_count integer default 0,
    total_pnl integer default 0,
    created_at timestamptz default now()
);

-- 6. 키움 OAuth 토큰 공유 캐시 (백엔드/MCP/웹 공용)
create table if not exists kiwoom_token (
    env text primary key,             -- 'mock' 또는 'real'
    access_token text not null,
    expires_at numeric not null,      -- unix epoch(초)
    updated_at timestamptz default now()
);

alter table kiwoom_token disable row level security;

grant select, insert, update on kiwoom_token to service_role, postgres;

-- 7. 뷰

create or replace view v_open_positions as
select *
from trades
where exit_time is null;

create materialized view if not exists mv_condition_performance as
select
    hc.id as condition_id,
    hc.name as condition_name,
    hc.style,
    count(t.id) as total_trades,
    count(*) filter (where t.pnl_amount > 0) as win_count,
    count(*) filter (where t.pnl_amount <= 0) as loss_count,
    coalesce(sum(t.pnl_amount), 0) as total_pnl,
    round(avg(t.pnl_pct), 2) as avg_pnl_pct,
    round(
        count(*) filter (where t.pnl_amount > 0)::numeric
        / nullif(count(t.id), 0) * 100,
        2
    ) as win_rate_pct
from hts_conditions hc
left join trades t on t.condition_id = hc.id and t.exit_time is not null
group by hc.id, hc.name, hc.style;
