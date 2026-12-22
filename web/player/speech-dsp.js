/* Attach only to the dedicated local-file element; remote links retain native playback. */
(() => {
  const levels = Object.freeze({ off: 0, gentle: 3, balanced: 6, strong: 9 });
  const states = new WeakMap();
  const moduleURL = new URL('speech-worklet.js', document.currentScript.src).href;

  async function initialize(audio, state) {
    // Resume under a play/control gesture, before awaiting the external module.
    const context = state.context;
    await context.resume();
    await context.audioWorklet.addModule(moduleURL);
    if (state.mode === 'off' && !state.needBus) return;
    const node = new AudioWorkletNode(context, 'mariana-speech', {
      channelCount: 2, channelCountMode: 'clamped-max', outputChannelCount: [2],
    });
    // Set up both routes before capturing the element. A denied module or a
    // missing worklet therefore leaves the native player untouched.
    const dry = context.createGain(), wet = context.createGain();
    wet.gain.value = 0;
    const bus = context.createGain();
    bus.connect(context.destination);
    dry.connect(bus);
    node.connect(wet);
    wet.connect(bus);
    state.bus = bus;
    const source = context.createMediaElementSource(audio);
    source.connect(dry);
    source.connect(node);
    state.node = node;
    state.dry = dry;
    state.wet = wet;
    const reset = () => { node.port.postMessage('reset'); state.fx?.port.postMessage('reset'); };
    audio.addEventListener('loadstart', reset);
    audio.addEventListener('seeking', reset);
    // Never leak a delayed fragment while the element is paused or buffering.
    const transport=paused=>state.fx?.port.postMessage({pulseTransport:{
      paused,position:Number.isFinite(audio.currentTime)?audio.currentTime:0
    }});
    for (const event of ['seeking','waiting','pause','ended','loadstart'])
      audio.addEventListener(event,()=>transport(true));
    audio.addEventListener('playing',()=>transport(false));
    audio.addEventListener('seeked',()=>transport(audio.paused));
    node.onprocessorerror = () => {
      state.failed = true;
      dry.gain.value = 1;
      wet.gain.value = 0;
      audio.dispatchEvent(new Event('mariana-speech-bypass'));
    };
  }

  async function setLevel(audio, mode, needBus = false) {
    if (!Object.prototype.hasOwnProperty.call(levels, mode)) return false;
    let state = states.get(audio);
    if (!state && mode === 'off' && !needBus) return true;
    const Audio = window.AudioContext || window.webkitAudioContext;
    if (!Audio || !window.AudioWorkletNode) return mode === 'off';
    try {
      if (!state) {
        const context = new Audio();
        if (!context.audioWorklet) { await context.close(); return false; }
        state = { context, mode, failed: false, version: 0 };
        states.set(audio, state);
      }
      state.mode = mode;
      if (needBus) state.needBus = true;
      const version = ++state.version;
      if (state.failed) return mode === 'off';
      if (!state.node) {
        if (!state.loading && (mode !== 'off' || needBus)) {
          state.loading = initialize(audio, state).finally(() => { state.loading = null; });
        }
        await state.loading;
      }
      if (version !== state.version) return true;
      if (state.node) {
        if (state.context.state !== 'running') await state.context.resume();
        if (version !== state.version) return true;
        state.node.parameters.get('maxReduction').value = levels[mode];
        state.wet.gain.value = mode === 'off' ? 0 : 1;
        state.dry.gain.value = mode === 'off' ? 1 : 0;
      }
      return true;
    } catch {
      if (state?.dry) { state.dry.gain.value = 1; state.wet.gain.value = 0; }
      return false;
    }
  }
  async function setRack(audio, rack, moduleURL, enabled = Object.values(rack).some(Boolean)) {
    if (!await setLevel(audio, states.get(audio)?.mode || 'off', true)) return false;
    const state=states.get(audio);
    if (!state?.bus) return false;
    try {
      if (!state.fx && enabled) {
        if (!state.fxLoading) state.fxLoading=(async () => {
          await state.context.audioWorklet.addModule(moduleURL);
          const node=new AudioWorkletNode(state.context,'mariana-effects',{outputChannelCount:[2]});
          node.onprocessorerror=()=>{
            state.bus.disconnect();
            node.disconnect();
            state.bus.connect(state.context.destination);
            state.fx=null;
            state.routed=false;
            audio.dispatchEvent(new Event('mariana-fx-bypass'));
          };
          node.port.onmessage=({data})=>audio.dispatchEvent(new CustomEvent('mariana-fx-meter',{detail:data.meters}));
          state.fx=node;
        })().finally(()=>{state.fxLoading=null;});
        await state.fxLoading;
      }
      if (state.fx) {
        if (enabled) {
          state.fx.port.postMessage({...rack,position:audio.currentTime || 0,paused:audio.paused});
          if (!state.routed) {
            state.bus.disconnect();
            state.fx.connect(state.context.destination);
            state.bus.connect(state.fx);
          }
        } else {
          state.fx.port.postMessage({layers:[]});
          state.bus.disconnect();
          state.fx.disconnect();
          state.bus.connect(state.context.destination);
        }
        state.routed=enabled;
      }
      return true;
    } catch {
      state.routed=false;
      state.fx?.disconnect();
      state.bus.disconnect(); state.bus.connect(state.context.destination);
      return false;
    }
  }
  let duckRevision = 0;
  async function duck(audio, target, ms) {
    const revision = ++duckRevision;
    let state = states.get(audio);
    if (!state?.bus && target !== 1) {
      await setLevel(audio, state?.mode || 'off', true);
      state = states.get(audio);
    }
    if (!state?.bus || revision !== duckRevision) return;
    const param = state.bus.gain, time = state.context.currentTime;
    param.cancelScheduledValues(time);
    param.setValueAtTime(param.value,time);
    param.linearRampToValueAtTime(target,time + ms/1000);
  }
  window.MarianaSpeech = Object.freeze({ setLevel, setRack, duck });
})();
