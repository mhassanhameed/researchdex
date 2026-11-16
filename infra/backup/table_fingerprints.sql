-- One line per table: name, row count, md5 over the rows in a fixed order.
-- The worker's job queue (procrastinate_*) changes every few seconds and is not compared.
SELECT c.table_name,
       (xpath('/row/n/text()', query_to_xml(
           format('SELECT count(*) AS n FROM public.%I', c.table_name), false, true, '')))[1]::text,
       (xpath('/row/h/text()', query_to_xml(
           format('SELECT md5(coalesce(string_agg(t::text, E''\n'' ORDER BY t::text), '''')) AS h FROM public.%I t',
                  c.table_name), false, true, '')))[1]::text
FROM information_schema.tables c
WHERE c.table_schema = 'public' AND c.table_type = 'BASE TABLE'
  AND c.table_name NOT LIKE 'procrastinate%'
ORDER BY 1;
