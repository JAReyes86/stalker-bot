import test from 'node:test';
import assert from 'node:assert/strict';
import {PdaAudio} from '../pda-audio.js';

function environment(stored = null) {
  const sources = [], values = new Map([['stalkerweb.sfx.v1', stored]]);
  class Context {
    constructor() { this.state = 'suspended'; this.currentTime = 1; this.sampleRate = 44100; }
    resume() { this.state = 'running'; return Promise.resolve(); }
    suspend() { this.state = 'suspended'; return Promise.resolve(); }
    createGain() { return {gain:{value:0,setValueAtTime(){},linearRampToValueAtTime(){},exponentialRampToValueAtTime(){}},connect(){},disconnect(){}}; }
    createBuffer() { return {getChannelData:() => new Float32Array(1764)}; }
    createBiquadFilter() { return {frequency:{},connect(){},disconnect(){}}; }
    createBufferSource() { return this.createOscillator(); }
    createOscillator() {
      const node = {frequency:{setValueAtTime(){},exponentialRampToValueAtTime(){}},connect(){},disconnect(){},start(time){this.startTime=time;},stop(time){this.stopTime=time;}};
      sources.push(node);
      return node;
    }
  }
  return {sources, values, host:{AudioContext:Context,localStorage:{getItem:key=>values.get(key),setItem:(key,value)=>values.set(key,value)}}};
}

test('audio is lazy, defaults on, and schedules distinct bounded sounds after unlock', () => {
  const {host,sources} = environment(), audio = new PdaAudio(host);
  audio.play('generate');
  assert.equal(audio.context, undefined);
  audio.unlock();
  assert.equal(audio.context.state, 'running');
  audio.play('click');
  assert.equal(sources.length, 2);
  audio.play('generate'); // Rapid duplicate events are coalesced.
  assert.equal(sources.length, 2);
  audio.context.currentTime += 1;
  audio.play('tab');
  assert.equal(sources.length, 6);
  audio.context.currentTime += 1;
  audio.play('generate');
  assert.equal(sources.length, 19);
  for (const source of sources) assert.ok(source.stopTime > source.startTime);
});

test('mute persists, stops scheduled voices, and survives a fresh instance', async () => {
  const {host,sources,values} = environment(), audio = new PdaAudio(host);
  audio.unlock(); audio.play('generate'); audio.setEnabled(false);
  await Promise.resolve();
  assert.equal(values.get('stalkerweb.sfx.v1'), 'off');
  assert.ok(sources.every(source=>source.stopTime === undefined));
  assert.equal(audio.sources.size, 0);
  const muted = new PdaAudio(host);
  muted.unlock();
  assert.equal(muted.context, undefined);
  audio.setEnabled(true);
  assert.equal(values.get('stalkerweb.sfx.v1'), 'on');
  assert.equal(audio.context.state, 'running');
});

test('missing APIs, denied storage, rejected resume and partial audio fail silently', async () => {
  const denied = {getItem(){throw Error('denied');},setItem(){throw Error('denied');}};
  for (const host of [{}, {localStorage:denied}, {AudioContext:class {constructor(){throw Error('blocked');}}}]) {
    const audio = new PdaAudio(host);
    assert.doesNotThrow(()=>{audio.unlock();audio.play();audio.setEnabled(false);audio.setEnabled(true);});
  }
  const {host} = environment();
  host.AudioContext.prototype.resume = () => Promise.reject(Error('blocked'));
  const audio = new PdaAudio(host);
  audio.unlock();
  await new Promise(resolve=>setImmediate(resolve));
  audio.context.state = 'running';
  audio.context.createOscillator = () => {throw Error('unavailable');};
  assert.doesNotThrow(()=>audio.play());
});

test('silence cuts pending generation audio on blur and allows a later unlock', async () => {
  const {host} = environment(), audio = new PdaAudio(host);
  audio.unlock(); audio.play('generate'); audio.silence();
  await Promise.resolve();
  assert.equal(audio.context.state, 'suspended');
  assert.equal(audio.sources.size, 0);
  audio.unlock();
  assert.equal(audio.context.state, 'running');
});

test('the first keyboard action waits for resume, and blur discards pending audio', async () => {
  const {host,sources} = environment();
  let finishResume;
  host.AudioContext.prototype.resume = function () {
    return new Promise(resolve => { finishResume = () => { this.state = 'running'; resolve(); }; });
  };
  const audio = new PdaAudio(host);
  audio.unlock(); audio.play('tab');
  assert.equal(sources.length, 0);
  finishResume(); await Promise.resolve();
  assert.equal(sources.length, 4);
  audio.silence(); audio.unlock(); audio.play('generate'); audio.silence();
  finishResume(); await Promise.resolve();
  assert.equal(sources.length, 4);
});


test('boot retries blocked autoplay on a gesture, uses a limiter, and respects mute', async () => {
  const {host,sources} = environment();
  let attempts = 0, limiter;
  host.AudioContext.prototype.createDynamicsCompressor = () => limiter = {
    threshold:{}, knee:{}, ratio:{}, attack:{}, release:{}, connect(){}
  };
  host.AudioContext.prototype.resume = function () {
    attempts++;
    if (attempts === 1) return Promise.reject(new Error('NotAllowedError'));
    this.state = 'running'; return Promise.resolve();
  };
  const audio = new PdaAudio(host);
  audio.requestBoot();
  await new Promise(resolve=>setImmediate(resolve));
  assert.equal(sources.length, 0);
  assert.equal(audio.bootPending, true);
  audio.unlock();
  await new Promise(resolve=>setImmediate(resolve));
  assert.equal(sources.length, 5);
  assert.equal(audio.bootPending, false);
  assert.equal(limiter.ratio.value, 12);
  audio.setEnabled(false);
  audio.requestBoot(); audio.unlock();
  assert.equal(sources.length, 5);
});
