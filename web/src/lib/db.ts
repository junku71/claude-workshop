import postgres from "postgres";

declare global {
  var __dbSql: postgres.Sql | undefined;
}

export const sql =
  global.__dbSql ??
  postgres(process.env.DATABASE_URL!, {
    prepare: false,
  });

if (process.env.NODE_ENV !== "production") {
  global.__dbSql = sql;
}
