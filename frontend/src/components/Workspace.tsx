"use client";

import Link from "next/link";
import {useEffect, useState, FormEvent} from "react";
import {apiRequest as api, clearAuthSession, getStoredToken, saveAuthSession} from "@/lib/auth-client";

type Membership = {business_name:string; business_id:string; role:string};
type Me = {user:{email:string}; active_workspace:Membership|null; memberships:Membership[]};
type Client = {id:string; name:string; status:string; [key:string]:string};
type Note = {id:string; channel:string; content:string; occurred_at:string; hindsight_status:string};
type Task = {id:string; title:string; due_date:string; status:string};
type Evidence = {text:string; id:string; interaction_id?:string; document_id?:string; occurred_at?:string; due_date?:string};
type Reply = {query:string;answer:string;evidence:Evidence[]};
type Activity = {
  interactions:Note[]; commitments:Task[];
  documents:{id:string; file_name:string; extraction_status:string; extracted_text:string}[];
  ai_sessions:{id:string;title:string;messages:Reply[]}[];
};
type Audit = {id:string;operation:string;status:string;created_at:string};
const date = (value?:string) => value ? new Date(value).toLocaleString() : "";
const request = (body:unknown,method="POST") => ({method,body:body instanceof FormData?body:JSON.stringify(body)});
const fields = ["name","company_name","email","phone","industry","notes"];
function EvidenceList({items}:{items:Evidence[]}){
  return <ol>{items.map((r,i)=><li key={i} className="mt-3 border-l-2 border-teal-500 pl-3">
    [{i+1}] {r.text}<small>{date(r.occurred_at || r.due_date)} · {r.interaction_id||r.document_id||r.id}</small>
  </li>)}</ol>
}

export default function Workspace({section}:{section:string}){
  const [me,setMe]=useState<Me>();
  const [clients,setClients]=useState<Client[]>([]);
  const [id,select]=useState("");
  const [search,filter]=useState("");
  const [status,setStatus]=useState("");
  const [error,fail]=useState("");
  const [busy,setBusy]=useState(false);
  useEffect(()=>{
    if(!getStoredToken()){fail("Sign in to open your workspace.");return}
    api<Me>("/auth/me").then(async user=>{
      setMe(user);
      if(section==="Settings"||!user.active_workspace)return;
      const rows=await api<Client[]>("/clients");
      setClients(rows);
      const chosen=new URLSearchParams(location.search).get("client");
      select(rows.find(c=>c.id===chosen)?.id||rows[0]?.id||"");
    }).catch(e=>fail(e.message))
  },[section]);
  const active=me?.active_workspace;
  const staff=active && active.role!=="client";
  const client=clients.find(c=>c.id===id);
  const shown=clients.filter(c=>(!status||c.status===status)&&[c.name,c.company_name,c.email].join(" ").toLowerCase().includes(search.toLowerCase()));
  function changeWorkspace(value:string){
    saveAuthSession(getStoredToken(),value);
    location.assign("/");
  }
  async function submit(e:FormEvent<HTMLFormElement>,path:string){
    e.preventDefault();setBusy(true);fail("");
    const data=Object.fromEntries(Array.from(new FormData(e.currentTarget),([k,v])=>[k,String(v).trim()||null]));
    try{
      const res=await api<{id:string;business_id:string}>(path,request(data,path.startsWith("/clients/")?"PATCH":"POST"));
      if(path.startsWith("/clients"))location.assign("/clients?client="+res.id);
      else changeWorkspace(res.business_id||res.id)
    }catch(e){fail((e as Error).message)}finally{setBusy(false)}
  }
  function profile(c?:Client){
    return <form key={c?.id||"new"} onSubmit={e=>submit(e,c?"/clients/"+c.id:"/clients")}>
      <div className="grid gap-3 sm:grid-cols-2">{fields.map(k=><label key={k}>{k.replace("_"," ")}
      <input name={k} type={k==="email"?"email":"text"} required={k==="name"} defaultValue={c?.[k]||""}/></label>)}</div>
      {c&&<label>Status<select name="status" defaultValue={c.status}><option>active</option><option>inactive</option><option>archived</option></select></label>}
      <button disabled={busy}>{c?"Save profile":"Create client"}</button></form>
  }
  return <div className="workspace">
    <small>{active?active.business_name+" / "+active.role:"ClientMind AI"}</small>
    <h1>{section}</h1>
    {error&&<p role="alert">{error} <Link href="/login">Sign in</Link> · <Link href="/register">Register</Link></p>}
    {!me&&!error&&<p>Opening workspace…</p>}
    {me&&<><div className="flex flex-wrap items-center gap-3">
      <select aria-label="Workspace" value={active?.business_id||""} onChange={e=>changeWorkspace(e.target.value)}>
        {me.memberships.map(m=><option key={m.business_id} value={m.business_id}>{m.business_name}</option>)}
      </select>
      <button onClick={async()=>{try{await api("/auth/logout",{method:"POST"})}catch{window.alert("Local sign-out only. The server could not confirm session revocation.")}finally{clearAuthSession();location.assign("/login")}}}>Sign out</button>
    </div>
    {section==="Settings"?<>
      <article><h2>Account</h2>{me.user.email} · <Link href="/forgot-password">Reset password</Link></article>
      <form onSubmit={e=>submit(e,"/businesses")}><h2>New workspace</h2><input name="name" placeholder="Business name" required minLength={2}/><button disabled={busy}>Create workspace</button></form>
      <form onSubmit={e=>submit(e,"/businesses/invitations/accept")}><h2>Join a workspace</h2><input name="token" placeholder="Invitation token" required/><button disabled={busy}>Accept invitation</button></form>
    </>:<>
      {section==="Overview"&&<article><h2>{clients.length} clients · {clients.filter(c=>c.status==="active").length} active</h2><Link href="/clients">Manage clients</Link></article>}
      {section==="Clients"&&<>
        {staff&&<details><summary>Add client</summary>{profile()}</details>}
        <input placeholder="Search name, company or email" value={search} onChange={e=>filter(e.target.value)}/>
        <select aria-label="Filter status" value={status} onChange={e=>setStatus(e.target.value)}><option value="">All statuses</option><option>active</option><option>inactive</option><option>archived</option></select>
        {shown.map(c=><button key={c.id} aria-pressed={id===c.id} onClick={()=>select(c.id)}>{c.name} · {c.status}</button>)}
        {!shown.length&&<p>No matching clients.</p>}
        {client&&staff&&<details key={id}><summary>Edit {client.name}</summary>{profile(client)}</details>}
      </>}
      {!clients.length&&!error&&<p>No clients in view. <Link href="/clients">Clients</Link> · <Link href="/settings">Workspace settings</Link></p>}
      {client&&<>
        <label>Viewing client<select value={id} onChange={e=>select(e.target.value)}>{clients.map(c=><option key={c.id} value={c.id}>{c.name}</option>)}</select></label>
        <div className="flex flex-wrap gap-4">{(staff?["Interactions","Documents","Commitments","Memory","Assistant"]:["Interactions","Commitments"]).map(x=><Link key={x} href={"/"+x.toLowerCase()+"?client="+id}>{x}</Link>)}</div>
        <ClientPanel key={id} id={id} section={section} staff={!!staff}/>
      </>}
    </>}</>}
  </div>
}

function ClientPanel({id,section,staff}:{id:string;section:string;staff:boolean}){
  const base="/clients/"+id;
  const [page,turn]=useState(0);
  const [summary,setSummary]=useState<{interactions:number;open:number;upcoming:Task[]}>();
  const [activity,set]=useState<Activity>();
  const [busy,lock]=useState(false);
  const [error,fail]=useState("");
  const [notice,notify]=useState("");
  const [audit,log]=useState<Audit[]>([]);
  const [facts,show]=useState<Evidence[]>([]);
  const [answer,reflect]=useState("");
  const [draft,suggest]=useState("");
  const overview=["Overview","Clients"].includes(section);
  const memory=section==="Memory";
  async function load(next=page){
    set(await api<Activity>(base+"/activity?page="+next));
    turn(next);
    if(overview)setSummary(await api(base+"/summary"));
    if(staff&&(memory||overview))log(await api<Audit[]>("/memory/audit?client_id="+id+"&limit=10"));
    if(staff&&memory)show((await api<{items:Evidence[]}>(base+"/memories")).items)
  }
  useEffect(()=>{load().catch(e=>fail(e.message))},[id]);
  async function save(path:string,body:unknown,method="POST",form?:HTMLFormElement){
    lock(true);fail("");notify("");
    try{
      const result=await api<{hindsight_status?:string;answer?:string;results?:Evidence[];supporting_memories?:Evidence[]}>(path,request(body,method));
      if(path.startsWith("/memory/")){
        reflect(result.answer||"");show(result.results||result.supporting_memories||[]);
        log(await api<Audit[]>("/memory/audit?client_id="+id+"&limit=10"));
      }else{
        form?.reset();suggest("");
        notify(result.hindsight_status==="failed"?"Saved. Memory delivery failed. Retry in Interactions.":"Saved");
        await load(0)
      }
    }catch(e){fail((e as Error).message)}finally{lock(false)}
  }
  function send(e:FormEvent<HTMLFormElement>){
    e.preventDefault();
    const form=e.currentTarget, fd=new FormData(form);
    if(section==="Documents")return save(base+"/documents",fd,"POST",form);
    const body:Record<string,unknown>=Object.fromEntries(fd);
    for(const k of ["occurred_at","due_date"])if(k in body)body[k]=body[k]?new Date(String(body[k])).toISOString():null;
    if(memory){
      const mode=body.mode;delete body.mode;
      return save("/memory/"+mode,{...body,client_id:id})
    }
    return save(base+"/"+(section==="Assistant"?"ask":section.toLowerCase()),body,"POST",form)
  }
  const notes=activity?.interactions||[];
  const tasks=activity?.commitments||[];
  const open=summary?.upcoming||[];
  const suggestions=notes.flatMap(n=>n.content.split(/\n|\. /)).filter(t=>/\b(will|must|follow up|send|confirm|call|share|deadline)\b/i.test(t)&&!tasks.some(x=>x.title===t)).slice(0,4);
  return <>
    {error&&<p role="alert">{error}</p>}{notice&&<p role="status">{notice}</p>}
    {!activity&&!error&&<p>Loading activity…</p>}
    {activity&&<fieldset disabled={busy} className="min-w-0">
      {overview&&<div className="grid grid-cols-2 gap-3"><article><small>Total interactions</small><h1>{summary?.interactions??"…"}</h1></article><article><small>Open commitments</small><h1>{summary?.open??"…"}</h1></article></div>}
      {staff&&!overview&&<form onSubmit={send}>
        {section==="Interactions"&&<>
          <label>Interaction type<select name="channel">{["meeting","call","email","conversation","feedback","requirement","decision","preference","correction","notes"].map(x=><option key={x}>{x}</option>)}</select></label>
          <label>When (defaults to now)<input type="datetime-local" name="occurred_at"/></label>
          <textarea name="content" required maxLength={20000} placeholder="What changed? Include decisions and next steps."/>
        </>}
        {section==="Commitments"&&<>
          {suggestions.map((t,i)=><button type="button" key={i} onClick={()=>suggest(t.slice(0,300))}>Suggested · {t.slice(0,85)}</button>)}
          <input name="title" required maxLength={300} placeholder="What did you promise?" value={draft} onChange={e=>suggest(e.target.value)}/>
          <select name="commitment_type"><option>follow_up</option><option>deadline</option><option>promise</option><option>approval</option></select>
          <label>Due date · assigned to you<input type="datetime-local" name="due_date"/></label>
        </>}
        {["Commitments","Interactions"].includes(section)&&<label><input type="checkbox" name="is_shared_with_client" value="true"/> Approve sharing this record in the client portal</label>}
        {section==="Documents"&&<><h2>Extract for review</h2><p>Private · 5 MB · 20,000 characters. Only approved text goes to memory.</p><input type="file" name="file" accept=".pdf,.docx,.txt" required/></>}
        {(memory||section==="Assistant")&&<>
          <select name="mode">{(memory?["recall","reflect"]:["Answer","Email","Proposal","Meeting summary","Message","Status report","Meeting brief"]).map(m=><option key={m}>{m}</option>)}</select>
          <textarea name="query" required maxLength={1800} placeholder="How have their preferences changed since our first meeting?"/>
          <small>Review drafts and evidence before use. Nothing is sent. {section==="Assistant"&&"Follow-ups use your last five exchanges with this client."}</small>
        </>}
        <button>{busy?"Working…":({Documents:"Upload and extract",Interactions:"Save and retain",Commitments:"Add commitment",Assistant:"Generate draft",Memory:"Explore memory"} as Record<string,string>)[section]}</button>
      </form>}
      {!staff&&!overview&& !["Interactions","Commitments"].includes(section)&&<p>Only shared interactions and commitments are available in the client portal.</p>}
      {section==="Documents"&&activity.documents?.map(d=><article key={d.id}><h2>{d.file_name}</h2><small>{d.extraction_status}</small>
        {d.extraction_status==="extracted"?<form onSubmit={e=>{e.preventDefault();save(base+"/documents/"+d.id+"/approve",{content:new FormData(e.currentTarget).get("content")})}}>
          <textarea rows={9} name="content" defaultValue={d.extracted_text} required maxLength={20000}/>
          <label><input type="checkbox" required/> I verified this text and approve retaining it.</label><button>Approve and retain</button>
        </form>:<p>{d.extracted_text}</p>}</article>)}
      {section==="Assistant"&&activity.ai_sessions?.map(a=><article key={a.id}><small>{a.title} · Private history</small>{a.messages.map((m,i)=><div key={i}><h2>{m.query}</h2><p>{m.answer}</p><details><summary>Sources ({m.evidence.length})</summary><EvidenceList items={m.evidence}/></details></div>)}</article>)}
      {memory&&staff&&<article><h2>Memory evidence</h2><p>{answer}</p><EvidenceList items={facts}/>{!facts.length&&<p>No facts to show.</p>}<Link href={"/interactions?client="+id}>Record a correction in Interactions</Link></article>}
      {(overview||section==="Commitments")&&<><h2>{overview?"Upcoming commitments":"Commitment history"}</h2>
        {(overview?open.slice(0,5):tasks).map(t=><article key={t.id}>{t.title}<small>{date(t.due_date)||"No due date"} · {t.status}</small>
          {staff&&!overview&&<select aria-label="Update status" value={t.status} onChange={e=>save(base+"/commitments/"+t.id+"?status="+e.target.value,{},"PATCH")}>{["pending","in_progress","completed","cancelled"].map(x=><option key={x}>{x}</option>)}</select>}</article>)}
        {(!overview||summary)&&!(overview?open:tasks).length&&<p>No commitments here.</p>}</>}
      {(overview||section==="Interactions"||memory)&&<><h2>{memory?"Preferences and corrections":"Interaction timeline"}</h2>
        {!notes.length&&<p>No interactions yet.</p>}
        {notes.filter(n=>!memory||["preference","correction","requirement","decision"].includes(n.channel)).slice(0,overview?5:100).map(n=><article key={n.id}><small>{date(n.occurred_at)} · {n.channel} {n.hindsight_status}</small><p>{n.content}</p>
          {staff&&n.hindsight_status==="failed"&&<button onClick={()=>save(base+"/retry/"+n.id,{})}>Retry memory delivery</button>}</article>)}</>}
      {!overview&&(page>0||Object.values(activity).some(rows=>rows.length===50))&&<div>
        <button disabled={!page} onClick={()=>load(page-1).catch(e=>fail(e.message))}>Newer</button>
        Activity page {page+1}
        <button disabled={!Object.values(activity).some(rows=>rows.length===50)} onClick={()=>load(page+1).catch(e=>fail(e.message))}>Older</button>
      </div>}
      {!!audit.length&&<article><h2>Memory activity</h2>{audit.map(a=><small key={a.id}>{date(a.created_at)} · {a.operation} · {a.status}</small>)}</article>}
    </fieldset>}
  </>
}
