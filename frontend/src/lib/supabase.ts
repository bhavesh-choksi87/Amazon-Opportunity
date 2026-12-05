import { createClient, type SupabaseClient } from "@supabase/supabase-js";

const url = process.env.NEXT_PUBLIC_SUPABASE_URL;
const anonKey = process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY;

/** Null when Supabase is not configured: the app then runs in single-user demo mode. */
export const supabase: SupabaseClient | null = url && anonKey ? createClient(url, anonKey) : null;
export const authEnabled = supabase !== null;
