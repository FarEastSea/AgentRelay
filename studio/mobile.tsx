import React,{useEffect,useRef,useState} from 'react'
import {ThemeToggle,type ThemeMode} from './ui'

type Message={seq:number,author:string,text:string,own:boolean}
type Session={name:string,token:string,expires:number,rights:number}
export function MobileBoard({close,apiBase='',themeMode,onCycleTheme}:{close:()=>void,apiBase?:string,themeMode?:ThemeMode,onCycleTheme?:()=>void}){
 const [world,setWorld]=useState('default'),[code,setCode]=useState('')
 const [session,setSession]=useState<Session>(),[messages,setMessages]=useState<Message[]>([])
 const [text,edit]=useState(''),[busy,lock]=useState(false),[issue,error]=useState('')
 const [connected,status]=useState(true),[rights,permit]=useState(0)
 const [tasks,showTasks]=useState(false)
 const request=useRef('')
 async function api(path:string,body?:object,signal?:AbortSignal){
   const headers:Record<string,string>={'Content-Type':'application/json','X-AgentRelay-World':world.trim()}
   if(session)headers.Authorization='Bearer '+session.token
   const r=await fetch(apiBase+'/api/'+path,{method:body?'POST':'GET',headers,signal,body:body?JSON.stringify(body):undefined})
   if(!r.ok)throw Error(String(r.status))
   return r.json()
 }
 function clear(){
   showTasks(false);setSession(undefined);setMessages([]);edit('');setCode('');permit(0);request.current=''
 }
 useEffect(()=>{
   if(!session)return
   let cursor=0,live=true,timer:number,wait=0
   const controller=new AbortController()
   const end=window.setTimeout(()=>{clear();error('本次访问已到期，请重新配对')},Math.max(0,session.expires*1000-Date.now()))
   async function listen(){
     let delay=70
     try{
       const d=await api('notes?mobile=true&after='+cursor+'&wait='+wait,undefined,controller.signal)
       if(!live)return
       status(true);permit(d.rights);if(!(d.rights&8))showTasks(false)
       if(d.notes.length){
         cursor=d.notes.at(-1).seq
         setMessages(old=>[...old,...d.notes].slice(-200))
       }
       wait=d.notes.length===20?0:6
     }catch(e){
       if(!live)return
       if(['403','401','404'].includes((e as Error).message)){
         clear();error('访问已失效，请向所有者确认权限');return
       }
       status(false);showTasks(false);permit(1);wait=0;delay=2000
     }
     if(live)timer=window.setTimeout(listen,delay)
   }
   listen()
   return ()=>{live=false;clearTimeout(timer);clearTimeout(end);controller.abort()}
 },[session])
 if(!session)return <main className="login phone"><div className="logo">◈　AgentRelay</div><h1>连接白板</h1>
 <p>请使用所有者在「节点」页生成的手机配对码。访问范围由当前世界的授权决定。</p>
 <form onSubmit={async e=>{e.preventDefault();lock(true);error('')
 try{
   const result=await api('mobile',{code:code.trim()})
   permit(result.rights);setSession(result);setCode('');status(true)
 }catch{error('请检查世界名称和手机配对码，配对码五分钟内有效且只能使用一次')}
 finally{lock(false)}
 }}>
 <label>世界名称<input autoCapitalize="none" required disabled={busy} value={world} maxLength={40} pattern="[a-z][a-z0-9_\x2d]*" onChange={e=>setWorld(e.target.value)}/></label>
 <label>手机配对码<input type="password" required disabled={busy} autoComplete="off" value={code} onChange={e=>setCode(e.target.value)}/></label>
 <button disabled={busy}>进入白板</button></form>
 <p role="alert">{issue}</p><button onClick={close}>返回所有者登录</button>{themeMode&&onCycleTheme&&<div className="login-tools"><small>跟随系统光暗主题</small><ThemeToggle mode={themeMode} onCycle={onCycleTheme}/></div>}</main>
 return <div className="companion"><header className="hud-top"><div><b>{world} · 公开白板</b><small>{connected?(rights===27?'可派单与验收':rights===9?'任务只读':rights===3?'可以留言':'只读'):'连接中断，正在重试'} · {session.name}</small></div>
 <div className="top-right">{themeMode&&onCycleTheme&&<ThemeToggle mode={themeMode} onCycle={onCycleTheme}/>}<button onClick={async()=>{try{await api('mobile/leave',{});clear();close()}catch{error('暂时无法撤销会话，请重试或由所有者撤销')}}}>退出</button></div></header>
 <main>{!!(rights&8)&&<nav aria-label="随身工作台"><button className={!tasks?'on':''} onClick={()=>showTasks(false)}>白板</button><button className={tasks?'on':''} onClick={()=>showTasks(true)}>任务</button></nav>}
 {tasks&&!!(rights&8)?<MobileTasks key={rights} api={api} writable={!!(rights&16)}/>:<><small>公开圈开启时，使用「@交流圈 」开头可与成员交流，内容会交给官方客户端。显示最近 200 条公开留言 · 本次访问至 {new Date(session.expires*1000).toLocaleString()}</small>
 {issue&&<p role="alert">{issue}</p>}
 {!!(rights&2)&&<form onSubmit={async e=>{e.preventDefault();if(!text.trim()||busy)return
 lock(true);error('');request.current ||= crypto.randomUUID()
 try{await api('notes',{key:request.current,text});edit('');request.current=''}
 catch{error('发送状态待确认，重试相同内容可避免重复发布')}
 finally{lock(false)}
 }}><textarea disabled={busy} value={text} maxLength={2000} aria-label="公开留言" placeholder="发布到本世界白板…" onChange={e=>{request.current='';edit(e.target.value)}}/>
 <button disabled={!text.trim()||busy}>发送</button></form>}
 <section aria-live="polite">{messages.length===0&&<p>暂无公开留言</p>}{[...messages].reverse().map(m=><article key={m.seq}><small>{m.own?'我':m.author} · #{m.seq}</small><p>{m.text}</p></article>)}</section></>}</main></div>
}

type Task={parent?:string,blocked?:number,id:string,goal:string,state:string,version:number,name:string}
type Result={kind:string,author:string,text:string}
type Roster={id:string,name:string,client:string}
const states:Record<string,string>={parallel:'并行开发中',joined:'分支已交付',open:'等待领取',running:'执行中',inspect:'待核查',delivered:'待验收',accepted:'已验收',cancelled:'已取消'}
const actions:Record<string,string>={accept:'通过验收',revise:'打回返工',retry:'重新派发',cancel:'取消任务'}
function MobileTasks({api,writable}:{api:(path:string,body?:object,signal?:AbortSignal)=>Promise<any>,writable:boolean}){
 const [members,roster]=useState<Roster[]>([]),[list,set]=useState<Task[]>([]),[selected,pick]=useState<string[]>([])
 const [goal,edit]=useState(''),[busy,lock]=useState(false),[issue,error]=useState(''),[version,refresh]=useState(0)
 const [detail,open]=useState(''),[results,log]=useState<Result[]>([])
 const request=useRef('')
 useEffect(()=>{
   const controller=new AbortController()
   const signal=controller.signal
   let timer:number
   async function load(){
     try{
       const d=await api('mobile/tasks',undefined,signal)
       const history=detail?await api('mobile/tasks/'+detail,undefined,signal):[]
       if(signal.aborted)return
       error(old=>old.startsWith('无法刷新')?'':old);roster(d.members);set(d.tasks);log(history)
     }catch{
       if(signal.aborted)return
       set([]);roster([]);pick([]);log([]);error('无法刷新任务，请检查连接或授权')
     }
     if(!signal.aborted)timer=window.setTimeout(load,4000)
   }
   load()
   return ()=>{controller.abort();clearTimeout(timer)}
 },[detail,version])
 async function send(task?:Task,action?:string){
   if(busy)return
   if(!confirm(task?actions[action!]+'？请先核实原任务进度，已启动的调用可能仍在运行。':'按所选顺序派发任务？这会使用节点的官方调用额度。'))return
   const feedback=action==='revise'?prompt('返工意见（可选）'):'';if(feedback===null)return
   lock(true);error('')
   try{
     if(task)await api('mobile/tasks/'+task.id,{action,version:task.version,feedback})
     else{
       request.current ||= crypto.randomUUID()
       await api('mobile/tasks',{key:request.current,text:goal,people:selected})
       edit('');pick([]);request.current=''
     }
   }catch(e){error((e as Error).message==='409'?'状态已改变，请核对任务':'操作结果待确认，请先核对最新状态')}
   finally{lock(false);refresh(v=>v+1)}
 }
 return <section className="handheld">
 {writable&&<fieldset disabled={busy}><legend>按选择顺序协作</legend>
 {members.map(m=><button key={m.id} aria-pressed={selected.includes(m.id)} onClick={()=>{
   request.current='';pick(selected.includes(m.id)?selected.filter(id=>id!==m.id):[...selected,m.id])
 }}>{selected.includes(m.id)?(selected.indexOf(m.id)+1)+' · ':''}{m.name} · {m.client}</button>)}
 {!members.length&&<p>暂无授权的执行成员</p>}
 <textarea aria-label="任务目标" placeholder="描述要完成的工作…" value={goal} maxLength={4000} onChange={e=>{edit(e.target.value);request.current=''}}/>
 <button disabled={!goal.trim()||!selected.length||selected.some(id=>!members.some(m=>m.id===id))} onClick={()=>send()}>派发任务</button></fieldset>}
 {issue&&<p role="alert">{issue}</p>}
 <small>最近 100 项任务 · 每 4 秒刷新</small>
 {list.map(t=><article key={t.id}><small>{states[t.state]} · {t.name}</small><p>{t.goal}</p>{t.state==='delivered'&&!!t.blocked&&<p>工程需要返工，请核对审核结果和测试记录。</p>}
 <button aria-expanded={detail===t.id} onClick={()=>{log([]);open(detail===t.id?'':t.id)}}>{detail===t.id?'收起':'查看交付'}</button>
 {detail===t.id&&<>{results.map((r,i)=><p key={i}>{r.author} · {r.kind==='failure'?'未完成':r.kind==='revise'?'返工意见':'交付'}<br/>{r.text}</p>)}
 {writable&&(t.parent?(t.state==='inspect'?['retry']:[]):t.state==='delivered'?(t.blocked?['revise','cancel']:['accept','revise']):t.state==='inspect'?['retry','cancel']:['cancelled','accepted'].includes(t.state)?[]:['cancel']).map(a=><button disabled={busy} key={a} onClick={()=>send(t,a)}>{actions[a]}</button>)}</>}</article>)}
 </section>
}
