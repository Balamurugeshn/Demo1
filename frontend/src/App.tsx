import { FormEvent, useEffect, useRef, useState } from "react";
import "./App.css";

type ChatMessage = { role: "user" | "assistant"; content: string };
type TripRequest = {
  origin: string;
  destination: string;
  start_date: string;
  end_date: string;
  travelers: number;
  budget: number;
  currency: string;
  vehicle_mode: "car" | "motorcycle";
};
type WorkflowEvent = {
  id: number;
  type: "progress" | "message" | "error";
  agent?: string;
  label?: string;
  status?: string;
  from?: string;
  to?: string;
  kind?: string;
  content?: string;
};
type TripResult = {
  trip_id: string;
  destination: string;
  itinerary: Array<{ day_number: number; activities: Array<{ time?: string; place?: string; activity?: string }> }>;
  budget: { estimated_total?: number; currency?: string; within_budget?: boolean };
  notes?: string[];
};

const greeting = "Hello! I’m Eden, your travel coordinator. Tell me where you’re starting from, where you’d like to go, your dates, budget, number of travellers and whether you prefer a car or motorcycle. I’ll coordinate the planning team for you.";

const agentNames = ["Coordinator Agent", "Weather Agent", "Places & Itinerary Agent", "Budget Agent"];

export default function App() {
  const [messages, setMessages] = useState<ChatMessage[]>([{ role: "assistant", content: greeting }]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [workflowRunning, setWorkflowRunning] = useState(false);
  const [error, setError] = useState("");
  const [events, setEvents] = useState<WorkflowEvent[]>([]);
  const [statuses, setStatuses] = useState<Record<string, string>>({});
  const [result, setResult] = useState<TripResult | null>(null);
  const bottomRef = useRef<HTMLDivElement>(null);
  const eventId = useRef(0);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, loading, events]);

  function addEvent(event: Omit<WorkflowEvent, "id">) {
    setEvents(current => [...current, { ...event, id: ++eventId.current }]);
  }

  async function runWorkflow(trip: TripRequest) {
    setWorkflowRunning(true);
    setResult(null);
    setEvents([]);
    setStatuses({});
    addEvent({ type: "message", from: "Eden Coordinator", to: "Agent team", kind: "delegation", content: "Trip details confirmed. Eden is starting the planning workflow and coordinating the agents." });

    const response = await fetch("http://127.0.0.1:8000/api/trips/plan/stream", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(trip),
    });
    if (!response.ok || !response.body) {
      const data = await response.json().catch(() => ({}));
      throw new Error(typeof data.detail === "string" ? data.detail : "Eden could not start the agent workflow.");
    }

    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    let finalResult: TripResult | null = null;
    try {
      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const blocks = buffer.split("\n\n");
        buffer = blocks.pop() ?? "";
        for (const block of blocks) {
          const eventName = block.split("\n").find(line => line.startsWith("event: "))?.slice(7).trim();
          const dataLine = block.split("\n").find(line => line.startsWith("data: "))?.slice(6);
          if (!eventName || !dataLine) continue;
          const data = JSON.parse(dataLine);
          if (eventName === "progress") {
            setStatuses(current => ({ ...current, [data.label]: data.status }));
            addEvent({ type: "progress", agent: data.agent, label: data.label, status: data.status });
          } else if (eventName === "message") {
            addEvent({ type: "message", from: data.from, to: data.to, kind: data.kind, content: data.content });
          } else if (eventName === "result") {
            finalResult = data as TripResult;
            setResult(finalResult);
          } else if (eventName === "error") {
            throw new Error(data.message || "An agent encountered an error.");
          }
        }
      }
    } finally {
      reader.releaseLock();
    }
    if (finalResult) {
      const days = finalResult.itinerary?.length ?? 0;
      setMessages(current => [...current, {
        role: "assistant",
        content: `Your ${finalResult.destination} travel plan is ready! I coordinated the agents and saved your trip (reference: ${finalResult.trip_id}). The itinerary contains ${days} day(s). The current estimated budget is ${finalResult.budget?.estimated_total ?? "unavailable"} ${finalResult.budget?.currency ?? trip.currency}.`,
      }]);
    }
  }

  async function sendMessage(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const text = input.trim();
    if (!text || loading || workflowRunning) return;
    const conversation = [...messages, { role: "user" as const, content: text }];
    setMessages(conversation);
    setInput("");
    setError("");
    setLoading(true);
    try {
      const response = await fetch("http://127.0.0.1:8000/api/chat/coordinator", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ messages: conversation }),
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : `Eden could not reply (HTTP ${response.status}).`);
      if (typeof data.reply !== "string" || !data.reply.trim()) throw new Error("Eden returned an empty response. Please try again.");
      setMessages(current => [...current, { role: "assistant", content: data.reply.trim() }]);
      if (data.trip_request) {
        await runWorkflow(data.trip_request as TripRequest);
      }
    } catch (err) {
      const message = err instanceof Error ? err.message : "Unable to reach Eden. Check that the backend is running.";
      setError(message);
      setMessages(current => [...current, { role: "assistant", content: "I’m sorry — I couldn’t complete that step. " + message }]);
    } finally {
      setLoading(false);
      setWorkflowRunning(false);
    }
  }

  function startNewChat() {
    if (loading || workflowRunning) return;
    setMessages([{ role: "assistant", content: greeting }]);
    setError("");
    setInput("");
    setEvents([]);
    setStatuses({});
    setResult(null);
  }

  return (
    <main className="eden-page">
      <header className="site-nav">
        <a className="wordmark" href="#top" aria-label="Eden home"><span className="brand-mark">e</span> eden<span className="brand-period">.</span></a>
        <nav aria-label="Main navigation"><a href="#top">Discover</a><a className="nav-active" href="#chat">Plan your trip</a><a href="#workflow">Agent activity</a></nav>
        <button className="new-chat" type="button" onClick={startNewChat} disabled={loading || workflowRunning}>New conversation <span>↗</span></button>
      </header>

      <section className="travel-hero" id="top">
        <div className="hero-overlay" />
        <div className="hero-copy">
          <p className="hero-kicker">TRAVEL, THOUGHTFULLY PLANNED</p>
          <h1>Find your<br />kind of <em>somewhere.</em></h1>
          <p className="hero-description">One conversation. A thoughtful travel companion. A journey shaped around you.</p>
          <a className="hero-link" href="#chat">Start a conversation <span>↗</span></a>
        </div>
        <div className="hero-stamp"><span>✳</span><small>YOUR JOURNEY<br />STARTS HERE</small></div>
        <div className="hero-caption">EDEN — YOUR PERSONAL TRAVEL COORDINATOR</div>
      </section>

      <section className="chat-section" id="chat">
        <div className="chat-heading">
          <p className="section-kicker">A LITTLE CHAT. A BIG ADVENTURE.</p>
          <h2>Where shall we<br /><em>take you?</em></h2>
          <p>Tell Eden what you have in mind. You don’t need all the details yet — Eden will gather what’s needed and coordinate the agents automatically.</p>
          <div className="chat-promise"><span>✳</span> Car and motorcycle journeys · India-first travel planning</div>
        </div>

        <section className="chat-card" aria-label="Chat with Eden">
          <div className="chat-topline">
            <div className="eden-avatar">e<span>✳</span></div>
            <div className="chat-identity"><strong>Eden</strong><small><i /> YOUR AI TRAVEL COORDINATOR</small></div>
            <span className="secure-label">{workflowRunning ? "COORDINATING" : loading ? "THINKING" : "ONLINE"}</span>
          </div>
          <div className="chat-history" aria-live="polite">
            {messages.map((message, index) => (
              <article className={`chat-message ${message.role}`} key={index}>
                {message.role === "assistant" && <div className="message-avatar">e</div>}
                <div className="message-content">
                  <span>{message.role === "assistant" ? "EDEN" : "YOU"}</span>
                  <p>{message.content}</p>
                </div>
              </article>
            ))}
            {(loading || workflowRunning) && <article className="chat-message assistant"><div className="message-avatar">e</div><div className="message-content"><span>{workflowRunning ? "EDEN IS COORDINATING THE AGENTS" : "EDEN IS THINKING"}</span><div className="typing"><i /><i /><i /></div></div></article>}
            <div ref={bottomRef} />
          </div>
          {error && <p className="chat-error" role="alert">{error}</p>}
          <form className="chat-input-area" onSubmit={sendMessage}>
            <input value={input} onChange={event => setInput(event.target.value)} placeholder="Tell Eden about your journey…" aria-label="Message Eden" disabled={loading || workflowRunning} />
            <button type="submit" disabled={loading || workflowRunning || !input.trim()}>{loading || workflowRunning ? "Working…" : "Send ↗"}</button>
          </form>
          <p className="chat-footnote">Eden starts the agent workflow once the required trip details are confirmed.</p>
        </section>
      </section>

      <section className="workflow-section" id="workflow">
        <div className="workflow-heading">
          <p className="section-kicker">BEHIND THE JOURNEY</p>
          <h2>Eden’s <em>agent team.</em></h2>
          <p>Watch the coordinator delegate tasks and receive responses from each specialist agent.</p>
        </div>
        <div className="workflow-panel">
          <div className="workflow-panel-head"><div><strong>Live workflow monitor</strong><small>Agent status and actual workflow events</small></div><span className={workflowRunning ? "workflow-live active" : "workflow-live"}><i />{workflowRunning ? "LIVE" : result ? "COMPLETED" : "WAITING"}</span></div>
          <div className="agent-status-grid">
            {agentNames.map(name => <div className="agent-status" key={name}><span className="agent-dot">{name.startsWith("Coordinator") ? "e" : name.startsWith("Weather") ? "☼" : name.startsWith("Places") ? "⌖" : "₹"}</span><div><strong>{name}</strong><small>{statuses[name] === "running" ? "Working now…" : statuses[name] === "completed" ? "Completed" : statuses[name] === "unavailable" ? "Unavailable" : "Waiting"}</small></div><span className={statuses[name] === "completed" ? "status-check done" : statuses[name] === "running" ? "status-check running" : "status-check"}>{statuses[name] === "completed" ? "✓" : statuses[name] === "running" ? "…" : "—"}</span></div>)}
          </div>
          <div className="workflow-feed">
            <div className="workflow-feed-title">COORDINATOR COMMUNICATION LOG</div>
            {events.length === 0 && <p className="workflow-empty">When you share a complete trip request, Eden’s messages to the agents and their returned results will appear here.</p>}
            {events.map(item => item.type === "message" ? <article className="workflow-message" key={item.id}><div className="workflow-message-route"><strong>{item.from}</strong><span>→</span><strong>{item.to}</strong><small>{item.kind === "request" ? "TASK REQUEST" : item.kind === "delegation" ? "COORDINATION" : "AGENT RESPONSE"}</small></div><p>{item.content}</p></article> : <article className="workflow-progress" key={item.id}><span className={item.status === "completed" ? "progress-icon done" : "progress-icon"}>{item.status === "completed" ? "✓" : "…"}</span><span>{item.label}</span><small>{item.status}</small></article>)}
          </div>
          {result && <div className="trip-result"><strong>Your trip has been saved</strong><span>Reference: {result.trip_id}</span>{result.itinerary?.map(day => <div key={day.day_number}><b>Day {day.day_number}</b>{day.activities?.map((activity, index) => <p key={index}>{activity.time ? activity.time + " · " : ""}{activity.place ?? "Activity"} — {activity.activity ?? ""}</p>)}</div>)}</div>}
        </div>
      </section>

      <footer className="site-footer"><a className="wordmark" href="#top"><span className="brand-mark">e</span> eden<span className="brand-period">.</span></a><span>GO SOMEWHERE MEANINGFUL.</span><span>POWERED BY AI · BUILT AROUND YOU</span></footer>
    </main>
  );
}
