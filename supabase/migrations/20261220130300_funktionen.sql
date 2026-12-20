-- M2 Datenmodell, Teil 4: Spielregeln als Datenbankfunktionen (Entscheid 20.12.2026).
-- Die Web-App ruft sie mit supabase.rpc(...) auf. Jede Funktion prüft Login,
-- Deadline und Regeln und speichert alles in einer Transaktion: ganz oder gar nicht.
-- Fehlermeldungen sind für die Anzeige in der App gedacht (KAD-05).

-- Interne Hilfsfunktionen -----------------------------------------------------

-- Nächste Runde der aktiven Saison, deren Deadline noch nicht erreicht ist
create function public.naechste_runde()
returns public.spielrunde
language sql
stable
security definer
set search_path = ''
as $$
  select r.*
    from public.spielrunde r
    join public.saison s on s.id = r.saison_id and s.aktiv
   where r.deadline > now()
   order by r.deadline
   limit 1
$$;

-- Eigenes Team des eingeloggten Managers, sonst Fehler
create function public._eigenes_team()
returns public.team
language plpgsql
stable
security definer
set search_path = ''
as $$
declare
  t public.team;
begin
  if auth.uid() is null then
    raise exception 'Bitte melde dich an.';
  end if;
  select * into t from public.team where id = auth.uid();
  if not found then
    raise exception 'Bitte lege zuerst ein Team an.';
  end if;
  return t;
end;
$$;

-- Runde ist offen und die nächste? (AUF-04, AUF-05)
create function public._offene_runde(p_runde int)
returns public.spielrunde
language plpgsql
stable
security definer
set search_path = ''
as $$
declare
  r public.spielrunde;
  n public.spielrunde;
begin
  select * into r from public.spielrunde where id = p_runde;
  if not found then
    raise exception 'Diese Spielrunde gibt es nicht.';
  end if;
  if r.deadline is null or r.deadline <= now() then
    raise exception 'Die Deadline von Runde % ist vorbei, Änderungen sind gesperrt.', r.nummer;
  end if;
  n := public.naechste_runde();
  if n.id is distinct from r.id then
    raise exception 'Änderungen sind nur für die nächste Spielrunde (Runde %) möglich.', n.nummer;
  end if;
  return r;
end;
$$;

-- Legt team_runde und Kader einer Runde an, falls es sie noch nicht gibt.
-- Kopiert das Kader der Vorrunde (AUF-07), nach einem Free Hit das Kader davor
-- (CHP-05), und schreibt den Gratis-Transfer gut: min(5, übrige + 1) (TRA-02).
-- Wird von den Funktionen unten und vom Job (runde_vorbereiten_alle) genutzt.
create function public._runde_vorbereiten(p_team uuid, p_runde int)
returns void
language plpgsql
security definer
set search_path = ''
as $$
declare
  ziel      public.spielrunde;
  vor       record;
  quelle_id int;
  uebrig    int;
begin
  if exists (select 1 from public.team_runde where team_id = p_team and spielrunde_id = p_runde) then
    return;
  end if;

  select * into ziel from public.spielrunde where id = p_runde;

  select tr.*, r.nummer into vor
    from public.team_runde tr
    join public.spielrunde r on r.id = tr.spielrunde_id
   where tr.team_id = p_team and r.saison_id = ziel.saison_id and r.nummer < ziel.nummer
   order by r.nummer desc
   limit 1;

  if not found then
    -- Neues Team: noch kein Kader, Transfers bis zur ersten Deadline gratis
    insert into public.team_runde (team_id, spielrunde_id, gratis_transfers)
    values (p_team, p_runde, 0);
    return;
  end if;

  if not exists (select 1 from public.kader_eintrag k
                  where k.team_id = p_team and k.spielrunde_id = vor.spielrunde_id) then
    -- Team ohne Kader in der Vorrunde: weiterhin wie ein neues Team
    insert into public.team_runde (team_id, spielrunde_id, gratis_transfers)
    values (p_team, p_runde, 0);
    return;
  end if;

  -- Gratis-Transfers: was in der Vorrunde nicht gebraucht wurde, plus 1, max. 5
  select greatest(0, vor.gratis_transfers - count(*) filter (where not t.kostenlos))
    into uebrig
    from public.transfer t
   where t.team_id = p_team and t.spielrunde_id = vor.spielrunde_id;

  insert into public.team_runde (team_id, spielrunde_id, gratis_transfers)
  values (p_team, p_runde, least(5, uebrig + 1));

  -- Kader-Quelle: Vorrunde, nach Free Hit die Runde davor
  quelle_id := vor.spielrunde_id;
  if exists (select 1 from public.chip_einsatz c
              where c.team_id = p_team and c.spielrunde_id = vor.spielrunde_id and c.chip = 'free_hit') then
    select tr.spielrunde_id into quelle_id
      from public.team_runde tr
      join public.spielrunde r on r.id = tr.spielrunde_id
     where tr.team_id = p_team and r.saison_id = ziel.saison_id and r.nummer < vor.nummer
       and exists (select 1 from public.kader_eintrag k
                    where k.team_id = tr.team_id and k.spielrunde_id = tr.spielrunde_id)
     order by r.nummer desc
     limit 1;
    quelle_id := coalesce(quelle_id, vor.spielrunde_id);
  end if;

  insert into public.kader_eintrag (team_id, spielrunde_id, spieler_id, platz, kaufpreis, ist_captain, ist_vize)
  select team_id, p_runde, spieler_id, platz, kaufpreis, ist_captain, ist_vize
    from public.kader_eintrag
   where team_id = p_team and spielrunde_id = quelle_id;
end;
$$;

-- Zählt Transfers einer Runde und berechnet den Abzug (TRA-02, TRA-03, TRA-04)
create function public._transfers_berechnen(p_team uuid, p_runde int)
returns void
language plpgsql
security definer
set search_path = ''
as $$
declare
  gratis_runde boolean;
  anzahl       int;
begin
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

-- Kader speichern: erstes Kader oder Transfers --------------------------------
-- p_spieler: die 15 gewünschten Spieler. Die Funktion vergleicht mit dem
-- bisherigen Kader; Abgänge und Zugänge derselben Position werden zu Transfers.
create function public.kader_speichern(p_runde int, p_spieler int[])
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
  t         public.team;
  r         public.spielrunde;
  alt       int[];
  rein      int[];
  raus      int[];
  wert      numeric;
  rec       record;
  falsch    text;
  i         int;
  tr        public.transfer;
  zr        public.team_runde;
begin
  t := public._eigenes_team();
  r := public._offene_runde(p_runde);
  perform public._runde_vorbereiten(t.id, p_runde);

  -- Grundregeln (KAD-02)
  if p_spieler is null or cardinality(p_spieler) <> 15 then
    raise exception 'Ein Kader braucht genau 15 Spieler.';
  end if;
  if (select count(distinct x) from unnest(p_spieler) x) <> 15 then
    raise exception 'Jeder Spieler darf nur einmal im Kader sein.';
  end if;
  if (select count(*) from public.spieler s where s.id = any(p_spieler)) <> 15 then
    raise exception 'Mindestens ein Spieler ist unbekannt.';
  end if;

  select string_agg(format('%s %s statt %s', x.ist, x.position, x.soll), ', ' order by x.position)
    into falsch
    from (
      select p.position, p.soll, count(s.id) as ist
        from (values ('TH'::public.position_typ, 2), ('VE', 5), ('MF', 5), ('ST', 3)) p (position, soll)
        left join public.spieler s on s.position = p.position and s.id = any(p_spieler)
       group by p.position, p.soll
      having count(s.id) <> p.soll
    ) x;
  if falsch is not null then
    raise exception 'Ein Kader braucht 2 TH, 5 VE, 5 MF und 3 ST. Jetzt: %.', falsch;
  end if;

  alt  := array(select k.spieler_id from public.kader_eintrag k
                 where k.team_id = t.id and k.spielrunde_id = p_runde);
  rein := array(select x from unnest(p_spieler) with ordinality u (x, n)
                 where x <> all(alt) order by n);
  raus := array(select x from unnest(alt) x where x <> all(p_spieler));

  -- Nur aktive Spieler mit Preis sind kaufbar (KAD-08, DAT-04)
  select string_agg(s.anzeigename, ', ') into falsch
    from public.spieler s
   where s.id = any(rein) and (s.preis is null or not s.aktiv);
  if falsch is not null then
    raise exception 'Nicht kaufbar: %.', falsch;
  end if;

  -- Budget (KAD-04): Behaltene zum Kaufpreis, Zugänge zum aktuellen Preis
  select coalesce(sum(k.kaufpreis), 0) into wert
    from public.kader_eintrag k
   where k.team_id = t.id and k.spielrunde_id = p_runde and k.spieler_id = any(p_spieler);
  wert := wert + (select coalesce(sum(s.preis), 0) from public.spieler s where s.id = any(rein));
  if wert > 100 then
    raise exception 'Das Kader kostet % Mio., das Budget ist 100 Mio.', wert;
  end if;

  -- Max. 3 pro Verein (KAD-03). Nach einem Vereinswechsel dürfen es vorübergehend
  -- mehr sein, aber kein Zugang darf einen Verein über 3 bringen (Entscheid 20.12.2026)
  for rec in
    select v.name, count(*) as anzahl
      from public.spieler s
      join public.verein v on v.id = s.verein_id
     where s.id = any(p_spieler)
     group by v.id, v.name
    having count(*) > 3 and bool_or(s.id = any(rein))
  loop
    raise exception 'Maximal 3 Spieler pro Verein. Von % wären es %.', rec.name, rec.anzahl;
  end loop;

  if cardinality(alt) = 0 then
    -- Erstes Kader: Startelf 4-4-2, Bank TH, VE, MF, ST.
    -- Captain und Vize: die zwei teuersten Spieler der Startelf.
    insert into public.kader_eintrag (team_id, spielrunde_id, spieler_id, platz, kaufpreis)
    select t.id, p_runde, x.id,
           case x.position
             when 'TH' then case when x.n = 1 then 1 else 12 end
             when 'VE' then case when x.n <= 4 then 1 + x.n else 13 end
             when 'MF' then case when x.n <= 4 then 5 + x.n else 14 end
             when 'ST' then case when x.n <= 2 then 9 + x.n else 15 end
           end,
           x.preis
      from (
        select s.id, s.position, s.preis,
               row_number() over (partition by s.position order by u.n) as n
          from unnest(p_spieler) with ordinality u (sid, n)
          join public.spieler s on s.id = u.sid
      ) x;

    update public.kader_eintrag k
       set ist_captain = (c.rang = 1), ist_vize = (c.rang = 2)
      from (
        select spieler_id, row_number() over (order by kaufpreis desc, platz) as rang
          from public.kader_eintrag
         where team_id = t.id and spielrunde_id = p_runde and platz <= 11
      ) c
     where k.team_id = t.id and k.spielrunde_id = p_runde and k.spieler_id = c.spieler_id;
  else
    -- Transfers: Abgänge und Zugänge nach Position sortiert paaren, so trifft
    -- immer ein Abgang auf einen Zugang derselben Position. Der Zugang übernimmt
    -- Platz, Captain- und Vize-Markierung des Abgangs.
    raus := array(select k.spieler_id from public.kader_eintrag k
                    join public.spieler s on s.id = k.spieler_id
                   where k.team_id = t.id and k.spielrunde_id = p_runde and k.spieler_id = any(raus)
                   order by s.position, k.platz);
    rein := array(select u.x from unnest(rein) with ordinality u (x, n)
                    join public.spieler s on s.id = u.x
                   order by s.position, u.n);
    for i in 1 .. coalesce(cardinality(raus), 0) loop
      -- Wurde der Abgang in dieser Runde erst gekauft, wird der Transfer
      -- angepasst statt ein zweiter gezählt. Ein Rückkauf hebt ihn ganz auf.
      select * into tr from public.transfer
       where team_id = t.id and spielrunde_id = p_runde and spieler_rein_id = raus[i];
      if found then
        if tr.spieler_raus_id = rein[i] then
          delete from public.transfer where id = tr.id;
        else
          update public.transfer
             set spieler_rein_id = rein[i],
                 preis_rein = (select preis from public.spieler where id = rein[i])
           where id = tr.id;
        end if;
      else
        insert into public.transfer (team_id, spielrunde_id, spieler_raus_id, spieler_rein_id, preis_raus, preis_rein)
        select t.id, p_runde, raus[i], rein[i], k.kaufpreis, s.preis
          from public.kader_eintrag k, public.spieler s
         where k.team_id = t.id and k.spielrunde_id = p_runde and k.spieler_id = raus[i]
           and s.id = rein[i];
      end if;

      update public.kader_eintrag
         set spieler_id = rein[i],
             kaufpreis = (select preis from public.spieler where id = rein[i])
       where team_id = t.id and spielrunde_id = p_runde and spieler_id = raus[i];
    end loop;
  end if;

  if t.erste_runde_id is null then
    update public.team set erste_runde_id = p_runde where id = t.id;
  end if;

  perform public._transfers_berechnen(t.id, p_runde);

  select * into zr from public.team_runde where team_id = t.id and spielrunde_id = p_runde;
  return jsonb_build_object(
    'kaderwert', wert,
    'restbudget', 100 - wert,
    'transfers', zr.transfers_total,
    'gratis_transfers', zr.gratis_transfers,
    'punkteabzug', zr.transfer_abzug
  );
end;
$$;

-- Aufstellung speichern (AUF-01 bis AUF-03) ---------------------------------
-- p_plaetze: die 15 Kaderspieler in Reihenfolge, 1 bis 11 Startelf, 12 bis 15 Bank
create function public.aufstellung_speichern(p_runde int, p_plaetze int[], p_captain int, p_vize int)
returns void
language plpgsql
security definer
set search_path = ''
as $$
declare
  t      public.team;
  r      public.spielrunde;
  elf    int[];
  anz_th int;
  anz_ve int;
  anz_st int;
begin
  t := public._eigenes_team();
  r := public._offene_runde(p_runde);
  perform public._runde_vorbereiten(t.id, p_runde);

  if not exists (select 1 from public.kader_eintrag
                  where team_id = t.id and spielrunde_id = p_runde) then
    raise exception 'Stelle zuerst dein Kader zusammen.';
  end if;

  if p_plaetze is null or cardinality(p_plaetze) <> 15
     or (select array_agg(x order by x) from unnest(p_plaetze) x)
        is distinct from
        (select array_agg(spieler_id order by spieler_id) from public.kader_eintrag
          where team_id = t.id and spielrunde_id = p_runde) then
    raise exception 'Die Aufstellung muss genau die 15 Spieler deines Kaders enthalten.';
  end if;

  elf := p_plaetze[1:11];
  select count(*) filter (where position = 'TH'),
         count(*) filter (where position = 'VE'),
         count(*) filter (where position = 'ST')
    into anz_th, anz_ve, anz_st
    from public.spieler where id = any(elf);

  if anz_th <> 1 then
    raise exception 'In der Startelf steht genau 1 Torhüter.';
  end if;
  if anz_ve < 3 then
    raise exception 'In der Startelf stehen mindestens 3 Verteidiger.';
  end if;
  if anz_st < 1 then
    raise exception 'In der Startelf steht mindestens 1 Stürmer.';
  end if;
  if p_captain is null or p_vize is null or p_captain = p_vize then
    raise exception 'Bestimme einen Captain und einen anderen Spieler als Vize-Captain.';
  end if;
  if p_captain <> all(elf) or p_vize <> all(elf) then
    raise exception 'Captain und Vize-Captain müssen in der Startelf stehen.';
  end if;

  update public.kader_eintrag
     set platz = array_position(p_plaetze, spieler_id),
         ist_captain = (spieler_id = p_captain),
         ist_vize = (spieler_id = p_vize)
   where team_id = t.id and spielrunde_id = p_runde;
end;
$$;

-- Chips (CHP-01 bis CHP-06) ----------------------------------------------------

create function public.chip_setzen(p_runde int, p_chip public.chip_typ)
returns void
language plpgsql
security definer
set search_path = ''
as $$
declare
  t public.team;
  r public.spielrunde;
begin
  t := public._eigenes_team();
  r := public._offene_runde(p_runde);
  perform public._runde_vorbereiten(t.id, p_runde);

  if (select count(*) from public.kader_eintrag
       where team_id = t.id and spielrunde_id = p_runde) <> 15 then
    raise exception 'Stelle zuerst dein Kader zusammen.';
  end if;
  if p_chip in ('wildcard', 'free_hit')
     and (t.erste_runde_id is null or t.erste_runde_id = p_runde) then
    raise exception 'Bis zu deiner ersten Deadline sind Transfers ohnehin gratis.';
  end if;
  if exists (select 1 from public.chip_einsatz where team_id = t.id and spielrunde_id = p_runde) then
    raise exception 'Pro Spielrunde ist nur ein Chip erlaubt.';
  end if;
  if exists (select 1 from public.chip_einsatz
              where team_id = t.id and chip = p_chip and haelfte = r.chip_haelfte) then
    raise exception 'Diesen Chip hast du in dieser Saisonhälfte schon eingesetzt.';
  end if;

  insert into public.chip_einsatz (team_id, chip, haelfte, spielrunde_id)
  values (t.id, p_chip, r.chip_haelfte, p_runde);

  perform public._transfers_berechnen(t.id, p_runde);
end;
$$;

create function public.chip_entfernen(p_runde int)
returns void
language plpgsql
security definer
set search_path = ''
as $$
declare
  t public.team;
  r public.spielrunde;
  c public.chip_einsatz;
begin
  t := public._eigenes_team();
  r := public._offene_runde(p_runde);

  select * into c from public.chip_einsatz where team_id = t.id and spielrunde_id = p_runde;
  if not found then
    return;
  end if;
  if c.chip = 'wildcard' and exists (select 1 from public.transfer
                                      where team_id = t.id and spielrunde_id = p_runde) then
    raise exception 'Die Wildcard kann nach bestätigten Transfers nicht mehr zurückgenommen werden.';
  end if;

  delete from public.chip_einsatz where team_id = t.id and spielrunde_id = p_runde;
  perform public._transfers_berechnen(t.id, p_runde);
end;
$$;

-- Private Ligen (R2, LIG-02, LIG-03) -----------------------------------------

create function public.liga_erstellen(p_name text)
returns public.liga
language plpgsql
security definer
set search_path = ''
as $$
declare
  t public.team;
  l public.liga;
  c text;
begin
  t := public._eigenes_team();
  loop
    c := upper(substr(md5(random()::text || clock_timestamp()::text), 1, 6));
    exit when not exists (select 1 from public.liga where code = c);
  end loop;
  insert into public.liga (name, code, erstellt_von) values (btrim(p_name), c, t.id) returning * into l;
  insert into public.liga_mitglied (liga_id, team_id) values (l.id, t.id);
  return l;
end;
$$;

create function public.liga_beitreten(p_code text)
returns int
language plpgsql
security definer
set search_path = ''
as $$
declare
  t public.team;
  l int;
begin
  t := public._eigenes_team();
  select id into l from public.liga where code = upper(btrim(p_code));
  if not found then
    raise exception 'Zu diesem Code gibt es keine Liga.';
  end if;
  insert into public.liga_mitglied (liga_id, team_id) values (l, t.id) on conflict do nothing;
  return l;
end;
$$;

-- Für den Job: nächste Runde für alle Teams anlegen ---------------------------
-- Nach der Deadline von p_runde aufrufen («Teams der Runde einfrieren», BPMN v2).
create function public.runde_vorbereiten_alle(p_runde int)
returns int
language plpgsql
security definer
set search_path = ''
as $$
declare
  naechste int;
  tm       uuid;
  anzahl   int := 0;
begin
  select n.id into naechste
    from public.spielrunde a
    join public.spielrunde n on n.saison_id = a.saison_id and n.nummer = a.nummer + 1
   where a.id = p_runde;
  if naechste is null then
    return 0;
  end if;
  for tm in select distinct k.team_id from public.kader_eintrag k where k.spielrunde_id = p_runde loop
    perform public._runde_vorbereiten(tm, naechste);
    anzahl := anzahl + 1;
  end loop;
  return anzahl;
end;
$$;

-- Ausführungsrechte -----------------------------------------------------------
-- Postgres erlaubt neue Funktionen standardmässig allen; hier wird eingeschränkt.

revoke execute on all functions in schema public from public, anon, authenticated;

grant execute on function public.ist_admin()                 to anon, authenticated;
grant execute on function public.deadline_vorbei(int)        to anon, authenticated;
grant execute on function public.ist_ligamitglied(int)       to authenticated;
grant execute on function public.naechste_runde()            to anon, authenticated;
grant execute on function public.kader_speichern(int, int[]) to authenticated;
grant execute on function public.aufstellung_speichern(int, int[], int, int) to authenticated;
grant execute on function public.chip_setzen(int, public.chip_typ) to authenticated;
grant execute on function public.chip_entfernen(int)         to authenticated;
grant execute on function public.liga_erstellen(text)        to authenticated;
grant execute on function public.liga_beitreten(text)        to authenticated;

grant execute on all functions in schema public to service_role;
