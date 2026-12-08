-- =========================================================
-- supabase_data.sql
-- Зөвхөн ДАТА шинэчилнэ. Хүснэгт үүсгэхгүй.
-- Хэдэн ч удаа "Run" дарж болно — алдаа гарахгүй.
-- Доорх утгуудыг хүссэнээрээ засаад ажиллуулна уу.
-- =========================================================


-- ---------------------------------------------------------
-- 1. НООРОГ ПОСТУУД — хуучныг устгаад шинээр оруулна
-- ---------------------------------------------------------
delete from public.content_drafts;

insert into public.content_drafts (title, body, platform, status) values
  ('Хөвсгөл нуурын зуны аялал', 'Цэнгэг ус, нарсан ой, морин аялал. 5 өдрийн аяллын хөтөлбөр бэлэн боллоо.', 'facebook',  'draft'),
  ('Говийн од эрхэс',           'Хонгорын элсэнд шөнө хоноод тэнгэрийн сүүн замыг нүдээрээ хар.',             'instagram', 'ready'),
  ('Тэрэлжид амралтын өдөр',    'Улаанбаатараас ердөө 1 цаг. Мэлхий хад, явган аялал, гэр буудал.',          'facebook',  'published');


-- ---------------------------------------------------------
-- 2. ЗАХИАЛГУУД — хуучныг устгаад шинээр оруулна
-- ---------------------------------------------------------
delete from public.bookings;

insert into public.bookings (customer_name, phone, email, service, booking_date, booking_time, status, note) values
  ('Бат-Эрдэнэ', '99112233', 'bat@example.com',      'Зөвлөгөө',    '2026-12-10', '10:00', 'pending',   'Анх удаа ирж байна'),
  ('Сарангэрэл', '88114455', 'saraa@example.com',    'Сургалт',     '2026-12-12', '14:30', 'confirmed', null),
  ('Тэмүүлэн',   '95116677', 'temuulen@example.com', 'Танилцуулга', '2026-12-15', '16:00', 'cancelled', 'Өөр өдөр шилжүүлнэ');


-- ---------------------------------------------------------
-- 3. НЭВТРЭХ ХЭРЭГЛЭГЧ — байвал нууц үгийг нь шинэчилнэ,
--    байхгүй бол нэмнэ.
-- ---------------------------------------------------------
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
  values (my_email, extensions.crypt(my_password, extensions.gen_salt('bf')))
  on conflict (email) do update
    set password_hash = excluded.password_hash;
end $$;
