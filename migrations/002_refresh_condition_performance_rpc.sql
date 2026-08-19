-- mv_condition_performance 새로고침용 RPC
-- Supabase REST에는 REFRESH MATERIALIZED VIEW를 직접 실행하는 방법이 없어
-- db.py의 TradingDB.refresh_condition_performance()가 이 함수를 rpc()로 호출한다.

create or replace function refresh_condition_performance()
returns void
language plpgsql
security definer
set search_path = public
as $$
begin
    refresh materialized view mv_condition_performance;
end;
$$;

grant execute on function refresh_condition_performance() to service_role, postgres;
