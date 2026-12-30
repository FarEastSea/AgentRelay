import {Engine} from '@babylonjs/core/Engines/engine'
import {Scene} from '@babylonjs/core/scene'
import {ArcRotateCamera} from '@babylonjs/core/Cameras/arcRotateCamera'
import {Vector3} from '@babylonjs/core/Maths/math.vector'
import {Color3,Color4} from '@babylonjs/core/Maths/math.color'
import {HemisphericLight} from '@babylonjs/core/Lights/hemisphericLight'
import {DirectionalLight} from '@babylonjs/core/Lights/directionalLight'
import {CreateSphere} from '@babylonjs/core/Meshes/Builders/sphereBuilder'
import {CreateBox} from '@babylonjs/core/Meshes/Builders/boxBuilder'
import {StandardMaterial} from '@babylonjs/core/Materials/standardMaterial'
import {TransformNode} from '@babylonjs/core/Meshes/transformNode'
import '@babylonjs/core/Culling/ray'

export function createWorld(canvas:HTMLCanvasElement, select:(id:string)=>void) {
 const compact=matchMedia('(max-width: 850px), (pointer: coarse)').matches
 const reduce=matchMedia('(prefers-reduced-motion: reduce)').matches
 const engine=new Engine(canvas,!compact,{preserveDrawingBuffer:false},false)
 engine.setHardwareScalingLevel(1/Math.min(window.devicePixelRatio||1,compact?1:1.5))
 const scene=new Scene(engine)
 scene.clearColor=new Color4(.83,.89,.86,1)
 const camera=new ArcRotateCamera('camera',-1.08,1.01,16,new Vector3(0,1,0),scene)
 camera.lowerRadiusLimit=6; camera.upperRadiusLimit=36;camera.upperBetaLimit=1.45
 camera.panningSensibility=0; camera.wheelPrecision=30;camera.attachControl(canvas,true)
 new HemisphericLight('sky',new Vector3(.2,1,.3),scene).intensity=.88
 new DirectionalLight('sun',new Vector3(-3,-6,1),scene).intensity=.78
 const mats=new Map<string,StandardMaterial>()
 const blue='#213e48',wood='#c78449',white='#fff4d6',mint='#459c82',leaf='#407a59'
 function shape(c:string,x:number,y:number,z:number,w:number,h:number,d:number,parent?:TransformNode,round=false){
   const m=round?CreateSphere('orb',{segments:10},scene):CreateBox('block',{},scene)
   if(!mats.has(c)){
     const mat=new StandardMaterial(c,scene);mat.diffuseColor=Color3.FromHexString(c)
     mat.specularColor=Color3.Black();mats.set(c,mat)
   }
   m.material=mats.get(c)!;m.parent=parent||null;m.scaling.set(w,h,d);m.position.set(x,y,z)
   m.isPickable=!!parent
   return m
 }
 shape(blue,0,-.32,0,12.4,.5,8.4)
 for(let i=0;i<16;i++)shape(i%2?'#edc895':'#e6c08a',0,0,i*.5-3.75,12,.16,.49)
 shape('#a2c8bf',0,1.6,4,12,3.1,.25)
 shape('#f9e4b6',-6,1.6,2.9,.25,3.1,2)
 for(const x of [-4,-1.5,1]){
    shape(white,x,1.98,3.83,2.35,2,.12)
    shape('#95cada',x,1.98,3.74,2.1,1.8,.1)
    shape(white,x,1.98,3.66,.08,1.8,.1)
    shape(white,x,2.14,3.66,2.1,.08,.1)
 }
 shape(blue,-5.8,1.95,2.9,.12,1.75,1.8)
 for(let i=0;i<7;i++)shape(i%2?'#ffd569':'#ed9775',-5.69,2.25-i%2*.55,2.2+i*.22,.12,.4,.32)
 for(const x of [-5.15,5.15])for(const z of [-3,3]){
   shape('#c66c46',x,.45,z,.65,.75,.65)
   for(let i=-1;i<=1;i++)shape(i?leaf:mint,x+i*.21,1.12,z,.44,1.1,.52,undefined,true).rotation.z=i*-.48
 }
 shape('#d27959',0,.1,0,8,.03,6.3)
 for(const z of [-1.6,1.6]){
   shape(wood,0,.93,z,7.8,.16,1.05)
   for(const x of [-3.4,3.4])shape(blue,x,.53,z,.21,.86,.74)
   for(const x of [-3,-1.5,0,1.5,3]){
     shape(blue,x,1.24,z,.12,.46,.1)
     shape(blue,x,1.58,z,1.05,.7,.1)
     shape('#89d2ba',x,1.58,z-.06,.92,.54,.03)
     shape(white,x,1.04,z-.33,.8,.05,.23)
   }
 }
 shape(wood,4.65,.95,.28,1.35,1.8,2.3)
 for(let i=0;i<5;i++)shape([blue,mint,white][i%3],4.65,2.13,i*.31-.4,.9,.56,.24)
 // Project meeting space and coffee alcove on opposite sides of the desks.
 for(const side of [-1,1]){
   const x=side*7.8
   shape(blue,x,-.32,0,3.7,.5,8.4)
   shape(side<0?'#c5dace':'#b9d6e8',x,0,0,3.7,.16,8)
   shape(side<0?leaf:blue,x,1.6,4,3.7,3.1,.25)
   shape(white,x,1.95,3.8,2.75,1.52,.1)
   for(let i=0;i<4;i++)shape(side<0?wood:mint,x-.64+i*.4,1.65,3.71,.23,.2+i*.17,.06)
   shape(wood,x,.86,0,1.14,.18,4.6)
   for(const z of [-1.8,1.8])shape(blue,x,.46,z,.7,.8,.25)
   for(const z of [-1.5,0,1.5]){
      if(side<0){shape(white,x,1.08,z,.32,.34,.32);shape('#624326',x,1.26,z,.22,.02,.22)}
      else shape(white,x,1,z,.7,.04,.47)
   }
 }
 const people=new Map<string,TransformNode>()
 const pins=new Map(['cafe','desk','meeting'].map((place,i)=>{
   const card=shape('#ffd45e',(i-1)*7.8,2.65,3.55,.85,.68,.07)
   card.rotation.z=-.12
   card.isVisible=false
   return [place,card] as const
 }))
 let prev=''
 function update(data:{id:string,color:string,active:boolean,place?:string,pins?:string[],speaking?:boolean}[]){
    const next=JSON.stringify(data)
    if(prev===next)return
    prev=next
    pins.forEach((card,place)=>card.isVisible=!!data[0]?.pins?.includes(place))
    const previous=new Map(Array.from(people,([id,n])=>[id,n.position.clone()] as const))
    people.forEach(n=>n.dispose());people.clear()
    const slots={cafe:0,meeting:0}
    data.slice(0,10).forEach(({id,color,active,place,speaking},i)=>{
      const n=new TransformNode(id,scene);people.set(id,n)
      n.position.set((i%5-2)*1.5,0,i<5?-2.78:.34)
      if(place==='cafe'||place==='meeting'){
        const k=slots[place]++
        n.position.set((place==='cafe'?-1:1)*(k<5?6.65:8.95),0,(k%5-2)*1.32)
      }
      const start=previous.get(id),end=n.position.clone()
      const route=(!reduce&&start&&!start.equals(end))?[start.clone(),end.clone(),end]:[]
      if(route.length){
        n.position.copyFrom(start!)
        route[0].z=route[1].z=-3.36
      }
      n.metadata={active,route}
      if(speaking){
        shape(white,0,2.65,0,1.1,.49,.22,n,true)
        for(const x of [-.2,0,.2])shape(blue,x,2.65,-.12,.085,.085,.065,n,true)
      }
      shape(blue,0,.16,0,1.14,.09,.78,n,true)
      for(const x of [-.17,.17]) shape(blue,x,.46,0,.24,.54,.31,n)
      shape(color,0,.97,0,.89,.85,.64,n,true)
      shape(white,0,1.6,0,.91,.83,.8,n,true)
      shape(blue,0,1.62,-.34,.71,.45,.16,n,true)
      for(const x of [-.13,.13])shape('#b1fbdb',x,1.62,-.418,.062,.11,.035,n,true)
      for(const x of [-.46,.46])shape(color,x,1.01,0,.22,.53,.26,n,true)
      shape(active?'#ffcd38':color,0,2.18,0,.24,.24,.24,n,true)
    })
 }
 scene.onPointerPick=(_,pick)=>{const id=pick.pickedMesh?.parent?.name;if(id)select(id)}
 const resize=new ResizeObserver(()=>{engine.resize();camera.radius=Math.max(18,Math.min(35,27*canvas.clientHeight/canvas.clientWidth))})
 resize.observe(canvas)
 let visible=true,lastFrame=0,frames=0,reported=0
 const viewport=new IntersectionObserver(([e])=>{visible=e.isIntersecting})
 viewport.observe(canvas)
 engine.runRenderLoop(()=>{
   const now=performance.now()
   if(document.hidden||!visible||now-lastFrame<(compact?32:15))return
   const step=Math.min(60,now-lastFrame)*.006
   lastFrame=now
   people.forEach(n=>{
     const route=n.metadata.route
     if(route.length){
       const delta=route[0].subtract(n.position)
       if(delta.length()<=step)n.position.copyFrom(route.shift())
       else n.position.addInPlace(delta.normalize().scale(step))
     }
     n.rotation.y=n.metadata.active&&!reduce?Math.sin(now/540)*.4:0
   })
   scene.render()
   frames++
   if(now-reported>=500){
     canvas.dataset.frames=String(frames)
     canvas.dataset.sampleAt=String(now)
     reported=now
   }
 })
 return {update,close(){viewport.disconnect();resize.disconnect();engine.dispose()}}
}
