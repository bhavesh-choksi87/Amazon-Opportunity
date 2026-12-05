// Forwards every /api/* call from the browser to the FastAPI backend (server-side, so the backend
// address and its secrets never reach the browser). A route handler rather than a rewrite so long
// AI requests get a known time limit and nothing is cached on the way.
export const maxDuration = 300; // seconds; Vercel Hobby allows up to 300

const BACKEND = (process.env.BACKEND_URL ?? "http://localhost:8000").replace(/\/+$/, "");
const HOP_BY_HOP = ["host", "connection", "content-length", "transfer-encoding", "accept-encoding", "keep-alive", "upgrade"];

async function proxy(req: Request, ctx: { params: Promise<{ path: string[] }> }) {
  const { path } = await ctx.params;
  const search = new URL(req.url).search;
  const target = `${BACKEND}/api/${path.map(encodeURIComponent).join("/")}${search}`;
  const headers = new Headers(req.headers);
  for (const h of HOP_BY_HOP) headers.delete(h);
  const init: RequestInit = { method: req.method, headers, redirect: "manual", cache: "no-store" };
  if (req.method !== "GET" && req.method !== "HEAD") init.body = await req.arrayBuffer();
  let res: Response;
  try {
    res = await fetch(target, init);
  } catch {
    return Response.json({ detail: "The backend could not be reached. Check BACKEND_URL." }, { status: 502 });
  }
  const out = new Headers(res.headers);
  for (const h of ["content-encoding", "content-length", "transfer-encoding", "connection"]) out.delete(h);
  out.set("Cache-Control", "no-store");
  return new Response(res.body, { status: res.status, statusText: res.statusText, headers: out });
}

export { proxy as DELETE, proxy as GET, proxy as PATCH, proxy as POST, proxy as PUT };
