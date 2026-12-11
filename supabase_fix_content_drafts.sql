-- =========================================================
-- supabase_fix_content_drafts.sql
-- content_drafts хүснэгтэд админ самбарт хэрэгтэй дутуу багануудыг нэмнэ.
-- (Хүснэгт өөр бүтэцтэйгээр дахин үүссэн тул самбар нэвтэрсний дараа
--  "Supabase-тэй холбогдоход асуудал гарлаа" гэж харуулж байсан.)
--
-- Supabase → SQL Editor дээр бүхэлд нь хуулж "Run" дарна.
-- Хэдэн ч удаа ажиллуулж болно. Одоо байгаа мөр, багана (n8n-ийн
-- fb_post_id, published_at, poster_id, view_link гэх мэт) устахгүй, өөрчлөгдөхгүй.
-- =========================================================

alter table public.content_drafts
  add column if not exists body         text,                                 -- постын текст
  add column if not exists content_id   text,                                 -- постын дугаар
  add column if not exists publish_date date,                                 -- нийтлэх огноо
  add column if not exists format       text,                                 -- Static Post, Carousel гэх мэт
  add column if not exists visual_idea  text,                                 -- зургийн санаа
  add column if not exists updated_at   timestamptz not null default now();   -- сүүлд өөрчилсөн

-- Ижил дугаартай пост хоёр удаа орохгүй байх хамгаалалт (Excel оруулахад хэрэгтэй).
-- Одоо давхардсан дугаар байвал юуг ч устгахгүй, зөвхөн анхааруулга өгнө.
do $$
begin
  if exists (select content_id from public.content_drafts
             where content_id is not null group by content_id having count(*) > 1) then
    raise notice 'Давхардсан content_id байгаа тул давхардлын хамгаалалтыг нэмсэнгүй. Excel оруулах ажиллахгүй, бусад нь ажиллана.';
  else
    create unique index if not exists content_drafts_content_id_key
      on public.content_drafts (content_id);
  end if;
end $$;

-- Самбар шинэ багануудыг шууд таньдаг болгох
notify pgrst, 'reload schema';
