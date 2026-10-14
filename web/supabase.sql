create extension if not exists citext;

create table if not exists public.access_requests (
  email citext primary key,
  audience text not null check (audience in ('early_access', 'founding_engineers')),
  name text,
  payload jsonb not null default '{}'::jsonb,
  source text not null default 'labrynn-web',
  user_agent text,
  created_at timestamptz not null default now()
);

create index if not exists access_requests_created_at_idx
  on public.access_requests (created_at desc);

create index if not exists access_requests_audience_idx
  on public.access_requests (audience);

create index if not exists access_requests_early_access_created_at_idx
  on public.access_requests (created_at desc)
  where audience = 'early_access';

create index if not exists access_requests_founding_engineers_created_at_idx
  on public.access_requests (created_at desc)
  where audience = 'founding_engineers';

create table if not exists public.email_queue (
  id uuid primary key default gen_random_uuid(),
  access_request_email citext references public.access_requests(email) on delete set null,
  recipient citext not null,
  recipient_kind text not null check (recipient_kind in ('user', 'admin')),
  template text not null,
  subject text not null,
  text_body text not null,
  html_body text not null,
  status text not null default 'pending' check (status in ('pending', 'sending', 'sent', 'failed')),
  attempts integer not null default 0,
  last_error text,
  next_attempt_at timestamptz not null default now(),
  last_attempt_at timestamptz,
  sent_at timestamptz,
  created_at timestamptz not null default now()
);

create index if not exists email_queue_pending_idx
  on public.email_queue (next_attempt_at, created_at)
  where status = 'pending';

create index if not exists email_queue_access_request_email_idx
  on public.email_queue (access_request_email);

create index if not exists email_queue_status_created_at_idx
  on public.email_queue (status, created_at desc);
