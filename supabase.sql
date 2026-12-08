-- =========================================================
-- supabase.sql
-- Supabase → SQL Editor дээр бүхэлд нь хуулж "Run" дарна.
-- АНХААР: доорх 3-р хэсэгт и-мэйл, нууц үгээ заавал бичнэ үү (Supabase дээр л, GitHub-д биш).
-- =========================================================


-- ---------------------------------------------------------
-- 1. ХҮСНЭГТҮҮД
-- ---------------------------------------------------------

-- Ноорог постууд
create table public.content_drafts (
  id          uuid primary key default gen_random_uuid(),
  title       text not null,
  body        text,
  platform    text,                                  -- facebook, instagram гэх мэт
  status      text not null default 'draft',         -- draft / ready / published
  created_at  timestamptz not null default now(),
  updated_at  timestamptz not null default now()
);

-- Захиалгууд
create table public.bookings (
  id            uuid primary key default gen_random_uuid(),
  customer_name text not null,
  phone         text,
  email         text,
  service       text not null,
  booking_date  date not null,
  booking_time  time,
  status        text not null default 'pending',     -- pending / confirmed / cancelled
  note          text,
  created_at    timestamptz not null default now()
);

-- Самбарт нэвтрэх хүмүүс
create table public.users (
  id             uuid primary key default gen_random_uuid(),
  email          text not null unique,
  password_hash  text not null,                      -- нууц үг биш, зөвхөн нууцалсан хувилбар
  created_at     timestamptz not null default now()
);


-- ---------------------------------------------------------
-- 2. ГАДНЫ ХҮНЭЭС ХАМГААЛАХ
-- Row Level Security асааж, зөвшөөрөл (policy) нэмэхгүй үлдээснээр
-- вэбээс нээлттэй түлхүүрээр (anon key) хэн ч уншиж, бичиж чадахгүй.
-- Зөвхөн Supabase самбар болон service_role түлхүүр хандана.
-- ---------------------------------------------------------

alter table public.content_drafts enable row level security;
alter table public.bookings       enable row level security;
alter table public.users          enable row level security;

revoke all on public.content_drafts from anon, authenticated;
revoke all on public.bookings       from anon, authenticated;
revoke all on public.users          from anon, authenticated;


-- ---------------------------------------------------------
-- 3. ЖИШЭЭ МЭДЭЭЛЭЛ
-- ---------------------------------------------------------

insert into public.content_drafts (title, body, platform, status) values
  ('Хөвсгөл нуурын зуны аялал', 'Цэнгэг ус, нарсан ой, морин аялал. 5 өдрийн аяллын хөтөлбөр бэлэн боллоо.', 'facebook',  'draft'),
  ('Говийн од эрхэс',           'Хонгорын элсэнд шөнө хоноод тэнгэрийн сүүн замыг нүдээрээ хар.',             'instagram', 'ready'),
  ('Тэрэлжид амралтын өдөр',    'Улаанбаатараас ердөө 1 цаг. Мэлхий хад, явган аялал, гэр буудал.',          'facebook',  'published');

insert into public.bookings (customer_name, phone, email, service, booking_date, booking_time, status, note) values
  ('Бат-Эрдэнэ', '99112233', 'bat@example.com',    'Зөвлөгөө',      '2026-12-10', '10:00', 'pending',   'Анх удаа ирж байна'),
  ('Сарангэрэл', '88114455', 'saraa@example.com',  'Сургалт',       '2026-12-12', '14:30', 'confirmed', null),
  ('Тэмүүлэн',   '95116677', 'temuulen@example.com','Танилцуулга',  '2026-12-15', '16:00', 'cancelled', 'Өөр өдөр шилжүүлнэ');

-- Таныг нэмэх. 'ЭНД_НУУЦ_ҮГЭЭ_БИЧ' гэдгийг өөрийн нууц үгээр солино уу.
-- Нууц үгийг bcrypt-ээр нууцалж хадгална — буцааж уншигдахгүй.
do $$
declare
  my_email    text := 'ЭНД_ИМЭЙЛЭЭ_БИЧ';   -- самбарт нэвтрэх и-мэйл (GitHub-д жинхэнийг бүү хадгал)
  my_password text := 'ЭНД_НУУЦ_ҮГЭЭ_БИЧ';
begin
  if position('ИМЭЙЛ' in my_email) > 0 or position('@' in my_email) = 0 then
    raise exception 'Нэвтрэх и-мэйлээ бичээгүй байна.';
  end if;
  if position('НУУЦ_ҮГ' in my_password) > 0 or length(my_password) < 8 then
    raise exception 'Нууц үгээ бичээгүй эсвэл 8 тэмдэгтээс богино байна.';
  end if;

  insert into public.users (email, password_hash)
  values (my_email, extensions.crypt(my_password, extensions.gen_salt('bf')));
end $$;
