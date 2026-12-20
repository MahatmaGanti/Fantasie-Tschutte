-- M2 Datenmodell, Teil 3: Row Level Security und Rechte.
-- Grundsatz: Die Web-App arbeitet mit dem Login des Managers (Rollen anon und
-- authenticated), der Import-Job mit dem Secret Key (Rolle service_role, umgeht RLS).
-- Manager schreiben ihr Kader nie direkt, sondern nur über die Funktionen in
-- 20261220130300_funktionen.sql.

-- Hilfsfunktionen ------------------------------------------------------------

-- Admin wird in app_metadata des Logins gesetzt; das kann nur der Service-Zugang (BEN-07)
create function public.ist_admin()
returns boolean
language sql
stable
set search_path = ''
as $$
  select coalesce(auth.jwt() -> 'app_metadata' ->> 'rolle', '') = 'admin'
$$;

-- Ist die Deadline der Runde vorbei? Danach sind fremde Teams sichtbar (LIG-05)
create function public.deadline_vorbei(p_runde int)
returns boolean
language sql
stable
set search_path = ''
as $$
  select coalesce((select r.deadline <= now() from public.spielrunde r where r.id = p_runde), false)
$$;

-- Security definer, damit die Policy auf liga_mitglied sich nicht selbst aufruft
create function public.ist_ligamitglied(p_liga int)
returns boolean
language sql
stable
security definer
set search_path = ''
as $$
  select exists (
    select 1 from public.liga_mitglied m
     where m.liga_id = p_liga and m.team_id = auth.uid()
  )
$$;

-- RLS einschalten ------------------------------------------------------------

alter table public.saison            enable row level security;
alter table public.spielrunde        enable row level security;
alter table public.verein            enable row level security;
alter table public.spieler           enable row level security;
alter table public.spieler_ausfall   enable row level security;
alter table public.spiel             enable row level security;
alter table public.spieler_statistik enable row level security;
alter table public.punkteregel       enable row level security;
alter table public.import_lauf       enable row level security;
alter table public.admin_korrektur   enable row level security;
alter table public.team              enable row level security;
alter table public.team_runde        enable row level security;
alter table public.kader_eintrag     enable row level security;
alter table public.transfer          enable row level security;
alter table public.chip_einsatz      enable row level security;
alter table public.liga              enable row level security;
alter table public.liga_mitglied     enable row level security;

-- Stammdaten: alle dürfen lesen, auch ohne Login (Spielplan, Regeln, Spielerliste)

create policy "Stammdaten lesen" on public.saison            for select to anon, authenticated using (true);
create policy "Stammdaten lesen" on public.spielrunde        for select to anon, authenticated using (true);
create policy "Stammdaten lesen" on public.verein            for select to anon, authenticated using (true);
create policy "Stammdaten lesen" on public.spieler           for select to anon, authenticated using (true);
create policy "Stammdaten lesen" on public.spieler_ausfall   for select to anon, authenticated using (true);
create policy "Stammdaten lesen" on public.spiel             for select to anon, authenticated using (true);
create policy "Stammdaten lesen" on public.spieler_statistik for select to anon, authenticated using (true);
create policy "Stammdaten lesen" on public.punkteregel       for select to anon, authenticated using (true);

-- Admin: Preise (ADM-01, ADM-05), Statistik-Korrekturen (ADM-03), Punktetabelle (PKT-03)

create policy "Admin ändert Spieler" on public.spieler
  for update to authenticated using (public.ist_admin()) with check (public.ist_admin());
create policy "Admin korrigiert Statistik" on public.spieler_statistik
  for update to authenticated using (public.ist_admin()) with check (public.ist_admin());
create policy "Admin ändert Punkteregeln" on public.punkteregel
  for update to authenticated using (public.ist_admin()) with check (public.ist_admin());
create policy "Admin liest Import-Läufe" on public.import_lauf
  for select to authenticated using (public.ist_admin());
create policy "Admin liest Korrekturen" on public.admin_korrektur
  for select to authenticated using (public.ist_admin());
create policy "Admin erfasst Korrekturen" on public.admin_korrektur
  for insert to authenticated with check (public.ist_admin() and admin_id = auth.uid());

-- Teams: alle Angemeldeten sehen alle Teams (Ranglisten nur mit Login)

create policy "Teams lesen" on public.team
  for select to authenticated using (true);
create policy "Eigenes Team anlegen" on public.team
  for insert to authenticated with check (id = auth.uid() and erste_runde_id is null);
create policy "Eigenen Teamnamen ändern" on public.team
  for update to authenticated using (id = auth.uid()) with check (id = auth.uid());

-- Kader, Runden, Transfers, Chips: eigene immer, fremde nach der Deadline (LIG-05).
-- Keine Schreib-Policies: Änderungen nur über die Funktionen.

create policy "Eigene oder nach Deadline" on public.team_runde
  for select to authenticated using (team_id = auth.uid() or public.deadline_vorbei(spielrunde_id));
create policy "Eigene oder nach Deadline" on public.kader_eintrag
  for select to authenticated using (team_id = auth.uid() or public.deadline_vorbei(spielrunde_id));
create policy "Eigene oder nach Deadline" on public.transfer
  for select to authenticated using (team_id = auth.uid() or public.deadline_vorbei(spielrunde_id));
create policy "Eigene oder nach Deadline" on public.chip_einsatz
  for select to authenticated using (team_id = auth.uid() or public.deadline_vorbei(spielrunde_id));

-- Ligen (R2): nur Mitglieder sehen Liga und Mitglieder; Beitritt per Funktion

create policy "Mitglieder sehen Liga" on public.liga
  for select to authenticated using (public.ist_ligamitglied(id));
create policy "Mitglieder sehen Mitglieder" on public.liga_mitglied
  for select to authenticated using (public.ist_ligamitglied(liga_id));
create policy "Liga verlassen" on public.liga_mitglied
  for delete to authenticated using (team_id = auth.uid());

-- Tabellenrechte -------------------------------------------------------------
-- RLS filtert Zeilen, die Rechte hier legen fest, welche Befehle überhaupt erlaubt sind.

revoke all on all tables in schema public from anon, authenticated;

grant select on public.saison, public.spielrunde, public.verein, public.spieler,
                public.spieler_ausfall, public.spiel, public.spieler_statistik,
                public.punkteregel
  to anon, authenticated;

grant select on public.team, public.team_runde, public.kader_eintrag, public.transfer,
                public.chip_einsatz, public.liga, public.liga_mitglied,
                public.import_lauf, public.admin_korrektur
  to authenticated;

grant insert (id, name) on public.team to authenticated;
grant update (name) on public.team to authenticated;
grant delete on public.liga_mitglied to authenticated;
grant update (preis, aktiv) on public.spieler to authenticated;
grant update (minuten, tore, assists, paraden, penalty_gehalten, penalty_verschossen,
              gegentore, gelb, rot, eigentore, korrigiert)
  on public.spieler_statistik to authenticated;
grant update (punkte, pro_anzahl) on public.punkteregel to authenticated;
grant insert (spiel_id, spieler_id, feld, alt, neu, admin_id) on public.admin_korrektur to authenticated;

grant all on all tables in schema public to service_role;
grant usage, select on all sequences in schema public to service_role;

revoke execute on function public.spielrunde_deadline_nachfuehren() from public, anon, authenticated;
