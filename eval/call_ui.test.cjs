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
        data={draft:{service:'haircut'},reply:'Which time?'};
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
  await flush();
  assert.equal(calls[0].message,'haircut monday');
  assert.equal(track.enabled,false);
  assert.equal(plays,2);
  player.onended();
  context.document.getElementById('input').value='two pm';
  const pending=elements.form.onsubmit({preventDefault(){}});
  await flush();
  assert.equal(calls[1].draft.service,'haircut');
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
  await elements.call.onclick();
});
