"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, Label } from "@/components/ui/input";
import { getAuthMode, setToken, type AuthMode } from "@/lib/auth";
import { supabase } from "@/lib/supabase";

export default function LoginPage() {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [mode, setMode] = useState<"signin" | "signup">("signin");
  const [msg, setMsg] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  if (!supabase) return <NoSupabase />;

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true); setMsg(null);
    const { error, data } = mode === "signin"
      ? await supabase!.auth.signInWithPassword({ email, password })
      : await supabase!.auth.signUp({ email, password });
    setBusy(false);
    if (error) return setMsg(error.message);
    if (data.session) router.replace("/");
    else setMsg("Check your email to confirm your account, then sign in.");
  }

  return (
    <div className="flex min-h-screen items-center justify-center p-4">
      <Card className="w-full max-w-sm">
        <CardHeader>
          <CardTitle className="text-lg">Amazon Opportunity Intelligence</CardTitle>
          <CardDescription>{mode === "signin" ? "Sign in to continue" : "Create an account"}</CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={submit} className="space-y-3">
            <div><Label>Email</Label><Input type="email" required value={email} onChange={(e) => setEmail(e.target.value)} /></div>
            <div><Label>Password</Label><Input type="password" required minLength={8} value={password} onChange={(e) => setPassword(e.target.value)} /></div>
            <Button type="submit" className="w-full" disabled={busy}>{busy ? "Please wait…" : mode === "signin" ? "Sign in" : "Sign up"}</Button>
            {msg && <p className="text-sm text-red-700">{msg}</p>}
            <button type="button" className="w-full text-xs text-muted hover:underline" onClick={() => setMode(mode === "signin" ? "signup" : "signin")}>
              {mode === "signin" ? "No account? Sign up" : "Have an account? Sign in"}
            </button>
          </form>
        </CardContent>
      </Card>
    </div>
  );
}


function NoSupabase() {
  const router = useRouter();
  const [mode, setMode] = useState<AuthMode | null>(null);
  const [password, setPassword] = useState("");
  const [msg, setMsg] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => { getAuthMode().then(setMode); }, []);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true); setMsg(null);
    try {
      const res = await fetch("/api/auth/login", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ password }) });
      const body = await res.json();
      if (!res.ok) { setMsg(typeof body.detail === "string" ? body.detail : "Sign-in failed"); return; }
      setToken(body.access_token, body.expires_at);
      router.replace("/");
    } catch { setMsg("Could not reach the server"); } finally { setBusy(false); }
  }

  if (mode === null) return <div className="p-10 text-sm text-muted">Loading…</div>;
  if (mode === "password") {
    return (
      <div className="flex min-h-screen items-center justify-center p-4">
        <Card className="w-full max-w-sm">
          <CardHeader>
            <CardTitle className="text-lg">Amazon Opportunity Intelligence</CardTitle>
            <CardDescription>Enter the app password to continue.</CardDescription>
          </CardHeader>
          <CardContent>
            <form onSubmit={submit} className="space-y-3">
              <div><Label>Password</Label><Input type="password" required autoFocus value={password} onChange={(e) => setPassword(e.target.value)} /></div>
              <Button type="submit" className="w-full" disabled={busy}>{busy ? "Checking…" : "Sign in"}</Button>
              {msg && <p className="text-sm text-red-700">{msg}</p>}
            </form>
          </CardContent>
        </Card>
      </div>
    );
  }
  return (
      <div className="flex min-h-screen items-center justify-center p-4">
        <Card className="max-w-md">
          <CardHeader><CardTitle>Sign-in is not configured</CardTitle>
            <CardDescription>The app is running in single-user demo mode. Set APP_PASSWORD on the backend for a simple password, or the Supabase variables for accounts.</CardDescription></CardHeader>
          <CardContent><Link href="/"><Button>Go to dashboard</Button></Link></CardContent>
        </Card>
      </div>
  );
}
