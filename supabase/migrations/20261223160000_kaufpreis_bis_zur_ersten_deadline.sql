-- Neue Preise gelten für gespeicherte Teams bis zu ihrer ersten Deadline.
-- Danach bleibt der Kaufpreis fix (TRA-05). Ein Team kann dadurch über 100 Mio. liegen;
-- kader_speichern verlangt beim nächsten Speichern wieder höchstens 100 Mio.

create function public._kaufpreis_nachfuehren()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
begin
  update public.kader_eintrag k
     set kaufpreis = new.preis
    from public.team t, public.spielrunde r
   where k.spieler_id = new.id
     and t.id = k.team_id and t.erste_runde_id = k.spielrunde_id
     and r.id = k.spielrunde_id and r.deadline > now();
  return null;
end;
$$;

revoke execute on function public._kaufpreis_nachfuehren() from public, anon, authenticated;

create trigger spieler_kaufpreis
after update of preis on public.spieler
for each row
when (new.preis is not null and new.preis is distinct from old.preis)
execute function public._kaufpreis_nachfuehren();

-- Einmalig: bestehende Teams auf die heutigen Preise bringen
update public.kader_eintrag k
   set kaufpreis = s.preis
  from public.team t, public.spielrunde r, public.spieler s
 where s.id = k.spieler_id and s.preis is not null and s.preis <> k.kaufpreis
   and t.id = k.team_id and t.erste_runde_id = k.spielrunde_id
   and r.id = k.spielrunde_id and r.deadline > now();
