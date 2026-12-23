const errorBox=document.querySelector('#auth-error')
function alertUser(message){
  errorBox.textContent=message
  errorBox.hidden=false
  errorBox.scrollIntoView({block:'nearest'})
}
document.addEventListener('allauth.error',event=>{
  const reason=event.detail.exception.name
  alertUser(reason==='InvalidStateError'?'This passkey is already registered.':
    'Passkey verification did not finish. Retry with your device unlocked or use another sign-in method.')
})
if(!window.PublicKeyCredential || !window.isSecureContext){
  for(const id of ['passkey_login','mfa_webauthn_add','mfa_webauthn_authenticate']){
    const button=document.getElementById(id)
    if(button){button.disabled=true;alertUser('Passkeys need a supported browser on HTTPS or localhost.')}
  }
}
if('serviceWorker' in navigator) navigator.serviceWorker.register('/sw.js')
const draft=document.querySelector('[data-draft]')
if(draft){
 const key=draft.dataset.draft
 if(!draft.querySelector('.errorlist') && sessionStorage[key]){
   const values=JSON.parse(sessionStorage[key])
   for(const field of draft.elements){
     if(field.type==='checkbox')field.checked=values[field.name]?.includes(field.value)??false
     else if(values[field.name])field.value=values[field.name][0]
   }
 }
 draft.oninput=()=>{
   const data=new FormData(draft),values={}
   for(const [name,value] of data)if(typeof value==='string'&&name!=='csrfmiddlewaretoken')values[name]=data.getAll(name)
   sessionStorage[key]=JSON.stringify(values)
 }
}
if(location.pathname==='/desk/' && document.querySelector('.notice')?.textContent.includes('Saved successfully')){
 for(const key of Object.keys(sessionStorage))if(/-(profile|school)$/.test(key))sessionStorage.removeItem(key)
}
const test=document.querySelector('#test')
if(test){
 const timer=document.querySelector('#timer'),statusText=document.querySelector('#saved')
 const due=Date.parse(timer.dataset.due)
 let wait,queue=Promise.resolve()
 function save(action='save'){
   const body=new FormData(test)
   body.set('action',action)
   queue=queue.then(async()=>{
     try{
       const result=await fetch(location.href,{method:'POST',body,keepalive:true})
       if(!(await result.json()).saved)throw Error()
       statusText.textContent='Saved'
     }catch{statusText.textContent='Offline. Keep this tab open to retry.'}
   })
 }
 test.oninput=()=>{clearTimeout(wait);wait=setTimeout(()=>save(),350)}
 window.addEventListener('online',()=>save())
 document.addEventListener('visibilitychange',()=>{if(document.hidden)save('hidden')})
 setInterval(()=>{
   const left=Math.max(0,Math.ceil((due-Date.now())/1000))
   timer.textContent=Math.floor(left/60)+':'+String(left%60).padStart(2,'0')+' left'
   if(!left && navigator.onLine)test.submit()
 },1000)
}
const video=document.querySelector('#id_video')
if(video){
 const form=video.form
 const progress=document.createElement('progress'),info=document.createElement('p')
 info.setAttribute('role','status')
 progress.hidden=true
 form.append(progress,info)
 video.accept='video/mp4,video/webm'
 video.onchange=()=>{
   const file=video.files[0]
   if(file)info.textContent=(file.size/1048576).toFixed(1)+' MB of data. Choose this same file later to resume.'
 }
 form.onsubmit=async e=>{
   const file=video.files[0]
   if(!file)return
   e.preventDefault()
   if(file.size>104857600 || !file.size || form.elements.live_slot.value){
     info.textContent='Select a video up to 100 MB and leave the live slot blank.'
     return
   }
   const button=form.querySelector('button')
   button.disabled=true
   progress.hidden=false
   progress.max=file.size
   let offset=-1
   try{
     while(true){
       const data=new FormData(form)
       data.delete('video')
       data.set('offset',offset)
       data.set('size',file.size)
       data.set('filename',file.name)
       data.set('key',file.name+':'+file.lastModified)
       if(offset>=0 && offset<file.size)data.set('chunk',file.slice(offset,offset+1048576))
       const response=await fetch('/api/v1/demo-lessons/upload/',{method:'POST',body:data})
       const result=await response.json()
       if(result.error){info.textContent=result.error;break}
       if(result.done){location.assign('/desk/');return}
       if(!Number.isInteger(result.offset))throw Error()
       progress.value=offset=result.offset
       info.textContent=offset===file.size?'Checking file…':Math.round(offset/file.size*100)+'% uploaded'
     }
   }catch{info.textContent='Upload interrupted. Retry with the same file to resume.'}
   button.disabled=false
   button.textContent='Retry upload'
 }
}
const toggle=document.querySelector('.toggle')
function closeMenu(){toggle.setAttribute('aria-expanded','false');document.querySelector('nav').classList.remove('open')}
toggle.addEventListener('click',()=>{
 if(toggle.getAttribute('aria-expanded')==='true')return closeMenu()
 toggle.setAttribute('aria-expanded','true')
 document.querySelector('nav').classList.add('open')
 document.querySelector('#navlinks a').focus()
})
document.addEventListener('keydown',e=>{if(e.key==='Escape' && toggle.getAttribute('aria-expanded')==='true'){closeMenu();toggle.focus()}})
document.addEventListener('click',e=>{if(!e.target.closest('nav'))closeMenu()})
document.querySelector('.sort select')?.addEventListener('change',e=>e.target.form.requestSubmit())
