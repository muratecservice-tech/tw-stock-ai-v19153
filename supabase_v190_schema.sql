-- V1.9.0 Supabase personal watchlist schema
-- Run in Supabase SQL Editor. Enable email/password auth in Authentication settings.
create table if not exists public.personal_watchlist (
  user_id uuid not null default auth.uid() references auth.users(id) on delete cascade,
  stock_id text not null check (stock_id ~ '^[0-9]{4,6}$'),
  stock_name text not null,
  category text not null default '觀察' check (category in ('觀察','持有','重點追蹤')),
  note text not null default '',
  updated_at timestamptz not null default now(),
  primary key (user_id, stock_id)
);
alter table public.personal_watchlist enable row level security;
drop policy if exists "users manage own watchlist" on public.personal_watchlist;
create policy "users manage own watchlist"
on public.personal_watchlist for all
using (auth.uid() = user_id)
with check (auth.uid() = user_id);
grant select, insert, update, delete on public.personal_watchlist to authenticated;
