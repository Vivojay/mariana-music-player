/* Stereo local monitor; the host never routes a remote media URL into this node. */
const impulse = [
  [.004,.25,.02], [.011,.19,-.04], [.019,-.16,.11], [.027,.14,.04],
  [.039,-.11,-.08], [.061,.09,.07], [.083,.07,-.05], [.112,-.05,.04],
  [.156,.035,.028], [.207,-.023,.02], [.267,.017,-.012], [.337,.01,.009],
];
const nonEffectKeys = new Set(['chorus_rate','chorus_depth','delay_time','delay_repeats','room_size','pan_rate',
  'convolve_size','reverb_decay','mix','retune_ms','tune_key','tune_notes','tune_scale','preserve_formants']);
function audible(rack) {
  return rack.mix !== 0 && Object.entries(rack).some(([key,value]) =>
    !nonEffectKeys.has(key) && !/^(low|mid|high|band)_/.test(key) && (key === 'width' ? value !== 100 : value !== 0));
}

class RadixFFT {
  constructor(size) {
    this.size=size;
    this.reverse=new Uint16Array(size);
    for (let i=1;i<size;i++) this.reverse[i]=(this.reverse[i>>1]>>1)|((i&1)*(size>>1));
    this.cos=Float64Array.from({length:size/2},(_,i)=>Math.cos(2*Math.PI*i/size));
    this.sin=Float64Array.from({length:size/2},(_,i)=>Math.sin(2*Math.PI*i/size));
  }
  transform(real,imag,inverse=false) {
    const {size,reverse,cos,sin}=this;
    for (let i=0;i<size;i++) {
      const j=reverse[i];
      if (j<=i) continue;
      const r=real[i], q=imag[i];
      real[i]=real[j]; imag[i]=imag[j]; real[j]=r; imag[j]=q;
    }
    for (let width=2;width<=size;width*=2) {
      const half=width/2, stride=size/width;
      for (let start=0;start<size;start+=width) {
        for (let j=0;j<half;j++) {
          const a=start+j, b=a+half, angle=j*stride;
          const c=cos[angle], s=inverse ? sin[angle] : -sin[angle];
          const r=real[b]*c-imag[b]*s, q=real[b]*s+imag[b]*c;
          real[b]=real[a]-r; imag[b]=imag[a]-q;
          real[a]+=r; imag[a]+=q;
        }
      }
    }
    if (inverse) {
      for (let i=0;i<size;i++) { real[i]/=size; imag[i]/=size; }
    }
  }
}

class FormantShifter {
  constructor(rate) {
    const size=2**Math.round(Math.log2(rate*2048/48000));
    this.size=size;
    this.hop=size/4;
    this.fft=new RadixFFT(size);
    this.window=Float64Array.from({length:size},(_,i)=>Math.sin(Math.PI*(i+.5)/size));
    this.lifter=Float64Array.from({length:size},(_,i)=>
      Math.max(0,Math.min(1,(.0024-Math.min(i,size-i)/rate)/.0012)));
    this.band=Float64Array.from({length:size/2+1},(_,i)=>{
      const hz=i*rate/size;
      return Math.max(0,Math.min(1,(hz-85)/160))*Math.max(0,Math.min(1,(8500-hz)/3200));
    });
    this.input=[new Float64Array(size),new Float64Array(size)];
    this.output=[new Float64Array(size),new Float64Array(size)];
    this.real=new Float64Array(size); this.imag=new Float64Array(size);
    this.envelope=new Float64Array(size); this.scratch=new Float64Array(size);
    this.sample=new Float64Array(2);
    this.reset();
  }
  reset() {
    this.index=0;
    for (const channel of this.input) channel.fill(0);
    for (const channel of this.output) channel.fill(0);
  }
  shift(left,right,semitones) {
    const {index,input,output,size}=this;
    this.sample[0]=output[0][index]; this.sample[1]=output[1][index];
    output[0][index]=output[1][index]=0;
    input[0][index]=left; input[1][index]=right;
    this.index=(index+1)%size;
    if (this.index%this.hop===0) this.frame(semitones);
    return this.sample;
  }
  frame(semitones) {
    const {real,imag,window,lifter,band,output,input,envelope,scratch,size,index,fft}=this;
    const half=size/2, mask=size-1;
    for (let i=0;i<size;i++) {
      const pos=(index+i)&mask, weight=window[i];
      real[i]=input[0][pos]*weight; imag[i]=input[1][pos]*weight;
    }
    if (Math.abs(semitones)>=.001) {
      // Pack stereo into a complex FFT and derive one linked spectral envelope.
      fft.transform(real,imag);
      for (let i=0;i<=half;i++) {
        const j=(-i)&mask;
        const power=real[i]**2+imag[i]**2+real[j]**2+imag[j]**2;
        envelope[i]=envelope[j]=.5*Math.log(Math.max(1e-12,power));
      }
      scratch.fill(0);
      fft.transform(envelope,scratch,true);
      for (let i=0;i<size;i++) { envelope[i]*=lifter[i]; scratch[i]=0; }
      fft.transform(envelope,scratch);
      const ratio=2**(-semitones/12);
      for (let i=0;i<=half;i++) {
        const j=(-i)&mask, warped=Math.min(half,i*ratio);
        const lo=Math.floor(warped), frac=warped-lo;
        const shifted=envelope[lo]*(1-frac)+envelope[Math.min(half,lo+1)]*frac;
        const gain=Math.exp(Math.max(-1.38,Math.min(1.38,(shifted-envelope[i])*band[i])));
        real[i]*=gain; imag[i]*=gain;
        if (j!==i) { real[j]*=gain; imag[j]*=gain; }
      }
      fft.transform(real,imag,true);
    }
    for (let i=0;i<size;i++) {
      const pos=(index+i)&mask, weight=.5*window[i];
      output[0][pos]+=real[i]*weight; output[1][pos]+=imag[i]*weight;
    }
  }
}

const voiceFrame=768, voiceHop=256;
const chromatic=Array.from({length:12},(_,i)=>i);
function scaleTarget(note,key,intervals) {
  const base=12*Math.floor((note-key)/12)+key;
  let lower=base, upper=base+12;
  for (const step of intervals) {
    const candidate=base+step;
    if (candidate>note) { upper=candidate; break; }
    lower=candidate;
  }
  return note-lower<=upper-note ? lower : upper;
}

// Same complementary crossover and stereo-linked RMS gain law as the native rack.
// All buffers and coefficients are prepared outside the sample loop.
class Multiband {
  constructor(r) {
    const pole=hz=>Math.exp(-2*Math.PI*Math.min(hz,.45*sampleRate)/sampleRate);
    this.low=pole(r.low_split ?? 200);
    this.high=pole(r.high_split ?? 3000);
    this.detector=Math.exp(-1000/(sampleRate*(r.band_window ?? 10)));
    this.release=12000/(sampleRate*(r.band_release ?? 150));
    this.knee=r.band_knee ?? 6;
    this.monitor=r.band_monitor || 0;
    this.mix=r.multiband/100;
    this.settings=['low','mid','high'].map(name=>({
      threshold:r[name+'_threshold'] ?? -18,
      slope:1-1/(r[name+'_ratio'] ?? 2),
      trim:r[name+'_trim'] ?? 0,
    }));
    this.tails=new Float64Array(4);
    this.bands=new Float64Array(6);
    this.power=new Float64Array(3);
    this.reduction=new Float64Array(3);
  }
  reset() {
    this.tails.fill(0); this.power.fill(0); this.reduction.fill(0);
  }
  process(pair) {
    const {tails,bands,power,reduction,knee,detector}=this;
    for (let c=0;c<2;c++) {
      const x=pair[c];
      const bass=tails[c]=(1-this.low)*x+this.low*tails[c];
      const body=tails[c+2]=(1-this.high)*x+this.high*tails[c+2];
      bands[c]=bass; bands[c+2]=body-bass; bands[c+4]=x-body;
    }
    let left=0, right=0;
    for (let i=0;i<3;i++) {
      if (this.monitor && this.monitor!==i+1) continue;
      const l=bands[2*i], r=bands[2*i+1];
      const {threshold,slope,trim}=this.settings[i];
      power[i]=.5*(1-detector)*(l*l+r*r)+detector*power[i];
      const level=10*Math.log10(Math.max(1e-16,power[i]))-threshold;
      const over=Math.abs(level)<knee/2 ? (level+knee/2)**2/(2*knee) : Math.max(0,level);
      reduction[i]=Math.max(over*slope,reduction[i]-this.release);
      const gain=10**((trim-reduction[i])/20);
      left+=l*gain; right+=r*gain;
    }
    pair[0]+=(left-pair[0])*this.mix;
    pair[1]+=(right-pair[1])*this.mix;
  }
}

class EffectStage {
  constructor(config) {
    this.config = config;
    this.multiband=config.multiband ? new Multiband(config) : null;
    this.length = Math.ceil(sampleRate * 1.36) + 2;
    this.history = [new Float32Array(this.length), new Float32Array(this.length)];
    const trackVoice=config.pitch || config.tune;
    this.voice = trackVoice ? new Float64Array(voiceFrame) : null;
    this.voiceAnalysis = trackVoice ? new Float64Array(voiceFrame) : null;
    const retune=config.retune_ms ?? 35;
    this.retuneDecay=retune ? Math.exp(-1000/(sampleRate*retune)) : 0;
    this.formants=(config.formant || (config.preserve_formants && (config.pitch || config.tune)))
      ? new FormantShifter(sampleRate) : null;
    const makeHistory=()=>[new Float32Array(this.length),new Float32Array(this.length)];
    this.shapedHistory=this.formants ? makeHistory() : this.history;
    this.temporalHistory=this.formants ? makeHistory() : this.history;
    this.formantDry=this.formants && (config.mix ?? 100)!==100
      ? [new Float32Array(this.formants.size),new Float32Array(this.formants.size)] : null;
    this.bands = Array.from({length:8}, (_, i) => {
      const w = 2*Math.PI*140*Math.pow(1.7, i)/sampleRate, alpha = Math.sin(w)/3.6;
      return {b:alpha/(1+alpha), a1:-2*Math.cos(w)/(1+alpha), a2:(1-alpha)/(1+alpha),
              mem:new Float64Array(5)};
    });
    this.reverb=config.reverb ? [.0297,.0371,.0411,.0437].map(seconds=>{
      const size=Math.max(1,Math.round(sampleRate*seconds));
      return {memory:[new Float32Array(size),new Float32Array(size)], feedback:10**(-3*seconds/(config.reverb_decay ?? 1.8))};
    }) : [];
    this.decimation = Math.max(1,Math.round(sampleRate/12000));
    this.stateReset();
  }
  stateReset() {
    for (const h of this.history) h.fill(0);
    for (const band of this.bands) band.mem.fill(0);
    this.voice?.fill(0);
    this.formants?.reset();
    this.multiband?.reset();
    this.formantDry?.forEach(channel=>channel.fill(0));
    if (this.formants) {
      this.shapedHistory.forEach(channel=>channel.fill(0));
      this.temporalHistory.forEach(channel=>channel.fill(0));
    }
    for (const {memory} of this.reverb) for (const channel of memory) channel.fill(0);
    this.pos = this.phase = this.correction = this.correctionTarget = this.voiceIndex = this.voiceSum = 0;
    this.tuning=null;
    this.grain=.045;
    this.low = [0,0]; this.crushSample = [0,0]; this.sibilance = this.total = 0;
  }
  tap(ch, seconds, history=this.temporalHistory) {
    const t = this.pos - seconds * sampleRate + this.length;
    const i = Math.floor(t), fraction=t-i, buffer=history[ch];
    return buffer[i%this.length]*(1-fraction) + buffer[(i+1)%this.length]*fraction;
  }
  analyseVoice() {
    const rate=sampleRate/this.decimation;
    const first=Math.max(2,Math.round(rate/900)), last=Math.min(voiceFrame/2-1,Math.ceil(rate/70));
    const ordered=this.voiceAnalysis, half=voiceFrame/2;
    let mean=0;
    for (let i=0;i<voiceFrame;i++) {
      ordered[i]=this.voice[(this.voiceIndex+i)%voiceFrame];
      mean+=ordered[i];
    }
    mean/=voiceFrame;
    let aa=0, bb=0;
    for (let i=0;i<voiceFrame;i++) ordered[i]-=mean;
    for (let i=0;i<half;i++) {
      aa+=ordered[i]**2;
      bb+=ordered[i+first-1]**2;
    }
    const previous=this.tuning?.[1];
    this.tuning=null;
    this.correctionTarget=0;
    if (aa<.015) return;
    let prev=0, prev2=0;
    for (let lag=first-1;lag<=last+1;lag++) {
      let pair=0;
      for (let i=0;i<half;i++) pair+=ordered[i]*ordered[i+lag];
      const score=bb<.015 ? 0 : pair/Math.sqrt(aa*bb);
      if (lag>first && prev>.90 && prev>=prev2 && prev>score) {
        const delta=.5*(score-prev2)/(2*prev-prev2-score);
        const hz=rate/((lag-1)+delta), note=69+12*Math.log2(hz/440);
        let target=scaleTarget(note,this.config.tune_key ?? 0,this.config.tune_notes ?? chromatic);
        if (previous!==undefined && Math.abs(previous-note)<=Math.abs(target-note)+.15) target=previous;
        this.correctionTarget=(target-note)*(this.config.tune || 0)/100;
        this.tuning=[hz,target];
        // Keep the two grain reads in phase on voiced input.
        this.grain=2*Math.max(1,Math.round(.045*hz/2))/hz;
        return;
      }
      bb+=ordered[lag+half]**2-ordered[lag]**2;
      prev2=prev; prev=score;
    }
  }
  vocode(mono, carrier) {
    let y=0;
    for (const {b,a1,a2,mem:s} of this.bands) {
      const v=b*mono+s[0], c=b*carrier+s[2];
      s[0]=s[1]-a1*v; s[1]=-b*mono-a2*v;
      s[2]=s[3]-a1*c; s[3]=-b*carrier-a2*c;
      s[4] += (Math.abs(v)-s[4])/(.009*sampleRate);
      y+=5*s[4]*c;
    }
    return y;
  }
  process(input, out) {
    const r=this.config;
    let inputPeak=0, outputPeak=0;
    const secs=Math.PI*2/sampleRate;
    const crushAmount=(r.bitcrush || 0)/100;
    const crushHold=1+Math.round(15*crushAmount);
    const crushLevels=2**(15-Math.round(12*crushAmount));
    const mix=(r.mix ?? 100)/100, gain=10**((r.gain ?? 0)/20);
    const interval=(r.delay_time ?? 225)/1000, repeats=(r.delay_repeats ?? 56)/100;
    const space=(r.room_size ?? 100)/100;
    const width=(r.width ?? 100)/100*(1-(r.swap || 0)/50);
    const midGain=1-(r.center_cancel || 0)/100;
    const clip=(r.soft_clip || 0)/100, knee=1-clip;
    const balance=(r.balance || 0)/100, depth=(r.auto_pan || 0)/100;
    const panSpeed=secs*(r.pan_rate ?? .5);
    const pair=this.pair ??= new Float64Array(2);
    const shifting=r.pitch || r.tune;
    for (let i=0;i<out[0].length;i++,this.pos++) {
      let dryLeft=input[0][i], dryRight=input[1]?.[i] ?? dryLeft;
      let left=dryLeft, right=dryRight;
      inputPeak=Math.max(inputPeak,Math.abs(left),Math.abs(right));
      if (r.deess) {
        // First-order sibilant detector with a stereo-linked smoothed gain.
        const alpha=1-Math.exp(-2*Math.PI*4800/sampleRate);
        this.low[0]+=alpha*(left-this.low[0]); this.low[1]+=alpha*(right-this.low[1]);
        const high=(left-this.low[0])**2+(right-this.low[1])**2;
        const smoothing=1-Math.exp(-1/(sampleRate*.005));
        this.sibilance+=smoothing*(high-this.sibilance);
        this.total+=smoothing*(left*left+right*right-this.total);
        const activity=Math.max(0,Math.min(1,(this.sibilance/Math.max(.0002,this.total)-.08)*5));
        const gain=10**(-9*activity*r.deess/2000);
        left*=gain; right*=gain;
      }
      if (r.vocoder) {
        const v=this.vocode((left+right)/2,2*((this.pos*110/sampleRate)%1)-1), mix=r.vocoder/100;
        left+=mix*(v-left); right+=mix*(v-right);
      }
      const idx=this.pos%this.length;
      if (shifting) {
        if (this.pos>=voiceFrame*this.decimation && this.pos%(voiceHop*this.decimation)===0)
          this.analyseVoice();
        this.voiceSum+=(left+right)/2;
        if ((this.pos+1)%this.decimation===0) {
          this.voice[this.voiceIndex]=this.voiceSum/this.decimation;
          this.voiceIndex=(this.voiceIndex+1)%voiceFrame;
          this.voiceSum=0;
        }
        this.correction=this.correctionTarget+(this.correction-this.correctionTarget)*this.retuneDecay;
      }
      const shift=(r.pitch || 0)+this.correction;
      if (this.formants) {
        const delayed=this.formantDry;
        if (delayed) {
          const at=this.formants.index, a=delayed[0][at], b=delayed[1][at];
          delayed[0][at]=dryLeft; delayed[1][at]=dryRight;
          dryLeft=a; dryRight=b;
        }
        const processed=this.formants.shift(left,right,(r.formant || 0)-shift);
        left=processed[0]; right=processed[1];
      }
      this.shapedHistory[0][idx]=left; this.shapedHistory[1][idx]=right;
      const grainWeight=shifting ? Math.sin(Math.PI*this.phase)**2 : 0;
      for (let c=0;c<2;c++) {
        let x=c ? right : left;
        if (shifting)
          x=grainWeight*this.tap(c,.002+this.grain*this.phase,this.shapedHistory)
            +(1-grainWeight)*this.tap(c,.002+this.grain*((this.phase+.5)%1),this.shapedHistory);
        pair[c]=x;
        if (this.formants) this.temporalHistory[c][idx]=x;
      }
      for (let c=0;c<2;c++) {
        let x=pair[c];
        if (r.chorus) {
          const phase=this.pos*secs*(r.chorus_rate ?? .72), depth=(r.chorus_depth ?? 4)/1000;
          const offset=c ? .023+1.25*depth*Math.sin(phase*(.87/.72)) : .019+depth*Math.sin(phase);
          x+=(this.tap(c,offset)-x)*r.chorus/155;
        }
        if (r.delay) x+=.5*r.delay/100*(this.tap(c,interval)+repeats*this.tap(c,2*interval)
          +.89*repeats*repeats*this.tap(c,3*interval));
        if (r.room) x+=r.room/100*(.34*this.tap(c,.031*space)+.25*this.tap(1-c,.051*space)
          +.2*this.tap(c,.079*space)+.15*this.tap(1-c,.109*space)
          +.1*this.tap(c,.167*space)+.075*this.tap(1-c,.251*space));
        if (r.convolve) {
          let wet=0;
          const size=(r.convolve_size ?? 100)/100;
          for (const [offset,same,cross] of impulse) {
            wet+=same*this.tap(c,offset*size)+cross*this.tap(1-c,offset*size);
          }
          x+=(wet-x)*r.convolve/100;
        }
        if (r.wobble) {
          const phase=this.pos*secs;
          const offset=.008+r.wobble/100*(.004*Math.sin(.57*phase)+.002*Math.sin(5.9*phase));
          x+=(this.tap(c,offset)-x)*r.wobble/100;
        }
        if (r.loss) {
          const soft=(this.tap(c,.00018)+this.tap(c,.00037)+this.tap(c,.00063))/3;
          x+=(soft-x)*r.loss/150;
        }
        pair[c]=x;
      }
      if (this.reverb.length) {
        let wetLeft=0, wetRight=0;
        for (let lane=0;lane<this.reverb.length;lane++) {
          const {memory,feedback}=this.reverb[lane];
          const index=(this.pos+lane)%memory[0].length;
          const left=memory[0][index], right=memory[1][index];
          memory[0][index]=pair[lane%2]+feedback*left;
          memory[1][index]=pair[1-lane%2]+feedback*right;
          const gain=lane%2 ? .22 : .27;
          wetLeft+=gain*left; wetRight+=gain*right;
        }
        pair[0]+=(wetLeft-pair[0])*r.reverb/100;
        pair[1]+=(wetRight-pair[1])*r.reverb/100;
      }
      for (let c=0;c<2;c++) {
        let x=pair[c];
        if (r.robot) x*=1+r.robot/100*(Math.sin(this.pos*secs*37)-1);
        if (r.tremolo) x*=1-r.tremolo/200*(1-Math.cos(this.pos*secs*5));
        if (r.tapestop) {
          const duration=.10+.90*r.tapestop/100, elapsed=Math.min(duration,this.pos/sampleRate);
          x=this.tap(c,.5*elapsed*elapsed/duration)*(1-elapsed/duration);
        }
        if (r.drive) { const gain=1+r.drive*.055; x=Math.tanh(x*gain)/Math.tanh(gain); }
        if (crushAmount) {
          if (this.pos%crushHold===0) this.crushSample[c]=Math.floor(x*crushLevels+.5)/crushLevels;
          x+=crushAmount*(this.crushSample[c]-x);
        }
        if (r.noise) {
          let random=(Math.imul(this.pos,1664525)+1013904223)>>>0;
          random=Math.imul(random^(random>>>16),0x45d9f3b)>>>0;
          x+=(((random^(random>>>16))>>>0)/2147483648-1)*r.noise*.00025;
        }
        pair[c]=x;
      }
      this.multiband?.process(pair);
      const centre=(pair[0]+pair[1])/2;
      const pan=depth ? Math.max(-1,Math.min(1,balance+depth*Math.sin(this.pos*panSpeed))) : balance;
      for (let ch=0;ch<out.length;ch++) {
        const dry=ch ? dryRight : dryLeft;
        let wet=(centre*midGain+(pair[Math.min(ch,1)]-centre)*width)*gain;
        if (pan) wet*=1-Math.max(0,ch ? -pan : pan);
        if (clip && Math.abs(wet)>knee) wet=Math.sign(wet)*(knee+clip*Math.tanh((Math.abs(wet)-knee)/clip));
        const result=Math.max(-1,Math.min(1,dry+(wet-dry)*mix));
        out[ch][i]=result;
        outputPeak=Math.max(outputPeak,Math.abs(result));
      }
      if (shifting) this.phase=(this.phase+1+(1-2**(shift/12))/(this.grain*sampleRate))%1;
    }
    this.inputPeak=inputPeak;
    this.outputPeak=outputPeak;
  }
}

// Local-file Pulse follows the monitor rack. The two prepared tables contain
// cell values and first differences. The processor owns only live DSP state.
class PulseInsert {
  constructor(config,position) {
    this.size=Math.ceil(sampleRate*12)+16; // Eight beats at 40 BPM, plus sinc guard.
    this.left=new Float32Array(this.size);
    this.right=new Float32Array(this.size);
    this.ramp=Math.max(1,Math.round(.003*sampleRate));
    this.dcDecay=Math.exp(-2*Math.PI*12/sampleRate);
    this.request(config);
    this.reset(position);
  }
  reset(position=0) {
    this.position=Math.max(0,Math.round(position*sampleRate));
    this.written=this.lastLag=this.fade=0;
    this.lastGain=1;
    this.tailL=this.tailR=this.biasL=this.biasR=0;
    this.peakIn=this.peakOut=0;
    this.current=this.next;
    this.when=0;
  }
  request(config) {
    const spb=sampleRate*60/config.bpm;
    const grid=config.sync==='beat'?1:config.sync==='bar'?4:0;
    const previous=this.current;
    const changed=previous && (previous.timeSlot!==config.timeSlot || previous.volumeSlot!==config.volumeSlot);
    const beat=this.position/spb-config.phase;
    this.when=changed && grid ? Math.round((Math.ceil(beat/grid-1e-8)*grid+config.phase)*spb) : 0;
    this.next={...config,spb,
      shift:config.compensate?Math.round(config.attack*.0005*sampleRate/spb/config.beats*8192):0,
      up:config.attack?1000/(sampleRate*config.attack):1,
      down:config.release?1000/(sampleRate*config.release):1,
      exponent:2**(2*config.tension)};
  }
  read(address,hi) {
    const base=Math.floor(address), f=address-base, i=base%this.size;
    if (!hi || !f) {
      const j=(i+1)%this.size;
      this.wetL=this.left[i]+f*(this.left[j]-this.left[i]);
      this.wetR=this.right[i]+f*(this.right[j]-this.right[i]);
      return;
    }
    let sum=0, l=0, r=0;
    for (let tap=-3;tap<=4;tap++) {
      const d=Math.PI*(f-tap);
      const weight=Math.sin(d)*Math.sin(d*.25)*4/(d*d);
      const j=Math.min(this.written,Math.max(0,base+tap))%this.size;
      l+=weight*this.left[j];
      r+=weight*this.right[j];
      sum+=weight;
    }
    this.wetL=l/sum;
    this.wetR=r/sum;
  }
  process(input,output) {
    const right=input[1] || input[0];
    // Match the native two-pass gain slew within each render quantum.
    let rising=this.lastGain;
    for (let i=0;i<output[0].length;i++,this.position++,this.written++) {
      if (this.current!==this.next && this.position>=this.when) {
        this.current=this.next;
        rising=this.lastGain;
      }
      const c=this.current;
      const l=input[0][i], r=right[i], index=this.written%this.size;
      this.left[index]=l;
      this.right[index]=r;
      const cycle=(this.position/c.spb-c.phase)/c.beats;
      this.phase=cycle-Math.floor(cycle);
      const cell=this.phase*8192;
      const j=Math.floor(cell)&8191, frac=cell-Math.floor(cell), offset=(j+c.shift)&8191;
      let lag=Math.max(0,Math.min(8,c.time[offset]+frac*c.time[offset+8192]))*c.spb;
      if (lag>this.written) lag=0;
      if (lag) this.read(this.written-lag,c.hq);
      else { this.wetL=l; this.wetR=r; }
      const value=Math.max(0,Math.min(1,c.volume[j]+frac*c.volume[j+8192]));
      const target=c.tension?value**c.exponent:value;
      rising=Math.min(rising+c.up,target);
      const level=Math.max(this.lastGain-c.down,rising);
      const gain=1+(level-1)*c.volumeMix;
      let a=(l+(this.wetL-l)*c.timeMix)*gain, b=(r+(this.wetR-r)*c.timeMix)*gain;
      if (c.declick && (Math.abs(this.lastLag-lag)>Math.max(16,sampleRate*.0008) ||
          Math.abs(this.lastGain-level)>.15)) {
        this.anchorL=this.tailL;
        this.anchorR=this.tailR;
        this.fade=this.ramp;
      }
      if (!c.declick) this.fade=0;
      if (this.fade>0) {
        const mix=1-this.fade--/this.ramp;
        a=this.anchorL+(a-this.anchorL)*mix;
        b=this.anchorR+(b-this.anchorR)*mix;
      }
      this.lastLag=lag;
      this.lastGain=level;
      this.tailL=a;
      this.tailR=b;
      if (c.dc) {
        this.biasL=this.dcDecay*this.biasL+(1-this.dcDecay)*a;
        this.biasR=this.dcDecay*this.biasR+(1-this.dcDecay)*b;
        a-=this.biasL;
        b-=this.biasR;
      } else this.biasL=this.biasR=0;
      this.peakIn=Math.max(this.peakIn,Math.abs(l),Math.abs(r));
      this.peakOut=Math.max(this.peakOut,Math.abs(a),Math.abs(b));
      output[0][i]=Math.max(-1,Math.min(1,a));
      if (output[1]) output[1][i]=Math.max(-1,Math.min(1,b));
    }
  }
  meter() {
    const c=this.current;
    const reading={time:c.timeSlot+1,volume:c.volumeSlot+1,delay:this.lastLag/c.spb,
      level:this.lastGain,phase:this.phase,pending:this.current!==this.next};
    const result=[-1,this.peakIn,this.peakOut,null,null,reading];
    this.peakIn=this.peakOut=0;
    return result;
  }
}

class MarianaEffects extends AudioWorkletProcessor {
  constructor() {
    super();
    this.stages=[];
    this.scratch=[new Float32Array(128),new Float32Array(128)];
    this.frames=0;
    this.port.onmessage=({data})=>{
      if (data?.pulseTransport) {
        this.pulsePaused=data.pulseTransport.paused;
        if (!this.pulsePaused) this.pulse?.reset(data.pulseTransport.position);
        return;
      }
      if (data==='reset') {
        this.pulse?.reset();
        for (const item of this.stages) {
          item.stage.stateReset();
          item.inputPeak=item.outputPeak=0;
        }
        this.frames=0;
      } else {
        if (data?.pulse) {
          if (this.pulse) this.pulse.request(data.pulse);
          else this.pulse=new PulseInsert(data.pulse,data.position ?? 0);
          this.pulsePaused=Boolean(data.paused);
        } else this.pulse=null;
        const layers=Array.isArray(data?.layers) ? data.layers.slice(0,4) : [{rack:data || {}}];
        // Unchanged stages retain their delay tails when another stage is edited.
        const previous=[...this.stages];
        this.stages=layers.flatMap((layer,index)=>{
          if (layer.bypass || !audible(layer.rack)) return [];
          const key=JSON.stringify(layer.rack);
          const match=previous.findIndex(item=>item.key===key);
          const stage=match>=0 ? previous.splice(match,1)[0].stage : new EffectStage(layer.rack);
          return [{key,index,stage,inputPeak:0,outputPeak:0}];
        });
      }
    };
  }
  process(inputs, outputs) {
    let input=inputs[0];
    const output=outputs[0];
    if (!input?.length || !output?.length) return true;
    const pulse=this.pulsePaused?null:this.pulse;
    if (!this.stages.length && !pulse) {
      output.forEach((channel,index)=>channel.set(input[index] || input[0]));
      return true;
    }
    if (this.scratch[0].length!==output[0].length) {
      this.scratch=[new Float32Array(output[0].length),new Float32Array(output[0].length)];
    }
    this.frames+=output[0].length;
    const publish=this.frames>=sampleRate/8;
    const meters=publish ? [] : null;
    this.stages.forEach((item,position)=>{
      const {stage,index}=item;
      const target=!pulse && position===this.stages.length-1 ? output : this.scratch;
      stage.process(input,target);
      input=target;
      item.inputPeak=Math.max(item.inputPeak,stage.inputPeak);
      item.outputPeak=Math.max(item.outputPeak,stage.outputPeak);
      if (meters) {
        const voice=stage.config.tune ? [stage.tuning,stage.correction] : null;
        const meter=[index,item.inputPeak,item.outputPeak,voice];
        if (stage.multiband) meter.push(Array.from(stage.multiband.reduction));
        meters.push(meter);
        item.inputPeak=item.outputPeak=0;
      }
    });
    if (pulse) {
      pulse.process(input,output);
      if (meters) meters.push(pulse.meter());
    }
    if (meters) { this.port.postMessage({meters}); this.frames=0; }
    return true;
  }
}
registerProcessor('mariana-effects',MarianaEffects);
