-- =========================================================
-- supabase_content_plan.sql
-- Контент төлөвлөгөөг (Excel) оруулахад хэрэгтэй 4 шинэ багана.
-- Supabase → SQL Editor дээр бүхэлд нь хуулж "Run" дарна.
-- Хэдэн ч удаа ажиллуулж болно. Одоо байгаа постууд устахгүй.
-- =========================================================

alter table public.content_drafts
  add column if not exists content_id   text,   -- постын дугаар, жишээ: TT-20261201-01
  add column if not exists publish_date date,   -- нийтлэх огноо
  add column if not exists format       text,   -- хэлбэр: Static Post, Carousel гэх мэт
  add column if not exists visual_idea  text;   -- зургийн санаа

-- Ижил дугаартай пост хоёр удаа орохгүй (хоосон дугаартай хуучин постуудад нөлөөлөхгүй)
create unique index if not exists content_drafts_content_id_key
  on public.content_drafts (content_id);

-- Самбар шинэ багануудыг шууд таньдаг болгох
notify pgrst, 'reload schema';
