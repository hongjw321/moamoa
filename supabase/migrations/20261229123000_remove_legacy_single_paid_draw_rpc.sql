-- Remove the superseded single-draw RPC after the client moved to draw_paid_characters.
drop function if exists public.draw_paid_character(text,uuid);
