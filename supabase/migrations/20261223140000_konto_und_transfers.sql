-- Konto löschen (BEN-06) und genaue Transferzählung bei Kettentransfers (TRA-02, TRA-03).

-- Konto löschen ---------------------------------------------------------------
-- Löscht das Login des Aufrufers. team, team_runde, kader_eintrag, transfer, chip_einsatz
-- und Ligamitgliedschaften verschwinden über on delete cascade mit.
create function public.konto_loeschen()
returns void
language plpgsql
security definer
set search_path = ''
as $$
begin
  if auth.uid() is null then
    raise exception 'Bitte melde dich an.';
  end if;
  delete from auth.users where id = auth.uid();
end;
$$;

revoke execute on function public.konto_loeschen() from public, anon;
grant execute on function public.konto_loeschen() to authenticated;

-- Transfers einer Runde zählen --------------------------------------------------
-- Neu: Ketten über zwei Transfers werden zusammengefasst. Beispiel: A -> B und X -> Y
-- sind gespeichert, danach tauscht der Manager B gegen X. Aus A -> X und X -> Y wird
-- A -> Y, also 1 Transfer statt 2 (Entscheid 20.12.2026: Rückkauf hebt auf).
create or replace function public._transfers_berechnen(p_team uuid, p_runde int)
returns void
language plpgsql
security definer
set search_path = ''
as $$
declare
  gratis_runde boolean;
  anzahl       int;
  kette        record;
begin
  loop
    select a.id as erster, b.id as zweiter, b.spieler_rein_id, b.preis_rein into kette
      from public.transfer a
      join public.transfer b on b.team_id = a.team_id and b.spielrunde_id = a.spielrunde_id
                            and b.spieler_raus_id = a.spieler_rein_id and b.id <> a.id
     where a.team_id = p_team and a.spielrunde_id = p_runde
     limit 1;
    exit when not found;
    delete from public.transfer where id = kette.zweiter;
    update public.transfer
       set spieler_rein_id = kette.spieler_rein_id, preis_rein = kette.preis_rein
     where id = kette.erster;
    delete from public.transfer where id = kette.erster and spieler_raus_id = spieler_rein_id;
  end loop;

  gratis_runde :=
    exists (select 1 from public.team t where t.id = p_team
               and (t.erste_runde_id is null or t.erste_runde_id = p_runde))
    or exists (select 1 from public.chip_einsatz c
                where c.team_id = p_team and c.spielrunde_id = p_runde
                  and c.chip in ('wildcard', 'free_hit'));

  update public.transfer set kostenlos = gratis_runde
   where team_id = p_team and spielrunde_id = p_runde;

  select count(*) into anzahl from public.transfer
   where team_id = p_team and spielrunde_id = p_runde;

  update public.team_runde tr
     set transfers_total   = anzahl,
         transfers_bezahlt = case when gratis_runde then 0 else greatest(0, anzahl - tr.gratis_transfers) end,
         transfer_abzug    = 4 * case when gratis_runde then 0 else greatest(0, anzahl - tr.gratis_transfers) end
   where tr.team_id = p_team and tr.spielrunde_id = p_runde;
end;
$$;
