import { useEffect, useMemo, useState } from "react";
import { api } from "./Auth";
import type { AuthSession } from "./Auth";

type Budget = {
  estimated_total?: number;
  partial_estimate?: boolean;
  fuel_estimate_status?: "estimated" | "unavailable";
  categories?: Record<string, number>;
  breakdown?: { category: string; amount: number | null; explanation: string }[];
  assumptions?: string[];
  destination_research_summary?: { status?: string };
};
type Row = {
  trip: { id: string; origin: string; destination: string; start_date: string; end_date: string; travelers: number; budget: number; currency: string; created_at?: string };
  user: { id: string; name: string };
  budget: Budget;
  agent_status: Record<string, string>;
};
const agents = [
  ["coordinator", "Coordinator", "✳"], ["weather", "Weather", "☀"], ["destination", "Destination", "⌖"],
  ["itinerary", "Itinerary", "▤"], ["budget", "Budget", "₹"],
];
const categories: Record<string, string> = { food_estimate: "Food", fuel_estimate: "Fuel", activities_estimate: "Activities", miscellaneous_estimate: "Miscellaneous", accommodation_estimate: "Accommodation" };
const isAmount = (v: unknown): v is number => typeof v === "number" && Number.isFinite(v) && v >= 0;
function money(value: unknown, currency: string) {
  if (!isAmount(value)) return "Not available";
  try { return new Intl.NumberFormat("en-IN", { style: "currency", currency, maximumFractionDigits: 2 }).format(value); }
  catch { return currency + " " + value.toLocaleString("en-IN"); }
}
function fuelMissing(budget: Budget) {
  return budget.fuel_estimate_status === "unavailable" || !(Number(budget.categories?.fuel_estimate) > 0);
}
function budgetState(row: Row) {
  const estimate = row.budget.estimated_total;
  if (!isAmount(estimate) || !isAmount(row.trip.budget)) return "unknown";
  if (estimate > row.trip.budget) return "over";
  if (fuelMissing(row.budget) || row.budget.partial_estimate || row.budget.destination_research_summary?.status === "unavailable") return "partial";
  return "within";
}
function agentState(value?: string) {
  switch (value) {
    case "completed": return { label: "Completed", tone: "good" };
    case "unavailable": case "limited": return { label: "Limited data", tone: "warn" };
    case "failed": case "error": return { label: "Failed", tone: "bad" };
    case "running": return { label: "Running", tone: "info" };
    case "queued": case "waiting": case "pending": return { label: "Waiting", tone: "neutral" };
    default: return { label: "Not reported", tone: "neutral" };
  }
}
function workflowState(row: Row) {
  const values = agents.map(([key]) => agentState(row.agent_status[key]).tone);
  if (values.includes("bad")) return "failed";
  if (values.includes("warn")) return "limited";
  if (values.includes("info")) return "running";
  if (values.every(v => v === "good")) return "completed";
  return "unknown";
}
const budgetLabels: Record<string, string> = { within: "Within budget", over: "Over budget", partial: "Partial estimate", unknown: "Estimate unavailable" };
const workLabels: Record<string, string> = { completed: "All agents completed", limited: "Limited data", failed: "Agent failed", running: "Running (saved status)", unknown: "Incomplete status" };
const tones: Record<string, string> = { within: "good", over: "bad", partial: "warn", unknown: "neutral", completed: "good", limited: "warn", failed: "bad", running: "info" };
function date(value: string) {
  const parsed = new Date(value + "T00:00:00");
  return Number.isNaN(parsed.getTime()) ? value : parsed.toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" });
}
function TripCard({row, onUser}: {row: Row; onUser: (id: string) => void}) {
  const {trip, user, budget} = row;
  const state = budgetState(row), flow = workflowState(row);
  const estimate = budget.estimated_total;
  const used = isAmount(estimate) && trip.budget > 0 ? estimate / trip.budget * 100 : null;
  const difference = isAmount(estimate) && isAmount(trip.budget) ? trip.budget - estimate : null;
  const partial = fuelMissing(budget) || budget.partial_estimate || budget.destination_research_summary?.status === "unavailable";
  return <article className="admin-trip-card glass-surface">
    <header className="admin-trip-head">
      <button className="admin-user-link" onClick={() => onUser(user.id)} title="Filter trips by this traveler">
        <span className="admin-avatar" aria-hidden="true">{user.name.trim().split(/\s+/).slice(0,2).map(n=>n[0]?.toUpperCase()).join("") || "E"}</span>
        <span><strong>{user.name || "Unnamed traveler"}</strong><small>View traveler history</small></span>
      </button>
      <span className={"admin-pill " + tones[flow]}>{workLabels[flow]}</span>
    </header>
    <div className="admin-route">
      <div><small>Origin</small><h3>{trip.origin}</h3></div><span aria-hidden="true" className="admin-route-arrow">→</span><div><small>Destination</small><h3>{trip.destination}</h3></div>
    </div>
    <div className="admin-trip-meta"><span>◷ {date(trip.start_date)} – {date(trip.end_date)}</span><span>♙ {trip.travelers} traveler(s)</span><span>#{trip.id.slice(0,8)}</span></div>
    <div className="admin-budget">
      <div className="admin-budget-heading"><h4>Budget comparison</h4><span className={"admin-pill "+tones[state]}>{budgetLabels[state]}</span></div>
      <div className="admin-budget-values"><div><small>Requested budget</small><strong>{money(trip.budget,trip.currency)}</strong></div><div><small>Estimated cost{partial ? " (partial)" : ""}</small><strong>{money(estimate,trip.currency)}</strong></div></div>
      {used !== null && <><div className="admin-budget-track" role="progressbar" aria-label="Percentage of budget estimated" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.min(100,Math.round(used))} aria-valuetext={Math.round(used)+"% of requested budget"}><span className={tones[state]} style={{width: Math.min(100,used)+"%"}}/></div><div className="admin-budget-foot"><span>{Math.round(used)}% of budget</span><strong>{difference !== null && (difference < 0 ? money(-difference,trip.currency)+" over" : money(difference,trip.currency)+(partial ? " nominal headroom" : " estimated remaining"))}</strong></div></>}
      {partial && <p className="admin-note">Some costs are unpriced. The final cost may be higher.</p>}
    </div>
    <div className="admin-agent-list"><h4>Saved agent results</h4><div>{agents.map(([key,label,symbol])=>{const status=agentState(row.agent_status[key]);return <div className="admin-agent" key={key}><span className="admin-agent-icon" aria-hidden="true">{symbol}</span><span><strong>{label}</strong><small className={status.tone}>{status.label}</small></span></div>})}</div></div>
    {(Object.keys(budget.categories || {}).length > 0 || !!budget.breakdown?.length || !!budget.assumptions?.length) && <details className="admin-details"><summary>Cost breakdown & assumptions</summary>{Object.entries({...budget.categories, fuel_estimate: fuelMissing(budget) ? null : budget.categories?.fuel_estimate}).map(([key,value])=><div className="admin-category" key={key}><span>{categories[key] || key.replace(/_/g," ")}</span><strong>{key === "fuel_estimate" && fuelMissing(budget) ? "Not estimated" : money(value,trip.currency)}</strong></div>)}{budget.breakdown?.map((item,i)=><div className="admin-explanation" key={i}><strong>{item.category} · {item.category === "Fuel" && fuelMissing(budget) ? "Not estimated" : money(item.amount,trip.currency)}</strong><p>{item.explanation}</p></div>)}{budget.assumptions?.map((note,i)=><p className="admin-note" key={i}>• {note}</p>)}</details>}
  </article>;
}
export default function AdminDashboard({session,onClose}: {session: AuthSession; onClose: () => void}) {
  const [rows,setRows]=useState<Row[]>([]);
  const [busy,setBusy]=useState(true);
  const [error,setError]=useState("");
  const [updated,setUpdated]=useState<Date|null>(null);
  const [refresh,setRefresh]=useState(0);
  const [search,setSearch]=useState("");
  const [budgetFilter,setBudgetFilter]=useState("all");
  const [workflowFilter,setWorkflowFilter]=useState("all");
  const [userFilter,setUserFilter]=useState("");
  const [sort,setSort]=useState("recent");
  useEffect(()=>{
    const controller=new AbortController();
    setBusy(true);setError("");
    api("/admin/trips?limit=100",session.access_token,{signal:controller.signal})
      .then((data: Row[])=>{if(!controller.signal.aborted){if(!Array.isArray(data))throw new Error("Unexpected response from Eden.");setRows(data);setUpdated(new Date());}})
      .catch((e: unknown)=>{if(!controller.signal.aborted){setRows([]);setUpdated(null);setError(e instanceof Error ? e.message : "Unable to load travel activity.");}})
      .finally(()=>{if(!controller.signal.aborted)setBusy(false);});
    return ()=>controller.abort();
  },[session.access_token,refresh]);
  const users=useMemo(()=>Array.from(new Map(rows.map(row=>[row.user.id,row.user.name])).entries()).sort((a,b)=>a[1].localeCompare(b[1])),[rows]);
  const countBudget=(state:string)=>rows.filter(r=>budgetState(r)===state).length;
  const completed=rows.filter(r=>workflowState(r)==="completed").length;
  const filtered=useMemo(()=>{
    const q=search.trim().toLowerCase();
    const list=rows.filter(r=>(!q || [r.user.name,r.trip.origin,r.trip.destination,r.trip.id].some(v=>v.toLowerCase().includes(q))) && (!userFilter || r.user.id===userFilter) && (budgetFilter==="all" || budgetState(r)===budgetFilter) && (workflowFilter==="all" || workflowState(r)===workflowFilter));
    if(sort==="oldest")list.reverse();
    if(sort==="departure")list.sort((a,b)=>a.trip.start_date.localeCompare(b.trip.start_date));
    return list;
  },[rows,search,budgetFilter,workflowFilter,userFilter,sort]);
  function clear(){setSearch("");setBudgetFilter("all");setWorkflowFilter("all");setUserFilter("");setSort("recent");}
  if(session.user.role!=="admin")return null;
  return <section className="eden-admin" aria-label="Admin console">
    <header className="admin-hero glass-surface"><div><span className="admin-kicker">Eden administration</span><h1>Travel activity</h1><p>Review planned journeys, estimated costs and the agent team's saved results.</p></div><div className="admin-hero-actions"><button className="quiet-button" onClick={onClose}>← Workspace</button><button className="primary-action" disabled={busy} onClick={()=>setRefresh(n=>n+1)}>{busy?"Refreshing…":"↻ Refresh"}</button></div></header>
    <div className="admin-data-caption"><span>Up to 100 latest saved trips · planned routes, not live locations</span>{updated&&<span>Updated {updated.toLocaleTimeString("en-IN",{hour:"2-digit",minute:"2-digit"})}</span>}</div>
    {error?<div role="alert" className="admin-feedback glass-surface"><h2>Couldn't load activity</h2><p>{error}</p><button className="primary-action" onClick={()=>setRefresh(n=>n+1)}>Try again</button></div>:busy&&!updated?<div className="admin-feedback glass-surface" role="status">Loading travel activity…</div>:<>
    <div className="admin-metrics">
      {[["▤","Saved trips",rows.length],["♙","Travelers in results",users.length],["✓","Within budget",countBudget("within")],["↗","Over budget",countBudget("over")],["✳","All agents completed",completed]].map(([symbol,label,value])=><div className="admin-metric glass-surface" key={label}><span aria-hidden="true">{symbol}</span><small>{label}</small><strong>{value}</strong></div>)}
    </div>
    <section className="admin-overview glass-surface"><div><h2>Budget distribution</h2><p>Based on the loaded trip records.</p></div><div className="admin-distribution" aria-label="Distribution of budget outcomes">{["within","over","partial","unknown"].map(key=><span key={key} className={tones[key]} style={{flex: countBudget(key)}}/>)}</div><div className="admin-distribution-legend">{["within","over","partial","unknown"].map(key=><span key={key}><i className={tones[key]}/>{budgetLabels[key]} <strong>{countBudget(key)}</strong></span>)}</div></section>
    <div className="admin-filters glass-surface">
      <label className="admin-search">Search<input value={search} onChange={e=>setSearch(e.target.value)} placeholder="Name, origin, destination, trip ID"/></label>
      <label>Traveler<select value={userFilter} onChange={e=>setUserFilter(e.target.value)}><option value="">All travelers</option>{users.map(([id,name])=><option key={id} value={id}>{name} · {id.slice(0,6)}</option>)}</select></label>
      <label>Budget<select value={budgetFilter} onChange={e=>setBudgetFilter(e.target.value)}><option value="all">All budgets</option>{Object.entries(budgetLabels).map(([k,v])=><option key={k} value={k}>{v}</option>)}</select></label>
      <label>Agents<select value={workflowFilter} onChange={e=>setWorkflowFilter(e.target.value)}><option value="all">All statuses</option>{Object.entries(workLabels).map(([k,v])=><option key={k} value={k}>{v}</option>)}</select></label>
      <label>Sort<select value={sort} onChange={e=>setSort(e.target.value)}><option value="recent">Recently saved</option><option value="oldest">Oldest saved</option><option value="departure">Departure date</option></select></label>
      <button className="quiet-button" onClick={clear}>Reset</button>
    </div>
    <div className="admin-list-heading"><h2>Journeys</h2><span aria-live="polite">{filtered.length} of {rows.length} trips</span></div>
    {filtered.length?<div className="admin-trip-grid">{filtered.map(row=><TripCard key={row.trip.id} row={row} onUser={setUserFilter}/>)}</div>:<div className="admin-feedback glass-surface"><h3>{rows.length?"No matching trips":"No saved trips yet"}</h3><p>{rows.length?"Try changing your search or filters.":"Newly saved travel plans will appear here."}</p>{!!rows.length&&<button className="quiet-button" onClick={clear}>Clear filters</button>}</div>}
    </>}
  </section>;
}
