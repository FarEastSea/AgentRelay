import React,{useEffect,useState} from 'react'

type Policy={autoselect?:boolean,meeting?:boolean,persona:string,style:string,growth:string,name?:string,follow?:boolean,write?:boolean,portable?:string}
type RecordItem={seq:number,at:number,kind:string,detail:string,goal:string,confidence:number,source:string,replaces?:number}
type Data={evolution?:{detail:string,seq:number,days:number,weight:number}[],version:number,profiles:Record<string,Policy>,default:Policy,history:{seq:number,value:Policy,at:number}[],records:RecordItem[],room:string}
type Api=(path:string,body?:unknown)=>Promise<any>
const modes:Record<string,string>={active:'主动参与',invited:'仅受邀行动',review:'仅讨论与审阅'}
export function People({api,roster}:{api:Api,roster:string[]}){
 const [key,select]=useState('*'),[data,setData]=useState<Data>(),[v,edit]=useState<Policy>()
 const [status,note]=useState(''),[serial,refresh]=useState(0),[busy,lock]=useState(false)
 useEffect(()=>{
   let live=true
   setData(undefined);edit(undefined)
   api('person?alias='+encodeURIComponent(key)).then((d:Data)=>{
    if(!live)return
    setData(d)
    edit(key==='*'?d.default:d.profiles[key]||{...d.default,name:'',write:true,portable:'',follow:false})
   }).catch(()=>{if(live)note('读取失败，请重试')})
   return ()=>{live=false}
 },[key,serial])
 const isDefault=key==='*'
 const choices=Array.from(new Set([...roster,...Object.keys(data?.profiles||{}),...(isDefault?[]:[key])]))
 const followers=Object.entries(data?.profiles||{}).filter(([,p])=>p.follow).map(([a,p])=>p.name||a)
 async function change(body:unknown,path='person'){
    lock(true)
    try{await api(path,body);note('已保存');refresh(s=>s+1)}
    catch{note('保存失败，请确认当前步骤已结束、姓名未重复并刷新版本。')}
    finally{lock(false)}
 }
 function save(restore?:number){
   if(!data||!v)return
   if(!confirm((restore?'恢复历史配置':'保存设置')+' · '+(isDefault?'新成员及跟随者 '+(followers.join('、')||'（暂无）'):key)+'？\n姓名对团队可见，性格与可携经验会交给该成员使用的官方服务。'))return
   change({alias:key,version:data.version,value:v,restore})
 }
 return <details className="scope people"><summary>成员档案与长期记忆</summary>
 <p>长期项目使用独立策略。未跟随的成员保留自己的设置。</p>
 <label>配置对象<select disabled={busy} value={key} onChange={e=>{select(e.target.value);note('')}}>
 <option value="*">新成员默认策略</option>
 {choices.map(k=><option key={k} value={k}>{data?.profiles[k]?.name||k} · {k}</option>)}</select></label>
 {data&&v&&<>
 {!isDefault&&<>
 <label><input type="checkbox" checked={v.meeting!==false} onChange={e=>edit({...v,meeting:e.target.checked})}/>允许进入会议区</label>
 <label>显示姓名<input maxLength={32} value={v.name} placeholder={key} onChange={e=>edit({...v,name:e.target.value})}/></label>
 <label><input type="checkbox" checked={v.follow} onChange={e=>edit({...v,...(e.target.checked?data.default:{}),follow:e.target.checked})}/>跟随默认策略</label>
 <label><input type="checkbox" checked={v.write} onChange={e=>edit({...v,write:e.target.checked})}/>允许在项目授权内写入和申请执行</label></>}
 <fieldset disabled={v.follow}>
 <label><input type="checkbox" checked={!!v.autoselect} onChange={e=>edit({...v,autoselect:e.target.checked})}/>成员可在本项目明确授权的服务间自主切换</label>
 <label>性格与偏好<textarea maxLength={500} value={v.persona} onChange={e=>edit({...v,persona:e.target.value})} placeholder="例如先验证假设，遇到争议主动给出反例"/></label>
 <label>行为策略<select value={v.style} onChange={e=>edit({...v,style:e.target.value})}>{Object.entries(modes).map(([k,n])=><option key={k} value={k}>{n}</option>)}</select></label>
 <label>人格成长<select value={v.growth} onChange={e=>edit({...v,growth:e.target.value})}><option value="core">保留核心 · 积累习惯</option><option value="adaptive">项目内动态演化</option></select></label>
 </fieldset>
 {isDefault?<small>跟随者 · {followers.join('、')||'暂无'}</small>:<label>允许带入其他项目的经验<textarea maxLength={800} value={v.portable} onChange={e=>edit({...v,portable:e.target.value})}/></label>}
 <button type="button" disabled={busy} onClick={()=>save()}>保存配置</button>
 <button onClick={()=>refresh(s=>s+1)}>重新读取</button>
 {data.history.length>1&&<details><summary>恢复历史设置</summary>{data.history.slice(1).map(r=><article key={r.seq}><small>#{r.seq} · {new Date(r.at*1000).toLocaleString()} · {modes[r.value.style]}</small><p>{r.value.name} {r.value.persona} {r.value.portable}</p><button disabled={busy} onClick={()=>save(r.seq)}>恢复此版本</button></article>)}</details>}
 {!isDefault&&<>{!!data.evolution?.length&&<section><h4>当前项目的人格演化</h4>
 <small>同一天的重复记录只计一次。成员记录每 90 天权重减半，所有者更正会重设成长基线。</small>
 {data.evolution.map((h,i)=><article key={h.seq}><b>{i===0&&v.growth==='adaptive'?'当前人格':'习惯'} · {h.days} 天</b><p>{h.detail}</p><small>权重 {h.weight}</small></article>)}</section>}
 <h4>当前项目的个人经历</h4><small>原始记录只供本人和所有者查看。更正保留历史；选择经验后需保存才能跨项目使用。</small>
 {data.records.map(r=><article key={r.seq}><b>{r.kind==='trait'?'人格变化':'经验'} · {r.goal}</b>
 <small>{new Date(r.at*1000).toLocaleString()} · {r.source==='owner'?'所有者更正':'成员记录'} · 置信度 {Math.round(100*r.confidence)}%</small>
 <p>{r.detail||'已停用'}</p>
 <button disabled={busy} onClick={()=>{const detail=prompt('更正内容。留空停用，原记录仍保留在本机。',r.detail);if(detail!==null)change({room:data.room,alias:key,kind:r.kind,replaces:r.seq,detail},'correct')}}>更正</button>
 <button disabled={!r.detail||((v.portable?.length||0)+r.detail.length+1>800)} onClick={()=>edit({...v,portable:[v.portable,r.detail].filter(Boolean).join('\n')})}>加入可携经验</button></article>)}</>}
 </>}
 <p role="status">{status}</p>
 </details>
}
