-- Guide section 7.4. Run ON THE MIRROR only, after the fresh backup (7.1), with the sync paused (7.2) and after 7.3 was reviewed:
--   ./scripts/mirror.sh exec -T db psql -U odoo -d vao_mirror -v ON_ERROR_STOP=1 < mirror/tools/fix_company_currency.sql
-- One transaction: any error and nothing is saved.
begin;

-- 1. the mirror's company works in SAR, like the client's books
update res_company set currency_id = (select id from res_currency where name = 'SAR');

-- 2. every table keeps a copy of "the company's currency" in a stored column: bring them all in line
do $$
declare t text; sar int;
begin
  select id into sar from res_currency where name = 'SAR';
  for t in select c.table_name from information_schema.columns c
           join information_schema.tables x using (table_schema, table_name)
           where c.column_name = 'company_currency_id' and c.table_schema = 'public' and x.table_type = 'BASE TABLE'
  loop
    execute format('update %I set company_currency_id = %s', t, sar);
  end loop;
end $$;

-- 3. moves with a line in another currency (the dollar ones) are marked as an old version: the repair pass of the next Full sync
--    sees a different version and resends them (forced, lines included) with the real SAR amounts
update account_move set x_source_write_date = '2000-01-01 00:00:00'
 where id in (select distinct move_id from account_move_line
               where currency_id <> (select id from res_currency where name = 'SAR'));

select count(*) as moves_marked from account_move where x_source_write_date = '2000-01-01 00:00:00';
commit;
