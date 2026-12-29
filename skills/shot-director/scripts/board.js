const player = document.querySelector("dialog");
const frame = player.querySelector("#frame");
const notes = player.querySelector("#notes");
const caption = player.querySelector("#caption");
const progress = player.querySelector("input");
const clock = player.querySelector("#clock");
const play = player.querySelector("#play");
const previous = player.querySelector("#previous");
const next = player.querySelector("#next");
const screening = document.body.classList.contains("screening");

let shots, cues, duration, current, origin, request, rehearsal;

function timecode(milliseconds) {
  const minutes = Math.floor(milliseconds / 60000);
  const seconds = ((milliseconds % 60000) / 1000).toFixed(3);
  return String(minutes).padStart(2, "0") + ":" + seconds.padStart(6, "0");
}

function showShot(index) {
  current = index;
  const card = shots[index].element;
  const image = card.querySelector("img");
  const staged = rehearsal?.select(index);
  if (!screening) {
    notes.replaceChildren(...Array.from(card.querySelectorAll(".top, h3, p, aside"),
      element => element.cloneNode(true)));
    notes.scrollTop = 0;
  }
  function placeholder(message) {
    const label = document.createElement("small");
    label.textContent = screening ? "画面缺失" : message;
    frame.replaceChildren(label);
    if (!screening) frame.append(notes.querySelector("p"));
    frame.scrollTop = 0;
  }
  if (staged) {
    frame.replaceChildren();
  } else if (image) {
    const still = image.cloneNode();
    still.onerror = () => {
      if (still.parentNode === frame) placeholder("文字占位 · 剧照无法读取");
    };
    frame.replaceChildren(still);
  } else {
    placeholder("文字占位 · 未附剧照");
  }
  previous.disabled = index === 0;
  next.disabled = index === shots.length - 1;
}

function render(position) {
  progress.value = position;
  const time = timecode(position);
  clock.textContent = time + " / " + timecode(duration);
  progress.setAttribute("aria-valuetext", time);
  const index = shots.findIndex(shot => shot.start > position);
  const active = index === -1 ? shots.length - 1 : index - 1;
  if (active !== current) showShot(active);
  rehearsal?.draw(position / 1000);
  const cue = cues.find(item => item.start <= position && position < item.end);
  const finished = screening && position === duration;
  caption.classList.toggle("question", finished);
  const text = finished ? "刚才发生了什么？你是从哪里看出来的？" : cue?.element.textContent ?? "";
  if (caption.textContent !== text) caption.textContent = text;
}

function pause() {
  cancelAnimationFrame(request);
  request = null;
  play.textContent = progress.valueAsNumber === duration ? "重播" : "播放";
}

function tick() {
  const position = Math.min(duration, Math.floor(performance.now() - origin));
  render(position);
  if (position === duration) pause();
  else request = requestAnimationFrame(tick);
}

function resume() {
  if (progress.valueAsNumber === duration) render(0);
  origin = performance.now() - progress.valueAsNumber;
  play.textContent = "暂停";
  request = requestAnimationFrame(tick);
}

function seek(position) {
  render(position);
  origin = performance.now() - position;
  if (request === null || position === duration) pause();
}

function timeline(section, selector) {
  return Array.from(section.querySelectorAll(selector), element => ({
    element, start: Number(element.dataset.start), end: Number(element.dataset.end)
  }));
}

for (const button of document.querySelectorAll(".preview")) {
  button.hidden = !player.showModal;
  button.onclick = () => {
    const section = button.closest("section");
    shots = timeline(section, "article");
    cues = timeline(section, "[data-end]");
    duration = Number(section.dataset.duration);
    progress.max = duration;
    current = -1;
    rehearsal?.remove();
    rehearsal = button.classList.contains("blocking") ? setupBlocking(section) : null;
    player.querySelector("#episode").textContent = section.querySelector("h2 b").textContent;
    render(0);
    player.showModal();
    play.focus();
    resume();
  };
}

play.onclick = () => request === null ? resume() : pause();
previous.onclick = () => seek(shots[current - 1].start);
next.onclick = () => seek(shots[current + 1].start);
progress.oninput = () => seek(progress.valueAsNumber);
player.querySelector("#close").onclick = () => player.close();
player.onclose = () => {
  if (!player.open) pause();
};
document.addEventListener("visibilitychange", () => {
  if (document.hidden && player.open) pause();
});
