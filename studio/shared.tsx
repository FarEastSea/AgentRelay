import React,{useState} from 'react'

type Files=Record<string,string>
type Result={conflicts?:string[],branches?:{member:number,paths:string[],test?:{code:number,output:string}}[],decision:string,paths:string[],test?:{code:number,output:string}}
type Snapshot={files:Files,original:Files,head:string,rounds:Result[]}
type API=(path:string,body?:object)=>Promise<any>
const skip=/(^|\/)([.]|node_modules\/|venv\/|dist\/|build\/|target\/|artifacts\/|vendor\/|site-packages\/|__pycache__\/)|(^|[\/._-])(secrets?|credentials?|passwords?|tokens?|private|auth|owner|desktop-node|device)([\/._-]|$)/i

export function SharedForm({names,goal,api,done}:{names:string[],goal:string,api:API,done:()=>void}){
 const [files,set]=useState<Map<string,File>>(new Map()),[entry,test]=useState('')
 const [rights,grant]=useState<Record<string,string>>({}),[filter,search]=useState('')
 const [busy,lock]=useState(false),[issue,error]=useState(''),[create,add]=useState('')
 const [retries,limit]=useState(0),[developers,divide]=useState(1),[progress,show]=useState(0)
 const [minimal,restrict]=useState(false),[deps,dependencies]=useState(''),[reused,resumed]=useState(0)
 async function digest(data:ArrayBuffer){
   return Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',data)),n=>n.toString(16).padStart(2,'0')).join('')
 }
 async function send(path:string,body?:object){
   for(let i=0;;i++){
     try{return await api(path,body)}
     catch(e){
       if(i>=4||!(e instanceof TypeError||/ (408|429|500|502|503|504)$/.test(String(e))))throw e
       await new Promise(resolve=>setTimeout(resolve,400*2**i))
     }
   }
 }
 function select(list:FileList|null){
   const next=new Map<string,File>()
   for(const f of Array.from(list||[])){
     const path=f.webkitRelativePath?.split('/').slice(1).join('/')||f.name
     if(!skip.test(path)&&/\.(py|[cm]?js|jsx|tsx?|vue|css|html|rs|go|java|c|cpp|h|hpp|cc|cmake|cxx|in|hxx|cs|kt|swift|md|txt|json|toml|sql|ya?ml|csv)$/i.test(path))next.set(path,f)
   }
   set(next);grant({});test('');restrict(false);dependencies('');add('');error(next.size?'':'没有可用的 UTF-8 源文件')
 }
 const all=[...files.keys()],selected=all.filter(p=>rights[p]),write=selected.filter(p=>rights[p]==='write')
 const visible=all.filter(p=>p.toLowerCase().includes(filter.toLowerCase()))
 async function submit(){
   if(!confirm('仅上传已授权的文件，所选成员及官方客户端可读取内容。确认不含密钥或个人数据？'))return
   lock(true);error('')
   try{
     const chunks:Record<string,[string,number,number][]>=Object.create(null)
     const meta=[goal,names,developers,retries,entry,create,minimal,deps,selected.map(p=>[p,rights[p],files.get(p)!.size,files.get(p)!.lastModified])]
     const slot='relay-upload-'+await digest(new TextEncoder().encode(JSON.stringify(meta)).buffer)
     const batch=sessionStorage.getItem(slot)||crypto.randomUUID()
     sessionStorage.setItem(slot,batch)
     const known=new Set<string>((await send('shared/upload/'+batch)).hashes)
     let saved=0
     resumed(0)
     let sent=0,used=0
     const parts:Blob[]=[],ranges:[string,number,number][]=[]
     show(0)
     async function flush(){
       if(!used)return
       const blob=new Blob(parts)
       const hash=await digest(await blob.arrayBuffer())
       if(known.has(hash)){
         saved+=used
         resumed(saved)
       }else{
         const value=await new Promise<string>((resolve,reject)=>{
           const reader=new FileReader()
           reader.onload=()=>resolve(String(reader.result).split(',')[1])
           reader.onerror=()=>reject(reader.error)
           reader.readAsDataURL(blob)
         })
         const reply=await send('shared/chunk',{key:batch,value})
         if(reply.hash!==hash)throw Error('数据校验失败')
         known.add(hash)
       }
       for(const [path,start,end] of ranges)chunks[path].push([hash,start,end])
       sent+=used
       show(sent)
       used=parts.length=ranges.length=0
     }
     for(const p of selected){
       const file=files.get(p)!
       chunks[p]=[]
       for(let offset=0;offset<file.size;){
         const size=Math.min(2097152-used,file.size-offset)
         parts.push(file.slice(offset,offset+size))
         ranges.push([p,used,used+size])
         offset+=size
         used+=size
         if(used===2097152)await flush()
       }
     }
     await flush()
     const project={chunks,entry,developers,...(entry&&minimal?{test_files:deps.split('\n').map(s=>s.trim()).filter(Boolean)}:{}),write:write.concat(create.split('\n').map(x=>x.trim()).filter(Boolean))}
     await send('shared',{text:goal,people:names,key:batch,project,retries})
     sessionStorage.removeItem(slot)
     done()
   }catch{error('提交未确认。请检查路径、写入授权和 UTF-8 文件，核对任务列表后使用相同文件和授权重试，已校验分块可复用一小时。')}
   finally{lock(false)}
 }
 return <fieldset className="shared" disabled={busy}>
 <legend>跨设备工程</legend>
 <p>按选择顺序分组。并行时首位成员制定分工，各自独立修改，首位成员整合冲突，剩余成员依次只读审计。自动返工会继续消耗执行节点额度。执行节点启动时需加 --projects。选择文件后逐项授权，原目录保持不变。</p>
 {developers>=names.length&&<small>至少保留一位成员独立审计，请增加成员或调整开发人数。</small>}
 <label>开发人数<select value={developers} onChange={e=>divide(Number(e.target.value))}>
 {Array.from({length:Math.max(1,names.length-1)},(_,i)=><option key={i} value={i+1}>{i+1} 人开发 · {Math.max(0,names.length-i-1)} 人审计</option>)}</select></label>
 {busy&&<small>已处理 {(progress/1048576).toFixed(1)} MiB · 复用 {(reused/1048576).toFixed(1)} MiB</small>}
 <label>源文件<input type="file" multiple onChange={e=>select(e.target.files)}/></label>
 <label>或选择工程目录<input type="file" {...{webkitdirectory:''}} onChange={e=>select(e.target.files)}/></label>
 {!!files.size&&<>
 <input placeholder="筛选相对路径" value={filter} onChange={e=>search(e.target.value)}/>
 <button type="button" onClick={()=>{if(confirm('将筛选匹配的 '+visible.length+' 个文件全部设为只读？')){grant({...rights,...Object.fromEntries(visible.map(p=>[p,'read']))})}}}>筛选结果全部只读</button>
 <div className="scope-list">{visible.slice(0,250).map(p=><label key={p}><span>{p}</span>
 <select aria-label={p+'授权'} value={rights[p]||''} onChange={e=>{if(entry===p)test('');grant({...rights,[p]:e.target.value})}}>
 <option value="">不共享</option><option value="read">只读</option><option value="write">可修改</option></select></label>)}</div>
 {visible.length>250&&<small>仅显示前 250 项，请按路径筛选。</small>}
 <label>允许新增的文件（每行一个相对路径）<textarea rows={2} value={create} onChange={e=>add(e.target.value)}/></label>
 <label>隔离测试入口<select value={entry} onChange={e=>test(e.target.value)}><option value="">不运行测试</option>
 {selected.filter(p=>rights[p]==='read'&&/\.(py|[cm]?js)$/i.test(p)).map(p=><option key={p}>{p}</option>)}</select></label>
 {entry&&<><label><input type="checkbox" checked={minimal} onChange={e=>restrict(e.target.checked)}/>只将测试入口、可改文件和指定依赖放入隔离环境</label>
 {minimal&&<label>额外测试依赖（已授权的只读路径，每行一个）<textarea rows={2} value={deps} onChange={e=>dependencies(e.target.value)}/></label>}</>}
 <label>审核或测试未通过时<select value={retries} onChange={e=>limit(Number(e.target.value))}>
 {[0,1,2,3,4,5].map(n=><option key={n} value={n}>{n?'最多自动返工 '+n+' 轮':'等待手动处理'}</option>)}</select></label>
 <small>已选 {selected.length} 项 · 可修改 {write.length} 项。测试入口须只读，支持 Windows 节点的 Python 和 Node.js。</small>
 </>}
 {issue&&<p role="alert">{issue}</p>}
 <button disabled={!goal.trim()||names.length<=developers||!selected.length||(!write.length&&!create.trim())} onClick={submit}>发送工程任务</button>
 </fieldset>
}

export function SharedResult({id,api,state,blocked}:{id:string,api:API,state:string,blocked:boolean}){
 const [data,set]=useState<Snapshot>(),[issue,error]=useState('')
 async function load(zip=false){
   try{
     error('')
     const result=await api('shared/'+id+(zip?'?download=true':'?delta=true'))
     if(!zip){set(result);return}
     const a=document.createElement('a');a.href=URL.createObjectURL(result);a.download=id+'.zip';a.click()
     setTimeout(()=>URL.revokeObjectURL(a.href),2000)
   }catch{error('工程读取失败，请刷新后重试')}
 }
 return <div className="shared"><small>任务 ID · {id}</small>
 {blocked&&<p>审核未通过、测试失败或尚无改动。请核对后打回返工。</p>}
 <button onClick={()=>data?set(undefined):load()}>{data?'收起工程':'查看工程变更'}</button>
 {state==='accepted'&&<button onClick={()=>load(true)}>下载验收版本</button>}
 {issue&&<p role="alert">{issue}</p>}
 {data&&<><small>版本 · {data.head.slice(0,12)}</small>
 {data.rounds.map((r,i)=><details key={i}><summary>{i+1} · {({approve:'通过',revise:'要求返工',submit:'开发',merge:'合并分支'} as Record<string,string>)[r.decision]} · {r.test?'测试退出码 '+r.test.code:'未配置测试'}</summary>
 {r.branches?.map(b=><pre key={b.member}>开发成员 {b.member} · {b.paths.join(' · ')} · {b.test?'分支测试退出码 '+b.test.code:'未配置测试'}{'\n'}{b.test?.output}</pre>)}
 {!!r.conflicts?.length&&<p>需整合的冲突 · {r.conflicts.join(' · ')}</p>}
 <pre>{r.paths.join('\n')}{'\n'}{r.test?.output}</pre></details>)}
 {Object.keys(data.files).filter(p=>data.files[p]!==data.original[p]).map(p=><details key={p}><summary>{p}</summary>
 <small>初始版本</small><pre>{data.original[p]??'新增文件'}</pre><small>当前版本</small><pre>{data.files[p]}</pre></details>)}</>}
 </div>
}
