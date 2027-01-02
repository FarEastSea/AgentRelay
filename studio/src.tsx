import React,{useEffect,useRef,useState} from 'react'
import {createRoot} from 'react-dom/client'
import './style.css'
import {SharedForm,SharedResult} from './shared'
import {MobileBoard} from './mobile'
import {WorkshopPanel,socialLabels,type Workshop} from './initiative'
import {useTheme,ThemeToggle,Icon,SystemModal,type UpdateInfo,type ResolvedTheme} from './ui'
import type {WorldMember,WorldTag} from './world'

type AttachMeta={id:string,kind:'image'|'file',name:string,mime:string,size:number}
type AttachDraft={kind:'image'|'file',name:string,mime:string,data:string,preview?:string}
type AskQuestion={question:string,options:string[],multi:boolean}
type Member={id:string,name:string,device:string,client:string,mode?:'collab'|'autonomous'}
type Task={parent?:string,head?:string,blocked?:number,retries?:number,id:string,assigned:string,state:string,goal:string,version:number,question?:AskQuestion}
type Entry={seq:number,kind:string,actor:string,body:{text?:string,id?:string,name?:string,title?:string,action?:string,stage?:string,attachments?:AttachMeta[],options?:string[],multi?:boolean},created:number}
type State={watch?:string,world?:string,studio?:Workshop,members:Member[],tasks:Task[],devices:{id:string,name:string,active:number,seen:number,mobile?:boolean,rights:number,revision:number}[],events:Entry[],local?:{running:boolean,left:number,done?:number,reason:string}}
const palette=['#d97757','#5b8c67','#6e8199','#c4944e','#9b798f']
const labels:Record<string,string>={ask_user:'等待答复',user_answer:'用户答复',awaiting_input:'待答复',agent_mode:'模式切换',members_added:'追加成员',member_removed:'移除成员',device_deleted:'删除设备记录',circle_note:'圈内留言',parallel:'并行开发中',division:'自主分工',merge:'合并',joined:'分支已交付',rejoined:'节点已重新配对',rejoin_issued:'生成重连码',REVISE:'待修正',access:'权限变更',open:'等待领取',running:'执行中',inspect:'待核查',delivered:'待验收',accepted:'已验收',cancelled:'已取消',paired:'节点接入',revoked:'节点撤销',claimed:'领取任务',failure:'交付异常',task:'发起任务',note:'留言',deliver:'提交成果',accept:'验收',revise:'返工',expired:'执行超时',retry:'重新派发',cancel:'取消'}

function AttachThumbs({items,apiBase,token,onZoom}:{items?:AttachMeta[],apiBase:string,token:string,onZoom:(url:string,name:string)=>void}){
  const [urls,setUrls]=useState<Record<string,string>>({})
  useEffect(()=>{
    if(!items?.length)return
    let alive=true
    const made:string[]=[]
    items.filter(a=>a.kind==='image').forEach(a=>{
      fetch(apiBase+'/api/attachments/'+a.id,{headers:{Authorization:'Bearer '+token}})
        .then(r=>r.ok?r.blob():null)
        .then(b=>{
          if(!b||!alive)return
          const u=URL.createObjectURL(b);made.push(u)
          setUrls(old=>({...old,[a.id]:u}))
        }).catch(()=>{})
    })
    return ()=>{alive=false;made.forEach(u=>URL.revokeObjectURL(u))}
  },[items,apiBase,token])
  if(!items?.length)return null
  return <div className="att-row">
    {items.map(a=>a.kind==='image'?(
      urls[a.id]?<img key={a.id} src={urls[a.id]} alt={a.name} className="att-thumb" onClick={()=>onZoom(urls[a.id],a.name)}/>:<span key={a.id} className="att-chip"><Icon.Image/> {a.name}</span>
    ):<span key={a.id} className="att-chip"><Icon.Doc/> {a.name}</span>)}
  </div>
}

function QuestionCard({task,busy,onAnswer}:{task:Task,busy:boolean,onAnswer:(text:string)=>void}){
  const q=task.question
  const [picked,setPicked]=useState<string[]>([])
  const [custom,setCustom]=useState('')
  if(!q)return null
  const toggle=(opt:string)=>setPicked(old=>q.multi?(old.includes(opt)?old.filter(x=>x!==opt):[...old,opt]):[opt])
  const finalText=[...picked,custom.trim()].filter(Boolean).join('；')
  return <div className="ask-card">
    <div className="ask-head"><span className="ask-dot"/><span>需要你确认</span>{q.multi&&<small className="ask-hint">可多选</small>}</div>
    <p className="ask-q">{q.question}</p>
    {q.options.length>0&&<div className="ask-list" role={q.multi?'group':'radiogroup'}>
      {q.options.map((opt,idx)=>{
        const on=picked.includes(opt)
        return <button key={opt} type="button" role={q.multi?'checkbox':'radio'} aria-checked={on} className={'ask-row'+(on?' on':'')} onClick={()=>toggle(opt)}>
          <span className={'ask-indicator'+(q.multi?' square':'')+(on?' on':'')}/>
          <span className="ask-idx">{idx+1}</span>
          <span className="ask-label">{opt}</span>
        </button>
      })}
    </div>}
    <div className="ask-other">
      <input className="ask-input" placeholder={q.options.length?'其他 / 补充说明（可选）':'输入你的答复…'} value={custom} onChange={e=>setCustom(e.target.value)}/>
      <button type="button" className="ask-send" disabled={busy||!finalText} onClick={()=>onAnswer(finalText)}>提交答复 →</button>
    </div>
  </div>
}

function Room({people,select,theme,focusId}:{people:WorldMember[],select:(id:string)=>void,theme:ResolvedTheme,focusId:string}){
 const canvas=useRef<HTMLCanvasElement>(null)
 const world=useRef<ReturnType<typeof import('./world').createWorld>|null>(null)
 const [failed,setFailed]=useState(false)
 const [tags,setTags]=useState<WorldTag[]>([])
 const last=useRef(people);last.current=people
 const themeRef=useRef(theme);themeRef.current=theme
 useEffect(()=>{
   let alive=true
   import('./world').then(({createWorld})=>{
     if(alive&&canvas.current){
       world.current=createWorld(canvas.current,select,{theme:themeRef.current,onTags:setTags})
       world.current.update(last.current)
     }
   }).catch(()=>setFailed(true))
   return ()=>{alive=false;world.current?.close()}
 },[])
 useEffect(()=>world.current?.update(people),[people])
 useEffect(()=>world.current?.setTheme(theme),[theme])
 useEffect(()=>{if(focusId)world.current?.focusMember(focusId)},[focusId])
 return (
   <div className="room">
     <canvas ref={canvas} aria-label="工作室，拖动环视，点选成员"/>
     {!failed&&<div className="world-overlay" aria-hidden="true">
       {tags.map(t=>(
         <div key={t.key} className={'world-tag'+(t.selected?' selected':'')+(t.pin?' pin-tag':'')} style={{left:t.x,top:t.y}}>
           {!t.pin&&<span className={'dot'+(t.active?' live':'')}/>}
           {t.text}
         </div>
       ))}
     </div>}
     <small>{failed?'图形不可用，仍可使用工作台':'01　/　共享办公室　·　拖动环视 · 点选聚焦'}</small>
   </div>
 )
}

const nodeGrants:[[number,string],...[number,string][]]=[[7,'正常启用（协作与白板）'],[0,'暂停权限']]
const mobileGrants:[[number,string],...[number,string][]]=[[1,'仅看白板'],[3,'白板留言'],[9,'白板 + 看任务'],[27,'完整控制（留言/派单/验收）'],[0,'暂停所有权限']]
const mobileTiers:Array<[number,string,string]>=[
  [1,'仅看白板','只查看本世界公开留言'],
  [3,'白板留言','查看并发布公开留言'],
  [9,'白板 + 看任务','额外查看任务与交付记录'],
  [27,'完整控制','留言、派单、验收与返工'],
]
function permBadges(rights:number,mobile?:boolean){
  if(!rights)return ['已暂停']
  const out:string[]=[]
  if(rights&1)out.push('看白板')
  if(rights&2)out.push('发留言')
  if(!mobile&&(rights&4))out.push('执行任务')
  if(mobile&&(rights&8))out.push('看任务')
  if(mobile&&(rights&16))out.push('派单验收')
  return out
}
type RemoteInfo={paired:boolean,url:string,urls?:string[],preferred?:string,world:string,worlds?:string[],members:Record<string,string>,running:boolean,done:number,projects:boolean,reason:string}

function App(){
 const [phone,setPhone]=useState(false)
 const [apiBase,setApiBase]=useState('')
 const [session,open]=useState({name:'default',secret:'',root:''})
 const themeState=useTheme()
 if(phone)return <MobileBoard close={()=>setPhone(false)} apiBase={apiBase} themeMode={themeState.mode} onCycleTheme={themeState.cycle}/>
 return <Workspace phone={()=>setPhone(true)} key={session.name} session={session} open={open} apiBase={apiBase} setApiBase={setApiBase} themeState={themeState}/>
}

function Workspace({session,open,phone,apiBase,setApiBase,themeState}:{phone:()=>void,session:{name:string,secret:string,root:string},open:(s:typeof session)=>void,apiBase:string,setApiBase:(u:string)=>void,themeState:ReturnType<typeof useTheme>}){
 const [token,setToken]=useState(session.secret),[key,setKey]=useState(''),[issue,error]=useState('')
 const isTauri='__TAURI_INTERNALS__' in window
 const [tauriReady,setTauriReady]=useState(!isTauri||Boolean(apiBase))

 const enterLocalTauri=async()=>{
   const internals=(window as any).__TAURI_INTERNALS__
   if(!internals?.invoke)return
   sessionStorage.removeItem('ar_signed_out')
   error('')
   const info=await internals.invoke('get_session') as {ready:boolean,url:string,token:string,error:string}
   if(info?.ready&&info.url&&info.token){
     setApiBase(info.url)
     setToken(info.token)
     open({name:'default',root:info.token,secret:info.token})
   }else if(info?.error){
     error(info.error)
   }
 }

 const signOut=()=>{
   try{sessionStorage.setItem('ar_signed_out','1')}catch{}
   setToken('')
   setKey('')
   open({name:'default',secret:'',root:''})
   set({members:[],events:[],tasks:[],devices:[]})
   seq.current=0
   pair('')
   error('')
   setSysOpen(false)
 }

 useEffect(()=>{
   const internals=(window as any).__TAURI_INTERNALS__
   if(!internals?.invoke||(apiBase&&token)){setTauriReady(true);return}
   const signedOut=(()=>{try{return sessionStorage.getItem('ar_signed_out')==='1'}catch{return false}})()
   internals.invoke('get_session').then((info:{ready:boolean,url:string,token:string,error:string})=>{
     if(info?.ready&&info.url){
       setApiBase(info.url)
       if(!signedOut&&info.token){
         setToken(info.token)
         if(!session.root)open({...session,root:info.token,secret:info.token})
       }
     }else if(info?.error){
       error(info.error)
     }
   }).catch(()=>{}).finally(()=>setTauriReady(true))
 },[])
 const [data,set]=useState<State>({members:[],events:[],tasks:[],devices:[]})
 const [scene,display]=useState(!matchMedia('(prefers-reduced-motion: reduce)').matches)
 const [workFiles,allowFiles]=useState(false)
 const [sharing,share]=useState(false)
 const [tab,show]=useState(0),[draft,write]=useState(''),[names,choose]=useState<string[]>([])
 const [code,pair]=useState(''),[pairKind,setPairKind]=useState<'node'|'mobile'>('node'),[pairTarget,setPairTarget]=useState(''),[copied,setCopied]=useState(''),[busy,lock]=useState(false)
 const [worlds,list]=useState<string[]>([])
 const [pairMode,setPairMode]=useState<'node'|'mobile'>('node')
 const [mobileGrant,setMobileGrant]=useState(1)
 const [remoteInfo,setRemoteInfo]=useState<RemoteInfo|null>(null)
 const [rUrl,setRUrl]=useState('')
 const [rCode,setRCode]=useState('')
 const [altUrl,setAltUrl]=useState('')
 const [addName,setAddName]=useState('')
 const [addClient,setAddClient]=useState('codex')
 const [devAddName,setDevAddName]=useState<Record<string,string>>({})
 const [devAddClient,setDevAddClient]=useState<Record<string,string>>({})
 const [rProjects,setRProjects]=useState(false)
 const [localPending,setLocalPending]=useState<''|'starting'|'stopping'>('')
 const [attachments,setAttachments]=useState<AttachDraft[]>([])
 const [dragOver,setDragOver]=useState(false)
 const [lightbox,setLightbox]=useState<{url:string,name:string}|null>(null)
 const filePickRef=useRef<HTMLInputElement>(null)

 async function addFiles(list:File[]){
   const next:AttachDraft[]=[]
   for(const f of list){
     if(attachments.length+next.length>=6){error('最多添加 6 个附件');break}
     if(f.type.startsWith('image/')){
       if(!['image/png','image/jpeg','image/webp','image/gif'].includes(f.type)){error('仅支持 PNG/JPEG/WebP/GIF 图片');continue}
       if(f.size>2*1024*1024){error('单张图片须小于 2 MiB');continue}
       const dataUrl=await new Promise<string>((res,rej)=>{const r=new FileReader();r.onload=()=>res(String(r.result||''));r.onerror=rej;r.readAsDataURL(f)})
       next.push({kind:'image',name:f.name||'pasted.png',mime:f.type,data:dataUrl,preview:dataUrl})
     }else{
       if(f.size>128*1024){error('文本附件须小于 128 KiB');continue}
       try{
         const txt=new TextDecoder('utf-8',{fatal:true}).decode(await f.arrayBuffer())
         next.push({kind:'file',name:f.name,mime:f.type||'text/plain',data:txt})
       }catch{error('仅支持图片或 UTF-8 文本文件')}
     }
   }
   if(next.length)setAttachments(old=>[...old,...next].slice(0,6))
 }
 const nodeGrant=7
 const clientOptions:[string,string][]=[['codex','Codex'],['antigravity','Antigravity'],['workbuddy','WorkBuddy'],['muse','Muse'],['doubao','豆包']]
 const [leftOpen,setLeftOpen]=useState(true)
 const [rightOpen,setRightOpen]=useState(true)
 const [focusId,setFocusId]=useState('')
 const [composerFocused,setComposerFocused]=useState(false)
 const [sysOpen,setSysOpen]=useState(false)
 const [sysTab,setSysTab]=useState<'update'|'storage'>('update')
 const [updateInfo,setUpdateInfo]=useState<UpdateInfo|null>(null)
 const [clientPerms,setClientPerms]=useState<Record<string,boolean>>({codex:true,antigravity:true,workbuddy:true,muse:true,doubao:true})
 const [serverMismatch,setServerMismatch]=useState(false)
 const initialVer=useRef('')
 const [isDesktop,setIsDesktop]=useState(()=>matchMedia('(min-width: 851px)').matches)

 useEffect(()=>{
   const mq=matchMedia('(min-width: 851px)')
   const onChange=(e:MediaQueryListEvent)=>setIsDesktop(e.matches)
   mq.addEventListener?.('change',onChange)
   return ()=>mq.removeEventListener?.('change',onChange)
 },[])

 const root=session.root||token
 async function manage(body?:unknown){
   const res=await fetch(apiBase+'/api/worlds',{method:body?'POST':'GET',headers:{Authorization:'Bearer '+root,'Content-Type':'application/json'},body:body?JSON.stringify(body):undefined})
   if(!res.ok){
     if(res.status===422)throw Error('世界名称须以小写英文字母开头，仅含小写字母、数字、下划线或短横线')
     if(res.status===409)throw Error('该世界已存在，或本机目录缺失/不匹配')
     if(res.status===403)throw Error('所有者令牌无效')
     throw Error('无法管理世界（'+res.status+'），请检查权限或运行状态')
   }
   return res.json()
 }
 async function copyText(label:string,value:string){
   try{
     await navigator.clipboard.writeText(value)
     setCopied(label);window.setTimeout(()=>setCopied(old=>old===label?'':old),1800)
   }catch{
     error('无法自动复制，请手动选中复制')
   }
 }
 useEffect(()=>{if(root&&(!('__TAURI_INTERNALS__' in window)||apiBase))manage().then(d=>list([...d.worlds,...d.offline])).catch(()=>list([]))},[root,apiBase])
 function switchTo(name:string,action='select'){
   if(!name)return
   act(async()=>{
     if(name==='default'){open({root,secret:root,name});return}
     const proof=action==='attach'?prompt('输入已有世界的所有者令牌。接入后默认世界的所有者可管理此世界。')?.trim().replace(/^"|"$/g,''):''
     if(action==='attach'&&!proof)return
     const d=await manage({name,action,proof})
     if(action==='detach'){alert('已取消自动载入，重启协调中心后生效。数据保留。');open({root,secret:root,name:'default'});return}
     open({root,secret:d.token,name})
   })
 }
 const seq=useRef(0),request=useRef('')
 async function api(path:string,body?:unknown,t=token,signal?:AbortSignal){
   const res=await fetch(apiBase+'/api/'+path,{signal,method:body?'POST':'GET',headers:{'X-AgentRelay-World':session.name,Authorization:'Bearer '+t,'Content-Type':'application/json'},body:body?JSON.stringify(body):undefined})
   const ver=res.headers.get('X-AgentRelay-Version')
   if(ver){
     if(!initialVer.current)initialVer.current=ver
     else if(initialVer.current!==ver)setServerMismatch(true)
   }
   if(!res.ok){
     let detail=''
     try{const j=await res.json();if(typeof j?.detail==='string')detail=j.detail;else if(typeof j?.error==='string')detail=j.error;else if(Array.isArray(j?.detail)&&j.detail[0]?.msg)detail=j.detail[0].msg}catch{}
     throw Error(res.status===403?(detail||'访问令牌无效'):res.status===409?(detail||'状态已改变，请核对后再操作'):detail||('请求失败 '+res.status))
   }
   return (path.startsWith('project/')||path.startsWith('build/')||path.endsWith('?download=true'))?res.blob():res.json()
 }
 useEffect(()=>{
   if(!token||(('__TAURI_INTERNALS__' in window)&&!apiBase))return
   api('update/status').then(setUpdateInfo).catch(()=>{})
   api('clients/permissions').then(d=>d&&setClientPerms(d)).catch(()=>{})
   api('remote/status').then(d=>d&&setRemoteInfo(d)).catch(()=>{})
   let alive=true,timer:number,watch=''
   const controller=new AbortController()
   async function poll(){
     let delay=2200
     try{
       const d:State=await api('state?after='+seq.current+'&watch='+watch,undefined,token,controller.signal)
       watch=d.events.length===200?'':d.watch||''
       if(d.watch)delay=45
       if(!alive)return
       error(previous=>previous==='连接中断，正在重试'?'':previous)
       seq.current=d.events.at(-1)?.seq??seq.current
       set(old=>({...d,events:old.events.concat(d.events)}))
     }catch{
       watch=''
       if(alive)error('连接中断，正在重试')
     }
     if(alive)timer=window.setTimeout(poll,delay)
   }
   poll();return ()=>{alive=false;controller.abort();clearTimeout(timer)}
 },[token,apiBase])
 async function act(fn:()=>Promise<unknown>){
   if(busy)return
   lock(true);error('')
   try{await fn()}catch(e){error(String(e))}finally{lock(false)}
 }
 if(!tauriReady)return <main className="login"><div className="logo">◈　AgentRelay</div><h1>正在启动工作室…</h1><p>正在连接本地协调服务，请稍候。</p></main>
 if(!token)return (
   <main className="login">
     <div className="logo">◈　AgentRelay</div>
     <h1>进入工作室</h1>
     <p>输入协调中心 owner.json 中的令牌，仅在本页使用。</p>
     <form onSubmit={e=>{e.preventDefault();act(async()=>{
       const t=key.trim().replace(/^"|"$/g,'');await api('state',undefined,t);setToken(t);setKey('')
     })}}>
       <input type="password" placeholder="所有者令牌" value={key} onChange={e=>setKey(e.target.value)}/>
       <button disabled={busy}>连接</button>
     </form>
     {issue&&<p className="error" style={{position:'static',transform:'none',borderRadius:'10px'}}>{issue}</p>}
     {isTauri&&<button className="companion-entry" onClick={()=>{act(enterLocalTauri)}}>进入本机工作室</button>}
     <button className="companion-entry" onClick={phone}>使用手机配对码</button>
     <div className="login-tools">
       <small>跟随系统光暗主题</small>
       <ThemeToggle mode={themeState.mode} onCycle={themeState.cycle}/>
     </div>
   </main>
 )

 const memberLabels=new Map(Object.entries(data.studio?.ids||{}).map(([alias,id])=>[id,data.studio?.labels?.[alias]]))
 const members=data.members.filter(m=>m.client!=="mobile").map(m=>({...m,name:memberLabels.get(m.id)||m.name})).filter(m=>data.devices.some(d=>d.id===m.device&&d.active===1))
 const name=(id:string)=>memberLabels.get(id)??data.members.find(m=>m.id===id)?.name??(id==='owner'?'我':'系统')
 const toggle=(id:string)=>{request.current='';setFocusId(id);choose(old=>old.includes(id)?old.filter(x=>x!==id):[...old,id])}
 const studio=data.studio
 const current=studio?.projects.at(-1)
 const working=studio?.busy&&current?.next?studio.ids?.[current.next]:undefined
 const world=studio?.world
 const positions=new Map(Object.entries(studio?.ids||{}).map(([alias,id])=>[id,current?.places?.[alias]]))
 const pins=Object.keys(current?.community?.objects??{})
 const speaker=current?.community&&studio?.ids?.[current.messages.at(-1)?.actor??'']
 const ordered=members.slice().sort((a,b)=>Number(positions.has(b.id))-Number(positions.has(a.id)))
 const people:WorldMember[]=ordered.map((m,i)=>({
   id:m.id,label:m.name,pins:i===0?pins:undefined,speaking:speaker===m.id,
   place:positions.get(m.id),color:palette[i%5],selected:names.includes(m.id),
   active:working===m.id||data.tasks.some(t=>t.assigned===m.id&&t.state==='running')
 }))

 const hudMode=isDesktop&&scene

 const headerEl=(
   <header className="hud-top">
     <div className="top-left">
       <div className="logo">◈　AgentRelay</div>
       {worlds.length?<div className="worlds">
         <select aria-label="切换世界" disabled={busy} value={session.name} onChange={e=>switchTo(e.target.value)}>{worlds.map(w=><option key={w} value={w}>{w==='default'?'默认世界 (default)':w}</option>)}</select>
         <button disabled={busy} onClick={()=>switchTo(prompt('新世界名称，以小写英文开头，可用小写字母、数字、下划线和短横线')?.trim()||'','create')}>新建世界</button>
         <button disabled={busy} title="挂载本机已有的世界数据目录（不是节点或手机配对）" onClick={()=>switchTo(prompt('输入本机已有的世界目录名称（仅限挂载本地世界；配对节点或手机请打开右侧「节点」页）')?.trim()||'','attach')}>挂载世界</button>
         {session.name!=='default'&&<button disabled={busy} onClick={()=>{if(confirm('重启后不再自动载入这个世界，保留全部数据？'))switchTo(session.name,'detach')}}>移出</button>}
       </div>:<span>世界　/　{data.world||session.name}</span>}
     </div>
     <div className="top-right">
       <button className="scene-toggle" aria-pressed={scene} onClick={()=>display(!scene)}><Icon.Cube/>{scene?'收起 3D':'显示 3D'}</button>
       <button className={'pill-btn'+(updateInfo?.available?' has-update':'')} onClick={()=>{setSysTab('update');setSysOpen(true)}} title="版本更新与空间管理">
         {updateInfo?.available&&<span className="update-dot"/>}
         {updateInfo?'v'+updateInfo.version:'更新与空间'}
       </button>
       <ThemeToggle mode={themeState.mode} onCycle={themeState.cycle}/>
       <button onClick={signOut}>退出登录</button>
     </div>
   </header>
 )

 const membersBlock=(
   <>
     <div className="hud-head-row">
       <h1><Icon.Users/> 工作室 <span>{members.length} 名成员</span></h1>
       {hudMode&&<div className="mini-actions"><button className="icon-only" aria-label="收起成员面板" onClick={()=>setLeftOpen(false)}><Icon.Close/></button></div>}
     </div>
     {current?.community&&<div className="scene-note">
       <b>{current.community.phase==='work'?'小组协作':'自由交流'}</b>
       {current.messages.at(-1)?.number&&<span>{studio?.labels?.[current.messages.at(-1)!.actor]||current.messages.at(-1)!.actor}　{current.messages.at(-1)!.text.slice(0,80)}</span>}
       {pins.map(place=><span key={place}>✎ {({desk:'工位',cafe:'咖啡区',meeting:'会议区'} as Record<string,string>)[place]} · {current.community!.objects![place].text}</span>)}
       <button onClick={()=>{show(3);setRightOpen(true);document.getElementById('panel')?.scrollIntoView()}}>加入讨论</button>
     </div>}
     {world&&<div className="clock">
       <b>{new Date(world.at*1000).toLocaleString()}</b>
       <select disabled={busy} aria-label="世界时间倍率" value={world.rate} onChange={e=>{
         const rate=Number(e.target.value)
         act(async()=>{const w=await api('world',{rate,revision:world.revision});set(old=>({...old,studio:old.studio?{...old.studio,world:w}:undefined}))})
       }}>{[0,0.5,1,2,8,60,1440].map(r=><option key={r} value={r}>{r?r+' ×':'世界暂停'}</option>)}</select>
       <small>{world.pending?'待同步 '+world.pending+' 条结果':'现实任务按实际时间执行'}</small>
     </div>}
     {studio&&<button className="studio-line" onClick={()=>{show(3);setRightOpen(true);if(innerWidth<=850)document.getElementById('panel')?.scrollIntoView()}}>
       <strong>自主共创 · {socialLabels[studio.status]}</strong>
       <span>{current?.goal||'让成员自己提出目标并组队'} →</span>
     </button>}
     {data.local&&<div className="local">
       <span>{data.local.running?'本机 CLI · 持续接单中（已领取 '+(data.local.done??0)+' 步）':data.local.reason||'本机 CLI · 手动开启，持续接单直至暂停'}</span>
       <label><input type="checkbox" checked={workFiles} disabled={!!data.local?.running} onChange={e=>allowFiles(e.target.checked)}/>领取工程并隔离测试</label>
       <details className="client-auth">
         <summary>客户端授权（默认沿用已有授权）</summary>
         <div className="client-auth-list">
           {([['codex','Codex'],['antigravity','Antigravity'],['workbuddy','WorkBuddy']] as const).map(([cid,cname])=>(
             <label key={cid}><input type="checkbox" checked={!!clientPerms[cid]} onChange={e=>{
               const next=e.target.checked
               act(async()=>{const res=await api('clients/permissions',{[cid]:next});setClientPerms(res)})
             }}/>{cname}</label>
           ))}
         </div>
         <small>取消勾选可切回只读/忽略配置沙箱；Muse / 豆包等云端运行时始终使用自身完整环境。</small>
       </details>
       <button disabled={busy||Boolean(localPending)||studio?.status==='active'||studio?.busy} onClick={()=>act(async()=>{
         const wasRunning=Boolean(data.local?.running)
         if(!wasRunning&&!confirm('将持续领取本机待办直至手动点击「暂停领取」。任务与前序成果会交给所选官方客户端，工程模式下包含授权源码，每步可请求最多三次上下文，消耗账号额度。确认只使用可分享的内容？'))return
         setLocalPending(wasRunning?'stopping':'starting')
         try{
           const res=await api(wasRunning?'pause':workFiles?'local?projects=true':'local',{})
           const nextLocal=res?.local??{running:!wasRunning,left:0,done:wasRunning?(data.local?.done??0):0,reason:''}
           set(old=>({...old,local:nextLocal}))
         }finally{
           setLocalPending('')
         }
       })}>{localPending==='starting'?'正在开启…':localPending==='stopping'?'正在暂停…':data.local.running?'暂停领取':'启用本机协作'}</button>
     </div>}
     <h2 style={{marginTop:12}}>成员 <span>按选择顺序起草、复核</span></h2>
     <div className="members">{ordered.map((m,i)=>{
       const mode=m.mode==='autonomous'?'autonomous':'collab'
       const isSel=names.includes(m.id)
       const seen=(data.devices.find(d=>d.id===m.device)?.seen??0)>Date.now()/1000-10
       const stateText=people[i].active?'执行中':(studio?.status==='active'&&Object.values(studio.ids||{}).includes(m.id)?'共创待命':seen?'待命':'未连接')
       return (
         <div key={m.id} className={'member-row'+(isSel?' selected':'')}>
           <div className="member-head-line">
             <button type="button" aria-pressed={isSel} className={'member-main'+(isSel?' selected':'')} onClick={()=>toggle(m.id)}>
               <i style={{background:people[i].color}}>{isSel?names.indexOf(m.id)+1:m.name[0]}</i>
               <div>{m.name}{people[i].place==='cafe'?' · 咖啡区':people[i].place==='meeting'?' · 会议区':''}<small>{m.client} · {stateText}</small></div>
             </button>
             <button type="button" className="member-del" disabled={busy} title={'移除 '+m.name} aria-label={'移除 '+m.name} onClick={e=>{e.stopPropagation();if(confirm('移除成员「'+m.name+'」？其进行中任务将转为待核查，历史记录保留。'))act(()=>api('members/'+m.id+'/remove',{}))}}>×</button>
           </div>
           <div className="member-mode" role="group" aria-label={m.name+'行动模式'}>
             <button type="button" disabled={busy} className={mode==='collab'?'on':''} onClick={e=>{e.stopPropagation();if(mode!=='collab')act(()=>api('members/'+m.id+'/mode',{mode:'collab'}))}}>协作</button>
             <button type="button" disabled={busy} className={mode==='autonomous'?'on auto':''} onClick={e=>{e.stopPropagation();if(mode!=='autonomous')act(()=>api('members/'+m.id+'/mode',{mode:'autonomous'}))}}>自主</button>
           </div>
         </div>
       )
     })}
     {!members.length&&<button onClick={()=>{show(2);setRightOpen(true)}}>＋ 配对首个执行节点</button>}</div>
   </>
 )

 const composerBlock=(
   <div
     className={'compose'+(hudMode?' hud-composer':'')+(composerFocused||sharing||draft||attachments.length?' expanded':'')+(dragOver?' drag-over':'')}
     onDragOver={e=>{e.preventDefault();if(!dragOver)setDragOver(true)}}
     onDragLeave={e=>{if(!e.currentTarget.contains(e.relatedTarget as Node))setDragOver(false)}}
     onDrop={e=>{e.preventDefault();setDragOver(false);const fs=Array.from(e.dataTransfer.files||[]);if(fs.length)void addFiles(fs)}}
   >
     {attachments.length>0&&<div className="att-row draft-atts">
       {attachments.map((a,idx)=>(
         <div key={idx} className="att-draft">
           {a.kind==='image'&&a.preview?<img src={a.preview} alt={a.name}/>:<span><Icon.Doc/> {a.name}</span>}
           <button type="button" aria-label="移除附件" onClick={()=>setAttachments(old=>old.filter((_,i)=>i!==idx))}>×</button>
         </div>
       ))}
     </div>}
     <textarea
       maxLength={4000}
       placeholder="输入内容，支持粘贴截图或拖入文件…"
       value={draft}
       onFocus={()=>setComposerFocused(true)}
       onBlur={()=>setComposerFocused(false)}
       onPaste={e=>{
         const imgs=Array.from(e.clipboardData.items||[]).filter(it=>it.type.startsWith('image/')).map(it=>it.getAsFile()).filter(Boolean) as File[]
         if(imgs.length){e.preventDefault();void addFiles(imgs)}
       }}
       onChange={e=>{write(e.target.value);request.current=''}}
     />
     <input ref={filePickRef} type="file" multiple accept="image/png,image/jpeg,image/webp,image/gif,.txt,.md,.py,.ts,.tsx,.js,.jsx,.json,.yaml,.yml,.css,.html,.csv,.log" style={{display:'none'}} onChange={e=>{const fs=Array.from(e.target.files||[]);if(fs.length)void addFiles(fs);e.target.value=''}}/>
     {sharing?<SharedForm names={names} goal={draft} api={api} done={()=>{share(false);write('');choose([]);show(1);setRightOpen(true)}}/>:(
       <footer>
         <button type="button" className="share-mode icon-only-attach" title="添加图片或文本文件" aria-label="添加图片或文本文件" onClick={()=>filePickRef.current?.click()}><Icon.Clip/></button>
         <button className="share-mode" aria-pressed={sharing} onClick={()=>share(!sharing)}>{sharing?'返回':'共享工程'}</button>
         <span>{names.map(name).join(' → ')||'未选成员仅留言'}</span>
         <button disabled={busy||(!draft.trim()&&!attachments.length)} onClick={()=>act(async()=>{
           request.current ||=crypto.randomUUID()
           const payload=attachments.map(({kind,name,mime,data})=>({kind,name,mime,data}))
           await api('submit',{text:draft,key:request.current,people:names,attachments:payload})
           write(current=>current===draft?'':current);setAttachments([]);choose(current=>current===names?[]:current);request.current='';show(names.length?1:0);setRightOpen(true)
         })}>{names.length?'发起协作':'发送'} ↗</button>
       </footer>
     )}
     {sharing&&<div className="compose-tools"><button className="share-mode" aria-pressed={sharing} onClick={()=>share(false)}>返回普通协作</button></div>}
   </div>
 )

 const panelBody=(
   <>
     <div className="panel-top">
       <nav>{['白板','任务','节点',...(studio?['共创']:[])].map((s,i)=><button key={i} className={tab===i?'on':''} onClick={()=>show(i)}>{s}</button>)}</nav>
       {hudMode&&<button className="icon-only" aria-label="收起侧栏" onClick={()=>setRightOpen(false)}><Icon.Close/></button>}
     </div>
     <div className="quick"><a href="#desk">工作室</a>
       {['白板','任务','节点',...(studio?['共创']:[])].map((s,i)=><a key={s} href="#panel" aria-current={tab===i?'page':undefined} onClick={()=>show(i)}>{s}</a>)}
     </div>
     <div className="feed" key={tab}>
       {tab===3&&studio&&<WorkshopPanel api={api} s={studio} busy={busy} manual={!!data.local?.running} archive={offset=>api('creations?offset='+offset)}
         download={(id,rev,tag)=>act(async()=>{
           const a=document.createElement('a')
           a.download=tag?'dist-v'+rev+'.zip':'project-'+id.slice(0,8)+'-v'+rev+'.zip'
           a.href=URL.createObjectURL(await api(tag?'build/'+id+'/'+tag:'project/'+id+'/'+rev))
           a.click();setTimeout(()=>URL.revokeObjectURL(a.href),2000)
         })} send={payload=>act(async()=>{const s=await api('studio',payload);set(old=>({...old,studio:s}))})}/>}
       {tab===0&&[...data.events].reverse().map(e=>{
         const qTask=e.kind==='ask_user'?data.tasks.find(t=>t.id===e.body.id&&t.state==='awaiting_input'):undefined
         return <article key={e.seq}>
           <small>{new Date(e.created*1000).toLocaleTimeString()}　{labels[e.kind]||socialLabels[e.body.action||e.body.stage||e.kind]}　{e.body.id?.slice(0,6)}</small>
           {e.body.title&&<h3>{e.body.title}</h3>}
           <b>{e.body.name||name(e.actor)}</b>{e.body.text&&<p>{e.body.text}</p>}
           <AttachThumbs items={e.body.attachments} apiBase={apiBase} token={token} onZoom={(url,n)=>setLightbox({url,name:n})}/>
           {qTask&&<QuestionCard task={qTask} busy={busy} onAnswer={ans=>act(()=>api('work/'+qTask.id+'/answer',{version:qTask.version,answer:ans}))}/>}
         </article>
       })}
       {tab===1&&data.tasks.map(t=><article key={t.id}><small>{t.parent&&("分支 · "+t.parent.slice(0,6)+" / ")}{t.id.slice(0,6)}　{labels[t.state]}　{name(t.assigned)}</small><b>{t.goal}</b>
         {t.state==='awaiting_input'&&<QuestionCard task={t} busy={busy} onAnswer={ans=>act(()=>api('work/'+t.id+'/answer',{version:t.version,answer:ans}))}/>}
         {t.head&&<SharedResult key={t.version} id={t.id} api={api} state={t.state} blocked={t.state==='delivered'&&!!t.blocked}/>}
         {data.events.filter(e=>e.body.id===t.id&&e.kind==='deliver').map(e=><p key={e.seq}>{name(e.actor)} · {e.body.text}</p>)}
         {(t.parent?(t.state==='inspect'?['retry']:[]):t.state==='delivered'?(t.blocked?['revise','cancel']:['accept','revise']):t.state==='inspect'?['retry','cancel']:['cancelled','accepted'].includes(t.state)?[]:['cancel']).map(action=><button key={action} disabled={busy} onClick={()=>act(async()=>{
           if(['retry','cancel'].includes(action)&&!confirm('已核对原任务结果？已启动的官方调用可能仍在运行。'))return
           const feedback=action==='revise'?prompt('返工意见（可选）'):'';if(feedback===null)return
           await api('work/'+t.id,{version:t.version,action,feedback})})}>{labels[action]}</button>)}</article>)}
       {tab===2&&(()=>{
         const endpoint=apiBase||location.origin
         const isLoopback=/^https?:\/\/(127\.0\.0\.1|localhost|\[::1\])(:|\/|$)/i.test(endpoint)
         const worldFlag=session.name!=='default'?' --remote-world '+session.name:''
         const pairCmd=`python -B app/office.py pair --url ${endpoint} --data .agentrelay-node${worldFlag} --member 成员名=codex`
         const workCmd=`python -B app/office.py worker --url ${endpoint} --data .agentrelay-node${worldFlag} --member 成员名=codex`
         const activeGrant=pairMode==='mobile'?mobileGrant:nodeGrant
         return <>
         {data.local&&<details className="panel-section remote-card" open>
           <summary>
             <b>接入远程 / NAS 工作室</b>
             {remoteInfo?.paired&&<span className="sec-meta">{remoteInfo.running?`运行中 · ${remoteInfo.done} 步`:'已配对'}</span>}
           </summary>
           <div className="panel-section-body">
           {remoteInfo?.paired?(
             <>
               <details className="sub-section">
                 <summary>
                   <span>线路与世界</span>
                   <code className="sec-meta">{remoteInfo.url.replace(/^https?:\/\//,'')} · {remoteInfo.world==='default'?'default':remoteInfo.world}</code>
                 </summary>
                 <div className="sub-section-body">
                   <select aria-label="选择站点线路" value={remoteInfo.preferred||'auto'} onChange={e=>{
                     const nextPref=e.target.value
                     const urls=remoteInfo.urls&&remoteInfo.urls.length?remoteInfo.urls:[remoteInfo.url]
                     act(async()=>{setRemoteInfo(await api('remote/endpoints',{urls,preferred:nextPref}))})
                   }}>
                     <option value="auto">自动优选最快可达线路</option>
                     {(remoteInfo.urls&&remoteInfo.urls.length?remoteInfo.urls:[remoteInfo.url]).map(u=>(
                       <option key={u} value={u}>{u}</option>
                     ))}
                   </select>
                   <div className="remote-member-row" style={{gridTemplateColumns:'minmax(0,1fr) auto'}}>
                     <input placeholder="添加备用地址（如 https://relay.example.com）" value={altUrl} onChange={e=>setAltUrl(e.target.value)}/>
                     <button type="button" className="mini-copy" disabled={busy||!altUrl.trim()} onClick={()=>act(async()=>{
                       const urls=[...(remoteInfo.urls&&remoteInfo.urls.length?remoteInfo.urls:[remoteInfo.url]),altUrl.trim()]
                       setRemoteInfo(await api('remote/endpoints',{urls,preferred:remoteInfo.preferred||'auto'}))
                       setAltUrl('')
                     })}>添加</button>
                   </div>
                   {(remoteInfo.urls&&remoteInfo.urls.length>1)&&<div className="perm-badges">
                     {remoteInfo.urls.map(u=>(
                       <span key={u} className="pill-removable">{u.replace(/^https?:\/\//,'')}<button type="button" disabled={busy} title={'移除 '+u} aria-label={'移除 '+u} onClick={()=>act(async()=>{
                         const nextUrls=(remoteInfo.urls||[]).filter(x=>x!==u)
                         const nextPref=remoteInfo.preferred===u?'auto':(remoteInfo.preferred||'auto')
                         setRemoteInfo(await api('remote/endpoints',{urls:nextUrls,preferred:nextPref}))
                       })}>×</button></span>
                     ))}
                   </div>}
                   <select aria-label="选择已接入世界" value={remoteInfo.world} onChange={e=>{
                     const picked=e.target.value
                     if(picked!==remoteInfo.world){
                       error('当前配对码已绑定世界「'+(remoteInfo.world==='default'?'默认世界 (default)':remoteInfo.world)+'」，如需接入「'+(picked==='default'?'默认世界 (default)':picked)+'」请先移除并用该世界的配对码配对')
                     }
                   }}>
                     {(remoteInfo.worlds&&remoteInfo.worlds.length?remoteInfo.worlds:[remoteInfo.world]).map(w=>(
                       <option key={w} value={w}>{w==='default'?'默认世界 (default)':w}{w===remoteInfo.world?'（当前）':''}</option>
                     ))}
                   </select>
                 </div>
               </details>
               <div className="agent-chip-grid">
                 {clientOptions.map(([cid,label])=>{
                   const match=Object.entries(remoteInfo.members).find(([,v])=>v===cid)
                   const activeOn=Boolean(match)
                   return <button key={cid} type="button" className={'agent-chip-btn'+(activeOn?' on':'')} disabled={busy} onClick={()=>{
                     if(match){
                       if(confirm(`移除「${match[0]}」？`))act(async()=>{setRemoteInfo(await api('remote/members/remove',{name:match[0]}))})
                     }else{
                       act(async()=>{setRemoteInfo(await api('remote/members',{members:{[label]:cid}}))})
                     }
                   }}><span className={'chip-dot'+(activeOn?' on':'')}/>{label}</button>
                 })}
                 {Object.entries(remoteInfo.members).filter(([,v])=>!clientOptions.some(([cid])=>cid===v)||Object.entries(remoteInfo.members).filter(([,vv])=>vv===v).length>1).map(([k,v])=>(
                   <span key={k} className="pill-removable">{k} · {v}<button type="button" disabled={busy} title={'移除 '+k} onClick={()=>{if(confirm(`移除「${k}」？`))act(async()=>{setRemoteInfo(await api('remote/members/remove',{name:k}))})}}>×</button></span>
                 ))}
               </div>
               <details className="remote-add">
                 <summary>＋ 自定义名称</summary>
                 <div className="remote-member-row">
                   <input placeholder="如 Codex-2" value={addName} onChange={e=>setAddName(e.target.value)}/>
                   <select aria-label="追加客户端类型" value={addClient} onChange={e=>setAddClient(e.target.value)}>
                     {clientOptions.map(([val,label])=><option key={val} value={val}>{label}</option>)}
                   </select>
                   <button type="button" className="mini-copy" disabled={busy||!addName.trim()} onClick={()=>act(async()=>{
                     const res=await api('remote/members',{members:{[addName.trim()]:addClient}})
                     setRemoteInfo(res);setAddName('')
                   })}>添加</button>
                 </div>
               </details>
               {remoteInfo.reason&&<small className="remote-status">{remoteInfo.reason}</small>}
               <label className="remote-check"><input type="checkbox" checked={remoteInfo.running?remoteInfo.projects:rProjects} disabled={remoteInfo.running} onChange={e=>setRProjects(e.target.checked)}/>工程隔离测试</label>
               <div className="pair-actions">
                 <button disabled={busy||(!remoteInfo.running&&!Object.keys(remoteInfo.members).length)} onClick={()=>act(async()=>{const res=await api(remoteInfo.running?'remote/stop':'remote/start',remoteInfo.running?{}:{projects:rProjects});setRemoteInfo(res)})}>{remoteInfo.running?'⏸ 暂停':'▶ 启动'}</button>
                 <button disabled={busy} onClick={()=>act(async()=>{setRemoteInfo(await api('remote/status?sync=true'))})}>↻ 同步</button>
                 <button disabled={busy} onClick={()=>act(async()=>{if(confirm('移除该远端连接配置？不会删除远端数据。')){setRemoteInfo(await api('remote/remove',{}))}})}>✕ 移除</button>
               </div>
             </>
           ):(
             <>
               <div className="remote-form">
                 <input placeholder="协调中心地址（如 https://relay.example.com）" value={rUrl} onChange={e=>setRUrl(e.target.value)}/>
                 <input type="password" placeholder="粘贴设备配对码" autoComplete="off" value={rCode} onChange={e=>setRCode(e.target.value)}/>
                 <button disabled={busy||!rUrl.trim()||!rCode.trim()} onClick={()=>act(async()=>{
                   const res=await api('remote/pair',{url:rUrl.trim(),code:rCode.trim(),members:{}})
                   setRemoteInfo(res);setRCode('')
                 })}>立即配对</button>
               </div>
             </>
           )}
           </div>
         </details>}
         <details className="panel-section" open={!data.local||!isLoopback||Boolean(code)}>
           <summary>
             <b>生成配对码</b>
             <span className="sec-meta">{isLoopback?'仅本机':'邀请设备/手机'}</span>
           </summary>
           <div className="panel-section-body">
           <div className="pair-endpoint"><span>地址</span><code>{endpoint}</code><button type="button" className="mini-copy" onClick={()=>copyText('url',endpoint)}>{copied==='url'?'已复制':'复制'}</button></div>
           {isLoopback&&<div className="pair-warn">当前为本机地址，跨设备配对请打开公网/NAS 地址后再生成。</div>}
           <div className="perm-tabs" role="tablist" aria-label="配对设备类型">
             <button type="button" className={pairMode==='node'?'on':''} onClick={()=>setPairMode('node')}>接入设备</button>
             <button type="button" className={pairMode==='mobile'?'on':''} onClick={()=>setPairMode('mobile')}>手机白板</button>
           </div>
           {pairMode==='node'?(
             <div className="perm-panel">
               <button disabled={busy} onClick={()=>act(async()=>{const n=prompt('设备名称（例如：主力机 / 云端电脑）');if(n){const r=await api('codes',{name:n,rights:nodeGrant});setPairKind('node');setPairTarget(n);pair(r.code)}})}>生成设备配对码</button>
             </div>
           ):(
             <div className="perm-panel">
               <div className="perm-radio-list">
                 {mobileTiers.map(([val,title,desc])=>(
                   <label key={val} className={'perm-tier'+(mobileGrant===val?' on':'')}>
                     <input type="radio" name="mobileGrant" checked={mobileGrant===val} onChange={()=>setMobileGrant(val)}/>
                     <span><b>{title}</b><small>{desc}</small></span>
                   </label>
                 ))}
               </div>
               <button disabled={busy} onClick={()=>act(async()=>{const n=prompt('手机显示名');if(n){const r=await api('codes',{name:n,rights:mobileGrant,mobile:true});setPairKind('mobile');setPairTarget(n);pair(r.code)}})}>生成手机配对码</button>
             </div>
           )}
           <small>5 分钟有效、单次使用；手机访问最长 8 小时。</small>
           {code&&<div className="pair-secret">
             <div className="pair-secret-head"><strong>{pairKind==='mobile'?'手机配对码':'设备配对码'}{pairTarget?' · '+pairTarget:''}（{session.name==='default'?'default':session.name}）</strong><button type="button" className="mini-copy" onClick={()=>copyText('code',code)}>{copied==='code'?'已复制':'复制配对码'}</button></div>
             <p className="pair-code">{code}</p>
             {pairKind==='mobile'?(
               <ol className="pair-steps">
                 <li>手机打开 <code>{endpoint}</code></li>
                 <li>登录页选「使用手机配对码」，世界填 <code>{session.name}</code></li>
               </ol>
             ):(
               <ol className="pair-steps">
                 <li>桌面端在「接入远程 / NAS 工作室」填入地址与配对码；</li>
                 <li>命令行节点（支持 <code>codex</code> / <code>antigravity</code> / <code>workbuddy</code> / <code>muse</code> / <code>doubao</code>）：
                   <div className="cmd-box"><code>{pairCmd}</code><button type="button" className="mini-copy" onClick={()=>copyText('pair',pairCmd)}>{copied==='pair'?'已复制':'复制'}</button></div>
                 </li>
                 <li>启动接单：
                   <div className="cmd-box"><code>{workCmd}</code><button type="button" className="mini-copy" onClick={()=>copyText('work',workCmd)}>{copied==='work'?'已复制':'复制'}</button></div>
                 </li>
               </ol>
             )}
             <button type="button" onClick={()=>{pair('');setPairTarget('')}}>隐藏配对码</button>
           </div>}
           </div>
         </details>
         <div className="compact-action-row">
           <span><Icon.Trash/> 空间维护</span>
           <button type="button" className="mini-copy" onClick={()=>{setSysTab('storage');setSysOpen(true)}}>清理</button>
         </div>
         {data.devices.map(d=>{
           const devMembers=data.members.filter(m=>m.device===d.id)
           const dn=devAddName[d.id]||'',dc=devAddClient[d.id]||'codex'
           return <details key={d.id} className="panel-section" open={d.active===1&&!d.mobile&&d.name!=='本机 CLI'}>
           <summary>
             <b>{d.name}</b>
             <span className={'device-state'+(d.active===1?' on':'')}>{d.active===1?'已配对':'已撤销'}{devMembers.length?` · ${devMembers.length}`:''}</span>
           </summary>
           <div className="panel-section-body">
           <div className="perm-badges">{permBadges(d.rights,d.mobile).map(b=><span key={b}>{b}</span>)}</div>
           {!d.mobile&&d.active===1&&<div className="device-members">
             {devMembers.length>0&&<div className="perm-badges">{devMembers.map(m=>(
               <span key={m.id} className="pill-removable">{m.name} · {m.client}<button type="button" disabled={busy} title={'移除 '+m.name} aria-label={'移除 '+m.name} onClick={()=>{if(confirm('移除成员「'+m.name+'」？其进行中任务将转为待核查。'))act(()=>api('members/'+m.id+'/remove',{}))}}>×</button></span>
             ))}</div>}
             <div className="remote-member-row">
               <input placeholder="添加 Agent 名称" value={dn} onChange={e=>setDevAddName(old=>({...old,[d.id]:e.target.value}))}/>
               <select aria-label={d.name+'新增客户端类型'} value={dc} onChange={e=>setDevAddClient(old=>({...old,[d.id]:e.target.value}))}>
                 {clientOptions.map(([val,label])=><option key={val} value={val}>{label}</option>)}
               </select>
               <button type="button" className="mini-copy" disabled={busy||!dn.trim()} onClick={()=>act(async()=>{
                 await api('devices/'+d.id+'/members',{name:dn.trim(),client:dc})
                 setDevAddName(old=>({...old,[d.id]:''}))
               })}>添加</button>
             </div>
           </div>}
           {!d.mobile&&d.active===-1&&d.name!=='本机 CLI'&&devMembers.length>0&&<>
           <p>{devMembers.map(m=>m.name+'='+m.client).join(' · ')}</p>
           <div className="pair-actions">
             <button disabled={busy} onClick={()=>act(async()=>{
               const useRights=activeGrant<8?activeGrant:nodeGrant
               if(confirm('沿用原成员身份，授予「'+(nodeGrants.find(([v])=>v===useRights)?.[1]||'当前权限')+'」？使用新的设备配置目录，旧凭据不会恢复。')){
                 const r=await api('rejoin/'+d.id,{rights:useRights});setPairKind('node');setPairTarget(d.name+'（重连）');pair(r.code)
               }
             })}>生成重连码</button>
             <button disabled={busy} onClick={()=>act(async()=>{
               if(confirm('彻底删除设备「'+d.name+'」的配对记录及其名下成员？历史任务与白板记录会保留。'))await api('devices/'+d.id+'/delete',{})
             })}>删除记录</button>
           </div></>}
           {d.active===-1&&(d.mobile||d.name==='本机 CLI'||devMembers.length===0)&&<button disabled={busy} onClick={()=>act(async()=>{
             if(confirm('彻底删除设备「'+d.name+'」的配对记录？'))await api('devices/'+d.id+'/delete',{})
           })}>删除记录</button>}{d.active===1&&<select disabled={busy} aria-label={d.name+'权限'} value={d.rights} onChange={e=>{
             const rights=Number(e.target.value)
             if(confirm('修改该设备权限？关闭任务权限将中止任务交接并转为待核查。'))act(()=>api('access/'+d.id,{rights,revision:d.revision}))
           }}>{(d.mobile?mobileGrants:(nodeGrants.some(([v])=>v===d.rights)?nodeGrants:[[d.rights,'旧配置'],...nodeGrants])).map(([v,n])=><option key={v} value={v}>{n}</option>)}</select>}{d.active===1&&<button onClick={()=>act(async()=>{if(confirm('撤销设备 '+d.name+'？'))await api('revoke/'+d.id,{})})}>撤销</button>}
           </div>
           </details>
         })}</>
       })()}
       {((tab===0&&!data.events.length)||(tab===1&&!data.tasks.length))&&<article>暂无记录</article>}
     </div>
   </>
 )

 return (
   <div className={'workspace-shell'+(hudMode?' hud-active':'')}>
     {headerEl}
     {issue&&<button className="error" onClick={()=>error('')}>{issue}　×</button>}
     {serverMismatch&&<div className="update-banner"><span>检测到服务端版本已更新</span><button onClick={()=>location.reload()}>刷新加载新版</button></div>}

     {hudMode?(
       <>
         <Room people={people} select={toggle} theme={themeState.resolved} focusId={focusId}/>
         <div className={'hud-left'+(leftOpen?'':' collapsed')} id="desk">
           {leftOpen?<div className="hud-card">{membersBlock}</div>:(
             <button className="hud-toggle-pill" onClick={()=>setLeftOpen(true)}><Icon.Users/> 成员 ({members.length})</button>
           )}
         </div>
         {composerBlock}
         <aside id="panel" className={'hud-right'+(rightOpen?'':' collapsed')}>
           {rightOpen?panelBody:(
             <button className="hud-toggle-pill" onClick={()=>setRightOpen(true)}><Icon.Panel/> 工作面板</button>
           )}
         </aside>
       </>
     ):(
       <main className="layout">
         <section id="desk">
           {scene&&<Room people={people} select={toggle} theme={themeState.resolved} focusId={focusId}/>}
           <div className="hud-card" style={{marginTop:scene?12:0}}>{membersBlock}</div>
           {composerBlock}
         </section>
         <aside id="panel">{panelBody}</aside>
       </main>
     )}

     <SystemModal
       open={sysOpen}
       onClose={()=>setSysOpen(false)}
       api={api}
       updateInfo={updateInfo}
       setUpdateInfo={setUpdateInfo}
       initialTab={sysTab}
     />
     {lightbox&&<div className="lightbox-backdrop" onClick={()=>setLightbox(null)}>
       <img src={lightbox.url} alt={lightbox.name}/>
     </div>}
   </div>
 )
}

createRoot(document.getElementById('root')!).render(<App/>)
