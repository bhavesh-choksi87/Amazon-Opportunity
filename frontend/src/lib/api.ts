import { clearToken, getToken } from "./auth";
import { supabase } from "./supabase";

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

async function authHeaders(): Promise<Record<string, string>> {
  let token: string | null | undefined = null;
  if (supabase) {
    const { data } = await supabase.auth.getSession();
    token = data.session?.access_token;
  } else {
    token = getToken();
  }
  return token ? { Authorization: `Bearer ${token}` } : {};
}

function signedOut() {
  // Password sign-in expired or was changed: go back to the sign-in page.
  if (!supabase && typeof window !== "undefined" && window.location.pathname !== "/login") {
    clearToken();
    window.location.replace("/login"); // outside React, so no router here
  }
}

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers: Record<string, string> = { ...(await authHeaders()), ...(init.headers as Record<string, string>) };
  if (init.body && !(init.body instanceof FormData)) headers["Content-Type"] = "application/json";
  const res = await fetch(`/api${path}`, { ...init, headers, cache: "no-store" });
  if (!res.ok) {
    if (res.status === 401) signedOut();
    let msg = res.statusText;
    try {
      const body = await res.json();
      msg = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail ?? body);
    } catch {}
    throw new ApiError(res.status, msg);
  }
  return res.json() as Promise<T>;
}

export async function downloadFile(path: string, filename: string) {
  const res = await fetch(`/api${path}`, { headers: await authHeaders() });
  if (!res.ok) throw new ApiError(res.status, "Download failed");
  const blob = await res.blob();
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = filename;
  a.click();
  URL.revokeObjectURL(a.href);
}

export function qs(params: Record<string, string | number | boolean | null | undefined>) {
  const s = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v !== null && v !== undefined && v !== "") s.set(k, String(v));
  const out = s.toString();
  return out ? `?${out}` : "";
}

// ---- types mirroring the backend schemas ----
export type Product = {
  id: number; marketplace: string; asin: string; title: string; url: string | null;
  category: string | null; subcategory: string | null; image_url: string | null; brand: string | null;
  current_price: string | null; previous_price: string | null; sales_rank: number | null;
  previous_sales_rank: number | null; rank_change: number | null; review_count: number | null;
  rating: string | null; offer_count: number | null; estimated_monthly_demand: number | null;
  demand_source: string | null; weight_grams: number | null; length_cm: string | null;
  width_cm: string | null; height_cm: string | null; data_source: string; data_confidence: string;
  is_simulated: boolean; risk_flags: string[]; passes_filters: boolean;
  category_external_id: string | null; status: ProductStatus; notes: string | null; status_updated_at: string | null;
  listed_since: string | null; trend_keyword: string | null; opportunity_score: number | null;
  score_confidence: number | null; score_class: string | null; competition_level: CompetitionLevel | null;
  first_discovered_at: string; last_updated_at: string;
};
export type CompetitionLevel = "LOW" | "MODERATE" | "HIGH" | "VERY HIGH";
export type ScoreComponent = { key: string; label: string; points: number; max_points: number; explanation: string; provisional: boolean; missing: boolean };
export type Score = {
  calculated_at: string; version: string; total: number; confidence: number; completeness: number; classification: string;
  components: ScoreComponent[]; risk_flags: string[]; confidence_notes: string[]; missing: string[];
};
export type WindowTrend = {
  days: number; observations: number; start_rank: number | null; end_rank: number | null; rank_change: number | null;
  rank_change_pct: number | null; start_price: string | null; end_price: string | null; price_change_pct: number | null;
  review_growth: number | null; review_growth_pct: number | null; median_rank: number | null;
  direction: "improving" | "stable" | "worsening" | "insufficient";
};
export type Competition = {
  calculated_at: string; group_label: string; difficulty: CompetitionLevel; difficulty_points: number;
  reasons: string[]; opportunities: string[]; provisional: boolean; competitors: Product[];
  metrics: {
    competitor_count: number; established_count: number; avg_price: number | null; median_price: number | null;
    min_price: number | null; max_price: number | null; avg_rating: number | null; avg_reviews: number | null;
    median_reviews: number | null; avg_offers: number | null; best_competitor_rank: number | null;
    top3_review_share: number | null; top_brand: string | null; top_brand_share: number | null; brands_known: number;
    new_entrants_180d: number; listing_dates_known: number; poor_rating_count: number;
    price_distribution: { from: number; to: number; count: number }[];
  };
};
export type Analysis = {
  score: Score | null; score_history: { calculated_at: string; total: number; confidence: number }[];
  competition: Competition | null;
  trends: {
    windows: Record<string, WindowTrend>; consistency_cv: number | null; review_velocity_30d: number | null;
    seasonality: { status: string; reason: string; peak_month?: number }; history_days: number; observations: number;
  };
  search_interest: { keyword: string; geo: string; points: { period_start: string; value: number }[]; change_pct: number | null }[];
};
export type HotData = {
  days: number; products_considered: number; products_with_enough_data: number;
  lists: { key: string; title: string; description: string; items: { product: Product; trend: WindowTrend }[] }[];
};
export type TrendKeyword = { keyword: string; geo: string; points: number; first: string; last: string; linked_products: number };
export type ProductStatus = "new" | "investigating" | "sample_requested" | "watchlist" | "rejected";
export type Category = {
  id: number; source: string; external_id: string; parent_external_id: string | null; name: string;
  path: string | null; has_children: boolean; product_count: number | null; is_simulated: boolean; tracked_products: number;
};
export type Usage = {
  provider: string; tokens_left: number | null; last_call_at: string | null;
  days: { day: string; calls: number; tokens_consumed: number }[];
};
export type Snapshot = {
  observed_at: string; price: string | null; sales_rank: number | null; review_count: number | null;
  rating: string | null; offer_count: number | null; source: string; is_simulated: boolean;
};
export type ProductDetail = Product & { history: Snapshot[]; flag_labels: Record<string, string> };
export type ProductPage = { items: Product[]; total: number; page: number; page_size: number };
export type DiscoveryRun = {
  id: number; source: string; params: Record<string, unknown>; status: string; started_at: string;
  finished_at: string | null; products_seen: number; products_new: number; products_updated: number;
  tokens_left: number | null; error: string | null;
};
export type Source = {
  name: string; label: string; kind: string; status: string; priority: number;
  description: string; setup: string; docs_url: string | null;
};
export type Dashboard = {
  total_products: number; passing_filters: number; simulated_products: number; live_products: number;
  categories: { category: string; total: number; passing: number }[];
  top_rank_improvers: Product[]; top_candidates: Product[]; flag_counts: Record<string, number>;
  status_counts: Record<string, number>;
  last_run: DiscoveryRun | null; demo_mode: boolean; auth_enabled: boolean; keepa_configured: boolean;
};
export type Profile = {
  budget_inr: string; business_location: string; preferred_categories: string[];
  min_price_inr: string; max_price_inr: string; max_weight_grams: number; target_margin_pct: string;
  updated_at?: string | null;
};

export const FLAG_LABELS: Record<string, string> = {
  fragile: "Fragile", electronic: "Electronic", restricted: "Possibly restricted", seasonal: "Seasonal",
  heavy: "Heavy", oversize: "Oversize", high_competition: "High competition",
  price_out_of_range: "Price out of range", missing_price: "No price", low_rating: "Low rating",
  insufficient_history: "Little history", counterfeit_prone: "Counterfeit-prone",
};

export const STATUS_LABELS: Record<ProductStatus, string> = {
  new: "New", investigating: "Investigating", sample_requested: "Sample requested",
  watchlist: "On watchlist", rejected: "Rejected",
};

/** Plain-English explanations, shown in help tips next to each metric. */
export const HELP: Record<string, string> = {
  bsr: "Best Seller Rank: Amazon's ranking of how well a product sells in its category, updated hourly. A LOWER number means MORE sales. #500 sells far more than #50,000.",
  rankChange: "How the Best Seller Rank moved since the previous observation. Green arrow = rank number went down = selling better. One movement alone does not prove sales are growing.",
  reviews: "Total customer ratings and reviews. Many reviews on top products means new sellers find it harder to compete. Few reviews can mean an opening.",
  rating: "Average star rating out of 5. Below 3.8 often signals quality problems customers complain about, which can be an opportunity if you can fix them, or a return-rate risk.",
  offers: "How many sellers offer this product new. More sellers means more price competition.",
  confidence: "How complete and reliable the data is. High = price, rank and reviews all observed with plenty of history. Low = missing data, little history, or simulated.",
  demand: "Monthly units, only when a provider supplies them (Amazon's 'X+ bought in past month' badge, via Keepa, or your imported file). It is a minimum, not an exact figure. We never guess sales.",
  passes: "Passes your beginner filters: within your price range and weight limit, and not fragile, electronic, possibly restricted or counterfeit-prone.",
  bestsellers: "Amazon's top-selling products in a category or subcategory. Good for seeing what sells, but these are often crowded. Subcategories are usually better for finding niches.",
  finder: "Search all products in a category by your own rules, for example price ₹299-₹999, rank better than 20,000 and fewer than 300 reviews. Good for finding products that sell but have weaker competition.",
  keyword: "Search Amazon.in products by words in the title, for example 'drawer organiser'.",
  refresh: "Takes a new reading of products you already track, so you can see how price and rank change over time. Uses Keepa tokens for live products.",
  score: "Opportunity score out of 100, from a fixed formula in the brief: demand 25, growth 15, competition 15, profit margin 20, review opportunity 10, suppliers 5, shipping risk 5, seasonality 5. It is a research aid, not a guarantee.",
  scoreConfidence: "How much to trust the score (0-100), kept separate from the score. Missing data, short history, few competitors, imported or simulated data and the parts not built yet all lower it.",
  competition: "How hard it would be to win sales against the listings already there: LOW, MODERATE, HIGH or VERY HIGH. Each point added is explained.",
  provisional: "Provisional: based on an assumption (for example a purchase cost of 30% of price until you save your own costs in the profit calculator, or no verified supplier yet). Capped so it cannot inflate the score.",
  searchInterest: "Google's relative search interest (0-100) for a phrase in India, from a CSV you download from Google Trends. 100 is the peak in that file, not a search count.",
  contribution: "What each sale leaves you after the product, packing, Amazon fees, shipping, ads and an allowance for returns and damage. It is NOT taxable profit: income tax and your fixed costs still come out of it.",
  margin: "Contribution as a % of the price without GST. The brief asks for at least 20%.",
  breakEvenPrice: "The lowest selling price at which a sale still covers its own costs (contribution of zero), keeping your other figures the same.",
  breakEvenAcos: "ACoS = ad spend ÷ ad sales. Above this %, each ad-driven sale loses money.",
  workingCapital: "Cash needed up front: your first stock order (including the GST you pay the supplier), launch costs and the first month of ads.",
  itc: "Input tax credit: if you are GST-registered you can usually reclaim the GST you pay on stock and on Amazon fees. Confirm with your CA.",
  feesEstimate: "Amazon changes fees often and has no public fee API we can use. Until you check the fee schedule in Seller Central and mark it verified, every result uses estimates.",
  tokens: "Keepa charges in tokens. Your plan refills a fixed number per minute. Each product looked up costs tokens, so start small.",
};

// ---- Phase 4: profitability ----
export type Channel = "fba" | "easy_ship" | "self_ship";
export type Zone = "local" | "regional" | "national";
export type FeeOverrides = { referral_pct: number | null; closing: number | null; weight_handling: number | null; pick_pack: number | null; storage: number | null };
export type ProfitInputs = {
  selling_price: number; purchase_cost: number; category: string | null; channel: Channel; zone: Zone;
  product_gst_pct: number; purchase_gst_pct: number; itc_claimable: boolean; inbound_transport: number; packaging: number;
  labelling: number; weight_grams: number | null; length_cm: number | null; width_cm: number | null; height_cm: number | null;
  storage_months: number; peak_season: boolean; self_ship_courier_cost: number | null; ads_per_order: number | null;
  return_rate_pct: number; return_cost_each: number | null; damage_rate_pct: number; other_costs: number;
  monthly_units: number; order_quantity: number; launch_costs: number; fixed_monthly_costs: number;
  target_margin_pct: number; budget: number | null; fee_overrides: FeeOverrides;
};
export type Fees = {
  channel: Channel; referral_pct: number; referral: number; closing: number; weight_handling: number; pick_pack: number;
  storage: number; total_ex_gst: number; gst_on_fees: number; total_incl_gst: number; gst_recoverable: boolean; notes: string[];
};
export type ProfitResult = {
  channel: Channel; channel_label: string; selling_price: number; price_ex_gst: number; output_gst: number;
  purchase_cost: number; purchase_gst: number; landed_cost: number; fees: Fees; amazon_fees: number; shipping_cost: number;
  ads_per_order: number; return_allowance: number; damage_allowance: number; other_costs: number; variable_cost: number;
  contribution: number; contribution_before_ads: number; margin_pct: number; meets_target: boolean; monthly_units: number;
  monthly_revenue: number; monthly_contribution: number; break_even_price: number | null; break_even_units: number | null;
  monthly_break_even_units: number | null; inventory_investment: number; working_capital: number; fits_budget: boolean | null;
  return_on_inventory_pct: number | null; monthly_return_on_inventory_pct: number | null; months_of_stock: number | null;
  break_even_acos_pct: number | null; cash_held_per_unit: number; sourcing_pct: number; warnings: string[]; assumptions: string[];
};
export type ProfitAnalysis = {
  inputs: ProfitInputs; result: ProfitResult; channels: ProfitResult[]; best_channel: Channel;
  scenarios: { key: string; label: string; description: string; result: ProfitResult }[];
  fees_status: "estimate" | "verified"; fee_schedule_name: string; disclaimer: string;
};
export type SavedCalc = {
  id: number; product_id: number | null; name: string | null; created_at: string; channel: Channel; contribution: string;
  margin_pct: string; fees_status: string; inputs: ProfitInputs; summary: Record<string, number | boolean | null>;
  product_title?: string | null; asin?: string | null; is_simulated?: boolean | null;
};
export type ProductProfit = { saved: SavedCalc[]; uses_saved_inputs: boolean; analysis: ProfitAnalysis };
type Slabs = Record<"first_500g" | "500g_to_1kg" | "each_extra_500g", Record<Zone, number>>;
export type FeeScheduleData = {
  name: string; status: "estimate" | "verified"; verified_at: string | null; verified_note: string | null; effective_note: string;
  referral: { zero_below_price: number | null; note: string; default_pct: number; category_pct: Record<string, number>; zero_excluded_categories: string[] };
  closing: { note: string; fba: [number | null, number][]; easy_ship: [number | null, number][]; self_ship: [number | null, number][] };
  weight_handling: { note: string; easy_ship: Slabs; fba: Slabs };
  fba: { note: string; pick_pack: number; storage_per_cuft_month: number; storage_peak_per_cuft_month: number };
  self_ship: { note: string; default_courier_cost: number };
  gst_on_fees_pct: number; tcs_pct: number; tds_pct: number; tax_note: string;
  sources: { title: string; url: string; checked: string | null }[];
};
export type FeeSchedule = { data: FeeScheduleData; status: "estimate" | "verified"; updated_at: string; updated_by: string | null };

// ---- Phase 5: AI (Claude) ----
export type AIStatus = { enabled: boolean; model: string; effort: string; runs: number; input_tokens: number; output_tokens: number; setup: string };
export type Theme = {
  title: string; category: string; description: string; review_ids: number[]; count: number; share_pct: number;
  excerpts: { review_id: number; quote: string; rating: number | null; verified_quote: boolean }[];
  suggested_improvement: string; commercial_advantage: string;
};
export type ReviewGroup = { total: number; analysed: number; themes: Theme[]; summary: string };
export type AIRun<O = Record<string, unknown>> = {
  id: number; kind: string; product_id: number | null; dataset_id: number | null; created_at: string; model: string;
  status: "succeeded" | "failed"; error: string | null; output: O; facts: Record<string, unknown>;
  input_tokens: number | null; output_tokens: number | null; used_simulated_data: boolean; product_title?: string;
};
export type ReviewAnalysis = AIRun<{ groups: Record<"critical" | "positive", ReviewGroup>; notes: string[] }>;
export type ReviewDataset = {
  id: number; product_id: number | null; product_title: string | null; product_simulated: boolean | null; name: string;
  source: string; source_date: string | null; filename: string | null; uploaded_at: string; review_count: number;
  positive_count: number; critical_count: number; unrated_count: number; avg_rating: string | null;
  first_review_at: string | null; last_review_at: string | null;
  latest_analysis: { id: number; status: string; created_at: string } | ReviewAnalysis | null;
};
export type ReviewDatasetDetail = ReviewDataset & {
  latest_analysis: ReviewAnalysis | null;
  reviews: { id: number; rating: number | null; title: string | null; body: string; review_date: string | null; verified: boolean | null }[];
};
export type Pick = {
  product_id: number; title: string; headline: string; why: string[]; risks: string[]; first_steps: string[];
  suggested_first_order_units: number; confidence: "low" | "medium" | "high"; estimated_first_order_cost_inr: number;
  margin_pct: number; score: number | null; competition: string | null; simulated: boolean;
};
export type Recommendation = AIRun<{
  picks: Pick[]; avoid: { product_id: number; title: string; reason: string }[]; portfolio_advice: string; data_warning: string;
  budget_inr: number; total_first_order_cost_inr: number; fits_budget: boolean; dropped_invalid_picks: number;
}>;
export type InvestmentReport = AIRun<{
  verdict: "investigate" | "request_sample" | "watchlist" | "reject"; verdict_reason: string; summary: string; strengths: string[];
  risks: { risk: string; severity: "low" | "medium" | "high"; mitigation: string }[]; differentiation_ideas: string[];
  what_to_verify: string[]; supplier_questions: string[]; sample_plan: string;
}>;
export const AI_LABEL = "AI opinion from Claude, based only on the data shown. It can be wrong: check before you spend money.";

// ---- Phase 6: suppliers ----
export type SupplierStatus = "lead" | "contacted" | "verified" | "rejected";
export const SUPPLIER_STATUS_LABELS: Record<SupplierStatus, string> = {
  lead: "Lead (unverified)", contacted: "Contacted", verified: "Verified", rejected: "Rejected",
};
export type GstinCheck = { gstin: string; valid_format: boolean; state: string | null; pan?: string; message: string };
export type Supplier = {
  id: number; name: string; company_name: string | null; website: string | null; city: string | null; state: string | null;
  address: string | null; categories: string[]; contact_person: string | null; phone: string | null; email: string | null;
  contact_source: string | null; catalogue_url: string | null; gstin: string | null; gstin_check: GstinCheck | null;
  gst_invoice: boolean | null; custom_packaging: boolean | null; private_label: boolean | null;
  quality_rating: number | null; communication_rating: number | null; reliability_rating: number | null;
  status: SupplierStatus; verified_at: string | null; last_contacted_at: string | null; notes: string | null;
  source: string; source_url: string | null; is_simulated: boolean; created_at: string; updated_at: string;
  quote_count: number; verification_missing: string[];
};
export type VerificationStep = { key: string; label: string; how: string; required: boolean; done: boolean; at: string | null; by: string | null; note: string | null };
export type SupplierQuote = {
  id: number; supplier_id: number; product_id: number | null; product_title: string | null; product_asin: string | null;
  item_description: string | null; unit_price: string; gst_pct: string | null; moq: number | null; sample_price: string | null;
  freight_per_unit: string | null; lead_time_days: number | null; gst_invoice: boolean | null; custom_packaging: boolean | null;
  packaging_notes: string | null; quoted_at: string; valid_until: string | null; quote_source: string | null; notes: string | null;
  is_simulated: boolean; created_at: string;
};
export type SupplierDetail = Supplier & { verification: VerificationStep[]; quotes: SupplierQuote[] };
export type SupplierList = { items: Supplier[]; counts: Partial<Record<SupplierStatus, number>> };
export type SupplierMeta = {
  hubs: string[]; steps: { key: string; label: string; how: string; required: boolean }[];
  criteria: { key: string; label: string }[];
  web_search: { configured: boolean; provider: string; setup: string }; gst_portal_url: string;
};
export type DirectoryLink = { name: string; url: string; note: string };
export type SupplierSearch = {
  query: string; city: string | null; links: DirectoryLink[]; configured: boolean; error: string | null; note: string;
  results: { title: string; url: string; description: string; site: string; saved_supplier_id: number | null }[];
};
export type QuoteRow = {
  quote_id: number; supplier_id: number; supplier_name: string; company_name: string | null; city: string | null;
  supplier_status: SupplierStatus; is_simulated: boolean; unit_price: number; gst_pct: number | null; freight_per_unit: number | null;
  landed_unit: number; landed_unit_incl_gst: number; moq: number | null; moq_cash: number | null; moq_budget_pct: number | null;
  sample_price: number | null; lead_time_days: number | null; gst_invoice: boolean | null; custom_packaging: boolean | null;
  private_label: boolean | null; sourcing_pct: number | null; quoted_at: string; valid_until: string | null; expired: boolean;
  quote_source: string | null; item_description: string | null; notes: string | null;
  margin: { margin_pct: number; contribution: number; meets_target: boolean; working_capital: number; channel_label: string } | null;
  criteria: Record<string, number | null>; criteria_known: number; overall: number | null; warnings: string[];
};
export type QuoteComparison = {
  product_id: number; selling_price: number | null; budget: number; quotes: QuoteRow[]; recommendation: string | null;
  criteria: { key: string; label: string }[]; method: string; is_simulated: boolean;
};
