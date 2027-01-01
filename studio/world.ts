import {Engine} from '@babylonjs/core/Engines/engine'
import {Scene} from '@babylonjs/core/scene'
import {ArcRotateCamera} from '@babylonjs/core/Cameras/arcRotateCamera'
import {Vector3,Matrix} from '@babylonjs/core/Maths/math.vector'
import {Color3,Color4} from '@babylonjs/core/Maths/math.color'
import {HemisphericLight} from '@babylonjs/core/Lights/hemisphericLight'
import {DirectionalLight} from '@babylonjs/core/Lights/directionalLight'
import {ShadowGenerator} from '@babylonjs/core/Lights/Shadows/shadowGenerator'
import {CreateSphere} from '@babylonjs/core/Meshes/Builders/sphereBuilder'
import {CreateBox} from '@babylonjs/core/Meshes/Builders/boxBuilder'
import {CreateCylinder} from '@babylonjs/core/Meshes/Builders/cylinderBuilder'
import {CreateDisc} from '@babylonjs/core/Meshes/Builders/discBuilder'
import {StandardMaterial} from '@babylonjs/core/Materials/standardMaterial'
import {TransformNode} from '@babylonjs/core/Meshes/transformNode'
import {Mesh} from '@babylonjs/core/Meshes/mesh'
import '@babylonjs/core/Culling/ray'
import '@babylonjs/core/Lights/Shadows/shadowGeneratorSceneComponent'

export type WorldMember={id:string,label?:string,color:string,active:boolean,place?:string,pins?:string[],speaking?:boolean,selected?:boolean}
export type WorldTag={key:string,text:string,x:number,y:number,active?:boolean,selected?:boolean,pin?:boolean}

// Architectural Porcelain / Midnight Slate 3D studio matching the new UI design system.
export function createWorld(
  canvas:HTMLCanvasElement,
  select:(id:string)=>void,
  options?:{theme?:'light'|'dark',onTags?:(tags:WorldTag[])=>void}
) {
 const compact=matchMedia('(max-width: 850px), (pointer: coarse)').matches
 const reduce=matchMedia('(prefers-reduced-motion: reduce)').matches
 const engine=new Engine(canvas,!compact,{preserveDrawingBuffer:false},false)
 engine.setHardwareScalingLevel(1/Math.min(window.devicePixelRatio||1,compact?1:1.5))
 const scene=new Scene(engine)
 const camera=new ArcRotateCamera('camera',-1.02,1.02,19.5,new Vector3(0,1,0),scene)
 camera.lowerRadiusLimit=5.5; camera.upperRadiusLimit=38; camera.upperBetaLimit=1.45
 camera.panningSensibility=0; camera.wheelPrecision=28; camera.attachControl(canvas,true)

 const skyLight=new HemisphericLight('sky',new Vector3(.2,1,.3),scene)
 const sunLight=new DirectionalLight('sun',new Vector3(-4,-9,3.5),scene)
 sunLight.position=new Vector3(9,18,-7)
 let shadows:ShadowGenerator|null=null
 if(!compact){
   shadows=new ShadowGenerator(1024,sunLight)
   shadows.useBlurExponentialShadowMap=true
   shadows.blurKernel=18
 }

 const mats=new Map<string,StandardMaterial>()
 function getMat(hex:string,spec=.14,emissive='',alpha=1){
   const key=`${hex}|${spec}|${emissive}|${alpha}`
   if(!mats.has(key)){
     const mat=new StandardMaterial(key,scene)
     mat.diffuseColor=Color3.FromHexString(hex)
     mat.specularColor=new Color3(spec,spec,spec)
     mat.specularPower=32
     if(emissive)mat.emissiveColor=Color3.FromHexString(emissive)
     if(alpha<1)mat.alpha=alpha
     mats.set(key,mat)
   }
   return mats.get(key)!
 }

 function box(c:string,x:number,y:number,z:number,w:number,h:number,d:number,parent?:TransformNode,spec=.14,emissive='',alpha=1,cast=true){
   const m=CreateBox('b',{},scene)
   m.material=getMat(c,spec,emissive,alpha)
   m.parent=parent||null; m.scaling.set(w,h,d); m.position.set(x,y,z)
   m.isPickable=!!parent
   if(shadows&&cast)shadows.addShadowCaster(m)
   return m
 }
 function orb(c:string,x:number,y:number,z:number,w:number,h:number,d:number,parent?:TransformNode,spec=.22,emissive='',cast=true){
   const m=CreateSphere('s',{segments:14},scene)
   m.material=getMat(c,spec,emissive)
   m.parent=parent||null; m.scaling.set(w,h,d); m.position.set(x,y,z)
   m.isPickable=!!parent
   if(shadows&&cast)shadows.addShadowCaster(m)
   return m
 }
 function cyl(c:string,x:number,y:number,z:number,diam:number,h:number,parent?:TransformNode,spec=.18){
   const m=CreateCylinder('c',{diameter:diam,height:h,tessellation:16},scene)
   m.material=getMat(c,spec)
   m.parent=parent||null; m.position.set(x,y,z)
   m.isPickable=!!parent
   if(shadows)shadows.addShadowCaster(m)
   return m
 }

 // Theme-reactive architectural shell
 const mainSlab=box('#262421',0,-.36,0,20.2,.5,8.8,undefined,.12,'',1,false); mainSlab.receiveShadows=true
 const mainFloor=box('#f0ede4',0,0,0,12,.14,8.2,undefined,.16,'',1,false); mainFloor.receiveShadows=true
 const cafeFloor=box('#ece4d7',-7.8,0,0,3.8,.14,8.2,undefined,.16,'',1,false); cafeFloor.receiveShadows=true
 const meetFloor=box('#e8e6de',7.8,0,0,3.8,.14,8.2,undefined,.16,'',1,false); meetFloor.receiveShadows=true
 const rug=box('#e0c3b2',0,.09,0,8.2,.03,6.2,undefined,.04,'',1,false); rug.receiveShadows=true
 const backWall=box('#f6f3eb',0,1.65,4.1,19.8,3.2,.24,undefined,.08,'',1,false); backWall.receiveShadows=true
 const trimBar=box('#c96442',0,3.28,4.1,19.8,.08,.3,undefined,.3,'#7a3c28',1,false)

 // Architectural glass window bays
 for(const x of [-4,-1.3,1.4]){
   box('#cbd5e1',x,1.92,3.93,2.35,2.1,.1,undefined,.15,'',1,false)
   const pane=box('#7dd3fc',x,1.92,3.85,2.15,1.9,.06,undefined,.55,'#1e3a5f',.72,false)
   pane.receiveShadows=false
   box('#e2e8f0',x,1.92,3.78,.06,1.9,.06,undefined,.2,'',1,false)
 }

 // Center workspace desks (birchwood / clean titanium)
 const frame='#3e3b36',deskTop='#d8bfa0',white='#faf8f3',indigo='#c96442',slate='#2b2926'
 for(const z of [-1.6,1.6]){
   const top=box(deskTop,0,.92,z,7.8,.13,1.08,undefined,.2)
   top.receiveShadows=true
   for(const x of [-3.5,3.5])box(frame,x,.48,z,.14,.88,.76)
   for(const x of [-3,-1.5,0,1.5,3]){
     box(frame,x,1.22,z,.1,.44,.08)
     box(slate,x,1.56,z,1.04,.66,.08,undefined,.28)
     box('#e2b89a',x,1.56,z-.05,.92,.52,.03,undefined,.3,'#784126',1,false)
     box(white,x,1.02,z-.33,.72,.04,.22,undefined,.15,'',1,false)
   }
 }

 // Lounge coffee counter & meeting table
 for(const side of [-1,1]){
   const x=side*7.8
   box(side<0?'#a39b8f':'#c96442',x,1.65,3.95,3.1,1.65,.12,undefined,.14,side<0?'':'#5a2a1a',1,false)
   box(white,x,1.65,3.86,2.85,1.4,.06,undefined,.1,'',1,false)
   for(let i=0;i<4;i++)box(side<0?'#d97757':'#5b8c67',x-.65+i*.44,1.45,3.78,.24,.22+i*.18,.06,undefined,.2,'',1,false)
   const tbl=box(deskTop,x,.86,0,1.18,.15,4.6,undefined,.2); tbl.receiveShadows=true
   for(const z of [-1.8,1.8])box(frame,x,.44,z,.68,.82,.16)
   for(const z of [-1.5,0,1.5]){
     if(side<0){cyl(white,x,1.08,z,.3,.3);cyl('#451a03',x,1.23,z,.2,.04)}
     else box(white,x,.97,z,.68,.04,.46,undefined,.1,'',1,false)
   }
 }

 // Minimalist potted greenery
 for(const x of [-5.2,5.2])for(const z of [-2.9,2.9]){
   cyl('#e2e8f0',x,.4,z,.62,.68)
   orb('#10b981',x,.98,z,.76,.92,.76,undefined,.12)
   orb('#059669',x+.16,1.14,z+.08,.48,.6,.48,undefined,.1)
 }

 // Storage credenza
 box(deskTop,4.7,.92,.25,1.3,1.72,2.2,undefined,.18)
 for(let i=0;i<4;i++)box([slate,indigo,'#0ea5e9'][i%3],4.7,2.04,i*.34-.48,.82,.52,.22,undefined,.2)

 function applyTheme(theme:'light'|'dark'){
   if(theme==='dark'){
     scene.clearColor=new Color4(.122,.118,.114,1) // #1F1E1D warm charcoal
     skyLight.intensity=.56
     skyLight.diffuse=Color3.FromHexString('#f5e8d8')
     skyLight.groundColor=Color3.FromHexString('#1e1c1a')
     sunLight.intensity=.92
     sunLight.diffuse=Color3.FromHexString('#ffd9b3')
     scene.fogMode=Scene.FOGMODE_EXP2
     scene.fogDensity=.012
     scene.fogColor=Color3.FromHexString('#1f1e1d')
     mainFloor.material=getMat('#2d2b28',.18)
     cafeFloor.material=getMat('#2f2a25',.18)
     meetFloor.material=getMat('#2b2c2d',.18)
     rug.material=getMat('#5a392d',.05)
     backWall.material=getMat('#262422',.08)
     trimBar.material=getMat('#d97757',.35,'#7a3c28')
   }else{
     scene.clearColor=new Color4(.980,.976,.961,1) // #FAF9F5 warm parchment
     skyLight.intensity=.96
     skyLight.diffuse=Color3.FromHexString('#fffdf8')
     skyLight.groundColor=Color3.FromHexString('#d6cfc2')
     sunLight.intensity=.72
     sunLight.diffuse=Color3.FromHexString('#fff3e0')
     scene.fogMode=Scene.FOGMODE_EXP2
     scene.fogDensity=.006
     scene.fogColor=Color3.FromHexString('#faf9f5')
     mainFloor.material=getMat('#f0ede4',.16)
     cafeFloor.material=getMat('#ece4d7',.16)
     meetFloor.material=getMat('#e8e6de',.16)
     rug.material=getMat('#e0c3b2',.05)
     backWall.material=getMat('#f6f3eb',.08)
     trimBar.material=getMat('#c96442',.3,'#7a3c28')
   }
 }
 applyTheme(options?.theme||'light')

 type AgentRig={
   root:TransformNode
   halo:Mesh
   bulb:Mesh
   bubble:TransformNode
   bodyColor:string
   label:string
   active:boolean
   selected:boolean
   route:Vector3[]
 }
 const agents=new Map<string,AgentRig>()
 const pins=new Map(['cafe','desk','meeting'].map((place,i)=>{
   const card=box('#fbbf24',(i-1)*7.8,2.65,3.6,.82,.64,.06,undefined,.1,'#78350f',1,false)
   card.rotation.z=-.1
   card.isVisible=false
   return [place,card] as const
 }))
 const placeNames:Record<string,string>={cafe:'咖啡区',desk:'工位',meeting:'会议区'}

 let cameraTargetGoal:Vector3|null=null
 let cameraRadiusGoal:number|null=null

 function buildAgent(id:string,color:string):AgentRig{
   const root=new TransformNode(id,scene)
   const halo=CreateDisc('halo',{radius:.76,tessellation:32},scene)
   halo.parent=root; halo.position.set(0,.12,0); halo.rotation.x=Math.PI/2
   halo.isPickable=false
   const haloMat=new StandardMaterial('halo-'+id,scene)
   haloMat.diffuseColor=Color3.FromHexString('#6366f1')
   haloMat.emissiveColor=Color3.FromHexString('#4f46e5')
   haloMat.alpha=.55
   halo.material=haloMat; halo.isVisible=false

   cyl(slate,0,.12,0,.92,.08,root,.2)
   for(const x of [-.16,.16])box(slate,x,.44,0,.2,.52,.26,root,.18)
   orb(color,0,.96,0,.86,.86,.64,root,.26)
   orb(white,0,1.62,0,.88,.8,.76,root,.24)
   orb(slate,0,1.64,-.32,.68,.42,.15,root,.35)
   for(const x of [-.12,.12])orb('#38bdf8',x,1.64,-.39,.065,.11,.04,root,.4,'#0284c7',false)
   for(const x of [-.46,.46])orb(color,x,1.0,0,.2,.5,.24,root,.22)
   const bulb=orb(color,0,2.2,0,.22,.22,.22,root,.35,'',false)

   const bubble=new TransformNode('bubble-'+id,scene)
   bubble.parent=root
   orb(white,0,2.68,0,1.08,.46,.2,bubble,.12,'',false)
   for(const x of [-.2,0,.2])orb(indigo,x,2.68,-.12,.08,.08,.06,bubble,.1,'#312e81',false)
   bubble.setEnabled(false)

   return {root,halo,bulb,bubble,bodyColor:color,label:'',active:false,selected:false,route:[]}
 }

 function update(data:WorldMember[]){
   const activePins=data[0]?.pins||[]
   pins.forEach((card,place)=>{card.isVisible=activePins.includes(place)})
   const keep=new Set<string>()
   const slots={cafe:0,meeting:0}
   data.slice(0,10).forEach(({id,label,color,active,place,speaking,selected},i)=>{
     keep.add(id)
     let rig=agents.get(id)
     const isNew=!rig
     if(!rig||rig.bodyColor!==color){
       if(rig){rig.root.dispose();agents.delete(id)}
       rig=buildAgent(id,color)
       agents.set(id,rig)
     }
     const end=new Vector3((i%5-2)*1.5,0,i<5?-2.78:.34)
     if(place==='cafe'||place==='meeting'){
       const k=slots[place]++
       end.set((place==='cafe'?-1:1)*(k<5?6.65:8.95),0,(k%5-2)*1.32)
     }
     if(isNew){
       rig.root.position.copyFrom(end)
       rig.route=[]
     }else if(!reduce&&Vector3.Distance(rig.root.position,end)>.08){
       const via=rig.root.position.clone(); via.z=-3.36
       const viaEnd=end.clone(); viaEnd.z=-3.36
       rig.route=[via,viaEnd,end]
     }else{
       rig.root.position.copyFrom(end)
       rig.route=[]
     }
     rig.label=label||''
     rig.active=active
     rig.selected=!!selected
     rig.halo.isVisible=!!selected||active
     const hMat=rig.halo.material as StandardMaterial
     hMat.alpha=selected?.75:.34
     hMat.emissiveColor=Color3.FromHexString(selected?'#d97757':'#5b8c67')
     rig.bulb.material=getMat(active?'#5b8c67':color,.35,active?'#2e5438':'')
     rig.bubble.setEnabled(!!speaking)
   })
   Array.from(agents.keys()).forEach(id=>{
     if(!keep.has(id)){agents.get(id)!.root.dispose();agents.delete(id)}
   })
 }

 function focusMember(id:string){
   const rig=agents.get(id)
   if(!rig)return
   cameraTargetGoal=new Vector3(rig.root.position.x,1.1,rig.root.position.z)
   cameraRadiusGoal=11.5
 }

 function resetView(){
   cameraTargetGoal=new Vector3(0,1,0)
   cameraRadiusGoal=Math.max(19,Math.min(35,28*canvas.clientHeight/Math.max(1,canvas.clientWidth)))
 }

 scene.onPointerPick=(_,pick)=>{
   let node=pick.pickedMesh?.parent
   while(node&&!agents.has(node.name))node=node.parent
   if(node&&agents.has(node.name)){
     focusMember(node.name)
     select(node.name)
   }
 }

 const resize=new ResizeObserver(()=>{
   engine.resize()
   if(!cameraTargetGoal){
     camera.radius=Math.max(19,Math.min(35,28*canvas.clientHeight/Math.max(1,canvas.clientWidth)))
   }
 })
 resize.observe(canvas)

 let visible=true,lastFrame=0,frames=0,reported=0,lastTagPush=0
 const viewport=new IntersectionObserver(([e])=>{visible=e.isIntersecting})
 viewport.observe(canvas)

 function projectTags(){
   if(!options?.onTags)return
   const w=canvas.clientWidth,h=canvas.clientHeight
   if(w<10||h<10)return
   const vp=scene.getTransformMatrix()
   const vpRect=camera.viewport.toGlobal(w,h)
   const tags:WorldTag[]=[]
   agents.forEach((rig,id)=>{
     if(!rig.label)return
     const pos=Vector3.Project(
       new Vector3(rig.root.position.x,2.92,rig.root.position.z),
       Matrix.Identity(),vp,vpRect
     )
     if(pos.z>=0&&pos.z<=1&&pos.x>-40&&pos.x<w+40&&pos.y>-40&&pos.y<h+40){
       tags.push({key:id,text:rig.label,x:Math.round(pos.x),y:Math.round(pos.y),active:rig.active,selected:rig.selected})
     }
   })
   pins.forEach((card,place)=>{
     if(!card.isVisible)return
     const pos=Vector3.Project(card.position.add(new Vector3(0,.65,0)),Matrix.Identity(),vp,vpRect)
     if(pos.z>=0&&pos.z<=1){
       tags.push({key:'pin-'+place,text:placeNames[place]||place,x:Math.round(pos.x),y:Math.round(pos.y),pin:true})
     }
   })
   options.onTags(tags)
 }

 engine.runRenderLoop(()=>{
   const now=performance.now()
   if(document.hidden||!visible||now-lastFrame<(compact?32:15))return
   const dt=Math.min(60,now-lastFrame)
   const step=dt*.006
   lastFrame=now
   if(cameraTargetGoal){
     const lerp=reduce?1:Math.min(1,dt*.008)
     camera.target=Vector3.Lerp(camera.target,cameraTargetGoal,lerp)
     if(cameraRadiusGoal!=null)camera.radius+=(cameraRadiusGoal-camera.radius)*lerp
     if(Vector3.Distance(camera.target,cameraTargetGoal)<.05){cameraTargetGoal=null;cameraRadiusGoal=null}
   }
   agents.forEach(rig=>{
     if(rig.route.length){
       const delta=rig.route[0].subtract(rig.root.position)
       if(delta.length()<=step)rig.root.position.copyFrom(rig.route.shift()!)
       else rig.root.position.addInPlace(delta.normalize().scale(step))
     }
     rig.root.rotation.y=rig.active&&!reduce?Math.sin(now/540)*.35:0
     if(rig.halo.isVisible&&!reduce){
       const s=1+(Math.sin(now/420)*.06)
       rig.halo.scaling.set(s,s,1)
     }
   })
   scene.render()
   if(now-lastTagPush>=80){
     projectTags()
     lastTagPush=now
   }
   frames++
   if(now-reported>=500){
     canvas.dataset.frames=String(frames)
     canvas.dataset.sampleAt=String(now)
     reported=now
   }
 })
 return {update,setTheme:applyTheme,focusMember,resetView,close(){viewport.disconnect();resize.disconnect();engine.dispose()}}
}
