import {PdaAudio} from './pda-audio.js';

export function initPdaFeedback(doc = document, win = window) {
  const device = doc.querySelector('.device');
  const toggle = doc.getElementById('sfx-toggle');
  const audio = new PdaAudio(win);
  let timer;
  const active = () => doc.visibilityState === 'visible' && doc.hasFocus();
  const sync = () => {
    device.dataset.power = active() ? 'online' : 'standby';
    if (!active()) {
      device.classList.remove('pda-activity');
      win.clearTimeout(timer);
      audio.silence();
    }
  };
  const renderToggle = () => {
    toggle.textContent = `SFX ${audio.enabled ? 'ON' : 'OFF'}`;
    toggle.setAttribute('aria-pressed', String(audio.enabled));
    toggle.title = `PDA sound effects ${audio.enabled ? 'on' : 'off'}`;
  };
  const feedback = (kind = 'click') => {
    if (!active()) return;
    device.classList.add('pda-activity');
    // Restart only the LED animations, without changing geometry.
    for (const led of device.querySelectorAll('[data-pda-activity]')) {
      for (const animation of led.getAnimations?.() || []) animation.currentTime = 0;
    }
    win.clearTimeout(timer);
    timer = win.setTimeout(() => device.classList.remove('pda-activity'), 220);
    if (kind !== 'activity') audio.play(kind);
  };
  const unlock = event => { if (event.isTrusted && active()) audio.unlock(); };
  doc.addEventListener('pointerdown', unlock, true);
  doc.addEventListener('keydown', unlock, true);
  doc.addEventListener('touchstart', unlock, true);
  doc.addEventListener('visibilitychange', sync);
  win.addEventListener('focus', sync);
  win.addEventListener('blur', sync);
  win.addEventListener('pagehide', () => audio.silence());
  win.addEventListener('pageshow', sync);
  toggle.addEventListener('click', () => {
    audio.setEnabled(!audio.enabled);
    renderToggle();
    feedback();
  });
  // Delegation includes dynamically rendered copy/pin/remove controls.
  doc.addEventListener('click', event => {
    const button = event.target.closest('button');
    if (!button || button.disabled || button === toggle) return;
    const action = button.matches('[role=tab], [data-dice], #generate-npc') || (button.form && button.type === 'submit');
    // Even an invalid form or a reselected tab registers a hardware light flash.
    feedback(action ? 'activity' : 'click');
  }, true);
  doc.addEventListener('change', event => { if (event.target.matches('select')) feedback(); });
  sync();
  renderToggle();
  feedback.boot = () => audio.requestBoot();
  return feedback;
}
