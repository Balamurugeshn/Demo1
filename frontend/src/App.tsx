import { FormEvent, useEffect, useRef, useState } from "react";
import "./App.css";

type ChatMessage = { role: "user" | "assistant"; content: string };

const greeting = "Hello! I’m Eden, your travel coordinator. Where would you like to go? You can tell me your starting point, destination, dates, budget and whether you prefer travelling by car or bike. We’ll plan it together.";

export default function App() {
  const [messages, setMessages] = useState<ChatMessage[]>([{ role: "assistant", content: greeting }]);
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
      if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : `Eden could not reply (HTTP ${response.status}).`);
      if (typeof data.reply !== "string" || !data.reply.trim()) throw new Error("Eden returned an empty response. Please try again.");
      setMessages(current => [...current, { role: "assistant", content: data.reply.trim() }]);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to reach Eden. Check that the backend is running.");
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
        <a className="wordmark" href="#top" aria-label="Eden home"><span className="brand-mark">e</span> eden<span className="brand-period">.</span></a>
        <nav aria-label="Main navigation"><a href="#top">Discover</a><a className="nav-active" href="#chat">Plan your trip</a></nav>
        <button className="new-chat" type="button" onClick={startNewChat}>New conversation <span>↗</span></button>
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
          <p>Tell Eden what you have in mind. You don’t need all the details yet — we’ll work them out together.</p>
          <div className="chat-promise"><span>✳</span> Car and bike journeys · India-first travel planning</div>
        </div>

        <section className="chat-card" aria-label="Chat with Eden">
          <div className="chat-topline">
            <div className="eden-avatar">e<span>✳</span></div>
            <div className="chat-identity"><strong>Eden</strong><small><i /> YOUR AI TRAVEL COORDINATOR</small></div>
            <span className="secure-label">ONLINE</span>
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
            <input value={input} onChange={event => setInput(event.target.value)} placeholder="I’m thinking about a weekend trip to…" aria-label="Message Eden" disabled={loading} />
            <button type="submit" disabled={loading || !input.trim()} aria-label="Send message">{loading ? "Thinking…" : "Send ↗"}</button>
          </form>
          <p className="chat-footnote">Your conversation stays here while you plan. Start a new conversation whenever you like.</p>
        </section>
      </section>

      <footer className="site-footer"><a className="wordmark" href="#top"><span className="brand-mark">e</span> eden<span className="brand-period">.</span></a><span>GO SOMEWHERE MEANINGFUL.</span><span>POWERED BY AI · BUILT AROUND YOU</span></footer>
    </main>
  );
}
