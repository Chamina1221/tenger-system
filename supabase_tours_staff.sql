-- =========================================================
-- supabase_tours_staff.sql
-- Аялал (tours), Ажилтан (staff) гэсэн 2 шинэ хүснэгт.
-- Supabase → SQL Editor дээр бүхэлд нь хуулж "Run" дарна.
-- Хэдэн ч удаа ажиллуулж болно: байгаа хүснэгтийг дахин үүсгэхгүй,
-- жишээ мэдээллийг давхардуулж оруулахгүй.
-- =========================================================


-- ---------------------------------------------------------
-- 1. ХҮСНЭГТҮҮД
-- ---------------------------------------------------------

-- Аяллууд
create table if not exists public.tours (
  id             uuid primary key default gen_random_uuid(),
  name           text not null,
  destination    text not null,
  start_date     date,
  duration_days  integer not null check (duration_days > 0),
  price          integer check (price >= 0),                 -- төгрөгөөр
  seats          integer check (seats >= 0),
  status         text not null default 'active'
                 check (status in ('active', 'full', 'closed')),  -- идэвхтэй / дүүрсэн / хаагдсан
  description    text,
  created_at     timestamptz not null default now(),
  updated_at     timestamptz not null default now()
);

-- Ажилтнууд
create table if not exists public.staff (
  id          uuid primary key default gen_random_uuid(),
  full_name   text not null,
  position    text not null,
  phone       text,
  email       text,
  hired_date  date,
  status      text not null default 'active'
              check (status in ('active', 'leave', 'left')),   -- ажиллаж буй / чөлөөтэй / гарсан
  created_at  timestamptz not null default now(),
  updated_at  timestamptz not null default now()
);


-- ---------------------------------------------------------
-- 2. ГАДНЫ ХҮНЭЭС ХАМГААЛАХ
-- Нээлттэй түлхүүрээр (anon key) хэн ч уншиж, бичиж чадахгүй.
-- Зөвхөн Supabase самбар болон самбарын нууц түлхүүр хандана.
-- ---------------------------------------------------------

alter table public.tours enable row level security;
alter table public.staff enable row level security;

revoke all on public.tours from anon, authenticated;
revoke all on public.staff from anon, authenticated;


-- ---------------------------------------------------------
-- 3. ЖИШЭЭ МЭДЭЭЛЭЛ (хүснэгт хоосон үед л оруулна)
-- ---------------------------------------------------------

insert into public.tours (name, destination, start_date, duration_days, price, seats, status, description)
select * from (values
  ('Хөвсгөл нуурын зуны аялал', 'Хөвсгөл', date '2027-07-05', 5, 1250000, 16, 'active',
   'Цэнгэг ус, нарсан ой, морин аялал. Гэр буудалд хоноглоно.'),
  ('Говийн од эрхэс',           'Өмнөговь', date '2027-08-12', 4, 980000, 12, 'full',
   'Хонгорын элс, Ёлын ам. Шөнө тэнгэрийн сүүн зам үзнэ.'),
  ('Тэрэлжид амралтын өдөр',    'Тэрэлж',   date '2027-06-20', 2, 320000, 20, 'active',
   'Улаанбаатараас 1 цаг. Мэлхий хад, явган аялал.')
) as v(name, destination, start_date, duration_days, price, seats, status, description)
where not exists (select 1 from public.tours);

insert into public.staff (full_name, position, phone, email, hired_date, status)
select * from (values
  ('Дорж Ганбат',       'Аяллын хөтөч',        '99001122', 'ganbat@example.com', date '2023-04-01', 'active'),
  ('Батболд Номин',     'Захиалгын менежер',   '88003344', 'nomin@example.com',  date '2024-02-15', 'active'),
  ('Цэрэндорж Анужин',  'Маркетингийн ажилтан', '95005566', 'anujin@example.com', date '2025-09-10', 'leave')
) as v(full_name, position, phone, email, hired_date, status)
where not exists (select 1 from public.staff);
