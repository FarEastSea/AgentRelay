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
import {CreateDisc} from '@babylonjs/core/Meshes/Builders/discBuilder'
import {StandardMaterial} from '@babylonjs/core/Materials/standardMaterial'
import {TransformNode} from '@babylonjs/core/Meshes/transformNode'
import {Mesh} from '@babylonjs/core/Meshes/mesh'
import '@babylonjs/core/Culling/ray'
import '@babylonjs/core/Lights/Shadows/shadowGeneratorSceneComponent'

export type WorldMember={id:string,label?:string,color:string,active:boolean,place?:string,pins?:string[],speaking?:boolean,selected?:boolean}
export type WorldTag={key:string,text:string,x:number,y:number,active?:boolean,selected?:boolean,pin?:boolean}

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
 const camera=new ArcRotateCamera('camera',-1.08,1.01,18,new Vector3(0,1,0),scene)
 camera.lowerRadiusLimit=5.5; camera.upperRadiusLimit=38; camera.upperBetaLimit=1.45
 camera.panningSensibility=0; camera.wheelPrecision=28; camera.attachControl(canvas,true)

 const skyLight=new HemisphericLight('sky',new Vector3(.2,1,.3),scene)
 const sunLight=new DirectionalLight('sun',new Vector3(-4,-8,3),scene)
 sunLight.position=new Vector3(8,16,-6)
 let shadows:ShadowGenerator|null=null
 if(!compact){
   shadows=new ShadowGenerator(1024,sunLight)
   shadows.useBlurExponentialShadowMap=true
   shadows.blurKernel=16
 }

 const mats=new Map<string,StandardMaterial>()
 function getMat(hex:string,spec=.12){
   const key=hex+'|'+spec
   if(!mats.has(key)){
     const mat=new StandardMaterial(key,scene)
     mat.diffuseColor=Color3.FromHexString(hex)
     mat.specularColor=new Color3(spec,spec,spec)
     mat.specularPower=28
     mats.set(key,mat)
   }
   return mats.get(key)!
 }

 function applyTheme(theme:'light'|'dark'){
   if(theme==='dark'){
     scene.clearColor=new Color4(.06,.11,.10,1)
     skyLight.intensity=.52
     skyLight.diffuse=Color3.FromHexString('#9ad1c2')
     skyLight.groundColor=Color3.FromHexString('#142522')
     sunLight.intensity=.92
     sunLight.diffuse=Color3.FromHexString('#ffdca8')
     scene.fogMode=Scene.FOGMODE_EXP2
     scene.fogDensity=.014
     scene.fogColor=Color3.FromHexString('#101c1a')
   }else{
     scene.clearColor=new Color4(.87,.92,.89,1)
     skyLight.intensity=.92
     skyLight.diffuse=Color3.FromHexString('#ffffff')
     skyLight.groundColor=Color3.FromHexString('#9ebcb1')
     sunLight.intensity=.76
     sunLight.diffuse=Color3.FromHexString('#fff4dc')
     scene.fogMode=Scene.FOGMODE_EXP2
     scene.fogDensity=.008
     scene.fogColor=Color3.FromHexString('#dce7e1')
   }
 }
 applyTheme(options?.theme||'light')

 const blue='#213e48',wood='#c78449',white='#f6efd9',mint='#459c82',leaf='#407a59'
 function shape(c:string,x:number,y:number,z:number,w:number,h:number,d:number,parent?:TransformNode,round=false,spec=.12,castShadow=true){
   const m=round?CreateSphere('orb',{segments:12},scene):CreateBox('block',{},scene)
   m.material=getMat(c,spec); m.parent=parent||null; m.scaling.set(w,h,d); m.position.set(x,y,z)
   m.isPickable=!!parent
   if(shadows&&castShadow)shadows.addShadowCaster(m)
   return m
 }

 // Ground platform & soft floor slab
 const base=shape(blue,0,-.34,0,12.4,.5,8.4,undefined,false,.08,false); base.receiveShadows=true
 for(let i=0;i<16;i++){
   const plank=shape(i%2?'#e7c494':'#deb985',0,0,i*.5-3.75,12,.16,.49,undefined,false,.1,false)
   plank.receiveShadows=true
 }
 const backWall=shape('#98bfb5',0,1.6,4,12,3.1,.25,undefined,false,.04,false); backWall.receiveShadows=true
 const leftWall=shape('#f0dcaf',-6,1.6,2.9,.25,3.1,2,undefined,false,.04,false); leftWall.receiveShadows=true
 for(const x of [-4,-1.5,1]){
   shape(white,x,1.98,3.83,2.35,2,.12,undefined,false,.06,false)
   const glass=shape('#8cc4d6',x,1.98,3.74,2.1,1.8,.1,undefined,false,.35,false)
   const gMat=glass.material as StandardMaterial
   gMat.emissiveColor=Color3.FromHexString('#1e4552')
   shape(white,x,1.98,3.66,.08,1.8,.1,undefined,false,.06,false)
   shape(white,x,2.14,3.66,2.1,.08,.1,undefined,false,.06,false)
 }
 shape(blue,-5.8,1.95,2.9,.12,1.75,1.8,undefined,false,.1,false)
 for(let i=0;i<7;i++)shape(i%2?'#ffd569':'#ed9775',-5.69,2.25-i%2*.55,2.2+i*.22,.12,.4,.32,undefined,false,.05,false)
 for(const x of [-5.15,5.15])for(const z of [-3,3]){
   shape('#c66c46',x,.45,z,.65,.75,.65,undefined,false,.08)
   for(let i=-1;i<=1;i++)shape(i?leaf:mint,x+i*.21,1.12,z,.44,1.1,.52,undefined,true,.06).rotation.z=i*-.48
 }
 const rug=shape('#c97658',0,.1,0,8,.03,6.3,undefined,false,.02,false); rug.receiveShadows=true
 for(const z of [-1.6,1.6]){
   const desk=shape(wood,0,.93,z,7.8,.16,1.05,undefined,false,.16)
   desk.receiveShadows=true
   for(const x of [-3.4,3.4])shape(blue,x,.53,z,.21,.86,.74)
   for(const x of [-3,-1.5,0,1.5,3]){
     shape(blue,x,1.24,z,.12,.46,.1)
     shape(blue,x,1.58,z,1.05,.7,.1,undefined,false,.22)
     const screen=shape('#74c9b1',x,1.58,z-.06,.92,.54,.03,undefined,false,.35,false)
     ;(screen.material as StandardMaterial).emissiveColor=Color3.FromHexString('#144a3c')
     shape(white,x,1.04,z-.33,.8,.05,.23,undefined,false,.1,false)
   }
 }
 shape(wood,4.65,.95,.28,1.35,1.8,2.3,undefined,false,.12)
 for(let i=0;i<5;i++)shape([blue,mint,white][i%3],4.65,2.13,i*.31-.4,.9,.56,.24,undefined,false,.1)

 // Coffee alcove & meeting room
 for(const side of [-1,1]){
   const x=side*7.8
   shape(blue,x,-.34,0,3.7,.5,8.4,undefined,false,.08,false)
   const floor=shape(side<0?'#bdd4c6':'#b3d0e3',x,0,0,3.7,.16,8,undefined,false,.08,false); floor.receiveShadows=true
   const wall=shape(side<0?leaf:blue,x,1.6,4,3.7,3.1,.25,undefined,false,.05,false); wall.receiveShadows=true
   shape(white,x,1.95,3.8,2.75,1.52,.1,undefined,false,.05,false)
   for(let i=0;i<4;i++)shape(side<0?wood:mint,x-.64+i*.4,1.65,3.71,.23,.2+i*.17,.06,undefined,false,.05,false)
   const tbl=shape(wood,x,.86,0,1.14,.18,4.6,undefined,false,.16); tbl.receiveShadows=true
   for(const z of [-1.8,1.8])shape(blue,x,.46,z,.7,.8,.25)
   for(const z of [-1.5,0,1.5]){
     if(side<0){shape(white,x,1.08,z,.32,.34,.32,undefined,false,.2);shape('#624326',x,1.26,z,.22,.02,.22,undefined,false,.05,false)}
     else shape(white,x,1,z,.7,.04,.47,undefined,false,.05,false)
   }
 }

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
   const card=shape('#ffd45e',(i-1)*7.8,2.65,3.55,.85,.68,.07,undefined,false,.08,false)
   card.rotation.z=-.12
   card.isVisible=false
   return [place,card] as const
 }))
 const placeNames:Record<string,string>={cafe:'咖啡区',desk:'工位',meeting:'会议区'}

 let cameraTargetGoal:Vector3|null=null
 let cameraRadiusGoal:number|null=null

 function buildAgent(id:string,color:string):AgentRig{
   const root=new TransformNode(id,scene)
   const halo=CreateDisc('halo',{radius:.76,tessellation:28},scene)
   halo.parent=root; halo.position.set(0,.12,0); halo.rotation.x=Math.PI/2
   halo.isPickable=false
   const haloMat=new StandardMaterial('halo-'+id,scene)
   haloMat.diffuseColor=Color3.FromHexString('#31b596')
   haloMat.emissiveColor=Color3.FromHexString('#1e7a64')
   haloMat.alpha=.55
   halo.material=haloMat; halo.isVisible=false

   shape(blue,0,.16,0,1.14,.09,.78,root,true,.15)
   for(const x of [-.17,.17])shape(blue,x,.46,0,.24,.54,.31,root,false,.14)
   shape(color,0,.97,0,.89,.85,.64,root,true,.22)
   shape(white,0,1.6,0,.91,.83,.8,root,true,.22)
   shape(blue,0,1.62,-.34,.71,.45,.16,root,true,.3)
   for(const x of [-.13,.13]){
     const eye=shape('#b1fbdb',x,1.62,-.418,.062,.11,.035,root,true,.4,false)
     ;(eye.material as StandardMaterial).emissiveColor=Color3.FromHexString('#59e5b3')
   }
   for(const x of [-.46,.46])shape(color,x,1.01,0,.22,.53,.26,root,true,.2)
   const bulb=shape(color,0,2.18,0,.24,.24,.24,root,true,.3,false)

   const bubble=new TransformNode('bubble-'+id,scene)
   bubble.parent=root
   shape(white,0,2.65,0,1.1,.49,.22,bubble,true,.1,false)
   for(const x of [-.2,0,.2])shape(blue,x,2.65,-.12,.085,.085,.065,bubble,true,.1,false)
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
       const via=rig.root.position.clone()
       via.z=-3.36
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
     hMat.alpha=selected?.75:.32
     hMat.emissiveColor=Color3.FromHexString(selected?'#ffd45e':'#259b80')
     rig.bulb.material=getMat(active?'#ffcd38':color,.35)
     ;(rig.bulb.material as StandardMaterial).emissiveColor=active?Color3.FromHexString('#7a5900'):Color3.Black()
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
   cameraRadiusGoal=Math.max(18,Math.min(35,27*canvas.clientHeight/Math.max(1,canvas.clientWidth)))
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
     camera.radius=Math.max(18,Math.min(35,27*canvas.clientHeight/Math.max(1,canvas.clientWidth)))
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
       new Vector3(rig.root.position.x,2.9,rig.root.position.z),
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
