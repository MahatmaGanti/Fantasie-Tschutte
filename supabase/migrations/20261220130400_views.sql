-- M2 Datenmodell, Teil 5: Views für die Web-App.
-- security_invoker: Die View läuft mit den Rechten des Aufrufers, RLS gilt weiter.

-- Nächste Runde mit Deadline in der Zukunft (INF-01, AUF-06)
create view public.v_naechste_runde with (security_invoker = true) as
select r.*
  from public.spielrunde r
  join public.saison s on s.id = r.saison_id and s.aktiv
 where r.deadline > now()
 order by r.deadline
 limit 1;

-- Spielerliste für Transfers (KAD-01, UI-03, UI-10 bis UI-12, UI-17)
create view public.v_spieler_liste with (security_invoker = true) as
select s.id,
       s.anzeigename,
       s.position,
       s.preis,
       s.aktiv,
       s.geburtsdatum,
       s.verein_id,
       v.name    as verein,
       v.kuerzel as verein_kuerzel,
       coalesce(p.saisonpunkte, 0) as saisonpunkte,
       a.typ as ausfall,
       a.bis as ausfall_bis,
       g.gegner_kuerzel,
       g.heim
  from public.spieler s
  join public.verein v on v.id = s.verein_id
  left join lateral (
    select sum(st.punkte)::int as saisonpunkte
      from public.spieler_statistik st
      join public.spiel sp on sp.id = st.spiel_id
      join public.spielrunde r on r.id = sp.spielrunde_id
      join public.saison sa on sa.id = r.saison_id and sa.aktiv
     where st.spieler_id = s.id
  ) p on true
  left join lateral (
    select au.typ, au.bis
      from public.spieler_ausfall au
     where au.spieler_id = s.id
       and au.von <= current_date
       and (au.bis is null or au.bis >= current_date)
     order by au.von desc
     limit 1
  ) a on true
  left join lateral (
    select case when sp.heim_verein_id = s.verein_id then gv.kuerzel else hv.kuerzel end as gegner_kuerzel,
           sp.heim_verein_id = s.verein_id as heim
      from public.spiel sp
      join public.v_naechste_runde nr on nr.id = sp.spielrunde_id
      join public.verein hv on hv.id = sp.heim_verein_id
      join public.verein gv on gv.id = sp.gast_verein_id
     where s.verein_id in (sp.heim_verein_id, sp.gast_verein_id)
     order by sp.anpfiff
     limit 1
  ) g on true;

-- Kaderwert und Restbudget des eigenen Teams in seiner neusten Runde (KAD-04, UI-14)
create view public.v_team_budget with (security_invoker = true) as
select distinct on (k.team_id)
       k.team_id,
       k.spielrunde_id,
       sum(k.kaufpreis) over w       as kaderwert,
       100 - sum(k.kaufpreis) over w as restbudget
  from public.kader_eintrag k
  join public.spielrunde r on r.id = k.spielrunde_id
 where k.team_id = auth.uid()
window w as (partition by k.team_id, k.spielrunde_id)
 order by k.team_id, r.nummer desc;

-- Gesamtrangliste (LIG-01, LIG-04). Nur mit Login sichtbar.
-- Gleichstand: tieferer Kaderwert, dann jüngerer Altersschnitt, jeweils im Kader
-- der letzten Runde mit abgelaufener Deadline.
create view public.v_rangliste_gesamt with (security_invoker = true) as
with letzte as (
  select r.id
    from public.spielrunde r
    join public.saison s on s.id = r.saison_id and s.aktiv
   where r.deadline <= now()
   order by r.deadline desc
   limit 1
),
punkte as (
  select tr.team_id, coalesce(sum(tr.punkte), 0)::int as gesamtpunkte
    from public.team_runde tr
    join public.spielrunde r on r.id = tr.spielrunde_id and r.deadline <= now()
    join public.saison s on s.id = r.saison_id and s.aktiv
   group by tr.team_id
),
kader as (
  select k.team_id,
         sum(k.kaufpreis) as kaderwert,
         round(avg((current_date - sp.geburtsdatum) / 365.25), 1) as altersschnitt
    from public.kader_eintrag k
    join letzte l on l.id = k.spielrunde_id
    join public.spieler sp on sp.id = k.spieler_id
   group by k.team_id
)
select t.id   as team_id,
       t.name as teamname,
       coalesce(p.gesamtpunkte, 0) as gesamtpunkte,
       lr.punkte as punkte_letzte_runde,
       k.kaderwert,
       k.altersschnitt,
       rank() over (order by coalesce(p.gesamtpunkte, 0) desc,
                             k.kaderwert asc nulls last,
                             k.altersschnitt asc nulls last) as rang
  from public.team t
  join kader k on k.team_id = t.id
  left join punkte p on p.team_id = t.id
  left join public.team_runde lr on lr.team_id = t.id and lr.spielrunde_id = (select id from letzte);

-- Rangliste pro private Liga (R2, LIG-04)
create view public.v_rangliste_liga with (security_invoker = true) as
select m.liga_id,
       g.team_id,
       g.teamname,
       g.gesamtpunkte,
       g.punkte_letzte_runde,
       g.kaderwert,
       g.altersschnitt,
       rank() over (partition by m.liga_id
                    order by g.gesamtpunkte desc,
                             g.kaderwert asc nulls last,
                             g.altersschnitt asc nulls last) as rang
  from public.liga_mitglied m
  join public.v_rangliste_gesamt g on g.team_id = m.team_id;

-- Supabase kann neuen Views automatisch Rechte geben; hier ausdrücklich festlegen
revoke all on public.v_naechste_runde, public.v_spieler_liste, public.v_team_budget,
              public.v_rangliste_gesamt, public.v_rangliste_liga from anon, authenticated;

grant select on public.v_naechste_runde, public.v_spieler_liste to anon, authenticated;
grant select on public.v_team_budget, public.v_rangliste_gesamt, public.v_rangliste_liga to authenticated;
grant select on public.v_naechste_runde, public.v_spieler_liste, public.v_team_budget,
                public.v_rangliste_gesamt, public.v_rangliste_liga to service_role;
