// Run with node --test eval/call_ui.test.cjs. No browser or microphone required.
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const html = fs.readFileSync(__dirname + '/../index.html','utf8');
const script = html.split('<script>')[1].split('</script>')[0];
const flush = () => new Promise(resolve=>setImmediate(resolve));

test('hands-free turn, pause during speech and hang up before a late reply', async () => {
  const elements = {};
  const track = {enabled:true, stop(){this.stopped=true;}};
  const stream = {getAudioTracks:()=>[track],getTracks:()=>[track]};
  let now=0, volume=0, timer, player, release, plays=0;
  const calls=[];
  const context={
    document:{
      getElementById:id=>elements[id]??={value:'',append(){},replaceChildren(){}},
      createElement:()=>({})
    },
    window:{MediaRecorder:true,addEventListener(){}},
    navigator:{mediaDevices:{getUserMedia:async()=>stream}},
    performance:{now:()=>now}, setInterval:fn=>timer=fn, clearInterval:()=>timer=null,
    Blob, URL, setTimeout, clearTimeout,
    AudioContext:class {
      resume(){} close(){} createMediaStreamSource(){return {connect(){}};}
      createAnalyser(){return {fftSize:64,getFloatTimeDomainData:a=>a.fill(volume)};}
    },
    OfflineAudioContext:class {decodeAudioData(){return {getChannelData:()=>[0.5]};}},
    MediaRecorder:class {
      start(){this.state='recording';}
      stop(){this.state='inactive';this.onstop?.();}
    },
    Audio:class {
      constructor(src){this.src=src;player=this;}
      play(){plays++;} pause(){}
    },
    async fetch(path,opts){
      let data=[];
      if(path==='/health') data={mode:'local',microphone:true,heart:true};
      if(path==='/chat') {
        assert.deepEqual(JSON.parse(opts.body).draft,{});
        data={draft:{service:'facial',period:'morning'},reply:'What day?',mode:'local'};
      }
      if(path==='/transcribe') data={text:'haircut monday'};
      if(path==='/call/turn'){
        calls.push(JSON.parse(opts.body));
        data=calls.at(-1).message==='hang on'
          ? {draft:{service:'facial',paused:true,pending:false},reply:'Take your time.',speech:'Take your time.'}
          : {draft:{service:'haircut'},reply:'Which time?'};
      }
      if(path==='/tts' && calls.length===2 && plays===2) await new Promise(resolve=>release=resolve);
      return {ok:true,json:async()=>data,blob:async()=>new Blob(['audio'])};
    }
  };
  vm.runInNewContext(script,context);
  await flush();
  await elements.call.onclick();
  assert.equal(plays,1);
  assert.equal(track.enabled,false);
  player.onended();
  assert.equal(track.enabled,true);
  volume=0.2;
  for(let i=0;i<5;i++){now+=60;timer();}
  volume=0;now+=1000;timer();
  assert.equal(calls.length,0);
  now+=400;timer();
  await flush();
  assert.equal(calls[0].message,'haircut monday');
  assert.equal(calls[0].language,'auto');
  elements.language.value='hinglish';
  assert.equal(track.enabled,false);
  assert.equal(plays,2);
  player.onended();
  context.document.getElementById('input').value='two pm';
  const pending=elements.form.onsubmit({preventDefault(){}});
  await flush();
  assert.equal(calls[1].draft.service,'haircut');
  assert.deepEqual(calls[1].history,[
    {role:'user',content:'haircut monday'},{role:'assistant',content:'Which time?'}
  ]);
  assert.equal(calls[1].language,'hinglish');
  await elements.call.onclick();
  release();
  await pending;
  assert.equal(track.stopped,true);
  assert.equal(timer,null);
  assert.equal(plays,2);
  elements.input.value='facial in the morning';
  await elements.form.onsubmit({preventDefault(){}});
  await elements.call.onclick();
  assert.equal(track.enabled,true);
  elements.input.value='monday';
  await elements.form.onsubmit({preventDefault(){}});
  assert.deepEqual(calls[2].draft,{service:'facial',period:'morning'});
  assert.equal(calls[2].history.at(-1).content,'What day?');
  track.stopped=false;
  elements.input.value='hang on';
  await elements.form.onsubmit({preventDefault(){}});
  assert.equal(track.stopped,true);
  player.onended();
  assert.equal(timer,null);
  assert.equal(track.enabled,false);
  await elements.call.onclick();
  elements.input.value='resume';
  await elements.form.onsubmit({preventDefault(){}});
  assert.deepEqual(calls[4].draft,{service:'facial',paused:true,pending:false});
  await elements.call.onclick();
  const runs=[];
  context.fetch=async(path,opts)=>{
    runs.push([path,opts.body]);
    return {ok:true,json:async()=>({text:'Monday'})};
  };
  elements.input.focus=()=>{};
  vm.runInNewContext('config.multilingual=true',context);
  elements.micMode.value='hi';
  await elements.mic.onclick();
  await elements.mic.onclick();
  await flush();
  assert.equal(elements.retryMic.hidden,false);
  elements.micMode.value='en';
  await elements.retryMic.onclick();
  assert.equal(runs[0][0],'/transcribe?mixed=true&language=hi&full=false');
  assert.equal(runs[1][0],'/transcribe?mixed=true&language=en&full=true');
  assert.equal(runs[0][1],runs[1][1]);
  assert.equal(calls.length,5);
  assert.match(elements.timing.textContent,/Mic /);
  let spoken;
  context.SpeechSynthesisUtterance=class {constructor(text){this.text=text;}};
  context.speechSynthesis=context.window.speechSynthesis={
    cancel(){},getVoices:()=>[{lang:'en-IN',localService:true}],
    speak(line){spoken=line;line.onstart();}
  };
  elements.quick.checked=true;
  elements.language.value='en';
  await elements.test.onclick();
  assert.equal(spoken.voice.lang,'en-IN');
  assert.equal(runs.length,2);
  assert.match(elements.timing.textContent,/Voice /);
  // Device playback: ignore a short noise, then interrupt sustained speech.
  elements.interrupt.checked=true;
  vm.runInNewContext('chatDraft={}',context);
  await elements.call.onclick();
  const interrupted=spoken;
  assert.equal(track.enabled,true);
  volume=0.1;
  for(let i=0;i<2;i++){now+=60;timer();}
  volume=0;now+=60;timer();
  assert.equal(elements.stop.hidden,false);
  volume=0.1;
  for(let i=0;i<4;i++){now+=60;timer();}
  assert.equal(elements.stop.hidden,true);
  const listening=timer;
  interrupted.onend();
  assert.equal(timer,listening);
  await elements.call.onclick();
  assert.equal(timer,null);
  assert.equal(track.enabled,false);
  assert.equal(runs.length,2);
  // Heart playback: an uninterrupted greeting sends nothing. A second
  // greeting interrupted by speech sends one turn with the caller's audio.
  elements.quick.checked=false;
  elements.micMode.value='fast';
  const submitted=[];
  context.fetch=async(path,opts)=>{
    if(path==='/call/turn') submitted.push(JSON.parse(opts.body).message);
    const data=path==='/transcribe' ? {text:'check parking'} :
      path==='/call/turn' ? {draft:{},reply:'Parking available',speech:'Parking available'} : [];
    return {ok:true,json:async()=>data,blob:async()=>new Blob(['audio'])};
  };
  await elements.call.onclick();
  volume=0;now+=3100;timer();
  player.onended();
  await flush();
  assert.deepEqual(submitted,[]);
  await elements.call.onclick();
  await elements.call.onclick();
  const lateEnd=player.onended;
  volume=0.1;
  for(let i=0;i<5;i++){now+=60;timer();}
  lateEnd();
  volume=0;now+=1400;timer();
  await flush();
  assert.deepEqual(submitted,['check parking']);
  await elements.call.onclick();
  assert.equal(timer,null);
});
