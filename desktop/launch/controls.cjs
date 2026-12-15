const {ipcRenderer}=require('electron')
let state={}
function draw(){
  const maximize=document.getElementById('maximize')
  if (!maximize) return
  const label=state.maximized?'Restore':'Maximize'
  maximize.title=label
  maximize.setAttribute('aria-label',label)
  maximize.classList.toggle('restore',!!state.maximized)
  const button=document.getElementById('workspace')
  button.hidden=!state.attached && !state.failed
  button.textContent=state.failed?'Quit Mariana':'Show workspace'
  document.querySelector('[role=status]').textContent=state.failed?'Startup stopped. See the terminal for details.':state.attached?'Starting audio engine…':'Opening player…'
}
ipcRenderer.on('mariana:launch-state',(_event,next)=>{state=next;draw()})
window.addEventListener('DOMContentLoaded',()=>{
  for(const intent of ['minimize','maximize','workspace']){
    document.getElementById(intent).addEventListener('click',()=>ipcRenderer.send('mariana:launch-control',intent==='workspace'&&state.failed?'exit':intent))
  }
  draw()
})
