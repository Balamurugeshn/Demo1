import {useEffect,useState} from "react";
import {api} from "./Auth";
import type {AuthSession} from "./Auth";
type Summary={id:string;title:string;updated_at:string};
export default function ChatHistory({session,activeId,onOpen,disabled,version}:{session:AuthSession;activeId:string|null;onOpen:(id:string)=>void;disabled:boolean;version:number}){
 const [rows,setRows]=useState<Summary[]>([]);const [busy,setBusy]=useState(true);const [error,setError]=useState("");const [retry,setRetry]=useState(0);
 useEffect(()=>{const controller=new AbortController();setBusy(true);setError("");api("/chat/conversations",session.access_token,{signal:controller.signal}).then(data=>{if(!controller.signal.aborted)setRows(Array.isArray(data)?data:[]);}).catch(e=>{if(!controller.signal.aborted)setError(e instanceof Error?e.message:"Could not load chats.");}).finally(()=>{if(!controller.signal.aborted)setBusy(false);});return()=>controller.abort();},[session.access_token,version,retry]);
 return <section className="sidebar-chats"><h3>Recent chats</h3>{busy?<small role="status">Loading…</small>:error?<><small role="alert">{error}</small><button onClick={()=>setRetry(n=>n+1)}>Retry</button></>:!rows.length?<small>Your conversations will appear here.</small>:<div className="sidebar-chat-list">{rows.map(row=><button key={row.id} className={row.id===activeId?"selected":""} aria-current={row.id===activeId?"true":undefined} disabled={disabled} onClick={()=>onOpen(row.id)} title={row.title}><span>{row.title}</span><small>{new Date(row.updated_at).toLocaleDateString("en-IN",{day:"numeric",month:"short"})}</small></button>)}</div>}</section>;
}
