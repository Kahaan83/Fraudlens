-- Supabase only (auth schema). Skipped by the test harness and CI.
-- Every Supabase Auth signup gets an app_users row with the default role 'analyst', keyed by the
-- same uuid as auth.users, so the backend can look the role up from the JWT's sub claim.
-- An admin promotes users with PATCH /users/{id}.

CREATE OR REPLACE FUNCTION public.handle_new_auth_user() RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
BEGIN
    INSERT INTO public.app_users (id, email, role)
    VALUES (NEW.id, NEW.email, 'analyst')
    ON CONFLICT (id) DO NOTHING;
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS on_auth_user_created ON auth.users;
CREATE TRIGGER on_auth_user_created
    AFTER INSERT ON auth.users
    FOR EACH ROW EXECUTE FUNCTION public.handle_new_auth_user();

REVOKE ALL ON FUNCTION public.handle_new_auth_user() FROM PUBLIC, anon, authenticated;
