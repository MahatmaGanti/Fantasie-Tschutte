-- Neue Supabase-Projekte geben Tabellen nicht automatisch fuer die API frei.
-- Leserecht fuer anon und authenticated, RLS-Policy regelt weiterhin welche Zeilen.
grant select on public.todos to anon, authenticated;
