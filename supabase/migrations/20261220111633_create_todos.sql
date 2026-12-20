-- Testtabelle fuer den Verbindungstest der App. Kann spaeter wieder entfernt werden.
create table public.todos (
  id bigint generated always as identity primary key,
  title text not null
);

alter table public.todos enable row level security;

create policy "Alle duerfen todos lesen"
  on public.todos
  for select
  to anon, authenticated
  using (true);

insert into public.todos (title) values ('Supabase ist verbunden');
