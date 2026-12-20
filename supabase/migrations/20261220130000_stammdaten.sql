-- M2 Datenmodell, Teil 1: Stammdaten und Betrieb.
-- Diese Tabellen schreibt der Import-Job (Secret Key). Beschreibung: docs/datenmodell.md

-- Aufzählungen ---------------------------------------------------------------

create type public.position_typ as enum ('TH', 'VE', 'MF', 'ST');
create type public.runden_status as enum ('geplant', 'laufend', 'provisorisch', 'final');
create type public.spiel_status as enum ('geplant', 'live', 'beendet', 'verschoben', 'abgesagt');
create type public.statistik_stand as enum ('live', 'provisorisch', 'final');
create type public.ausfall_typ as enum ('verletzung', 'sperre');
create type public.chip_typ as enum ('wildcard', 'free_hit', 'triple_captain', 'bench_boost');

-- Saison und Spielrunden -----------------------------------------------------

create table public.saison (
  id            int generated always as identity primary key,
  name          text not null unique,                 -- z. B. '2026/27'
  sportmonks_id bigint unique,
  aktiv         boolean not null default false
);
-- Höchstens eine aktive Saison
create unique index saison_nur_eine_aktiv on public.saison (aktiv) where aktiv;

create table public.spielrunde (
  id            int generated always as identity primary key,
  saison_id     int not null references public.saison (id),
  nummer        smallint not null check (nummer between 1 and 38),
  sportmonks_id bigint unique,
  -- Chips: Set 1 für Runde 1 bis 33, Set 2 ab Runde 34 (CHP-01, CHP-02)
  chip_haelfte  smallint generated always as (case when nummer <= 33 then 1 else 2 end) stored,
  -- Erster Anpfiff minus 90 Minuten, gepflegt vom Trigger auf spiel (AUF-06)
  deadline      timestamptz,
  status        public.runden_status not null default 'geplant',
  final_am      timestamptz,
  unique (saison_id, nummer)
);
create index spielrunde_deadline on public.spielrunde (deadline);

-- Vereine und Spieler --------------------------------------------------------

create table public.verein (
  id            int generated always as identity primary key,
  sportmonks_id bigint unique,
  name          text not null,
  kuerzel       text not null
);

create table public.spieler (
  id            int generated always as identity primary key,
  sportmonks_id bigint unique,
  verein_id     int not null references public.verein (id),
  vorname       text,
  nachname      text,
  anzeigename   text not null,
  position      public.position_typ not null,
  geburtsdatum  date,                                 -- für den Altersschnitt (LIG-04)
  -- Fixer Preis in Mio. Ohne Preis ist der Spieler nicht kaufbar (KAD-07, KAD-08)
  preis         numeric(4,1) check (preis >= 3.5),
  -- Verlässt ein Spieler die Liga, wird er nur deaktiviert (DAT-04)
  aktiv         boolean not null default true,
  erfasst_am    timestamptz not null default now()
);
create index spieler_verein on public.spieler (verein_id);
create index spieler_ohne_preis on public.spieler (erfasst_am) where preis is null;

create table public.spieler_ausfall (
  id            int generated always as identity primary key,
  spieler_id    int not null references public.spieler (id) on delete cascade,
  typ           public.ausfall_typ not null,
  grund         text,
  von           date not null,
  bis           date,                                 -- null = Ende offen
  sportmonks_id bigint unique
);
create index spieler_ausfall_spieler on public.spieler_ausfall (spieler_id);

-- Spiele und Statistiken -----------------------------------------------------

create table public.spiel (
  id             int generated always as identity primary key,
  sportmonks_id  bigint unique,
  -- Bleibt die ursprüngliche Runde, auch wenn das Spiel verschoben wird (PKT-07)
  spielrunde_id  int not null references public.spielrunde (id),
  heim_verein_id int not null references public.verein (id),
  gast_verein_id int not null references public.verein (id),
  anpfiff        timestamptz,
  status         public.spiel_status not null default 'geplant',
  tore_heim      smallint,
  tore_gast      smallint,
  check (heim_verein_id <> gast_verein_id)
);
create index spiel_runde on public.spiel (spielrunde_id);

create table public.spieler_statistik (
  spiel_id            int not null references public.spiel (id) on delete cascade,
  spieler_id          int not null references public.spieler (id),
  verein_id           int not null references public.verein (id),  -- Verein in diesem Spiel
  -- Werte, die live noch fehlen, bleiben null (PKT-05)
  minuten             smallint,
  tore                smallint,
  assists             smallint,
  paraden             smallint,
  penalty_gehalten    smallint,
  penalty_verschossen smallint,
  gegentore           smallint,
  gelb                smallint,
  rot                 smallint,
  eigentore           smallint,
  stand               public.statistik_stand not null default 'live',
  punkte              smallint,
  punkte_detail       jsonb,                          -- z. B. {"tor": 5, "gelb": -1} (PKT-08)
  aktualisiert_am     timestamptz not null default now(),
  korrigiert          boolean not null default false, -- Admin-Korrektur, Import überschreibt nicht (ADM-03)
  primary key (spiel_id, spieler_id)
);
create index spieler_statistik_spieler on public.spieler_statistik (spieler_id);

-- Punktetabelle als Konfiguration (PKT-03) ----------------------------------

create table public.punkteregel (
  aktion     text not null,
  position   public.position_typ not null,
  punkte     smallint not null,
  pro_anzahl smallint not null default 1 check (pro_anzahl >= 1),  -- «je 3 Paraden» = 3
  primary key (aktion, position)
);

-- Startwerte aus den Spielregeln, Abschnitt 7
insert into public.punkteregel (aktion, position, punkte, pro_anzahl)
select a.aktion, p.pos::public.position_typ, a.punkte, a.pro_anzahl
from (values
  ('minuten_unter_60',    'TH,VE,MF,ST',  1, 1),
  ('minuten_ab_60',       'TH,VE,MF,ST',  2, 1),
  ('tor',                 'TH',          10, 1),
  ('tor',                 'VE',           6, 1),
  ('tor',                 'MF',           5, 1),
  ('tor',                 'ST',           4, 1),
  ('assist',              'TH,VE,MF,ST',  3, 1),
  ('zu_null',             'TH,VE',        4, 1),
  ('zu_null',             'MF',           1, 1),
  ('paraden',             'TH',           1, 3),
  ('penalty_gehalten',    'TH',           5, 1),
  ('gegentore',           'TH,VE',       -1, 2),
  ('penalty_verschossen', 'TH,VE,MF,ST', -2, 1),
  ('gelb',                'TH,VE,MF,ST', -1, 1),
  ('rot',                 'TH,VE,MF,ST', -3, 1),
  ('eigentor',            'TH,VE,MF,ST', -2, 1)
) as a (aktion, positionen, punkte, pro_anzahl)
cross join lateral unnest(string_to_array(a.positionen, ',')) as p (pos);

-- Betrieb --------------------------------------------------------------------

create table public.import_lauf (
  id           int generated always as identity primary key,
  typ          text not null,                          -- stammdaten, live, auswertung
  spielrunde_id int references public.spielrunde (id),
  gestartet_am timestamptz not null default now(),
  beendet_am   timestamptz,
  status       text not null default 'laeuft' check (status in ('laeuft', 'ok', 'fehler')),
  meldung      text,
  details      jsonb
);

create table public.admin_korrektur (
  id          int generated always as identity primary key,
  spiel_id    int not null references public.spiel (id) on delete cascade,
  spieler_id  int not null references public.spieler (id),
  feld        text not null,
  alt         text,
  neu         text,
  admin_id    uuid references auth.users (id) on delete set null,
  erstellt_am timestamptz not null default now()
);

-- Deadline aus dem Spielplan nachführen (AUF-06, Entscheid 20.12.2026) -------
-- Massgebend ist das erste Spiel der Runde, das noch stattfindet. Eine bereits
-- abgelaufene Deadline bleibt unverändert.

create function public.spielrunde_deadline_nachfuehren()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
begin
  update public.spielrunde r
     set deadline = (
       select min(s.anpfiff) - interval '90 minutes'
         from public.spiel s
        where s.spielrunde_id = r.id
          and s.status not in ('verschoben', 'abgesagt')
     )
   where r.id in (
           case when tg_op <> 'DELETE' then new.spielrunde_id end,
           case when tg_op <> 'INSERT' then old.spielrunde_id end
         )
     and (r.deadline is null or r.deadline > now());
  return null;
end;
$$;

create trigger spiel_deadline
after insert or update of anpfiff, status, spielrunde_id or delete on public.spiel
for each row execute function public.spielrunde_deadline_nachfuehren();
