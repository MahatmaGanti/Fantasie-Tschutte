-- M2 Datenmodell, Teil 2: Spielstand der Manager.
-- Geschrieben wird nur über die Funktionen in 20261220130300_funktionen.sql.

create table public.team (
  -- Ein Team pro Login. Wird das Konto gelöscht, verschwinden alle Daten (BEN-06)
  id             uuid primary key references auth.users (id) on delete cascade,
  name           text not null check (char_length(btrim(name)) between 3 and 30),
  -- Erste Runde, für die das Team ein Kader gespeichert hat (KAD-06, TRA-04)
  erste_runde_id int references public.spielrunde (id),
  erstellt_am    timestamptz not null default now()
);
-- Teamnamen eindeutig, ohne Rücksicht auf Gross-/Kleinschreibung (Entscheid 20.12.2026)
create unique index team_name_eindeutig on public.team (lower(btrim(name)));

create table public.team_runde (
  team_id           uuid not null references public.team (id) on delete cascade,
  spielrunde_id     int not null references public.spielrunde (id),
  gratis_transfers  smallint not null default 0 check (gratis_transfers between 0 and 5),
  transfers_total   smallint not null default 0,
  transfers_bezahlt smallint not null default 0,
  transfer_abzug    smallint not null default 0,      -- 4 Punkte je bezahlter Transfer
  punkte_brutto     smallint,                         -- vor Transferabzug
  punkte            smallint,                         -- nach Transferabzug
  provisorisch      boolean not null default true,
  berechnet_am      timestamptz,
  primary key (team_id, spielrunde_id)
);
create index team_runde_runde on public.team_runde (spielrunde_id);

create table public.kader_eintrag (
  team_id       uuid not null,
  spielrunde_id int not null,
  spieler_id    int not null references public.spieler (id),
  -- 1 bis 11 = Startelf, 12 bis 15 = Bank in Wechselreihenfolge
  platz         smallint not null check (platz between 1 and 15),
  kaufpreis     numeric(4,1) not null,               -- Verkauf zum gleichen Preis (TRA-05)
  ist_captain   boolean not null default false,
  ist_vize      boolean not null default false,
  -- Vom Job gesetzt: 0 = zählt nicht, 1 = normal, 2 = Captain, 3 = Triple Captain
  faktor        smallint check (faktor between 0 and 3),
  punkte        smallint,
  primary key (team_id, spielrunde_id, spieler_id),
  -- deferrable, damit Plätze in einem Schritt getauscht werden können
  constraint kader_platz_eindeutig unique (team_id, spielrunde_id, platz) deferrable initially deferred,
  foreign key (team_id, spielrunde_id)
    references public.team_runde (team_id, spielrunde_id) on delete cascade
);
create index kader_eintrag_runde on public.kader_eintrag (spielrunde_id);

create table public.transfer (
  id              int generated always as identity primary key,
  team_id         uuid not null,
  spielrunde_id   int not null,
  spieler_raus_id int not null references public.spieler (id),
  spieler_rein_id int not null references public.spieler (id),
  preis_raus      numeric(4,1) not null,
  preis_rein      numeric(4,1) not null,
  -- Wildcard, Free Hit oder erste Runde des Teams
  kostenlos       boolean not null default false,
  erstellt_am     timestamptz not null default now(),
  foreign key (team_id, spielrunde_id)
    references public.team_runde (team_id, spielrunde_id) on delete cascade
);
create index transfer_team_runde on public.transfer (team_id, spielrunde_id);

create table public.chip_einsatz (
  team_id       uuid not null,
  chip          public.chip_typ not null,
  haelfte       smallint not null check (haelfte in (1, 2)),
  spielrunde_id int not null,
  erstellt_am   timestamptz not null default now(),
  -- Jeder Chip einmal pro Saisonhälfte (CHP-01, CHP-02)
  primary key (team_id, chip, haelfte),
  -- Höchstens ein Chip pro Runde (CHP-03)
  unique (team_id, spielrunde_id),
  foreign key (team_id, spielrunde_id)
    references public.team_runde (team_id, spielrunde_id) on delete cascade
);

-- Private Ligen (R2) ---------------------------------------------------------

create table public.liga (
  id           int generated always as identity primary key,
  name         text not null check (char_length(btrim(name)) between 3 and 40),
  code         text not null unique check (code ~ '^[A-Z0-9]{6}$'),
  erstellt_von uuid references public.team (id) on delete set null,
  erstellt_am  timestamptz not null default now()
);

create table public.liga_mitglied (
  liga_id        int not null references public.liga (id) on delete cascade,
  team_id        uuid not null references public.team (id) on delete cascade,
  beigetreten_am timestamptz not null default now(),
  primary key (liga_id, team_id)
);
create index liga_mitglied_team on public.liga_mitglied (team_id);
