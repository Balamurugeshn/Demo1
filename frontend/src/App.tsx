import { FormEvent, useEffect, useRef, useState } from "react";
import "./App.css";

type ChatMessage = { role: "user" | "assistant"; content: string };

const greeting = "Hello! I’m Eden, your travel companion. Where are you dreaming of going? Tell me a little about your trip and I’ll help you plan it step by step.";

export default function App() {
  const [messages, setMessages] = useState<ChatMessage[]>([
    { role: "assistant", content: greeting },
  ]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const bottomRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, loading]);

  async function sendMessage(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const text = input.trim();
    if (!text || loading) return;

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
      if (!response.ok) {
        throw new Error(data.detail || `Eden could not reply (HTTP ${response.status}).`);
      }
      if (typeof data.reply !== "string" || !data.reply.trim()) {
        throw new Error("Eden returned an empty response. Please try again.");
      }
      setMessages(current => [...current, { role: "assistant", content: data.reply.trim() }]);
    } catch (err) {
      const message = err instanceof Error ? err.message : "Unable to reach Eden. Check that the backend is running.";
      setError(message);
    } finally {
      setLoading(false);
    }
  }

  function startNewChat() {
    if (loading) return;
    setMessages([{ role: "assistant", content: greeting }]);
    setError("");
    setInput("");
  }

  return (
    <main className="eden-page">
      <header className="site-nav">
        <a className="wordmark" href="/" aria-label="Eden home"><span className="brand-mark">e</span> eden<span className="brand-period">.</span></a>
        <nav aria-label="Main navigation"><a className="nav-active" href="#home">Discover</a><a href="#conversation">Plan with Eden</a></nav>
        <button className="new-chat" type="button" onClick={startNewChat}>New conversation <span>↗</span></button>
      </header>

      <section className="travel-hero" id="home">
        <div className="hero-shade" />
        <div className="hero-copy">
          <p className="hero-kicker">A MORE PERSONAL WAY TO TRAVEL</p>
          <h1>The world is<br />waiting <em>for you.</em></h1>
          <p className="hero-description">Tell Eden what you have in mind. Your journey starts with a conversation.</p>
          <a className="hero-link" href="#conversation">Start planning <span>↓</span></a>
        </div>
        <div className="hero-note"><span>✳</span><div><strong>Made around you</strong><small>Not another ordinary itinerary.</small></div></div>
        <div className="hero-index">01 — EXPLORE MORE</div>
      </section>

      <section className="conversation-section" id="conversation">
        <div className="conversation-intro">
          <p className="section-kicker">YOUR TRAVEL CONCIERGE</p>
          <h2>Every great trip<br />starts with <em>hello.</em></h2>
          <p>Share your destination, dates, budget or even just an idea. Eden will ask the right questions and help shape your journey.</p>
          <div className="intro-detail"><span>✳</span> Your coordinator, available whenever inspiration strikes.</div>
        </div>

        <section className="chat-card" aria-label="Chat with Eden">
          <div className="chat-topline">
            <div className="eden-avatar">e<span>✳</span></div>
            <div className="chat-identity"><strong>Eden</strong><small><i /> AI TRAVEL COORDINATOR</small></div>
            <span className="secure-label">HERE TO HELP</span>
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
            {loading && <article className="chat-message assistant"><div className="message-avatar">e</div><div className="message-content"><span>EDEN IS THINKING</span><div className="typing"><i /><i /><i /></div></div></article>}
            <div ref={bottomRef} />
          </div>
          {error && <p className="chat-error" role="alert">{error}</p>}
          <form className="chat-input-area" onSubmit={sendMessage}>
            <input value={input} onChange={event => setInput(event.target.value)} placeholder="Tell Eden what you’re thinking…" aria-label="Message Eden" disabled={loading} />
            <button type="submit" disabled={loading || !input.trim()} aria-label="Send message">Send <span>↗</span></button>
          </form>
          <p className="chat-footnote">Eden can help with destinations, travel dates, car or bike journeys and budgets.</p>
        </section>
      </section>

      <footer className="site-footer"><a className="wordmark" href="#home"><span className="brand-mark">e</span> eden<span className="brand-period">.</span></a><span>GO SOMEWHERE MEANINGFUL.</span><span>POWERED BY AI · BUILT FOR YOUR JOURNEY</span></footer>
    </main>
  );
}
