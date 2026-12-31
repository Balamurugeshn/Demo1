function App() {
  return (
    <main className="app-shell">
      <section className="welcome-card">
        <p className="eyebrow">MULTI-AGENT TRAVEL PLANNER</p>
        <h1>Plan your next journey</h1>
        <p className="description">
          Your travel planning workspace is ready. The coordinator, weather,
          itinerary and budget agents will be connected in upcoming steps.
        </p>
        <div className="agent-list" aria-label="Planned agents">
          <span>Coordinator</span>
          <span>Weather</span>
          <span>Itinerary</span>
          <span>Budget</span>
        </div>
      </section>
    </main>
  );
}

export default App;
