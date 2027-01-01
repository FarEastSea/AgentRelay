import {Engine} from '@babylonjs/core/Engines/engine'
import {Scene} from '@babylonjs/core/scene'
import {ArcRotateCamera} from '@babylonjs/core/Cameras/arcRotateCamera'
import {Vector3,Matrix} from '@babylonjs/core/Maths/math.vector'
import {Color3,Color4} from '@babylonjs/core/Maths/math.color'
import {HemisphericLight} from '@babylonjs/core/Lights/hemisphericLight'
import {DirectionalLight} from '@babylonjs/core/Lights/directionalLight'
import {PointLight} from '@babylonjs/core/Lights/pointLight'
import {ShadowGenerator} from '@babylonjs/core/Lights/Shadows/shadowGenerator'
import {GlowLayer} from '@babylonjs/core/Layers/glowLayer'
import {DynamicTexture} from '@babylonjs/core/Materials/Textures/dynamicTexture'
import {PBRMaterial} from '@babylonjs/core/Materials/PBR/pbrMaterial'
import {CreateSphere} from '@babylonjs/core/Meshes/Builders/sphereBuilder'
import {CreateBox} from '@babylonjs/core/Meshes/Builders/boxBuilder'
import {CreateCylinder} from '@babylonjs/core/Meshes/Builders/cylinderBuilder'
import {CreateTorus} from '@babylonjs/core/Meshes/Builders/torusBuilder'
import {CreateDisc} from '@babylonjs/core/Meshes/Builders/discBuilder'
import {TransformNode} from '@babylonjs/core/Meshes/transformNode'
import {Mesh} from '@babylonjs/core/Meshes/mesh'
import '@babylonjs/core/Culling/ray'
import '@babylonjs/core/Lights/Shadows/shadowGeneratorSceneComponent'

export type WorldMember={id:string,label?:string,color:string,active:boolean,place?:string,pins?:string[],speaking?:boolean,selected?:boolean}
export type WorldTag={key:string,text:string,x:number,y:number,active?:boolean,selected?:boolean,pin?:boolean}

// Procedural high-craft PBR miniature studio diorama (Claude warm parchment / charcoal + terracotta).
export function createWorld(
  canvas:HTMLCanvasElement,
  select:(id:string)=>void,
  options?:{theme?:'light'|'dark',onTags?:(tags:WorldTag[])=>void}
) {
 const compact=matchMedia('(max-width: 850px), (pointer: coarse)').matches
 const reduce=matchMedia('(prefers-reduced-motion: reduce)').matches
 const engine=new Engine(canvas,!compact,{preserveDrawingBuffer:false},false)
 engine.setHardwareScalingLevel(1/Math.min(window.devicePixelRatio||1,compact?1:1.75))
 const scene=new Scene(engine)
 scene.imageProcessingConfiguration.toneMappingEnabled=true
 scene.imageProcessingConfiguration.toneMappingType=1 // ACES Filmic
 scene.imageProcessingConfiguration.exposure=1.08
 scene.imageProcessingConfiguration.contrast=1.1

 const camera=new ArcRotateCamera('camera',-1.06,1.02,19.5,new Vector3(0,1.05,0),scene)
 camera.lowerRadiusLimit=5.2; camera.upperRadiusLimit=36; camera.upperBetaLimit=1.44
 camera.panningSensibility=0; camera.wheelPrecision=28; camera.attachControl(canvas,true)

 const skyLight=new HemisphericLight('sky',new Vector3(.2,1,.3),scene)
 const sunLight=new DirectionalLight('sun',new Vector3(-5,-10,4),scene)
 sunLight.position=new Vector3(11,20,-9)

 const warmLamps=[
   new PointLight('lampCafe',new Vector3(-7.8,3.2,0),scene),
   new PointLight('lampDesk',new Vector3(0,3.5,0),scene),
   new PointLight('lampMeet',new Vector3(7.8,3.2,0),scene),
 ]
 warmLamps.forEach(l=>{l.diffuse=Color3.FromHexString('#ffd0a1'); l.range=14})

 let shadows:ShadowGenerator|null=null
 if(!compact){
   shadows=new ShadowGenerator(2048,sunLight)
   shadows.useBlurExponentialShadowMap=true
   shadows.blurKernel=24
   shadows.darkness=.28
 }
 let glow:GlowLayer|null=null
 if(!compact){
   glow=new GlowLayer('glow',scene,{mainTextureFixedSize:256,blurKernelSize:28})
   glow.intensity=.34
 }

 // --- Procedural Canvas Textures ---
 function makeWoodTexture(name:string,baseHex:string,grainHex:string,darkPlankHex:string){
   const tex=new DynamicTexture(name,{width:512,height:512},scene,true)
   const ctx=tex.getContext() as unknown as CanvasRenderingContext2D
   const rows=8
   const rh=512/rows
   for(let r=0;r<rows;r++){
     ctx.fillStyle=r%2?baseHex:darkPlankHex
     ctx.fillRect(0,r*rh,512,rh)
     // Wood grain streaks
     ctx.strokeStyle=grainHex
     ctx.globalAlpha=.16
     for(let i=0;i<14;i++){
       ctx.lineWidth=1+(i%2)
       ctx.beginPath()
       const yy=r*rh+(i/14)*rh
       ctx.moveTo(0,yy)
       ctx.bezierCurveTo(170,yy+((i%3)-1)*4,340,yy-((i%3)-1)*4,512,yy)
       ctx.stroke()
     }
     ctx.globalAlpha=.22
     ctx.fillStyle='#1f1b16'
     ctx.fillRect(0,r*rh,512,2)
     // Staggered plank seam
     const seam=((r*173)%400)+60
     ctx.fillRect(seam,r*rh,2,rh)
   }
   ctx.globalAlpha=1
   tex.update()
   return tex
 }

 function makeRugTexture(){
   const tex=new DynamicTexture('rugTex',{width:512,height:512},scene,true)
   const ctx=tex.getContext()
   ctx.fillStyle='#d8b4a0'
   ctx.fillRect(0,0,512,512)
   // Soft woven bouclé noise
   for(let y=0;y<512;y+=6){
     for(let x=0;x<512;x+=6){
       ctx.fillStyle=(x+y)%12===0?'rgba(255,250,244,0.16)':'rgba(120,62,42,0.08)'
       ctx.fillRect(x,y,4,4)
     }
   }
   // Editorial inner border frame
   ctx.strokeStyle='rgba(250,246,238,0.65)'
   ctx.lineWidth=12
   ctx.strokeRect(28,28,456,456)
   ctx.strokeStyle='rgba(168,84,56,0.45)'
   ctx.lineWidth=4
   ctx.strokeRect(48,48,416,416)
   tex.update()
   return tex
 }

 function makeSlatWallTexture(baseHex:string,slatHex:string){
   const tex=new DynamicTexture('slatTex',{width:512,height:256},scene,true)
   const ctx=tex.getContext()
   ctx.fillStyle=baseHex
   ctx.fillRect(0,0,512,256)
   for(let x=0;x<512;x+=16){
     ctx.fillStyle=slatHex
     ctx.fillRect(x,0,9,256)
     ctx.fillStyle='rgba(0,0,0,0.08)'
     ctx.fillRect(x+9,0,2,256)
   }
   tex.update()
   return tex
 }

 function makeScreenTexture(variant:number){
   const tex=new DynamicTexture('scr-'+variant,{width:256,height:160},scene,true)
   const ctx=tex.getContext()
   ctx.fillStyle='#1f1e1d'
   ctx.fillRect(0,0,256,160);
   // Top window dots
   ['#e06c58','#e5c07b','#79a885'].forEach((c,i)=>{
     ctx.fillStyle=c; ctx.beginPath(); ctx.arc(16+i*12,14,3.5,0,Math.PI*2); ctx.fill()
   })
   if(variant%3===0){
     // Code editor mock
     const colors=['#d97757','#e5c07b','#98c379','#abb2bf','#61afef']
     for(let i=0;i<7;i++){
       ctx.fillStyle=colors[i%colors.length]
       const indent=(i%3)*12
       ctx.fillRect(20+indent,34+i*16,70+((i*41)%120),7)
     }
   }else if(variant%3===1){
     // Dashboard bars
     const heights=[40,78,56,94,68,84]
     heights.forEach((h,i)=>{
       ctx.fillStyle=i===3?'#d97757':'#6e8f7b'
       ctx.fillRect(28+i*34,138-h,20,h)
     })
   }else{
     // Chat threads
     for(let i=0;i<4;i++){
       ctx.fillStyle=i%2?'#363432':'rgba(217,119,87,0.38)'
       ctx.fillRect(i%2?22:86,32+i*28,146,18)
     }
   }
   tex.update()
   return tex
 }

 function makeBoardTexture(title:string,accent:string){
   const tex=new DynamicTexture('board-'+title,{width:512,height:256},scene,true)
   const ctx=tex.getContext()
   ctx.fillStyle='#faf7f0'
   ctx.fillRect(0,0,512,256)
   ctx.fillStyle=accent
   ctx.fillRect(0,0,512,38)
   ctx.fillStyle='#ffffff'
   ctx.font='bold 22px "Segoe UI", sans-serif'
   ctx.fillText(title,20,27)
   // Mini roadmap cards
   const cardCols=['#f4dfd3','#e2ece4','#f3e8c8','#dfe6f0']
   for(let col=0;col<3;col++){
     for(let row=0;row<2;row++){
       ctx.fillStyle=cardCols[(col+row)%4]
       ctx.fillRect(24+col*158,64+row*84,138,66)
       ctx.fillStyle='rgba(40,36,32,0.28)'
       ctx.fillRect(36+col*158,82+row*84,84,8)
       ctx.fillRect(36+col*158,100+row*84,56,6)
     }
   }
   tex.update()
   return tex
 }

 const woodFloorLight=makeWoodTexture('woodFloorL','#e7d3b7','#9c7852','#dfc7a6')
 const woodFloorDark=makeWoodTexture('woodFloorD','#352e27','#1c1712','#2e2822')
 const slatLight=makeSlatWallTexture('#efe9dc','#dfd2bd')
 const slatDark=makeSlatWallTexture('#262320','#332e29')
 const rugTex=makeRugTexture()
 const screenMats=[0,1,2].map(v=>{
   const m=new PBRMaterial('scrMat-'+v,scene)
   const t=makeScreenTexture(v)
   m.albedoTexture=t; m.emissiveTexture=t; m.emissiveIntensity=.85
   m.roughness=.25; m.metallic=.1
   return m
 })
 const cafeBoardMat=new PBRMaterial('cafeBoard',scene)
 cafeBoardMat.albedoTexture=makeBoardTexture('COFFEE & NOTES','#c96442')
 cafeBoardMat.roughness=.78; cafeBoardMat.metallic=0
 const meetBoardMat=new PBRMaterial('meetBoard',scene)
 meetBoardMat.albedoTexture=makeBoardTexture('ROADMAP & TASKS','#5b8c67')
 meetBoardMat.roughness=.78; meetBoardMat.metallic=0

 // --- PBR Material Cache ---
 const mats=new Map<string,PBRMaterial>()
 function pbr(hex:string,rough=.62,metal=.04,emissive='',emPower=.4,alpha=1){
   const key=`${hex}|${rough}|${metal}|${emissive}|${emPower}|${alpha}`
   if(!mats.has(key)){
     const m=new PBRMaterial(key,scene)
     m.albedoColor=Color3.FromHexString(hex)
     m.roughness=rough; m.metallic=metal
     if(emissive){m.emissiveColor=Color3.FromHexString(emissive); m.emissiveIntensity=emPower}
     if(alpha<1)m.alpha=alpha
     mats.set(key,m)
   }
   return mats.get(key)!
 }

 function box(m:PBRMaterial,x:number,y:number,z:number,w:number,h:number,d:number,parent?:TransformNode,cast=true){
   const mesh=CreateBox('b',{},scene)
   mesh.material=m; mesh.parent=parent||null; mesh.scaling.set(w,h,d); mesh.position.set(x,y,z)
   mesh.isPickable=!!parent
   if(shadows&&cast)shadows.addShadowCaster(mesh)
   return mesh
 }
 function orb(m:PBRMaterial,x:number,y:number,z:number,w:number,h:number,d:number,parent?:TransformNode,cast=true,seg=18){
   const mesh=CreateSphere('s',{segments:seg},scene)
   mesh.material=m; mesh.parent=parent||null; mesh.scaling.set(w,h,d); mesh.position.set(x,y,z)
   mesh.isPickable=!!parent
   if(shadows&&cast)shadows.addShadowCaster(mesh)
   return mesh
 }
 function cyl(m:PBRMaterial,x:number,y:number,z:number,dTop:number,dBot:number,h:number,parent?:TransformNode,cast=true){
   const mesh=CreateCylinder('c',{diameterTop:dTop,diameterBottom:dBot,height:h,tessellation:20},scene)
   mesh.material=m; mesh.parent=parent||null; mesh.position.set(x,y,z)
   mesh.isPickable=!!parent
   if(shadows&&cast)shadows.addShadowCaster(mesh)
   return mesh
 }

 // --- Architectural Island Shell ---
 const plinthMat=pbr('#2b2926',.72,.08)
 box(plinthMat,0,-.42,0,20.8,.58,9.2,undefined,false).receiveShadows=true
 const brassLip=pbr('#b88b5a',.32,.78)
 box(brassLip,0,-.11,0,20.4,.05,8.85,undefined,false)

 const mainFloorMat=new PBRMaterial('mainFloor',scene); mainFloorMat.roughness=.58; mainFloorMat.metallic=.02
 const mainFloor=box(mainFloorMat,0,0,0,12.2,.14,8.4,undefined,false); mainFloor.receiveShadows=true
 const cafeFloor=box(pbr('#e2d6c4',.66,.02),-7.8,0,0,3.8,.14,8.4,undefined,false); cafeFloor.receiveShadows=true
 const meetFloor=box(pbr('#dce0da',.66,.02),7.8,0,0,3.8,.14,8.4,undefined,false); meetFloor.receiveShadows=true

 const rugMat=new PBRMaterial('rugMat',scene); rugMat.albedoTexture=rugTex; rugMat.roughness=.94; rugMat.metallic=0
 const rug=box(rugMat,0,.095,0,8.4,.035,6.4,undefined,false); rug.receiveShadows=true

 const slatWallMat=new PBRMaterial('slatWall',scene); slatWallMat.roughness=.78; slatWallMat.metallic=.02
 const backWall=box(slatWallMat,0,1.72,4.16,20.2,3.4,.26,undefined,false); backWall.receiveShadows=true
 const topCrown=box(pbr('#c96442',.48,.06),0,3.46,4.16,20.4,.1,.34,undefined,false)

 // Subtle glass partition fins separating coffee & meeting zones
 for(const px of [-5.85,5.85]){
   box(pbr('#3e3b36',.35,.55),px,1.45,3.5,.06,2.8,1.2,undefined,false)
   box(pbr('#c8dae3',.1,.15,'',0,.24),px,1.45,2.2,.04,2.6,1.4,undefined,false)
 }

 // Recessed architectural windows with warm daylight glass
 for(const x of [-4,-1.3,1.4]){
   box(pbr('#d6cfc3',.5,.04),x,1.98,3.99,2.38,2.1,.1,undefined,false)
   const glass=box(pbr('#a5cddc',.12,.1,'#588598',.42,.78),x,1.98,3.92,2.18,1.9,.05,undefined,false)
   glass.isPickable=false
   box(pbr('#ede8de',.45,.04),x,1.98,3.86,.06,1.9,.06,undefined,false)
   box(pbr('#ede8de',.45,.04),x,2.08,3.86,2.18,.06,.06,undefined,false)
 }

 // --- Ergonomic Desks, Monitors & Swivel Chairs ---
 const oakMat=pbr('#cca982',.46,.04)
 const frameMat=pbr('#35322e',.38,.62)
 const keyMat=pbr('#f6f3eb',.52,.04)
 const chairSeatMat=pbr('#8a5a44',.85,.02)
 const bulbShadeMat=pbr('#c96442',.42,.12)
 const lampGlowMat=pbr('#ffe0b5',.2,0,'#ffbe73',1.3)

 for(const z of [-1.6,1.6]){
   const top=box(oakMat,0,.92,z,7.9,.13,1.12)
   top.receiveShadows=true
   for(const x of [-3.5,3.5])box(frameMat,x,.47,z,.12,.88,.76)
   box(frameMat,0,.38,z,7.0,.08,.08)
   for(let idx=0;idx<5;idx++){
     const x=-3+idx*1.5
     // Monitor stand + slim rounded bezel + live screen texture
     box(frameMat,x,1.18,z,.08,.44,.07)
     box(frameMat,x,.99,z,.36,.03,.24)
     box(frameMat,x,1.56,z,1.06,.68,.07)
     box(screenMats[idx%3],x,1.56,z-.042,.95,.56,.02,undefined,false)
     // Keyboard & mouse
     box(keyMat,x,1.01,z-.33,.68,.03,.22,undefined,false)
     orb(keyMat,x+.44,1.01,z-.33,.09,.04,.13,undefined,false,10)
     // Ergonomic chair positioned behind each station
     const cz=z-.96
     cyl(frameMat,x,.14,cz,.12,.68,.08)
     cyl(frameMat,x,.34,cz,.07,.07,.38)
     orb(chairSeatMat,x,.54,cz,.64,.12,.62,undefined,true,14)
     orb(chairSeatMat,x,.86,cz-.24,.58,.52,.11,undefined,true,14)
   }
 }

 // Warm desk lamps on desk ends
 for(const x of [-3.55,3.55]){
   cyl(brassLip,x,1.02,-1.6,.22,.26,.06)
   cyl(brassLip,x,1.32,-1.6,.04,.04,.58)
   cyl(bulbShadeMat,x,1.62,-1.6,.18,.42,.26)
   orb(lampGlowMat,x,1.48,-1.6,.16,.16,.16,undefined,false,12)
 }

 // Hanging pendant lights along studio ceiling rail
 for(const lx of [-7.8,0,7.8]){
   cyl(frameMat,lx,3.42,0,.04,.04,.65,undefined,false)
   cyl(bulbShadeMat,lx,3.04,0,.22,.62,.28,undefined,false)
   orb(lampGlowMat,lx,2.88,0,.24,.2,.24,undefined,false,12)
 }

 // --- Coffee Espresso Lounge (Left) & Meeting Zone (Right) ---
 for(const side of [-1,1]){
   const x=side*7.8
   box(side<0?cafeBoardMat:meetBoardMat,x,1.88,3.96,3.05,1.52,.08,undefined,false)
   box(frameMat,x,1.88,4.01,3.16,1.62,.06,undefined,false)
   const tbl=box(oakMat,x,.86,0,1.22,.14,4.7); tbl.receiveShadows=true
   for(const z of [-1.8,1.8])box(frameMat,x,.44,z,.68,.82,.14)
   if(side<0){
     // Espresso machine + ceramic cups
     box(pbr('#c96442',.28,.45),x,.96+.28,1.85,.62,.54,.52)
     box(brassLip,x,1.16,1.58,.38,.28,.08)
     for(const z of [-1.3,-.1,.9]){
       cyl(keyMat,x,1.06,z,.28,.24,.28)
       cyl(pbr('#4a2d1b',.3,.05),x,1.18,z,.22,.22,.04)
     }
   }else{
     // Notebooks + tablet on meeting table
     for(const z of [-1.4,0,1.4]){
       box(keyMat,x,.96,z,.66,.035,.46,undefined,false)
       box(pbr('#5b8c67',.5,.02),x-.12,.99,z,.18,.025,.28,undefined,false)
     }
   }
 }

 // Credenza with potted accent & art books
 box(oakMat,4.72,.9,0,1.28,1.68,2.15)
 const bookCols=['#2b2926','#c96442','#5b8c67','#6e8199','#c4944e']
 for(let i=0;i<5;i++)box(pbr(bookCols[i],.62,.02),4.72,2.02,i*.32-.64,.76,.56,.22)

 // Ribbed ceramic terracotta planters with layered botanical foliage
 const planterMat=pbr('#c77a58',.74,.02)
 const leafA=pbr('#4c7c57',.72,.02)
 const leafB=pbr('#699672',.68,.02)
 for(const [px,pz] of [[-5.25,-2.95],[5.25,-2.95],[-5.25,2.95],[5.25,2.95]]){
   cyl(planterMat,px,.38,pz,.68,.52,.68)
   const soil=cyl(pbr('#3c2d22',.95,0),px,.71,pz,.62,.62,.04,undefined,false)
   soil.receiveShadows=false
   cyl(pbr('#5c4532',.85,0),px,.98,pz,.08,.11,.56)
   orb(leafA,px,1.38,pz,.78,.86,.78,undefined,true,14)
   orb(leafB,px+.22,1.52,pz+.12,.52,.62,.52,undefined,true,12)
   orb(leafB,px-.2,1.24,pz-.16,.48,.52,.48,undefined,true,12)
 }

 // --- Day / Night Lighting Sync ---
 function applyTheme(theme:'light'|'dark'){
   if(theme==='dark'){
     scene.clearColor=new Color4(.122,.118,.114,1) // #1F1E1D
     scene.imageProcessingConfiguration.exposure=1.05
     skyLight.intensity=.42
     skyLight.diffuse=Color3.FromHexString('#e8d9c8')
     skyLight.groundColor=Color3.FromHexString('#1e1c1a')
     sunLight.intensity=.52
     sunLight.diffuse=Color3.FromHexString('#b8c4d9')
     warmLamps.forEach(l=>{l.intensity=1.85})
     scene.fogMode=Scene.FOGMODE_EXP2
     scene.fogDensity=.012
     scene.fogColor=Color3.FromHexString('#1f1e1d')
     mainFloorMat.albedoTexture=woodFloorDark
     slatWallMat.albedoTexture=slatDark
     cafeFloor.material=pbr('#2b2621',.68,.02)
     meetFloor.material=pbr('#272928',.68,.02)
     if(glow)glow.intensity=.48
   }else{
     scene.clearColor=new Color4(.980,.976,.961,1) // #FAF9F5
     scene.imageProcessingConfiguration.exposure=1.06
     skyLight.intensity=.92
     skyLight.diffuse=Color3.FromHexString('#fffdf8')
     skyLight.groundColor=Color3.FromHexString('#d6cfc2')
     sunLight.intensity=.85
     sunLight.diffuse=Color3.FromHexString('#fff1dc')
     warmLamps.forEach(l=>{l.intensity=.42})
     scene.fogMode=Scene.FOGMODE_EXP2
     scene.fogDensity=.005
     scene.fogColor=Color3.FromHexString('#faf9f5')
     mainFloorMat.albedoTexture=woodFloorLight
     slatWallMat.albedoTexture=slatLight
     cafeFloor.material=pbr('#e2d6c4',.66,.02)
     meetFloor.material=pbr('#dce0da',.66,.02)
     if(glow)glow.intensity=.24
   }
 }
 applyTheme(options?.theme||'light')

 // --- Stylized Cute Mascot Agents (Node Reuse!) ---
 type AgentRig={
   root:TransformNode
   body:TransformNode
   halo:Mesh
   bulb:Mesh
   eyes:Mesh[]
   bubble:TransformNode
   bodyColor:string
   label:string
   active:boolean
   selected:boolean
   route:Vector3[]
   baseY:number
 }
 const agents=new Map<string,AgentRig>()
 const pins=new Map(['cafe','desk','meeting'].map((place,i)=>{
   const card=box(pbr('#f6c967',.55,.02,'#996600',.25),(i-1)*7.8,2.78,3.62,.82,.64,.06,undefined,false)
   card.rotation.z=-.08
   card.isVisible=false
   return [place,card] as const
 }))
 const placeNames:Record<string,string>={cafe:'咖啡区',desk:'工位',meeting:'会议区'}

 let cameraTargetGoal:Vector3|null=null
 let cameraRadiusGoal:number|null=null

 function buildAgent(id:string,color:string):AgentRig{
   const root=new TransformNode(id,scene)
   const halo=CreateDisc('halo',{radius:.82,tessellation:36},scene)
   halo.parent=root; halo.position.set(0,.12,0); halo.rotation.x=Math.PI/2
   halo.isPickable=false
   const haloMat=new PBRMaterial('halo-'+id,scene)
   haloMat.albedoColor=Color3.FromHexString('#d97757')
   haloMat.emissiveColor=Color3.FromHexString('#d97757')
   haloMat.emissiveIntensity=.9
   haloMat.alpha=.55
   halo.material=haloMat; halo.isVisible=false

   const body=new TransformNode('body-'+id,scene)
   body.parent=root

   const darkShoe=pbr('#2b2926',.45,.1)
   const creamHead=pbr('#faf6ee',.38,.06)
   const visorMat=pbr('#1f1e1d',.18,.35)
   const coatMat=pbr(color,.48,.05)
   const scarfMat=pbr('#f0e5d5',.82,0)
   const eyeMat=pbr('#ffd9a8',.2,0,'#ffb870',1.4)

   // Grounded soft shadow base + rounded shoes
   for(const x of [-.16,.16])orb(darkShoe,x,.14,-.04,.24,.18,.34,body,true,12)
   // Cozy pill torso
   orb(coatMat,0,.86,0,.92,.98,.72,body,true,20)
   // Scarf / collar torus
   const scarf=CreateTorus('scarf',{diameter:.68,thickness:.16,tessellation:22},scene)
   scarf.material=scarfMat; scarf.parent=body; scarf.position.set(0,1.25,0); scarf.isPickable=true
   // Cute rounded head + glossy dark visor + warm glowing eyes
   orb(creamHead,0,1.72,0,.96,.82,.82,body,true,22)
   orb(visorMat,0,1.72,-.31,.72,.44,.22,body,true,18)
   const eyes=[-0.14,0.14].map(ex=>orb(eyeMat,ex,1.74,-.41,.075,.11,.04,body,false,10))
   // Side ear-cups / headphones
   for(const x of [-.48,.48])orb(coatMat,x,1.72,0,.14,.32,.26,body,true,12)
   // Floating nub hands
   for(const x of [-.54,.54])orb(creamHead,x,.92,-.06,.2,.24,.22,body,true,12)
   // Top beacon antenna
   cyl(frameMat,0,2.2,.0,.04,.04,.2,body,false)
   const bulb=orb(coatMat,0,2.34,0,.22,.22,.22,body,false,14)

   const bubble=new TransformNode('bubble-'+id,scene)
   bubble.parent=root
   orb(pbr('#faf8f3',.35,0),0,2.82,0,1.08,.44,.18,bubble,false,16)
   for(const x of [-.2,0,.2])orb(pbr('#c96442',.4,0,'#7a3c28',.3),x,2.82,-.11,.085,.085,.05,bubble,false,10)
   bubble.setEnabled(false)

   return {root,body,halo,bulb,eyes,bubble,bodyColor:color,label:'',active:false,selected:false,route:[],baseY:0}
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
     const end=new Vector3((i%5-2)*1.5,0,i<5?-2.72:.4)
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
     const hMat=rig.halo.material as PBRMaterial
     hMat.alpha=selected?.72:.34
     hMat.emissiveColor=Color3.FromHexString(selected?'#d97757':'#5b8c67')
     rig.bulb.material=pbr(active?'#79a885':color,.28,0,active?'#79a885':'',active?1.2:0)
     rig.bubble.setEnabled(!!speaking)
   })
   Array.from(agents.keys()).forEach(id=>{
     if(!keep.has(id)){agents.get(id)!.root.dispose();agents.delete(id)}
   })
 }

 function focusMember(id:string){
   const rig=agents.get(id)
   if(!rig)return
   cameraTargetGoal=new Vector3(rig.root.position.x,1.15,rig.root.position.z)
   cameraRadiusGoal=10.5
 }

 function resetView(){
   cameraTargetGoal=new Vector3(0,1.05,0)
   cameraRadiusGoal=Math.max(19,Math.min(34,27*canvas.clientHeight/Math.max(1,canvas.clientWidth)))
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
     camera.radius=Math.max(19,Math.min(34,27*canvas.clientHeight/Math.max(1,canvas.clientWidth)))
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
       new Vector3(rig.root.position.x,3.05,rig.root.position.z),
       Matrix.Identity(),vp,vpRect
     )
     if(pos.z>=0&&pos.z<=1&&pos.x>-40&&pos.x<w+40&&pos.y>-40&&pos.y<h+40){
       tags.push({key:id,text:rig.label,x:Math.round(pos.x),y:Math.round(pos.y),active:rig.active,selected:rig.selected})
     }
   })
   pins.forEach((card,place)=>{
     if(!card.isVisible)return
     const pos=Vector3.Project(card.position.add(new Vector3(0,.68,0)),Matrix.Identity(),vp,vpRect)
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
   let idx=0
   agents.forEach(rig=>{
     idx++
     if(rig.route.length){
       const delta=rig.route[0].subtract(rig.root.position)
       if(delta.length()<=step)rig.root.position.copyFrom(rig.route.shift()!)
       else rig.root.position.addInPlace(delta.normalize().scale(step))
     }
     if(!reduce){
       rig.body.position.y=Math.sin(now/520+idx*1.1)*(rig.active?.055:.025)
       rig.root.rotation.y=rig.active?Math.sin(now/540+idx)*.32:Math.sin(now/1800+idx)*.08
       // Subtle periodic blink
       const blinkPhase=(now+idx*1700)%4200
       const eyScale=blinkPhase>4080?.15:1
       rig.eyes.forEach(eye=>{eye.scaling.y=.11*eyScale})
     }
     if(rig.halo.isVisible&&!reduce){
       const s=1+(Math.sin(now/420)*.055)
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
