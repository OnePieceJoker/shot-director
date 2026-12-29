const radians = Math.PI / 180;
const castColors = ["#5de1c3", "#ff9478", "#a9adff", "#f6ca7c", "#88d5ff", "#ff9ad8"];

function pose(keys, seconds) {
  const end = keys.findIndex(key => key[0] > seconds);
  if (end < 0) return keys[keys.length - 1];
  if (!end) return keys[0];
  const before = keys[end - 1], after = keys[end];
  const fraction = (seconds - before[0]) / (after[0] - before[0]);
  return before.map((value, index) => {
    let delta = after[index] - value;
    if (index === 3 && Math.abs(delta) > 180) delta -= 360 * Math.sign(delta);
    return value + fraction * delta;
  });
}

function sightDistance(camera, rayEast, raySouth, walls, limit) {
  for (const [east, south, lastEast, lastSouth] of walls) {
    const width = lastEast - east, height = lastSouth - south;
    const determinant = rayEast * height - raySouth * width;
    if (Math.abs(determinant) < 1e-9) continue;
    const offsetEast = east - camera[1], offsetSouth = south - camera[2];
    const along = (offsetEast * raySouth - offsetSouth * rayEast) / determinant;
    if (along < 0 || along > 1) continue;
    const distance = (offsetEast * height - offsetSouth * width) / determinant;
    if (distance > 0.0001 && distance < limit) limit = distance;
  }
  return limit;
}

function segment(context, points, color, width, dash = []) {
  context.beginPath();
  for (const point of points) context.lineTo(...point);
  context.strokeStyle = color;
  context.lineWidth = width;
  context.setLineDash(dash);
  context.stroke();
  context.setLineDash([]);
}

function disc(context, east, south, radius, color) {
  context.beginPath();
  context.arc(east, south, radius, 0, Math.PI * 2);
  context.fillStyle = color;
  context.fill();
}

function drawPlan(context, scene, actors, camera, route, rays) {
  const [width, height] = scene["场地"];
  const scale = Math.min(700 / width, 518 / height);
  const left = (800 - width * scale) / 2, top = (640 - height * scale) / 2;
  const point = (east, south) => [left + east * scale, top + south * scale];
  context.fillStyle = "#102927";
  context.fillRect(0, 0, 800, 640);
  context.strokeStyle = "#63847e";
  context.lineWidth = 2;
  context.strokeRect(left, top, width * scale, height * scale);
  const step = Math.max(1, Math.ceil(32 / scale));
  for (let east = step; east < width; east += step) {
    segment(context, [point(east, 0), point(east, height)], "#234441", 1);
  }
  for (let south = step; south < height; south += step) {
    segment(context, [point(0, south), point(width, south)], "#234441", 1);
  }
  context.font = "27px system-ui";
  context.fillStyle = "#b1cac4";
  context.fillText("↑ 北   /   " + width + " × " + height + " m", left, top - 18);
  const lens = point(camera[1], camera[2]);
  context.save();
  context.beginPath();
  context.rect(left, top, width * scale, height * scale);
  context.clip();
  context.beginPath();
  context.moveTo(...lens);
  for (const hit of rays) context.lineTo(...point(...hit));
  context.closePath();
  context.fillStyle = "#ffd38a38";
  context.fill();
  context.strokeStyle = "#f5ca91";
  context.lineWidth = 2;
  context.stroke();
  context.restore();
  for (const [east, south, lastEast, lastSouth] of scene["墙"]) {
    segment(context, [point(east, south), point(lastEast, lastSouth)], "#d8e6e1", 10);
  }
  function trail(keys, color) {
    segment(context, keys.map(key => point(key[1], key[2])), color, 3, [8, 8]);
  }
  trail(route, "#f5ca91");
  for (const actor of actors) trail(actor.keys, actor.color);
  for (const {position, name, color} of actors) {
    const [horizontal, vertical] = point(position[1], position[2]);
    const angle = position[3] * radians;
    const tip = [horizontal + Math.sin(angle) * 28, vertical - Math.cos(angle) * 28];
    segment(context, [[horizontal, vertical], tip], color, 6);
    disc(context, horizontal, vertical, 17, "#102927");
    disc(context, horizontal, vertical, 13, color);
    context.font = "bold 34px system-ui";
    context.textAlign = "center";
    const anchor = Math.max(94, Math.min(706, horizontal));
    context.lineWidth = 7;
    context.strokeStyle = "#102927";
    const baseline = vertical > 550 ? vertical - 32 : vertical + 58;
    context.strokeText(name, anchor, baseline, 180);
    context.fillStyle = color;
    context.fillText(name, anchor, baseline, 180);
    context.textAlign = "left";
  }
  context.save();
  context.translate(...lens);
  context.rotate(camera[3] * radians);
  context.fillStyle = "#f5ca91";
  context.fillRect(-15, -9, 30, 21);
  context.fillRect(-8, -16, 16, 7);
  context.restore();
}

function drawPerson(context, actor, camera, focal, depths) {
  const {depth, lateral, position, color} = actor;
  if (depth < 0.12) return;
  const scale = focal / depth;
  const center = 180 + lateral * scale;
  const start = Math.max(0, Math.floor(center - scale * 0.31));
  const stop = Math.min(360, Math.ceil(center + scale * 0.31));
  if (start >= stop) return;
  context.save();
  context.beginPath();
  for (let column = start; column < stop; column++) {
    if (depth < depths[column]) context.rect(column, 0, 1, 640);
  }
  context.clip();
  context.translate(center, 320 + scale * 1.5);
  context.scale(scale, -scale);
  context.lineCap = "round";
  const facing = (position[3] - camera[3]) * radians;
  const shoulders = 0.08 + 0.09 * Math.abs(Math.cos(facing));
  for (const side of [-1, 1]) {
    segment(context, [[0.08 * side, 0.86], [0.12 * side, 0.08]], color, 0.14);
    segment(context, [[shoulders * side, 1.34], [(shoulders + 0.055) * side, 0.82]], color, 0.105);
  }
  segment(context, [[0, 0.9], [0, 1.27]], color, shoulders * 2 + 0.05);
  disc(context, 0, 1.56, 0.14, color);
  if (Math.cos(facing) < 0.2) {
    const offset = Math.sin(facing) * 0.09;
    for (const side of [-1, 1]) disc(context, offset + side * 0.04, 1.57, 0.012, "#16312f");
  }
  context.restore();
}

function drawScene(plan, view, scene, route, seconds) {
  const camera = pose(route, seconds);
  const [, east, south, bearing, field] = camera;
  const forwardEast = Math.sin(bearing * radians), forwardSouth = -Math.cos(bearing * radians);
  const focal = 180 / Math.tan(field * radians / 2);
  const limit = Math.hypot(...scene["场地"]) + 1;
  const rays = [], depths = [];
  const actors = Object.entries(scene["人物"]).map(([name, keys], index) => {
    const position = pose(keys, seconds);
    const offsetEast = position[1] - east, offsetSouth = position[2] - south;
    return {
      name, keys, position, color: castColors[index % castColors.length],
      depth: offsetEast * forwardEast + offsetSouth * forwardSouth,
      lateral: offsetSouth * forwardEast - offsetEast * forwardSouth
    };
  });
  view.fillStyle = "#36514f";
  view.fillRect(0, 0, 360, 320);
  view.fillStyle = "#213937";
  view.fillRect(0, 320, 360, 320);
  for (let line = 1; line <= 12; line++) {
    const floor = 320 + focal * 1.5 / line;
    segment(view, [[0, floor], [360, floor]], "#38524f", 1);
  }
  for (let column = 0; column < 360; column++) {
    const side = (column + 0.5 - 180) / focal;
    const rayEast = forwardEast - side * forwardSouth;
    const raySouth = forwardSouth + side * forwardEast;
    const depth = sightDistance(camera, rayEast, raySouth, scene["墙"], limit);
    depths.push(depth);
    rays.push([east + depth * rayEast, south + depth * raySouth]);
    if (depth === limit) continue;
    const half = Math.round(focal * 1.5 / depth);
    view.fillStyle = "hsl(165 10% " + (68 - 28 * depth / limit) + "%)";
    view.fillRect(column, 320 - half, 1, half * 2);
  }
  drawPlan(plan, scene, actors, camera, route, rays);
  for (const actor of actors.sort((first, second) => second.depth - first.depth)) {
    drawPerson(view, actor, camera, focal, depths);
  }
  return Math.round((bearing + 360) % 360) + "°  /  水平视角 " + Math.round(field) + "°";
}

function setupBlocking(section) {
  const scenes = JSON.parse(section.querySelector(".plans").textContent);
  const panel = document.createElement("div");
  panel.className = "views";
  panel.innerHTML = `
    <figure><figcaption>俯视走位 · <b></b></figcaption>
      <canvas width="800" height="640" aria-label="人物朝向、轨迹、墙和摄影机视野"></canvas>
    </figure>
    <figure><figcaption>机位构图 · 9:16</figcaption>
      <canvas width="360" height="640" aria-label="当前平视构图示意"></canvas>
    </figure>
    <div><span>虚线为路线 · 金色为机位与视野</span><strong></strong></div>`;
  const [plan, view] = Array.from(panel.querySelectorAll("canvas"), canvas => canvas.getContext("2d"));
  const heading = player.querySelector(".player-head span");
  const stage = player.querySelector(".stage");
  stage.before(panel);
  const strip = document.createElement("div");
  strip.className = "cuts";
  const cuts = shots.map((shot, index) => {
    const number = shot.element.dataset.number;
    const scene = scenes.find(item => Object.prototype.hasOwnProperty.call(item["机位"], number));
    const button = document.createElement("button");
    button.textContent = number;
    button.title = "镜 " + number + (scene ? " · " + scene["场景"] : " · 未排调度");
    button.setAttribute("aria-label", button.title);
    button.style.flexGrow = (shots[index + 1]?.start ?? duration) - shot.start;
    button.onclick = () => seek(shot.start);
    strip.append(button);
    return {scene, route: scene?.["机位"][number], button};
  });
  progress.before(strip);
  let active;
  return {
    select(index) {
      active?.button.removeAttribute("aria-current");
      active = cuts[index];
      active.button.setAttribute("aria-current", "true");
      panel.hidden = !active.scene;
      player.classList.toggle("staged", !!active.scene);
      heading.textContent = active.scene ? "调度示意 · 平视 / 无声" : "未排调度 · 静帧 / 无声";
      panel.querySelector("b").textContent = active.scene?.["场景"] ?? "";
      return !!active.scene;
    },
    draw(seconds) {
      if (!active.scene) return;
      const readout = panel.querySelector("strong");
      const description = drawScene(plan, view, active.scene, active.route, seconds);
      if (readout.textContent !== description) readout.textContent = description;
    },
    remove() {
      panel.remove();
      strip.remove();
      player.classList.remove("staged");
      heading.textContent = "静帧预演 · 无声";
    }
  };
}
