-- ============================================================================
-- GeoSentry — Step 6 Supabase Postgres Schema
-- Paste this entire file into your Supabase Dashboard -> SQL Editor -> Run
-- ============================================================================

create extension if not exists pgcrypto;

-- 1. Monitored Clusters (Kujukuri Cluster 7, 12, 14, and future clusters)
create table if not exists public.clusters (
    cluster_id text primary key,
    name text not null,
    region text not null,
    building_count integer not null default 0,
    has_forecast boolean not null default false,
    geometry_mode text not null default 'polygon',
    date_start text,
    date_end text,
    date_count integer not null default 0,
    center jsonb not null,
    bounds jsonb not null,
    counts jsonb not null,
    last_updated timestamptz not null default now()
);

-- 2. Building Footprints, Kinematics, Anomaly Scores & 2021 Forecasts
create table if not exists public.buildings (
    building_id text primary key,
    cluster_id text not null references public.clusters(cluster_id) on delete cascade,
    hazard_level text not null,
    final_risk_score double precision,
    net_disp_mm double precision,
    ps_ids text,
    unique_ps_id text,
    geometry jsonb not null,
    properties jsonb not null,
    updated_at timestamptz not null default now()
);

create index if not exists idx_buildings_cluster_id
    on public.buildings(cluster_id);

create index if not exists idx_buildings_hazard_level
    on public.buildings(hazard_level);

create index if not exists idx_buildings_cluster_hazard
    on public.buildings(cluster_id, hazard_level);

-- 3. Historical PS-InSAR & 2021 Forecast Time-Series Curves (1 row per building)
create table if not exists public.building_timeseries (
    building_id text primary key references public.buildings(building_id) on delete cascade,
    cluster_id text not null references public.clusters(cluster_id) on delete cascade,
    ps_ids text,
    changepoint_date text,
    historical jsonb not null default '[]'::jsonb,
    forecast jsonb not null default '[]'::jsonb,
    updated_at timestamptz not null default now()
);

create index if not exists idx_building_timeseries_cluster_id
    on public.building_timeseries(cluster_id);

-- 4. Dataset Upload Audit Log (used by sync_supabase.py & Step 7 /admin panel)
create table if not exists public.dataset_uploads (
    id uuid primary key default gen_random_uuid(),
    cluster_id text,
    uploaded_by text not null default 'admin',
    buildings_upserted integer not null default 0,
    notes text,
    created_at timestamptz not null default now()
);

-- ============================================================================
-- Row Level Security (RLS)
-- Public read access for map tables; writes restricted to backend service_role
-- ============================================================================
alter table public.clusters enable row level security;
alter table public.buildings enable row level security;
alter table public.building_timeseries enable row level security;
alter table public.dataset_uploads enable row level security;

drop policy if exists "Allow public read on clusters" on public.clusters;
create policy "Allow public read on clusters"
    on public.clusters for select
    to anon, authenticated
    using (true);

drop policy if exists "Allow public read on buildings" on public.buildings;
create policy "Allow public read on buildings"
    on public.buildings for select
    to anon, authenticated
    using (true);

drop policy if exists "Allow public read on building_timeseries" on public.building_timeseries;
create policy "Allow public read on building_timeseries"
    on public.building_timeseries for select
    to anon, authenticated
    using (true);
