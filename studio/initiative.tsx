import {People} from './people'
import React,{useState} from 'react'

type Repo={prepare?:string[],checks?:string[],restore?:string[],locks?:Record<string,unknown>,root:string,read:string[],write:string[],entry:string,build?:string,mode?:string,python_deps?:boolean,node_deps?:boolean}
function describe(r?:Repo){
 return r?'\n前序步骤 '+(r.prepare||[]).join(' → ')+'\n追加验收 '+(r.checks||[]).join(' → ')+'\n联网恢复依赖 '+(r.restore||Object.keys(r.locks||{})).join('、')+'\n本地项目 '+r.root+'\n允许读取并分享 '+r.read.join('、')+'\n直接写入 '+(r.write.join('、')||'禁止')+'\n构建 '+(r.build||'跳过')+'\n隔离执行并分享输出 '+(r.entry||'关闭')+' · '+(r.mode||'script')+'\n共享给隔离进程的依赖 '+[r.python_deps?'.venv/Lib/site-packages':'',r.node_deps?'node_modules':''].join(' ')+'\n':''
}
const places:Record<string,string>={cafe:'咖啡区',meeting:'会议区',desk:'工位'}
type Circle={side?:{actor:string,number:number,to:string[],text:string}[],continuous?:boolean,last_close?:{number:number,voluntary?:boolean},public?:boolean,phase:string,quiet:number,signals:{to:string,kind:string}[],links:{pair:string[],meetings:number,utc_days?:number[],replies:number,projects:number}[],history:{goal:string,summary:string,team:string[]}[],objects?:Record<string,{actor:string,text:string}>,notes:{limited?:boolean,text:string,to:string,key:string}[],inbox:{limited?:boolean,text:string,to:string,key:string}[]}
type Contribution={provider?:string,model?:string,scope?:string,switch?:string,number?:number,reply?:number,place?:string,pin?:string,reverted?:boolean,failed?:boolean,exit?:number,actor:string,action:string,text:string,role:string,title?:string,invite?:string,progress?:string,state?:string,paths?:string[],version?:number}
type Goal={title:string,progress:string,state:string,members:string[]}
type Grant={scope:string,model:string,summary:string}
type Project={selected?:Record<string,string>,policy_version?:number,grants?:Record<string,Record<string,Grant>>,community?:Circle,places?:Record<string,string>,total?:number,repo?:Repo,result?:{artifact?:string,count?:number,code:number,entry:string,output:string,version:number},id:string,goal:string,stage:string,team:string[],messages:Contribution[],next?:string,revision:number,goals?:Goal[],paths?:string[],errors?:string[]}
export type Workshop={world?:{at:number,rate:number,revision:number,pending:number},labels?:Record<string,string>,usage?:Record<string,number>,status:string,left:number,cap:number,rounds:number,interval:number,reason:string,busy:boolean,
 projects:Project[],ids?:Record<string,string>,clients?:string[],due:number,expires:number}

export const socialLabels:Record<string,string>={
 living:'长期项目',COMMIT:'提交文件',REST:'休息',TALK:'交流',AWAY:'暂离 · 暂停或续期后可重试',open:'推进中',blocked:'遇阻',done:'成员标记完成',leave:'退出小组',
 studio:'共创设置',studio_message:'共创交流',studio_step:'开始工作',studio_error:'等待核查',
 propose:'寻找议题',invite:'回应邀请',answer:'澄清问题',compose:'创作中',review:'复核中',mediate:'独立复核',
 accepted:'通过互审',unresolved:'保留分歧',declined:'未成组',
 PROPOSE:'提议',JOIN:'加入',QUESTION:'提问',ANSWER:'回应',PASS:'放弃',DRAFT:'交付作品',ACCEPT:'通过',REVISE:'建议修改',
 active:'已开启',paused:'已暂停',inspect:'待核查',exhausted:'到达上限',stopped:'已停止',ended:'本轮结束',off:'未开启'
}
const clients:Record<string,string>={codex:'Codex',antigravity:'Antigravity',workbuddy:'WorkBuddy',muse:'Muse',doubao:'豆包'}
function display(key:string){
 const [name,id]=key.split('-')
 return (clients[name]||name)+(id?' '+id:'')
}
function Access({p,api}:{p:Project,api:(path:string,body?:unknown)=>Promise<any>}){
 const [alias,seat]=useState(p.team[0]),[provider,set]=useState(''),[model,id]=useState('')
 const [scope,grant]=useState('brief'),[summary,describe]=useState(''),[select,enable]=useState(true)
 const [status,notify]=useState(''),[busy,lock]=useState(false)
 const base=alias.split('-')[0],dest=provider||base,official=!!clients[dest],own=dest===base
 const entries=Object.entries(p.grants?.[alias]||{})
 async function apply(remove=false){
   const level=remove?'off':own?'full':scope
   if(!confirm(alias+' · '+dest+' '+model+' · '+(remove?'撤销授权':level==='full'?'允许发送项目文件、讨论、测试结果与该成员记忆':'只发送填写的需求，回复会向小组共享')+'。'+(!remove&&!official?'可能使用付费 API 或本地运行时。':'')+'确认？'))return
   lock(true)
   try{
     await api('model-access',{alias,room:p.id,version:p.policy_version||0,provider:dest,model:official?'':model,scope:level,summary,select:own||select})
     notify('已更新，继续前请核对当前服务。')
   }catch{notify('未更新。检查版本、模型 ID、服务端配置和暂停状态。')}
   finally{lock(false)}
 }
 function pick(a:string,k:string){
   const g=p.grants?.[a]?.[k]
   seat(a);set(k);id(g?.model||'');describe(g?.summary||'');grant(g?.scope||'brief');notify('')
 }
 return <details className="scope"><summary>项目模型与数据授权</summary>
 <label>成员席位<select value={alias} onChange={e=>pick(e.target.value,'')}>{p.team.map(a=><option key={a}>{a}</option>)}</select></label>
 <p>当前使用 {p.selected?.[alias]||base} · 原客户端保留原授权</p>
 {entries.map(([k,g])=><button key={k} onClick={()=>pick(alias,k)}>{k} {g.model} · {g.scope==='brief'?'需求':'完整'}</button>)}
 <label>候选服务<select value={dest} onChange={e=>pick(alias,e.target.value)}>{[...new Set(p.team.map(a=>a.split('-')[0])),'openai','deepseek','gemini','muse','doubao','ollama','lmstudio'].map(k=><option key={k} value={k}>{clients[k]||k}</option>)}</select></label>
 {!official&&<label>模型 ID<input value={model} maxLength={120} onChange={e=>id(e.target.value)}/><small>云服务从本机进程环境读取对应 API 密钥。请勿在此填写密钥。本地服务仅使用已加载的离线模型。</small></label>}
 {!own&&<><label>数据范围<select value={scope} onChange={e=>grant(e.target.value)}><option value="brief">仅提供手写需求</option><option value="full">完整项目与成员记忆</option></select></label>
 {scope==='brief'&&<label>独立需求<textarea value={summary} maxLength={2400} onChange={e=>describe(e.target.value)}/><small>仅可回复建议，切回原服务需由你操作。</small></label>}
 <label><input type="checkbox" checked={select} onChange={e=>enable(e.target.checked)}/>下次行动使用此服务</label></>}
 <button disabled={busy||(!official&&!model)||(!own&&scope==='brief'&&!summary.trim())} onClick={()=>apply()}>{own?'切回原服务':'保存授权'}</button>
 {p.grants?.[alias]?.[dest]&&<button disabled={busy} onClick={()=>apply(true)}>撤销此服务</button>}
 <small role="status">{status}</small></details>
}
export function WorkshopPanel({api,s,send,busy,manual,archive,download}:{api:(path:string,body?:unknown)=>Promise<any>,s:Workshop,send:(body:unknown)=>void,busy:boolean,manual:boolean,download:(id:string,rev:number,tag?:string)=>void,archive:(offset:number)=>Promise<{items:Project[],more:boolean}>}){
 const member=(key:string)=>s.labels?.[key]||display(key)
 const [past,setPast]=useState<{items:Project[],more:boolean,offset:number}>()
 const [archiveError,warn]=useState(false)
 async function load(offset:number){
    try{setPast({...await archive(offset),offset});warn(false)}
    catch{warn(true)}
 }
 const [allowed,setAllowed]=useState(['codex','antigravity','workbuddy'])
 const [rounds,setRounds]=useState(1),[budget,setBudget]=useState(12),[interval,setInterval]=useState(60)
 const [days,setDays]=useState(1)
 const ready=['off','ended','stopped'].includes(s.status)&&!s.busy
 const active=s.projects.at(-1)
 const [mode,setMode]=useState('social')
 const [hold,pauseFirst]=useState(false),[continuous,keep]=useState(false)
 const [broadcast,publish]=useState(false)
 const [note,compose]=useState(''),[to,mention]=useState(''),[sending,posting]=useState(false)
 const [status,inform]=useState('')
 const [limited,limit]=useState(false)
 const pending=React.useRef('')
 async function post(){
   if(!active||!note.trim()||sending)return
   posting(true)
   pending.current ||= crypto.randomUUID()
   try{
     await api('circle',{room:active.id,key:pending.current,text:note,to,limited:!!to&&limited&&!active.community?.public})
     pending.current=''
     compose('');inform(limited&&to&&!active.community?.public?'已发送，指定成员行动时可读。':'已发送，下一位成员行动时可读。')
   }catch{inform('未确认发送。请检查活动状态后重试。')}
   finally{posting(false)}
 }
 const [files,setFiles]=useState<Record<string,string>>({})
 const [fileIssue,notify]=useState('')
 const [direct,link]=useState(false)
 const [root,setRoot]=useState(''),[read,setRead]=useState(''),[write,setWrite]=useState(''),[entry,setEntry]=useState('')
 const scopes=(t:string)=>t.split(/[\n,，]+/).map(x=>x.trim().replaceAll('\\','/')).filter(Boolean)
 const [build,setBuild]=useState(''),[testMode,setTestMode]=useState('script')
 const [pyDeps,usePy]=useState(false),[nodeDeps,useNode]=useState(false)
 const [counts,setCounts]=useState<Record<string,number>>({codex:1,antigravity:1,workbuddy:1,muse:1,doubao:1})
 const roster=allowed.flatMap(c=>Array.from({length:counts[c]},(_,n)=>n?c+'-'+(n+1):c))
 const [prepare,setPrepare]=useState(''),[checks,setChecks]=useState(''),[online,setOnline]=useState<string[]>([])
 const repo:Repo={prepare:scopes(prepare),checks:scopes(checks),restore:online,build:build.trim().replaceAll('\\','/'),mode:testMode,python_deps:pyDeps,node_deps:nodeDeps,root:root.trim(),read:scopes(read),write:scopes(write),entry:entry.trim().replaceAll('\\','/')}
 const living=ready?mode!=='story':active?.stage==='living'
 async function pick(list:File[]){
   setFiles({});notify('读取中')
   try{
     const result:Record<string,string>={}
     let size=0
     for(const file of list){
       const name=file.webkitRelativePath?.split('/').slice(1).join('/')||file.name
       size+=file.size+name.length
       if(size>16*1024*1024||Object.hasOwn(result,name)||!/^([\w-]+\/)*\w[\w.-]*\.(py|js|ts|tsx|jsx|html|css|json|md|txt|csv|rs|go|sql|toml|java|c|cpp|h|svg|vue|yaml|yml)$/.test(name))throw Error()
       result[name]=new TextDecoder('utf-8',{fatal:true,ignoreBOM:true}).decode(await file.arrayBuffer())
     }
     if(new TextEncoder().encode(JSON.stringify(result)).length>19*1024*1024)throw Error()
     setFiles(result);notify('')
   }catch{notify('请选用不重名的 UTF-8 源文件，英文路径，合计不超过 16 MiB。清空选择可从零开始。')}
 }
 function command(action:string){
   if((action==='start'||action==='resume')&&!confirm(
      (s.status==='inspect'?'请确认已核查上次执行，重试可能重复计费。\n':'')+
      (living?'允许所选官方 CLI 共享项目文件及讨论并提交新版本。确认文件可交给这些服务，且无密钥及隐私。':'允许本机官方 CLI 自选主题并在工作室内分享提议、文稿与反馈。')+
      ((action==='start'?mode==='social'&&broadcast:active?.community?.public)?'此交流圈将公开成员发言，读取新的 @交流圈 白板留言并交给官方客户端。所有白板阅读者可见。':'')+
      describe(action==='start'?(living&&direct?repo:undefined):active?.repo)+
      ((action==='start'?continuous&&mode==='social':active?.community?.continuous)?'已选择连续讨论，可能很快用完预算。':'')+(action!=='start'&&active?.grants?'继续使用本项目已授权的服务，可能包含付费 API。':'')+'本次最多还可调用 '+(action==='start'||s.status==='exhausted'?budget:s.left)+' 次，使用账号额度。关闭页面不停止，重启服务可能继续。'))return
   send({action,hold:living&&hold,continuous:mode==="social"&&continuous,clients:roster,rounds,budget,interval,days,mode:living?"living":"story",social:action==="start"&&mode==="social",broadcast:action==="start"&&mode==="social"&&broadcast,...(living&&action==='start'?(direct?{repo}:{files}):{})})
 }
 const pickBudget=<label>调用上限<select value={budget} onChange={e=>setBudget(+e.target.value)}>{[4,6,8,12,16,24].map(n=><option key={n} value={n}>{n} 次</option>)}</select></label>
 return <div className="workshop">
 <People api={api} roster={roster}/>
 <div className="mission">
 <div className="between"><strong>自主共创</strong><small>{socialLabels[s.status]}</small></div>
 {ready?<><div className="roster">{['social','living','story'].map((id,i)=><button key={id} aria-pressed={mode===id} className={mode===id?'primary':''} onClick={()=>{setMode(id);publish(false)}}>{['自由交流','长期项目','作品互审'][i]}</button>)}</div>
 {mode==='social'&&<p>成员可以聊天、偶遇、留下便笺，也可以自己组队。结项后回到日常。圈内留言仅分享给本组，普通白板不会自动转发。</p>}
 {mode==='social'&&<label><input type="checkbox" checked={broadcast} onChange={e=>{publish(e.target.checked);link(false);setFiles({});notify('')}}/>向本世界白板公开成员发言，接收新的 @交流圈 留言</label>}
 {mode==='social'&&broadcast?<small>手机或节点可用「@交流圈 」参与。公开圈从空白开始，不接入已有文件。</small>:living?<><div className="roster"><label><input type="radio" checked={!direct} onChange={()=>link(false)}/>项目副本</label><label><input type="radio" checked={direct} onChange={()=>link(true)}/>接入本地仓库</label></div>
 {direct?<div className="scope">
 <label>仓库绝对路径<input value={root} onChange={e=>setRoot(e.target.value)} placeholder="D:\workspace\myapp"/></label>
 <label>可读取并分享的范围<input value={read} onChange={e=>setRead(e.target.value)} placeholder="src, tests, check.py"/></label>
 <label>可直接写入的范围<input value={write} onChange={e=>setWrite(e.target.value)} placeholder="src 或指定文件，留空只读"/></label>
 <label>前序构建 · 按顺序运行<input value={prepare} onChange={e=>setPrepare(e.target.value)} placeholder="prepare.py, bundle.cjs"/></label>
 {build.trim()==='CMakeLists.txt'&&<small>仅用于可信工程。允许隔离构建进程运行 CMake 脚本、NMake、CTest 与安装规则。最多 12 个进程、180 秒，产物写入临时 dist。</small>}
 <label>构建脚本 · 可选<input value={build} onChange={e=>setBuild(e.target.value)} placeholder="build.py / build.cjs / math.native.json / CMakeLists.txt"/></label>
 <label>验收方式<select value={testMode} onChange={e=>setTestMode(e.target.value)}>
 <option value="script">直接运行 Python / Node.js</option><option value="node-test">Node.js Test</option><option value="unittest">Python unittest</option><option value="pytest">Python pytest</option></select></label>
 <label>测试或程序入口 · 可选<input value={entry} onChange={e=>setEntry(e.target.value)} placeholder="check.py"/></label>
 <label>追加验收 · 可选<input value={checks} onChange={e=>setChecks(e.target.value)} placeholder="audit.mjs"/></label>
 <details><summary>锁文件恢复 · {online.length} 项</summary>
 {['python','node'].map(k=><label key={k}><input type="checkbox" checked={online.includes(k)} disabled={k==='python'?pyDeps:nodeDeps} onChange={e=>setOnline(e.target.checked?online.concat(k):online.filter(n=>n!==k))}/>{k==='python'?'PyPI · requirements.lock':'npm · package-lock.json'}</label>)}
 <small>明确授权协调中心读取项目根目录锁文件，向官方源请求包名与版本，按摘要验证并临时展开。无需全局安装。不会运行安装脚本。</small></details>
 <details><summary>离线依赖 · {Number(pyDeps)+Number(nodeDeps)} 项</summary>
 <label><input type="checkbox" checked={pyDeps} disabled={online.includes('python')} onChange={e=>usePy(e.target.checked)}/>Python · .venv/Lib/site-packages</label>
 <label><input type="checkbox" checked={nodeDeps} disabled={online.includes('node')} onChange={e=>useNode(e.target.checked)}/>Node.js · node_modules</label>
 <small>只复制所选项目中已有的依赖供隔离执行。依赖代码和数据可能出现在测试输出中。</small></details>
 <small>范围填相对路径，逗号分隔。点号表示整个仓库。只选择可交给参与方的源码，排除凭据。写入会直接改变本机文件。指定入口后，首次行动前和修改后自动执行，也可由成员发起。构建脚本写入 dist，测试通过后可下载。日志对成员可见。</small>
 </div>:<><p>从零开始，或导入源码副本。成员可自由讨论、组队并持续提交新版本。原文件保持不变。</p>
 <label>可选 · 仅选择可共享的源文件<input type="file" multiple disabled={fileIssue==='读取中'} onChange={e=>pick(Array.from(e.target.files||[]))}/></label>
 <small>{fileIssue||Object.keys(files).join(' · ')||'空白项目 · 可导入 UTF-8 文件，合计 16 MiB'}</small></>}</>:<p>不用派活。成员自己选题、邀请伙伴、组队创作并互审。仅分享共创内容，不读取普通留言和项目文件。</p>}
 <div className="roster">{Object.entries(clients).map(([id,name])=><label key={id}><input type="checkbox" checked={allowed.includes(id)}
 onChange={()=>setAllowed(allowed.includes(id)?allowed.filter(a=>a!==id):allowed.concat(id))}/>{name}</label>)}</div>
 <div className="limits">{allowed.map(id=><label key={id}>{clients[id]}<select aria-label={clients[id]+' 成员数'} value={counts[id]} onChange={e=>setCounts({...counts,[id]:Number(e.target.value)})}>{Array.from({length:10},(_,i)=><option key={i} value={i+1}>{i+1} 人</option>)}</select></label>)}</div>
 {living&&<details className="sub-section"><summary><span>高级选项</span><small className="sec-meta">{hold||continuous?'已自定义':'默认'}</small></summary><div className="sub-section-body"><label><input type="checkbox" checked={hold} onChange={e=>pauseFirst(e.target.checked)}/>创建后先暂停，手动调整额外模型授权</label>
 {mode==='social'&&<label><input type="checkbox" checked={continuous} onChange={e=>keep(e.target.checked)}/>连续讨论，直到全组休息或预算耗尽</label>}</div></details>}
 <small>{roster.length} / 10 名成员 · 同客户端独立上下文，共用账号和额度，按顺序调用。</small>
 <div className="limits">{!living&&<label>轮数<select value={rounds} onChange={e=>setRounds(+e.target.value)}>{[1,2,3,4,5,6].map(n=><option key={n}>{n}</option>)}</select></label>}
 {pickBudget}<label>授权期<select value={days} onChange={e=>setDays(+e.target.value)}>{[1,3,7].map(n=><option key={n} value={n}>{n} 天</option>)}</select></label>
 {(living||rounds>1)&&<label>轮间休息<select value={interval} onChange={e=>setInterval(+e.target.value)}>{[30,60,120,240,720,1440].map(n=><option value={n} key={n}>{n<60?'30 分':n/60+' 小时'}</option>)}</select></label>}</div>
 <small>{mode==='social'?'收到邀请可追加一轮交流，连续休息会延长间隔。':living?'成员各行动一次后休息，到期可续接原项目。':'每轮通常需 4–8 次。'}预算不逐日重置。只选择已登录的 CLI。</small>
 {!living&&(rounds*4>budget||(rounds-1)*interval>=days*1440)&&<p>预算或时间可能不足以完成全部轮次。</p>}
 <button className="primary" disabled={manual||busy||roster.length<2||roster.length>10||living&&(direct?(!repo.root||!repo.read.length||(!repo.build&&!!prepare)||(!repo.entry&&!!(online.length||checks||repo.build||nodeDeps||pyDeps||testMode!=='script'))):!!fileIssue)} onClick={()=>command('start')}>{manual?'请先暂停手动领取':roster.length>10?'最多十名成员':roster.length<2?'至少选择两名成员':'开启自主共创'}</button></>:<>
 <p>{s.clients?.map(member).join(' · ')}</p>
 <small>{active?.community?(active.community.phase==='social'?'自由交流':'小组协作'):living?'长期项目':'第 '+s.projects.length+' / '+s.rounds+' 轮'}　剩余 {s.left} / {s.cap} 次</small>
 {active?.community?.last_close&&<small>上次{active.community.last_close.voluntary?"全组休息":"可用成员休息"}在第 {active.community.last_close.number} 条后</small>}
 {active?.community?.continuous&&<small>已开启连续讨论</small>}
 {active?.grants&&Object.entries(active.grants).map(([a,g])=><small key={a}>{member(a)} · 当前 {active.selected?.[a]||a.split('-')[0]} · 已授权 {Object.keys(g).join('、')||'仅原客户端'}</small>)}
 {active&&living&&!s.busy&&['paused','exhausted'].includes(s.status)&&<Access api={api} p={active} key={active.id}/>}
 {s.usage&&<small>已预留调用 · {Object.entries(s.usage).map(([k,n])=>display(k)+' '+n+' 次').join(' / ')}</small>}
 <small>有效至 {new Date(s.expires*1000).toLocaleString()}</small>
 <progress max={s.cap} value={s.cap-s.left}/>
 <p>{s.reason||((s.due*1000>Date.now())?'下次唤醒 '+new Date(s.due*1000).toLocaleTimeString():'等待下一步')}</p>
 {s.busy&&active?.next&&<p className="live">{member(active.next)} · {socialLabels[active.stage]}</p>}
 {s.status==='exhausted'&&<>{pickBudget}<small>本次续期 {days} 天，不自动续费。</small></>}
 {s.status==='active'?<button disabled={busy} onClick={()=>command('pause')}>暂停</button>:
 s.status!=='stopped'&&<button disabled={busy||manual||s.busy} onClick={()=>command('resume')}>{s.status==='exhausted'?'补充预算并继续':'继续'}</button>}
 {s.status!=='stopped'&&<button disabled={busy} onClick={()=>{if(confirm('停止本轮？已发出的调用仍可能计费，结果不再采用。'))command('stop')}}>停止</button>}
 </>}
 </div>
 {s.reason&&ready&&<p>{s.reason}</p>}
 {active?.community&&!ready&&!past&&<section className="circle">
 <div className="between"><strong>{active.community.public?'公开交流圈':'交流圈'}</strong><small>{active.community.signals.length} 条提醒 · {active.community.history.length} 次结项</small></div>
 {s.world?.rate===0&&active.community.phase==='social'&&<p>世界已暂停。恢复时成员会读取留言。</p>}
 <form onSubmit={e=>{e.preventDefault();post()}}>
 <select aria-label="提醒成员" value={to} onChange={e=>{mention(e.target.value);pending.current=''}}><option value="">对全组说</option>{active.team.map(a=><option key={a} value={a}>提醒 {member(a)}</option>)}</select>
 {to&&!active.community.public&&<label><input type="checkbox" checked={limited} onChange={e=>{limit(e.target.checked);pending.current=''}}/>仅投递给该成员，所有者仍可查看</label>}
 <textarea aria-label="圈内留言" placeholder="分享想法，或者提出一个想一起做的项目" maxLength={1200} rows={2} value={note} disabled={sending} onChange={e=>{compose(e.target.value);pending.current='';inform('')}}/>
 <button className="primary" disabled={sending||!note.trim()||s.status==='inspect'}>发送到交流圈</button>
 <small role="status">{status?status:active.community.public?'成员回应会公开。不要发送私密信息。':to&&limited?'仅投递至指定成员获准使用的服务，避免发送敏感信息。':'全组和所选服务可读，可能提前唤醒成员并使用预算。'}</small></form>
 {[...active.community.inbox,...active.community.notes.slice(-3)].map(n=><p key={n.key}>{n.limited?"定向 · ":""}我{n.to?' → '+member(n.to):''}　{n.text}</p>)}
 </section>}
 <div className="between history"><b>{past?'历史记录':'本次活动'}</b>
 <button onClick={()=>past?setPast(undefined):load(0)}>{past?'返回本次':'查看历史'}</button></div>
 {archiveError&&<p>读取记录失败</p>}
 {past&&!past.items.length&&<small>尚无已结束的活动</small>}
 {(past?past.items:[...s.projects].reverse()).map(p=>{
 const draft=p.messages.filter(m=>m.action==='DRAFT').at(-1)
 return <section className="story" key={p.id}>
 <small>{p.community?'自由交流':socialLabels[p.stage]} · {p.team.map(member).join(' / ')||'选题中'} · {p.goals?'v'+p.revision:'返工 '+p.revision+' 次'}</small>
 {p.community&&<div className="circle">
 {Object.entries(p.community.objects||{}).map(([zone,item])=><p key={zone}><b>{places[zone]}便笺 · {member(item.actor)}</b><br/>{item.text}</p>)}
 <details open><summary>共同经历 · {p.community.links.length} 组</summary>
 {p.community.links.map(r=><p key={r.pair.join('/')}><b>{r.pair.map(member).join(' 与 ')}</b><br/>回复 {r.replies}　偶遇 {r.meetings}　合作完成 {r.projects}　互动日 {r.utc_days?.length??1}（UTC）</p>)}
 {p.community.side?.slice(-10).map(item=><p key={item.number}>定向 · {member(item.actor)} → {item.to.map(member).join('、')}<br/>{item.text}</p>)}
 {p.community.history.slice(-5).map((h,i)=><p key={i}>已完成 · {h.goal}　{h.team.map(member).join('、')}<br/>{h.summary}</p>)}</details></div>}
 {p.goals?<><h3>长期目标 · {p.goals.length}</h3>
 {past&&ready&&<button disabled={busy||manual} onClick={()=>{
   if(confirm(describe(p.repo)+'允许原成员 '+p.team.map(member).join('、')+' 继续共享此项目全部文件与讨论？本次授权 '+days+' 天，最多 '+budget+' 次，轮间休息 '+interval+' 分钟。使用已登录官方 CLI 额度。')){
     send({action:'start',mode:'living',clients:p.team,continue_id:p.id,days,budget,interval})
     setPast(undefined)
   }
 }}>原班成员继续项目</button>}
 {p.goals.map(g=><article key={g.title}><b>{g.title}</b><p>{g.progress}</p><small>{socialLabels[g.state]} · {g.members.map(member).join(' / ')||'等待接手'}</small></article>)}
 {p.repo&&<details open><summary>本地仓库 · 已索引 {p.total??0} 个源文件</summary>
 <p>{describe(p.repo)}</p>
 {p.errors?.map(e=><p key={e}>{e}</p>)}
 {p.result&&<><b>v{p.result.version} · {p.result.entry} · 退出码 {p.result.code}</b><pre>{p.result.output||'无输出'}</pre>
 {p.result.artifact&&<button disabled={busy} onClick={()=>download(p.id,p.result!.version,p.result!.artifact)}>下载构建产物 · {p.result.count} 个文件</button>}</>}
 {!past&&['paused','exhausted','inspect'].includes(s.status)&&p.revision>0&&!p.messages.some(m=>m.version===p.revision&&m.reverted)&&<button disabled={busy||s.busy} onClick={()=>{if(confirm('撤回最近一次文件提交？外部改动将导致撤回中止。'))send({action:'undo',room:p.id,revision:p.revision})}}>撤回最近提交</button>}
 </details>}
 {!p.repo&&!!p.paths?.length&&<details open><summary>项目文件 · {p.paths.length}</summary><p>{p.paths.join(' · ')}</p>
 <small>{p.errors?.join('，')||'仅对 Python 和 JSON 做语法检查。运行前请审查文件。'}</small>
 <button onClick={()=>download(p.id,p.revision)}>下载 v{p.revision} ZIP</button>
 {p.revision>0&&<button onClick={()=>download(p.id,0)}>原始版本</button>}</details>}
 <h3>项目交流</h3></>:
 <h3>{p.goal||'等待提议'}</h3>}
 {draft&&<details open={p.stage==='accepted'}><summary>最新作品</summary><p>{draft.text}</p>
 <button onClick={()=>{const a=document.createElement('a');a.download='作品-'+p.id.slice(0,8)+'.txt';a.href=URL.createObjectURL(new Blob([draft.text],{type:'text/plain'}));a.click();setTimeout(()=>URL.revokeObjectURL(a.href),2000)}}>保存文本</button></details>}
 {[...p.messages].reverse().map((m,i)=><article key={i}>
 {m.provider&&<small>{display(m.provider)} {m.model} {m.scope==='brief'?'仅需求':''} {m.switch?'下次切换至 '+m.switch:''}</small>}
 {m.number&&<small>#{m.number} · {places[m.place||'desk']}{m.reply?' · 回复 #'+m.reply:''}{m.pin?' · 留下便笺':''}</small>}
 <div className="between"><b>{member(m.actor)}</b><small>{socialLabels[m.action]} {m.role} {m.invite?' → '+member(m.invite):''}</small></div>
 {m.action==='DRAFT'?<details><summary>查看该版全文</summary><p>{m.text}</p></details>:<p>{m.text}</p>}
 {m.state&&<small>{socialLabels[m.state]}</small>}{m.progress&&<p>{m.progress}</p>}
 {p.repo&&<small>{m.paths?.join(' · ')} {m.reverted?'已撤回':m.failed?'写入失败':''} {m.exit!==undefined?'运行退出码 '+m.exit:''}</small>}
 {!p.repo&&!!m.paths?.length&&<button onClick={()=>download(p.id,m.version!)}>↓ v{m.version} · {m.paths.join(' · ')}</button>}</article>)}
 </section>})}
 {past&&<div className="between"><button disabled={!past.offset} onClick={()=>load(past.offset-5)}>上一页</button>
 <button disabled={!past.more} onClick={()=>load(past.offset+5)}>下一页</button></div>}
 </div>
}
