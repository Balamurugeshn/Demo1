import { authenticatedFetch, sessionRequest } from "./session";
import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";

export type User = {id:string;name:string;email:string;role:string;preferences:Record<string,string>};
export type AuthSession = {access_token:string;user:User};
const base = (import.meta.env.VITE_API_BASE_URL || "http://127.0.0.1:8000").replace(/\/$/, "");
export async function api(path:string, token:string, options:RequestInit = {}) {
  const response = await authenticatedFetch(base + "/api" + path, {...options, headers:{"Content-Type":"application/json",Authorization:"Bearer "+token,...options.headers}});
  const data = await response.json().catch(()=>({}));
  if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Request failed. Please try again.");
  return data;
}
export function LoginPage({onLogin}:{onLogin:(s:AuthSession)=>void}) {
  const [register,setRegister]=useState(false);
  const [error,setError]=useState("");
  const [busy,setBusy]=useState(false);
  const remember=useRef<HTMLInputElement>(null);
  const google=useRef<HTMLDivElement>(null);
  const clientId=import.meta.env.VITE_GOOGLE_CLIENT_ID;
  async function submit(path:string, body:object) {
    setBusy(true);setError("");
    try {
      const session=await sessionRequest(path.slice("/auth/".length), body, remember.current?.checked);
      if (session) onLogin(session);
    }
    catch(e){setError(e instanceof Error?e.message:"Sign-in failed.");}
    finally{setBusy(false);}
  }
  useEffect(()=>{
    if(!clientId)return;
    let active=true;
    const script=document.createElement("script");
    script.src="https://accounts.google.com/gsi/client";script.async=true;
    script.onload=()=>{
      if(!active||!google.current)return;
      const gis=(window as any).google.accounts.id;
      gis.initialize({client_id:clientId,callback:(r:{credential:string})=>{if(active)void submit("/auth/google",{credential:r.credential});}});
      gis.renderButton(google.current,{theme:"outline",size:"large",text:"continue_with"});
    };
    script.onerror=()=>{if(active)setError("Google Sign-In could not load.");};
    document.head.appendChild(script);
    return ()=>{active=false;script.remove();};
  },[clientId]);
  function handle(e:FormEvent<HTMLFormElement>){
    e.preventDefault();const f=new FormData(e.currentTarget);
    void submit(register?"/auth/register":"/auth/login",{email:f.get("email"),password:f.get("password"),...(register?{name:f.get("name")}:{})});
  }
  return <main className="eden-auth"><section><h1>eden.</h1><p>Your next adventure starts here.</p><h2>{register?"Create your account":"Welcome back"}</h2><form onSubmit={handle}>{register&&<label>Name<input name="name" required maxLength={120}/></label>}<label>Email<input name="email" type="email" required autoComplete="email"/></label><label>Password<input name="password" type="password" required minLength={12} maxLength={128} autoComplete={register?"new-password":"current-password"}/></label><label style={{display:"flex",alignItems:"center",gap:8,fontSize:14}}><input style={{width:"auto",height:"auto",margin:0}} type="checkbox" ref={remember} defaultChecked/>Keep me signed in for 7 days</label><button className="primary-action" disabled={busy}>{register?"Create account":"Sign in"}</button></form><div ref={google}/>{!clientId&&<small>Google Sign-In is not configured yet.</small>}<button className="quiet-button" onClick={()=>{setRegister(!register);setError("");}}>{register?"Already registered? Sign in":"New to Eden? Create account"}</button>{error&&<p role="alert">{error}</p>}<small>Trip routes and budgets may be reviewed by authorized administrators for service monitoring.</small></section></main>;
}
export function AccountPanel({session,onUpdate,onClose}:{session:AuthSession;onUpdate:(u:User)=>void;onClose:()=>void}){
 const [error,setError]=useState("");
 async function save(e:FormEvent<HTMLFormElement>){e.preventDefault();const f=new FormData(e.currentTarget);try{onUpdate(await api("/auth/preferences",session.access_token,{method:"PUT",body:JSON.stringify(Object.fromEntries(f))}));onClose();}catch(e){setError(String(e));}}
 return <section className="eden-account-panel"><h2>Travel preferences</h2><form onSubmit={save}><label>Language<select name="language" defaultValue={session.user.preferences.language||"English"}><option>English</option><option>Tamil</option><option>Tanglish</option></select></label><label>Travel style<input name="travel_style" maxLength={500} defaultValue={session.user.preferences.travel_style||""}/></label><label>Interests<input name="interests" maxLength={500} defaultValue={session.user.preferences.interests||""}/></label><button className="primary-action">Save preferences</button></form>{error&&<p role="alert">{error}</p>}</section>;
}
type SavedTrip={id:string;origin:string;destination:string;start_date:string;end_date:string;currency:string;budget:number;travelers:number};
export function TripHistory({session}:{session:AuthSession}){
 const [rows,setRows]=useState<SavedTrip[]>([]);const [error,setError]=useState("");const [busy,setBusy]=useState(true);
 useEffect(()=>{const controller=new AbortController();setBusy(true);setError("");api("/trips",session.access_token,{signal:controller.signal}).then(r=>{if(!controller.signal.aborted)setRows(r);}).catch(e=>{if(!controller.signal.aborted)setError(String(e));}).finally(()=>{if(!controller.signal.aborted)setBusy(false);});return()=>controller.abort();},[session.access_token]);
 return <section className="eden-account-panel"><h2>My trips</h2>{error&&<p role="alert">{error}</p>}{busy?<p role="status">Loading your journeys…</p>:!rows.length&&!error?<p>No trips to display.</p>:rows.map(t=><article key={t.id}><strong>{t.origin} → {t.destination}</strong><p>{t.start_date} – {t.end_date} · {t.travelers} traveler(s)</p><p>Requested budget: {t.currency} {t.budget.toLocaleString("en-IN")}</p></article>)}</section>;
}
