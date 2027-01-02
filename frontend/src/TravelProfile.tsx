import {useState} from "react";
import type {FormEvent} from "react";
import {api} from "./Auth";
import type {AuthSession, User} from "./Auth";

type Field = {key:string; label:string; options?:string[]; placeholder?:string; max?:number};
const steps: {title:string;description:string;fields:Field[]}[] = [
 {title:"How do you like to travel?",description:"Give Eden a starting point for your journeys.",fields:[
  {key:"language",label:"Preferred language",options:["English","Tamil","Tanglish"]},
  {key:"home_city",label:"Usual departure city",placeholder:"e.g. Chennai",max:120},
  {key:"companions",label:"Who do you usually travel with?",options:["Solo","Partner","Family","Friends","Varies"]},
  {key:"transport",label:"Preferred vehicle",options:["Car","Motorcycle","Either"]},
 ]},
 {title:"Make the journey yours",description:"Tell Eden what a great trip looks like to you.",fields:[
  {key:"travel_style",label:"Travel style",options:["Relaxed","Adventure","Spiritual","Nature & scenic","City exploration","Mixed"]},
  {key:"interests",label:"Favorite things to do",placeholder:"Temples, beaches, food trails, hiking…",max:500},
  {key:"budget_style",label:"Usual spending style",options:["Economical","Balanced","Comfort-first","Varies by trip"]},
  {key:"pace",label:"Ideal daily pace",options:["Slow with lots of breaks","Balanced","Explore as much as possible"]},
  {key:"accommodation",label:"Stay preference",options:["Day trips / no stay","Budget hotels","Homestays","Comfortable hotels","Flexible"]},
 ]},
 {title:"Food and comfort",description:"Optional details to help Eden plan more thoughtfully.",fields:[
  {key:"food_preference",label:"Food preference",options:["No preference","Vegetarian","Vegan","Non-vegetarian","Eggetarian","Other / varies"]},
  {key:"allergies",label:"Food allergies or ingredients to avoid",placeholder:"e.g. peanuts, shellfish (optional)",max:300},
  {key:"accessibility",label:"Mobility or accessibility needs",placeholder:"e.g. fewer stairs, frequent rest stops (optional)",max:300},
 ]},
];

export default function TravelProfile({session,onUpdate,onClose,firstTime=false,onLogout}:{session:AuthSession;onUpdate:(user:User)=>void;onClose:()=>void;firstTime?:boolean;onLogout?:()=>void}){
 const [values,setValues]=useState<Record<string,string>>(()=>({language:"English",...session.user.preferences}));
 const [step,setStep]=useState(0);
 const [busy,setBusy]=useState(false);
 const [error,setError]=useState("");
 const current=steps[step];
 function change(key:string,value:string){setValues(v=>({...v,[key]:value}));}
 async function save(skip=false){
  setBusy(true);setError("");
  const payload={...(skip?session.user.preferences:values),profile_setup:skip?"skipped":"completed"};
  try{onUpdate(await api("/auth/preferences",session.access_token,{method:"PUT",body:JSON.stringify(payload)}));onClose();}
  catch(e){setError(e instanceof Error?e.message:"Could not save preferences.");}
  finally{setBusy(false);}
 }
 function advance(e:FormEvent<HTMLFormElement>){
  e.preventDefault();if(step<steps.length-1)setStep(n=>n+1);else void save();
 }
 return <section className={"profile-wizard glass-surface"+(firstTime?" first-profile":"")} aria-label="Travel preferences">
   <header className="profile-heading"><span className="profile-mark" aria-hidden="true">e</span><div><h1>{firstTime?"Let’s get to know you, "+session.user.name.split(" ")[0]+"!":"Travel preferences"}</h1><p>Personalize Eden. You can change these any time.</p></div></header>
   <div className="profile-progress" aria-label={"Step "+(step+1)+" of "+steps.length}>{steps.map((s,i)=><button type="button" key={s.title} disabled={busy||i>step} className={i===step?"active":i<step?"done":""} onClick={()=>setStep(i)} aria-current={i===step?"step":undefined}>{["Travel","Experience","Comfort"][i]}</button>)}</div>
   <form onSubmit={advance}>
    <h2>{current.title}</h2><p className="profile-description">{current.description} All answers are optional.</p>
    <div className="profile-fields">{current.fields.map(field=><label key={field.key}>{field.label}{field.options?<select value={values[field.key]||""} onChange={e=>change(field.key,e.target.value)}><option value="">Not specified</option>{values[field.key]&&!field.options.includes(values[field.key])&&<option>{values[field.key]}</option>}{field.options.map(option=><option key={option}>{option}</option>)}</select>:<input value={values[field.key]||""} placeholder={field.placeholder} maxLength={field.max} onChange={e=>change(field.key,e.target.value)}/>}</label>)}</div>
    {step===2&&<div className="profile-privacy"><label><input type="checkbox" checked={values.share_sensitive==="yes"} onChange={e=>change("share_sensitive",e.target.checked?"yes":"no")}/><span>I choose to save and share my optional allergy and accessibility details with Gemini for planning. Without consent, these two fields are not saved.</span></label><p>Eden cannot verify food safety or accessibility. Confirm ingredients, cross-contact and facilities with venues directly. Your saved planning preferences are used for AI suggestions and are not included in the admin travel overview.</p></div>}
    <p className="profile-description">Saved preferences may be used in AI planning. Trip-specific choices override general preferences.</p>
    {error&&<p role="alert" className="error-note">{error}</p>}
    <div className="profile-actions">{step>0?<button type="button" className="quiet-button" disabled={busy} onClick={()=>setStep(n=>n-1)}>← Back</button>:firstTime?<button type="button" className="quiet-button" disabled={busy} onClick={()=>void save(true)}>Skip for now</button>:<button type="button" className="quiet-button" disabled={busy} onClick={onClose}>Cancel</button>}<button className="primary-action" type="submit" disabled={busy}>{busy?"Saving…":step===steps.length-1?"Save preferences":"Continue →"}</button></div>
   </form>
   {firstTime&&onLogout&&<button type="button" className="quiet-button" disabled={busy} onClick={onLogout}>Sign out</button>}
 </section>;
}
