import { FormEvent, useState } from "react";
import "./App.css";

type AgentId = "coordinator" | "weather" | "itinerary" | "budget";
type Agent = { id: AgentId; label: string; status: "waiting" | "running" | "completed" | "failed" };\ntype ChatMessage = { role: "user" | "assistant"; content: string };\ntype AgentMessage = { from: string; to: string; kind: "request" | "response" | "delegation"; content: string };
type Plan = {
  trip_id: string; origin: string; destination: string; vehicle_mode: string;
  places: Array<{ name: string }>; routes: Array<Record<string, unknown>>;
  intercity_route?: Record<string, unknown> | null;
  itinerary: Array<{ day_number: number; activities: Array<Record<string, unknown>> }>;
  budget: Record<string, unknown>;
};
const initial: Agent[] = [
  { id: "coordinator", label: "Coordinator Agent", status: "waiting" },
  { id: "weather", label: "Weather Agent", status: "waiting" },
  { id: "itinerary", label: "Places & Itinerary Agent", status: "waiting" },
  { id: "budget", label: "Budget Agent", status: "waiting" },
];

export default function App() {
  const [origin, setOrigin] = useState("Chennai");
  const [destination, setDestination] = useState("Ooty");
  const [start, setStart] = useState("2027-01-10");
  const [end, setEnd] = useState("2027-01-11");
  const [travelers, setTravelers] = useState(2);
  const [budget, setBudget] = useState(15000);
  const [vehicle, setVehicle] = useState<"car" | "motorcycle">("car");
  const [agents, setAgents] = useState(initial);
  const [plan, setPlan] = useState<Plan | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");\n  const [chat, setChat] = useState<ChatMessage[]>([{ role: "assistant", content: "Hello! I’m Eden, your travel Coordinator. Tell me where you would like to go, where you are starting from, your dates, budget and whether you prefer a car or bike. I’ll help organise the details before the agents begin." }]);\n  const [chatInput, setChatInput] = useState("");\n  const [chatBusy, setChatBusy] = useState(false);\n  const [agentMessages, setAgentMessages] = useState<AgentMessage[]>([]);

  async function sendChat(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const text = chatInput.trim();
    if (!text || chatBusy) return;
    const next = [...chat, { role: "user" as const, content: text }];
    setChat(next); setChatInput(""); setChatBusy(true);
    try {
      const response = await fetch("http://127.0.0.1:8000/api/chat/coordinator", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ messages: next }),
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || "Eden could not reply.");
      setChat(current => [...current, { role: "assistant", content: data.reply }]);
    } catch (e) {
      setChat(current => [...current, { role: "assistant", content: e instanceof Error ? e.message : "Chat request failed." }]);
    } finally { setChatBusy(false); }
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true); setError(""); setPlan(null);
    setAgents(initial.map((agent, i) => ({ ...agent, status: i === 0 ? "running" : "waiting" })));\n    setAgentMessages([]);
    try {
      const response = await fetch("http://127.0.0.1:8000/api/trips/plan/stream", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ origin, destination, start_date: start, end_date: end, travelers, budget, currency: "INR", vehicle_mode: vehicle }),
      });
      if (!response.ok || !response.body) throw new Error("Could not start trip planning.");
      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";
      while (true) {
        const part = await reader.read();
        if (part.done) break;
        buffer += decoder.decode(part.value, { stream: true });
        const blocks = buffer.split("\n\n"); buffer = blocks.pop() ?? "";
        for (const block of blocks) {
          const event = block.match(/^event: (.+)$/m)?.[1];
          const line = block.match(/^data: (.+)$/m)?.[1];
          if (!event || !line) continue;
          const data = JSON.parse(line);
          if (event === "progress") setAgents(current => current.map(a => a.id === data.agent ? { ...a, status: data.status } : a));\n          if (event === "message") setAgentMessages(current => [...current, data as AgentMessage]);
          if (event === "result") setPlan(data as Plan);
          if (event === "error") throw new Error(data.message || "Planning failed.");
        }
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : "Something went wrong.");
      setAgents(current => current.map(a => a.status === "running" ? { ...a, status: "failed" } : a));
    } finally { setBusy(false); }
  }

  const coordinator = agents[0];
  return <main className="shell">
    <header className="nav"><span className="brand">✦ Eden</span><span>TRAVEL PLANNING MULTI-AGENT SYSTEM</span></header>
    <section className="hero"><div><p className="eyebrow">YOUR JOURNEY, INTELLIGENTLY PLANNED</p><h1>Go somewhere<br/><i>meaningful.</i></h1><p>One travel request. A team of AI agents coordinating weather, places, routes and budget.</p></div><div className="hero-symbol">✦<span>⌖</span><b>☼</b></div></section>
    <section className="panel eden-chat">
      <p className="eyebrow">01 / CONVERSATION</p><h2>Talk to Eden</h2>
      <div className="chat-messages">{chat.map((message,index)=><div className={"chat-bubble "+message.role} key={index}><strong>{message.role==="assistant"?"Eden Coordinator":"You"}</strong><p>{message.content}</p></div>)}</div>
      <form className="chat-compose" onSubmit={sendChat}><input aria-label="Message Eden" value={chatInput} onChange={e=>setChatInput(e.target.value)} placeholder="Tell Eden about your travel plans…" /><button disabled={chatBusy || !chatInput.trim()}>{chatBusy?"Thinking…":"Send"} ↗</button></form>
    </section>
    <section className="layout">
      <form className="panel" onSubmit={submit}>
        <p className="eyebrow">02 / TRIP DETAILS</p><h2>Confirm your journey</h2>
        <div className="fields">
          <label>Starting from<input value={origin} onChange={e=>setOrigin(e.target.value)} required minLength={2}/></label>
          <label>Destination<input value={destination} onChange={e=>setDestination(e.target.value)} required minLength={2}/></label>
          <label>Departure<input type="date" value={start} onChange={e=>setStart(e.target.value)} required/></label>
          <label>Return<input type="date" value={end} min={start} onChange={e=>setEnd(e.target.value)} required/></label>
          <label>Travellers<input type="number" min={1} max={20} value={travelers} onChange={e=>setTravelers(Number(e.target.value))}/></label>
          <label>Budget (INR)<input type="number" min={1} value={budget} onChange={e=>setBudget(Number(e.target.value))}/></label>
        </div>
        <fieldset><legend>Travel by</legend><label className={vehicle==="car"?"vehicle chosen":"vehicle"}><input type="radio" checked={vehicle==="car"} onChange={()=>setVehicle("car")}/> 🚗 Car</label><label className={vehicle==="motorcycle"?"vehicle chosen":"vehicle"}><input type="radio" checked={vehicle==="motorcycle"} onChange={()=>setVehicle("motorcycle")}/> 🏍️ Bike</label></fieldset>
        <button disabled={busy}>{busy?"Agents are planning…":"Create my travel plan"} <span>↗</span></button>
        {error && <p className="error">{error}</p>}
      </form>
      <aside className="panel monitor"><div className="monitor-head"><div><p className="eyebrow">03 / LIVE WORKFLOW</p><h2>Agent activity</h2></div><span className={busy?"live on":"live"}>{busy?"● LIVE":"READY"}</span></div>
        <div className="coordinator"><div className={coordinator.status==="running"?"robot thinking":"robot"}><span>••</span><small>⌣</small></div><div><strong>Coordinator Agent</strong><p>{coordinator.status==="running"?"Thinking and coordinating the team…":coordinator.status==="completed"?"Coordination completed.": "Ready to organise your trip."}</p></div></div>
        <div className="agent-list">{agents.map((a,i)=><div className={"agent "+a.status} key={a.id}><span className="number">{a.status==="completed"?"✓":i+1}</span><div><strong>{a.label}</strong><small>{a.status==="running"?"Working now…":a.status==="completed"?"Completed":a.status==="failed"?"Failed":"Waiting"}</small></div><span className="dot"/></div>)}</div>
        <p className="hint">Live execution states from the backend.</p><div className="communication"><h3>Coordinator communication</h3>{agentMessages.length===0?<p className="hint">Messages will appear here when you start the agent workflow.</p>:agentMessages.map((m,i)=><article className={"message-card "+m.kind} key={i}><small>{m.from} → {m.to} · {m.kind}</small><p>{m.content}</p></article>)}</div>
      </aside>
    </section>
    {plan && <section className="panel results"><p className="eyebrow">YOUR GENERATED JOURNEY</p><h2>{plan.origin} → {plan.destination}</h2><div className="stats"><div><small>PLACES FOUND</small><strong>{plan.places.length}</strong></div><div><small>LOCAL ROUTES</small><strong>{plan.routes.length}</strong></div><div><small>ESTIMATED BUDGET</small><strong>₹{Number(plan.budget.estimated_total??0).toLocaleString("en-IN")}</strong></div></div>{plan.intercity_route && <p className="route">Intercity: {String(plan.intercity_route.distance_km)} km · {String(plan.intercity_route.duration_minutes)} minutes · {String(plan.intercity_route.mode)}</p>}<div className="days">{plan.itinerary.map(day=><article key={day.day_number}><p className="eyebrow">DAY {day.day_number}</p>{day.activities.map((a,i)=><div className="activity" key={i}><strong>{String(a.place??"Activity")}</strong><span>{String(a.activity??a.time??"")}</span></div>)}</article>)}</div></section>}
    <footer>EDEN · GEMINI · OPENSTREETMAP · LANGGRAPH</footer>
  </main>;
}
