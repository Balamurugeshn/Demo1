import { authenticatedFetch, sessionRequest, setActive } from "./session";
import { FormEvent, useCallback, useEffect, useRef, useState } from "react";
import "./App.css";
import "./Glass.css";
import "./Workspace.css";
import TravelProfile from "./TravelProfile";
import ChatHistory from "./ChatHistory";
import AdminDashboard from "./AdminDashboard";
import { LoginPage, api, TripHistory } from "./Auth";
import type { AuthSession } from "./Auth";
import LaunchScreen from "./LaunchScreen";

type ChatMessage = { role: "user" | "assistant"; content: string };
type ChatSuggestion = string;
type ChatPayload = {
  messages: ChatMessage[];
  conversation_id: string | null;
  budget_review?: {estimated_total: number; categories: Record<string, number>; fuel_estimate_status: "estimated" | "unavailable"; estimated_distance_km: number | null; trip_request: TripRequest | null};
};
type RetryAction = {kind: "message"; payload: ChatPayload} | {kind: "plan"; trip: TripRequest; chatId: string | null};

class EdenRequestError extends Error {
  constructor(message: string, readonly retrySeconds = 0) { super(message); }
}
function friendlyFailure(status: number, detail: unknown): EdenRequestError {
  const code = typeof detail === "object" && detail !== null && "code" in detail ? detail.code : "";
  if (code === "model_rate_limited" || status === 429) return new EdenRequestError("Eden has reached its AI usage limit for now. Your request is still here — please give the team a little time before trying again. 🌿", 60);
  if (code === "model_busy" || (status === 503 && code !== "model_unavailable")) return new EdenRequestError("Eden’s travel team is a little busy right now. Your request is safe here. Let’s try again in a moment! 🌿", 10);
  if (code === "model_unavailable") return new EdenRequestError("Eden’s travel team is temporarily unavailable. Please try again a little later. 💚", 10);
  if (status === 401 || status === 403) return new EdenRequestError("Your session may have expired. Please sign in again to continue.");
  if (status === 422) return new EdenRequestError("Eden couldn’t use some of the trip details. Please check your request and try again.");
  return new EdenRequestError("Eden couldn’t finish that step just now. You can try again without starting over. 💚");
}
type TripRequest = {
  origin: string; destination: string; start_date: string; end_date: string;
  travelers: number; budget: number; currency: string; vehicle_mode: "car" | "motorcycle";
  budget_preferences?: { food_total?: number | null; miscellaneous_total?: number | null };
  estimated_one_way_km?: number | null; mileage_kmpl?: number | null; fuel_price_per_litre?: number | null;
  travel_group?: string | null; trip_vibe?: string | null; response_language?: "Tamil" | "Tanglish" | "English";
};
type WorkflowEvent = {
  id: number; type: "progress" | "message"; agent?: string; label?: string;
  status?: string; from?: string; to?: string; kind?: string; content?: string;
};
type TripResult = {
  trip_id: string; origin: string; destination: string; start_date: string; end_date: string;
  travelers: number; vehicle_mode: string; weather: Record<string, any>;
  places: Array<Record<string, any>>;
  intercity_route?: Record<string, any> | null;
  destination_research?: { route_stops?: Array<{ name: string; category: string; distance_from_route_km: number; route_progress: number }>; route_research_status?: string; web_research?: { status: string; checked_on?: string; search_queries?: string[]; sources?: Array<{ title: string; url: string }> } };
  itinerary: Array<{ day_number: number; theme?: string; activities: Array<{ time?: string; place?: string; activity?: string }> }>;
  budget: { estimated_total?: number; user_budget?: number; currency?: string; within_budget?: boolean; partial_estimate?: boolean; estimated_distance_km?: number | null; distance_source?: string; fuel_estimate_status?: "estimated" | "unavailable"; vehicle_mode?: string; categories?: Record<string, number>; breakdown?: Array<{ category: string; amount: number | null; explanation: string }>; assumptions?: string[]; destination_research_summary?: { status?: string; places_found?: number; places_with_fee_information?: number; explicitly_free_places?: number } };
  notes?: string[];
};

const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || "http://127.0.0.1:8000").replace(/\/$/, "");

const greeting = "Hi! I’m Eden 🌿 Your travel coordinator. Tell me where you’d like to go, where you’re starting from, and what kind of journey you have in mind. We’ll figure out the details together.";
const agentNames = ["Coordinator Agent", "Weather Agent", "Destination Research Agent", "Places & Itinerary Agent", "Budget Agent"];

function dateLabel(value?: string) {
  if (!value) return "Date not available";
  return new Date(value + "T00:00:00").toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" });
}

function fuelUnavailable(budget: TripResult["budget"]) {
  return budget.fuel_estimate_status === "unavailable" || !(Number(budget.categories?.fuel_estimate) > 0);
}
function displayCategories(budget: TripResult["budget"]): Record<string, number | null> {
  return { ...budget.categories, fuel_estimate: fuelUnavailable(budget) ? null : budget.categories!.fuel_estimate };
}
function distanceDescription(budget: TripResult["budget"]) {
  const km = budget.estimated_distance_km;
  if (!km || km <= 0) return "Travel distance not available";
  const label = budget.distance_source === "coordinate_estimate" ? " (approximate, from map coordinates)" : budget.distance_source === "traveler_estimate" ? " (traveler estimate)" : "";
  return `Estimated travel distance: ${km.toLocaleString("en-IN")} km${label}`;
}
function downloadPlan(result: TripResult) {
  const lines = ["EDEN • YOUR TRAVEL PLAN", result.origin + " → " + result.destination,
    result.start_date + " – " + result.end_date, result.travelers + " traveller(s) · " + result.vehicle_mode,
    "", ...result.itinerary.flatMap(day => ["DAY " + day.day_number + " — " + (day.theme || ""),
      ...day.activities.map(a => [a.time, a.place, a.activity].filter(Boolean).join(" · ")), ""]),
    (fuelUnavailable(result.budget) ? "KNOWN EXPENSES SUBTOTAL (fuel not included): " : "BUDGET ESTIMATE: ") + (result.budget.currency || "INR") + " " + (result.budget.estimated_total ?? "Unknown"),
    distanceDescription(result.budget),
    ...Object.entries(displayCategories(result.budget)).map(([k,v]) => k.replace(/_/g," ") + ": " + (v ?? "Not estimated")),
    "", "NOTES", ...(result.notes || []), ...(result.budget.assumptions || []),
    "", "SOURCES", ...(result.destination_research?.web_research?.sources || []).map(s => s.title + " — " + s.url)];
  const url = URL.createObjectURL(new Blob([lines.join("\n")], {type:"text/plain;charset=utf-8"}));
  const link = document.createElement("a"); link.href = url; link.download = "eden-" + result.trip_id.slice(0,8) + ".txt";
  link.click(); setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export default function App() {
  const [session,setSession]=useState<AuthSession|null>(null);
  const [phase,setPhase]=useState<"checking"|"ready"|"offline"|"logout"|"failed">("checking");
  const [attempt,setAttempt]=useState(0);
  const accept=useCallback((value:AuthSession|null)=>{
    setActive(value);
    setSession(value);
    setPhase("ready");
  },[]);
  useEffect(()=>{
    let live=true;
    function receive(event:Event) { setSession((event as CustomEvent).detail); }
    function changed(event:StorageEvent) {
      if(event.key==="eden-auth-change") window.location.reload();
    }
    window.addEventListener("eden-session",receive);
    window.addEventListener("storage",changed);
    sessionRequest("refresh").then(value=>{if(live) accept(value);})
      .catch(()=>{if(live) setPhase("offline");});
    return ()=>{
      live=false;
      window.removeEventListener("eden-session",receive);
      window.removeEventListener("storage",changed);
    };
  },[attempt,accept]);
  function notifyTabs(){
    try { localStorage.setItem("eden-auth-change",String(Date.now())); } catch { /* storage disabled */ }
  }
  async function logout(){
    setActive(null);
    setSession(null);
    setPhase("logout");
    try { await sessionRequest("logout"); accept(null); notifyTabs(); }
    catch { setPhase("failed"); }
  }
  if(phase!=="ready")return <main className="eden-auth" role="status"><h1>eden.</h1>
    {phase==="checking" && <p>Checking your session…</p>}
    {phase==="logout" && <p>Signing out…</p>}
    {phase==="failed" && <><p>Sign-out couldn’t finish. Reconnect and try again.</p><button onClick={logout}>Retry sign-out</button></>}
    {phase==="offline" && <><p>We couldn’t check your session. Please reconnect and try again.</p><button onClick={()=>{setPhase("checking");setAttempt(n=>n+1);}}>Retry</button><button onClick={logout}>Sign out</button></>}
  </main>;
  if(!session)return <LoginPage onLogin={value=>{accept(value);notifyTabs();}}/>;
  return <Workspace key={session.user.id} session={session} onLogout={logout} onUpdate={user=>setSession(s=>s?{...s,user}:null)}/>;
}

function Workspace({session,onLogout,onUpdate}:{session:AuthSession;onLogout:()=>void;onUpdate:(user:AuthSession["user"])=>void}) {
  const admin=session.user.role==="admin";
  const [sidebar,setSidebar]=useState(false);
  const [panel,setPanel]=useState<"preferences"|"history"|"admin"|null>(null);
  const needsProfile = !session.user.preferences?.profile_setup;
  const [launching, setLaunching] = useState(!needsProfile);
  const dismissLaunch = useCallback(() => setLaunching(false), []);
  const [screen, setScreen] = useState<"chat" | "workflow" | "plan">("chat");
  const [messages, setMessages] = useState<ChatMessage[]>([{ role: "assistant", content: greeting }]);
  const [input, setInput] = useState("");
  const [suggestions, setSuggestions] = useState<ChatSuggestion[]>([]);
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [workflowRunning, setWorkflowRunning] = useState(false);
  const [error, setError] = useState("");
  const [pendingRetry,setPendingRetry]=useState<RetryAction|null>(null);
  const [retryAt,setRetryAt]=useState(0);
  const [clock,setClock]=useState(Date.now);
  const retrySeconds=Math.max(0,Math.ceil((retryAt-clock)/1000));
  const [events, setEvents] = useState<WorkflowEvent[]>([]);
  const [statuses, setStatuses] = useState<Record<string, string>>({});
  const [result, setResult] = useState<TripResult | null>(null);
  const [chatExpanded, setChatExpanded] = useState(false);
  const [openingChat,setOpeningChat]=useState(false);
  const [historyVersion,setHistoryVersion]=useState(0);
  const bottomRef = useRef<HTMLDivElement>(null);
  const eventId = useRef(0);
  const lastTripRef = useRef<TripRequest | null>(null);

  const feedBottomRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (screen === "chat") {const history=bottomRef.current?.parentElement;if(history)history.scrollTop=messages.length>1?history.scrollHeight:0;}
  }, [screen, messages, loading, workflowRunning]);

  useEffect(() => {
    if (screen === "workflow") feedBottomRef.current?.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }, [screen, events]);

  useEffect(() => {
    window.scrollTo({ top: 0, left: 0, behavior: "smooth" });
  }, [screen]);

  useEffect(()=>{
    if(!pendingRetry || retryAt<=Date.now()) return;
    const timer=window.setInterval(()=>{const now=Date.now();setClock(now);if(now>=retryAt)window.clearInterval(timer);},250);
    return ()=>window.clearInterval(timer);
  },[pendingRetry,retryAt]);

  function addEvent(event: Omit<WorkflowEvent, "id">) {
    setEvents(current => [...current, { ...event, id: ++eventId.current }]);
  }

  async function runWorkflow(trip: TripRequest, chatId: string | null) {
    lastTripRef.current = trip;
    setScreen(admin?"workflow":"chat");
    setWorkflowRunning(true);
    setResult(null);
    setEvents([]);
    setStatuses({});
    addEvent({ type: "message", from: "Eden · Coordinator", to: "Agent team", kind: "delegation", content: "The trip details are confirmed. I’m coordinating the specialist agents now and will bring their findings together into your travel plan." });

    const response = await authenticatedFetch(`${API_BASE_URL}/api/trips/plan/stream${chatId ? "?conversation_id="+encodeURIComponent(chatId) : ""}`, {
      method: "POST", headers: { "Content-Type": "application/json", Authorization: "Bearer "+session.access_token }, body: JSON.stringify(trip),
    });
    if (!response.ok || !response.body) {
      const data = await response.json().catch(() => ({}));
      throw friendlyFailure(response.status,data.detail);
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
            throw friendlyFailure(data.status || 502,{code:data.code});
          }
        }
        if (finalResult) break;
      }
    } finally { if(finalResult)await reader.cancel().catch(()=>{});reader.releaseLock(); }

    if (finalResult) {
      setResult(finalResult);
      setWorkflowRunning(false);
      setScreen("plan");
      setHistoryVersion(n=>n+1);
      setMessages(current => [...current, { role: "assistant", content: fuelUnavailable(finalResult.budget) ? "Your travel plan is ready, but fuel is not included yet. You can add fuel details from the budget card to complete the estimate. 💚" : "Your travel plan is ready! I’ve brought the team’s findings together. Have a look at your journey ✨" }]);
    } else {
      throw friendlyFailure(502,null);
    }
  }

  async function executeRequest(action: RetryAction) {
    let retryAction=action;
    setError("");setLoading(true);setRetryAt(0);
    try {
      if(action.kind==="message"){
        const response=await authenticatedFetch(`${API_BASE_URL}/api/chat/coordinator`,{
          method:"POST",headers:{"Content-Type":"application/json",Authorization:"Bearer "+session.access_token},
          body:JSON.stringify(action.payload),
        });
        const data=await response.json().catch(()=>({}));
        if(!response.ok)throw friendlyFailure(response.status,data.detail);
        if(typeof data.reply!=="string"||!data.reply.trim())throw friendlyFailure(502,null);
        const chatId=typeof data.conversation_id==="string"?data.conversation_id:action.payload.conversation_id;
        setConversationId(chatId);
        setSuggestions(Array.isArray(data.suggestions)?data.suggestions.filter((item:unknown)=>typeof item==="string").slice(0,6):[]);
        setMessages(current=>[...current,{role:"assistant",content:data.reply.trim()}]);
        setHistoryVersion(n=>n+1);
        if(data.trip_request){
          // The coordinator reply is already saved; a failed plan must retry only planning.
          retryAction={kind:"plan",trip:data.trip_request as TripRequest,chatId};
          await runWorkflow(retryAction.trip,retryAction.chatId);
        }
      }else{
        await runWorkflow(action.trip,action.chatId);
      }
      setPendingRetry(null);
    }catch(err){
      const failure=err instanceof EdenRequestError?err: new EdenRequestError("Eden couldn’t connect to the travel team. Check your connection and try again. 💚");
      const now=Date.now();
      setClock(now);setRetryAt(now+failure.retrySeconds*1000);
      setError(failure.message);setPendingRetry(retryAction);
      setScreen("chat");setWorkflowRunning(false);
    }finally{setLoading(false);}
  }

  async function sendMessage(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const text=input.trim();
    if(!text||loading||workflowRunning||openingChat||pendingRetry)return;
    const conversation=[...messages,{role:"user" as const,content:text}];
    setMessages(conversation);setInput("");setSuggestions([]);
    await executeRequest({kind:"message",payload:{
      messages:conversation,conversation_id:conversationId,
      budget_review:result&&result.budget?.estimated_total!==undefined?{
        estimated_total:result.budget.estimated_total,
        categories:Object.fromEntries(Object.entries(result.budget.categories||{}).filter(([k]) => k !== "fuel_estimate" || !fuelUnavailable(result.budget))),
        estimated_distance_km:result.budget.estimated_distance_km || null,
        fuel_estimate_status:fuelUnavailable(result.budget)?"unavailable":"estimated",trip_request:lastTripRef.current,
      }:undefined,
    }});
  }

  function retryRequest(){
    if(!pendingRetry||loading||workflowRunning||openingChat||Date.now()<retryAt)return;
    void executeRequest(pendingRetry);
  }

  function editOrDismissRetry(){
    if(!pendingRetry||loading)return;
    if(pendingRetry.kind==="message"){
      const conversation=pendingRetry.payload.messages;
      setInput(conversation[conversation.length-1]?.content||"");
      setMessages(conversation.slice(0,-1));
    }
    setPendingRetry(null);setRetryAt(0);setError("");
    requestAnimationFrame(()=>document.querySelector<HTMLInputElement>(".composer input")?.focus());
  }

  function discussBudget() {
    if (!result) return;
    const currency = result.budget?.currency || "INR";
    const amount = (value: number) => `${currency === "INR" ? "₹" : currency + " "}${value.toLocaleString("en-IN")}`;
    const estimated = amount(Number(result.budget?.estimated_total || 0));
    if (fuelUnavailable(result.budget)) {
      const distance = result.budget.estimated_distance_km;
      setMessages(current => [...current, {role:"assistant", content: distance && distance > 0
        ? `Fuel is not included in the ${estimated} subtotal. 💚 What fuel price per litre should I use? You can also share your vehicle's mileage.`
        : `Fuel is not included in the ${estimated} subtotal because I couldn't get the road distance. 💚 Approximately how many kilometres is the one-way drive? If you know your vehicle's mileage and fuel price per litre, share those too.`}]);
      setInput(""); setSuggestions([]); setChatExpanded(false); setScreen("chat");
      return;
    }
    const food = amount(Number(result.budget?.categories?.food_estimate || 0));
    const miscellaneous = amount(Number(result.budget?.categories?.miscellaneous_estimate || 0));
    setMessages(current => [...current, { role: "assistant", content: `Let’s review the trip estimate together 😊\n\nThe current estimate is ${estimated}, including ${food} for food and ${miscellaneous} for miscellaneous expenses. Tell me which allowance you’d like to adjust, or if you’re open to changing the itinerary. I’ll recalculate after you confirm. 💚` }]);
    setInput(`The current estimate is ${estimated}. Please help me adjust the trip to fit the budget I originally shared, without changing my destination or travel dates unless I agree. 💚`);
    setSuggestions(["Reduce the food allowance", "Adjust miscellaneous expenses", "Show me cheaper itinerary options"]);
    setChatExpanded(false);
    setScreen("chat");
  }

  function startNewChat() {
    if (loading || workflowRunning || openingChat) return;
    setMessages([{ role: "assistant", content: greeting }]);
    lastTripRef.current = null;
    setConversationId(null); setSuggestions([]);
    setInput(""); setError(""); setPendingRetry(null);setRetryAt(0); setEvents([]); setStatuses({}); setResult(null); setScreen("chat");
  }

  async function openConversation(id: string) {
    if(loading || workflowRunning || openingChat) return;
    setOpeningChat(true);setError("");setPanel(null);setScreen("chat");
    try {
      const data=await api("/chat/conversations/"+encodeURIComponent(id),session.access_token);
      setMessages(Array.isArray(data.messages)&&data.messages.length?data.messages:[{role:"assistant",content:greeting}]);
      setConversationId(id);setPendingRetry(null);setRetryAt(0);setSuggestions(Array.isArray(data.suggestions)?data.suggestions:[]);
      setInput("");setEvents([]);setStatuses({});setResult(null);lastTripRef.current=null;
      setSidebar(false);
      if(data.plan_id){
        try{
          const saved=await api("/trips/"+encodeURIComponent(data.plan_id),session.access_token);
          const t=saved.trip, r=saved.result, p=r?.final_plan;
          if(t&&r&&p){
            const restored:TripResult={trip_id:t.id,origin:t.origin,destination:t.destination,start_date:t.start_date,end_date:t.end_date,travelers:t.travelers,vehicle_mode:p.vehicle_mode||data.plan_request?.vehicle_mode||"car",weather:r.weather_data||{},places:p.places||[],itinerary:p.itinerary||[],intercity_route:p.intercity_route,destination_research:p.destination_research,budget:r.budget_data||{},notes:p.notes||[]};
            setResult(restored);lastTripRef.current=data.plan_request||null;
          }
        }catch{setError("Chat restored. Its linked plan is currently unavailable.");}
      }
    }catch(e){setError(e instanceof Error?e.message:"Unable to open conversation.");}
    finally{setOpeningChat(false);}
  }

  const completed = agentNames.filter(name => ["completed", "unavailable"].includes(statuses[name])).length;
  const activeAgent = agentNames.find(name => statuses[name] === "running") ?? "Eden";

  const adminOpen = admin && panel === "admin";
  if (needsProfile) return <main className="profile-onboarding"><TravelProfile session={session} onUpdate={onUpdate} onClose={()=>setLaunching(false)} firstTime onLogout={onLogout}/></main>;
  if (launching) return <LaunchScreen onDone={dismissLaunch} />;

  return (
    <div className={"eden-shell"+(sidebar?" sidebar-open":"")+(!adminOpen&&screen==="chat"?" chat-workspace":"")}>
      {sidebar&&<button className="eden-sidebar-scrim" aria-label="Close navigation" onClick={()=>setSidebar(false)}/>}
      {sidebar&&<aside className="eden-sidebar"><div className="sidebar-head"><h2>eden.</h2><button aria-label="Close sidebar" onClick={()=>setSidebar(false)}>×</button></div><button onClick={()=>{setPanel(null);startNewChat();setSidebar(false);}} disabled={loading||workflowRunning||openingChat}>＋ New journey</button><button onClick={()=>{setPanel(null);setScreen("chat");setSidebar(false);}}>Home</button><button aria-current={panel==="history"?"page":undefined} onClick={()=>{setPanel("history");setSidebar(false);}}>◷ My trips</button><button aria-current={panel==="preferences"?"page":undefined} onClick={()=>{setPanel("preferences");setSidebar(false);}}>⚙ Travel preferences</button>{admin&&<button aria-current={adminOpen?"page":undefined} onClick={()=>{setPanel("admin");setSidebar(false);}}>▦ Admin console</button>}<ChatHistory session={session} activeId={conversationId} onOpen={openConversation} disabled={loading||workflowRunning||openingChat} version={historyVersion}/><div className="eden-sidebar-account"><strong>{session.user.name}</strong><small>{session.user.email}</small><button onClick={onLogout}>Log out</button></div></aside>}
    <main className="eden-app">
      <header className="topbar"><div className="topbar-start"><button className="quiet-button menu-toggle" aria-label="Toggle sidebar" aria-expanded={sidebar} onClick={()=>setSidebar(v=>!v)}>☰</button>
        <a className="brand" href="#" onClick={event => { event.preventDefault(); setPanel(null); setScreen("chat"); }}><span className="brand-symbol">e</span> eden<span className="brand-dot">.</span></a></div>
        <div className="topbar-actions">{result && !workflowRunning && <button className="quiet-button eden-download" onClick={() => downloadPlan(result)}>↓ Download plan</button>}<button className="quiet-button" onClick={()=>{setPanel(null);startNewChat();}} disabled={loading || workflowRunning || openingChat}>＋ New journey</button></div>
      </header>
      {panel&&panel!=="admin"&&<div className="eden-panel-overlay"><button className="quiet-button" onClick={()=>setPanel(null)}>Close</button>{panel==="preferences"?<TravelProfile session={session} onUpdate={onUpdate} onClose={()=>setPanel(null)}/>:<TripHistory session={session}/>}</div>}
      {adminOpen ? <AdminDashboard session={session} onClose={()=>setPanel(null)}/> : <>
      <nav aria-label="Journey pages" className="workspace-nav">
        {(["chat", "workflow", "plan"] as const).filter(page=>page==="chat" || (page==="workflow" ? admin&&(events.length>0||workflowRunning) : !!result)).map(page => <button key={page} type="button" className={screen === page ? "eden-nav-icon active" : "eden-nav-icon"} aria-current={screen === page ? "page" : undefined} disabled={page === "workflow" ? !events.length && !workflowRunning && !result : page === "plan" ? !result || workflowRunning : false} onClick={() => {setPanel(null);setScreen(page);}}><svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" aria-hidden="true">{page === "chat" ? <path d="M4 4h16v12H9l-5 4z M8 8h8 M8 12h6"/> : page === "workflow" ? <path d="M9 3h6v6H9z M3 15h6v6H3z M15 15h6v6h-6z M12 9v3H6v3 M12 12h6v3"/> : <path d="M3 5l6-2 6 2 6-2v16l-6 2-6-2-6 2z M9 3v16 M15 5v16"/>}</svg><span>{page === "chat" ? "Chat" : page === "workflow" ? "Agents" : "Itinerary"}</span></button>)}
      </nav>

      {screen === "chat" && <section className={`chat-screen${chatExpanded ? " chat-expanded" : ""}`}>
        <section className="conversation-card">
          <div className="conversation-head"><div className="eden-face"><span>e</span><i /></div><div><strong>Eden</strong><small>Personal travel coordinator</small></div><div className="chat-head-tools"><button type="button" className="quiet-button" onClick={()=>setSidebar(true)}>◷ Chats</button><button type="button" className="expand-chat-button" onClick={() => setChatExpanded(value => !value)} aria-pressed={chatExpanded}>{chatExpanded ? "↙ Compact" : "⛶ Expand"}</button></div></div>
          <div className="conversation-history" aria-live="polite">
            {!conversationId&&messages.length===1&&<div className="chat-welcome"><div className="welcome-image" aria-hidden="true"/><div><h1>Where to next, {session.user.name.split(" ")[0]}?</h1><p>Let’s plan a journey that feels like you.</p></div></div>}
            {openingChat&&<p className="chat-opening" role="status">Opening your conversation…</p>}
            {messages.map((message, index) => <article className={`bubble-row ${message.role}`} key={index}>
              {message.role === "assistant" && <div className="bubble-avatar">e</div>}
              <div className="bubble"><small>{message.role === "assistant" ? "EDEN" : "YOU"}</small><p>{message.content}</p></div>
            </article>)}
            {messages.length===1&&!openingChat&&!loading&&<div className="chat-starters">{["Plan a weekend getaway","Find places along my route","Plan a budget-friendly bike trip"].map(prompt=><button key={prompt} type="button" onClick={()=>{setInput(prompt);document.querySelector<HTMLInputElement>(".composer input")?.focus();}}>{prompt} <span>↗</span></button>)}</div>}
            {workflowRunning && <article className="bubble-row eden-planning-message" role="status"><div className="bubble-avatar" aria-hidden="true">e</div><div className="bubble"><div className="eden-planning-line"><span className="eden-planning-spinner" aria-hidden="true"/><strong>Planning your trip…</strong></div><p>Finding places, checking weather and working out the costs.</p></div></article>}
            {loading && !workflowRunning && <article className="bubble-row"><div className="bubble-avatar">e</div><div className="bubble"><small>EDEN IS THINKING</small><div className="typing-dots"><i /><i /><i /></div></div></article>}
            <div ref={bottomRef} />
          </div>
          {error && (pendingRetry ? <div className="eden-retry-note" role="status"><div className="eden-retry-icon" aria-hidden="true">🌿</div><div className="eden-retry-content"><strong>{retrySeconds>0?"Taking a little breather":"Let’s try that again"}</strong><p>{error}</p><div className="eden-retry-actions"><button type="button" className="primary-action" disabled={loading||openingChat||retrySeconds>0} onClick={retryRequest}>{retrySeconds>0?`Try again in ${retrySeconds}s`:pendingRetry.kind==="plan"?"↻ Retry plan":"↻ Try again"}</button><button type="button" className="quiet-button" onClick={editOrDismissRetry} disabled={loading}>{pendingRetry.kind==="message"?"Edit message":"Return to chat"}</button></div></div></div> : <p className="error-note">{error}</p>)}
          {suggestions.length > 0 && !workflowRunning && !pendingRetry && <div className="chat-suggestions" aria-label="Suggested replies"><span className="suggestions-label">A FEW IDEAS</span><div className="suggestion-list">{suggestions.map((choice, index) => <button type="button" key={index} disabled={loading} onClick={() => { setInput(choice); requestAnimationFrame(() => document.querySelector<HTMLInputElement>('.composer input')?.focus()); }}>{choice}</button>)}</div></div>}
          <form className="composer" onSubmit={sendMessage}><input value={input} onChange={event => setInput(event.target.value)} placeholder="Tell Eden what you have in mind…" aria-label="Message Eden" disabled={loading||openingChat||workflowRunning||!!pendingRetry} /><button type="submit" disabled={loading || openingChat || workflowRunning || !!pendingRetry || !input.trim()} aria-label="Send message">Send <span>↗</span></button></form>
          <p className="conversation-hint">Your chats are saved to your account. Estimates and travel information may need verification.</p>
        </section>
      </section>}

      {admin && screen === "workflow" && <section className="workflow-screen">
        <div className="workflow-title"><div className="eyebrow"><span>✳</span> YOUR TRIP IS TAKING SHAPE</div><h1>Eden is on<br /><em>the journey.</em></h1><p>Your coordinator is bringing the specialist agents together. Watch their collaboration unfold below.</p></div>
        <div className="journey-stage">
          <div className="stage-sky"><span className="stage-cloud cloud-a">☁</span><span className="stage-cloud cloud-b">☁</span><span className="stage-star">✦</span><div className="stage-sun">✳</div><div className="stage-hill stage-hill-a" /><div className="stage-hill stage-hill-b" /><div className="stage-path" />
            <div className="mascot eden-mascot"><div className="mascot-head"><i /><i /><b>⌣</b></div><div className="mascot-body">e</div><span className="mascot-name">EDEN</span></div>
            <div className="agent-orbit orbit-weather"><div className="agent-character">☀</div><span>WEATHER</span></div>
            <div className="agent-orbit orbit-destination"><div className="agent-character">📍</div><span>DESTINATION</span></div><div className="agent-orbit orbit-places"><div className="agent-character">⌖</div><span>PLACES</span></div>
            <div className="agent-orbit orbit-budget"><div className="agent-character">₹</div><span>BUDGET</span></div>
            <div className="orbit-line line-one" /><div className="orbit-line line-two" /><div className="orbit-line line-three" />
          </div>
          <div className="stage-caption"><span className="pulse-dot" /> {workflowRunning ? `Eden is coordinating · ${activeAgent}` : "Bringing everything together"} <strong>{completed}/5 agents finished</strong></div>
        </div>
        <div className="workflow-layout">
          <section className="agent-board"><div className="board-heading"><div><span className="eyebrow">THE PEOPLE BEHIND YOUR PLAN</span><h2>Meet the team</h2></div><span className="live-pill"><i /> LIVE</span></div>
            {agentNames.map((name, index) => <div className={`agent-line ${statuses[name] || "waiting"}`} key={name}><div className="agent-icon">{["✳", "☀", "📍", "⌖", "₹"][index]}</div><div className="agent-info"><strong>{name}</strong><small>{statuses[name] === "running" ? "Working on your request…" : statuses[name] === "completed" ? "Task completed and reported to Eden" : statuses[name] === "unavailable" ? "Live data unavailable; Eden continued" : "Waiting for Eden’s request"}</small></div><span className="agent-state">{statuses[name] === "completed" ? "✓ DONE" : statuses[name] === "unavailable" ? "LIMITED" : statuses[name] === "running" ? "WORKING" : "QUEUED"}</span></div>)}
          </section>
          <section className="message-board"><div className="board-heading"><div><span className="eyebrow">LIVE AGENT CONVERSATION</span><h2>Behind the scenes</h2></div><span className="message-count">{events.length} updates</span></div>
            <div className="message-feed">{events.length === 0 && <p className="feed-empty">Eden is preparing the first delegation…</p>}
              {events.map(item => item.type === "message" ? <article className="agent-message" key={item.id}><div className="message-route"><strong>{item.from}</strong><span>→</span><strong>{item.to}</strong><small>{item.kind === "request" ? "REQUEST" : item.kind === "delegation" ? "COORDINATION" : "RESPONSE"}</small></div><p>{item.content}</p></article> : <div className="event-line" key={item.id}><span>{item.status === "completed" ? "✓" : item.status === "unavailable" ? "!" : "◌"}</span><strong>{item.label}</strong><small>{item.status}</small></div>)}
              <div ref={feedBottomRef} />
            </div>
          </section>
        </div>
        <div className="workflow-footer"><span>✦ Eden is doing the planning. You can sit back and enjoy the anticipation.</span><span className="progress-track"><i style={{ width: `${completed * 20}%` }} /></span></div>
      </section>}

      {screen === "plan" && result && <section className="plan-screen">
        <div className="plan-hero"><div className="eyebrow"><span>✳</span> MADE WITH CARE, BY EDEN</div><h1>Your next<br /><em>great escape.</em></h1><p>A journey from {result.origin} to {result.destination}, thoughtfully put together by your AI travel team.</p><div className="plan-hero-meta"><span>◷ {dateLabel(result.start_date)} – {dateLabel(result.end_date)}</span><span>♙ {result.travelers} traveller(s)</span><span>{result.vehicle_mode === "motorcycle" ? "🏍️" : "🚗"} {result.vehicle_mode}</span></div><div className="plan-illustration"><span className="plan-sun">☼</span><div className="plan-mountain m-one" /><div className="plan-mountain m-two" /><div className="plan-road" /><span className="plan-car">{result.vehicle_mode === "motorcycle" ? "🏍️" : "🚙"}</span></div></div>
        <div className="plan-content"><div className="plan-section-heading"><div><span className="eyebrow">THE ADVENTURE, DAY BY DAY</span><h2>Your itinerary</h2></div><span className="plan-reference">TRIP · {result.trip_id.slice(0, 8).toUpperCase()}</span></div>
          <div className="itinerary-list">{result.itinerary?.map((day, index) => <article className="day-card" key={day.day_number}><div className="day-number"><small>DAY</small><strong>{String(day.day_number).padStart(2, "0")}</strong><span>{index === 0 ? "✳" : "✦"}</span></div><div className="day-details"><h3>{day.theme || `Discover ${result.destination}`}</h3><div className="activity-list">{!day.activities?.length && <p className="muted">No sourced attractions available for this day. Try refining your destination with Eden.</p>}{day.activities?.map((activity, activityIndex) => <div className="activity" key={activityIndex}><span className="activity-time">{activity.time || ["Morning", "Afternoon", "Evening"][activityIndex] || "Explore"}</span><div><strong>{activity.place || "Explore nearby"}</strong>{result.places?.find(p => p.name === activity.place && p.verification === "web_suggestion") && <small className="web-suggestion-label">Web suggestion · location not verified</small>}<p>{activity.activity || "Enjoy your time and discover the destination."}</p></div></div>)}</div></div></article>)}</div>
          {Boolean(result.destination_research?.route_stops?.length) && <section className="insight-card route-stop-card">
            <h3>Discover along the way</h3>
            <p>Mapped landmarks near your outbound road. These are optional; travel time and detours vary.</p>
            <div className="route-stop-grid">{result.destination_research?.route_stops?.map(stop => <article className="route-stop-item" key={stop.name}>
              <span className="route-stop-icon">{stop.category === "place_of_worship" ? "🛕" : stop.category === "museum" ? "🏛️" : "📍"}</span>
              <div><strong>{stop.name}</strong><small>{stop.distance_from_route_km.toLocaleString("en-IN")} km from mapped route · {Math.round(stop.route_progress * 100)}% into journey</small>
              {result.intercity_route?.outbound_stops?.includes(stop.name) && <span className="route-stop-selected">Included on outbound day</span>}</div>
            </article>)}</div>
          </section>}
          {result.destination_research?.web_research?.status === "grounded" && <section className="insight-card live-research-card">
            <h3>Live travel research</h3><p>Source-linked findings checked {dateLabel(result.destination_research.web_research.checked_on)}. Prices and opening hours can change.</p>
            <div className="research-source-links">{result.destination_research.web_research.sources?.filter(source => source.url.startsWith("https://")).map((source, index) => <a key={`${source.url}-${index}`} href={source.url} target="_blank" rel="noopener noreferrer">{source.title} ↗</a>)}</div>
          </section>}
          {result.destination_research?.web_research?.status === "unavailable" && <p className="budget-research-note">Live web research unavailable; existing map data and indicative estimates used.</p>}
          <div className="plan-bottom-grid"><section className="insight-card weather-card"><span className="eyebrow">A LITTLE WEATHER CHECK</span><h3>Weather outlook</h3><p>{result.weather?.city || result.destination}</p>{result.weather?.forecast?.length ? result.weather.forecast.map((day: any) => <div className="weather-row" key={day.date}><span>{dateLabel(day.date)}</span><strong>{day.temperature_max_c}° / {day.temperature_min_c}°C</strong></div>) : <p className="muted">Forecast data is currently unavailable for these dates.</p>}</section>
            <section className="insight-card budget-card"><span className="eyebrow">SPEND SMART, TRAVEL HAPPY</span><h3>Budget snapshot</h3><div className="budget-total">₹{Number(result.budget?.estimated_total || 0).toLocaleString("en-IN")}</div><p>{fuelUnavailable(result.budget) ? "Known expenses subtotal (fuel not included)" : "Estimated trip cost"} · {result.budget?.currency || "INR"}</p><span className={result.budget?.within_budget && !fuelUnavailable(result.budget) && !result.budget?.partial_estimate && result.budget?.destination_research_summary?.status !== "unavailable" ? "budget-status good" : "budget-status"}>{result.budget?.within_budget ? (fuelUnavailable(result.budget) ? "Partial estimate · fuel not included" : (result.budget?.partial_estimate || result.budget?.destination_research_summary?.status === "unavailable") ? "Partial estimate · some costs unknown" : "Within your budget") : "Over the planned budget"}</span>{<p className="budget-distance">{distanceDescription(result.budget)} · {result.vehicle_mode === "motorcycle" ? "🏍️ Motorcycle" : "🚗 Car"}</p>}{result.budget?.categories && <div className="budget-breakdown">{Object.entries(displayCategories(result.budget)).map(([key, amount]) => <div className="budget-breakdown-row" key={key}><span>{({ food_estimate: "Food", fuel_estimate: "Fuel", activities_estimate: "Activities", miscellaneous_estimate: "Miscellaneous", accommodation_estimate: "Accommodation" } as Record<string, string>)[key] || key.replace(/_/g, " ")}</span><strong>{amount === null ? "Not estimated" : `₹${amount.toLocaleString("en-IN")}`}</strong></div>)}</div>}{result.budget.breakdown?.length ? <div className="budget-explanation"><h4>How Eden calculated this estimate</h4>{result.budget.breakdown.map(item => <div className="budget-explanation-row" key={item.category}><strong>{item.category} · {item.amount === null || (item.category === "Fuel" && fuelUnavailable(result.budget)) ? "Not estimated" : `₹${item.amount.toLocaleString("en-IN")}`}</strong><p>{item.explanation}</p></div>)}</div> : null}{result.budget.destination_research_summary && <p className="budget-research-note">📍 {result.budget.destination_research_summary.status === "unavailable" ? "Live destination research unavailable; ticket prices not verified." : `Destination research: ${result.budget.destination_research_summary.places_found || 0} places found; fee information available for ${result.budget.destination_research_summary.places_with_fee_information || 0}.`}</p>}<div className="budget-next-step"><p>{fuelUnavailable(result.budget) ? "Add your approximate travel distance or fuel price to complete the fuel estimate." : result.budget?.within_budget ? "Want to spend less or adjust an allowance? We can refine the estimate together. 🤝" : "That’s okay — your journey isn’t locked in. Talk with Eden and we’ll find a better balance together. 🤝"}</p><button type="button" className="budget-discuss-button" onClick={discussBudget}>{fuelUnavailable(result.budget) ? "Add fuel details with Eden" : "Discuss my budget with Eden"} <span>↗</span></button></div>{result.budget?.assumptions?.map(note => <small className="budget-note" key={note}>• {note}</small>)}</section></div>
          {result.notes?.length ? <div className="plan-notes"><strong>A note from Eden</strong>{result.notes.map(note => <p key={note}>{note}</p>)}</div> : null}
          <div className="plan-actions"><button className="primary-action" onClick={startNewChat}>Plan another journey ↗</button>{admin&&events.length>0&&<button className="quiet-button" onClick={() => setScreen("workflow")}>View agent collaboration</button>}</div>
        </div>
      </section>}

      <nav className="journey-prev-next" aria-label="Previous and next journey pages" style={{display:"flex", justifyContent:"space-between", flexWrap:"wrap", gap:12, padding:"20px 5%"}}>
        {screen !== "chat" && <button type="button" className="quiet-button" onClick={() => setScreen(screen === "plan" && admin && events.length ? "workflow" : "chat")}>← Previous</button>}
        {screen !== "plan" && (admin||!!result) && <button type="button" className="primary-action" disabled={screen === "chat" ? !events.length && !workflowRunning && !result : !result || workflowRunning} onClick={() => setScreen(screen === "chat" && admin ? "workflow" : "plan")}>Next →</button>}
      </nav>
      </>}
      <footer className="footer"><a className="brand" href="#" onClick={event => { event.preventDefault(); setScreen("chat"); }}><span className="brand-symbol">e</span> eden<span className="brand-dot">.</span></a><span>GO SOMEWHERE MEANINGFUL.</span><span>YOUR JOURNEY, THOUGHTFULLY PLANNED.</span></footer>
    </main></div>
  );
}
