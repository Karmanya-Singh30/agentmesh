// The 3D mesh behind the page. Decoration over the same data the page already lists as text.
import * as THREE from "./vendor/three.module.js";

const canvas = document.getElementById("stage");
const journey = document.getElementById("journey");
const steps = [...journey.querySelectorAll(".step")];
const COLOR = { a2a: 0x6ef2c0, mcp: 0xffd166, act: 0xff7a45, line: 0x8fa0ff };
const CAMERA = [[0, 5, 17], [0, 0, 17], [7, 3, 15], [-5, 2, 16], [3, 1.5, 14]];
const moving = () => document.documentElement.dataset.motion === "on";

const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true }); // throws without WebGL
renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
const scene = new THREE.Scene();
const camera = new THREE.PerspectiveCamera(45, 1, 0.1, 100);
scene.add(new THREE.HemisphereLight(0xffffff, 0x17236a, 2.2));
const sun = new THREE.DirectionalLight(0xffffff, 2);
sun.position.set(4, 6, 8);
scene.add(sun);

function label(lines) {
  const surface = document.createElement("canvas");
  surface.width = 512;
  surface.height = 128;
  const pen = surface.getContext("2d");
  pen.textAlign = "center";
  pen.lineWidth = 8;
  pen.strokeStyle = "#101a52";
  lines.forEach((text, i) => {
    pen.font = i ? "34px Consolas, monospace" : "600 44px 'Segoe UI', sans-serif";
    pen.fillStyle = i ? "#c3c8f4" : "#ffffff";
    const short = text.length > 22 ? `${text.slice(0, 21)}…` : text;
    pen.strokeText(short, 256, 52 + i * 48);
    pen.fillText(short, 256, 52 + i * 48);
  });
  const map = new THREE.CanvasTexture(surface);
  map.colorSpace = THREE.SRGBColorSpace;
  const sprite = new THREE.Sprite(new THREE.SpriteMaterial({ map, transparent: true, depthTest: false }));
  sprite.scale.set(3.2, 0.8, 1);
  sprite.renderOrder = 1; // after the shapes, or a near one paints over the name
  return sprite;
}

const material = (color, extra) => new THREE.MeshStandardMaterial({ color, flatShading: true, transparent: true, roughness: 0.45, ...extra });
const core = new THREE.Group();
core.add(new THREE.Mesh(new THREE.IcosahedronGeometry(0.9, 0), material(COLOR.act, { emissive: 0x551800 })));
const cage = new THREE.LineSegments(new THREE.WireframeGeometry(new THREE.IcosahedronGeometry(1.45, 1)),
  new THREE.LineBasicMaterial({ color: COLOR.line, transparent: true, opacity: 0.55 }));
const coreName = label(["your task"]);
coreName.position.y = -1.9;
core.add(cage, coreName);
scene.add(core);

const shapes = { a2a: new THREE.IcosahedronGeometry(0.55, 1), mcp: new THREE.OctahedronGeometry(0.62) };
const pillarShape = new THREE.BoxGeometry(0.5, 1, 0.5).translate(0, 0.5, 0);
const pulses = [0, 1, 2, 3].map(() => {
  const dot = new THREE.Mesh(new THREE.SphereGeometry(0.14, 8, 8), new THREE.MeshBasicMaterial({ color: COLOR.act }));
  scene.add(dot);
  return dot;
});
let nodes = [];
const mesh = new THREE.Group();
scene.add(mesh);

function rebuild() {
  const { agents, trace } = window.meshState;
  for (const node of nodes) {
    node.name.material.map.dispose();
    node.name.material.dispose();
    node.body.material.dispose();
    node.pillar.material.dispose();
    node.line.geometry.dispose();
    node.line.material.dispose();
  }
  mesh.clear();
  nodes = agents.map((agent, i) => {
    const rank = trace ? trace.candidates.findIndex((c) => c.agent_id === agent.id) : -1;
    const candidate = trace?.candidates[rank];
    const color = COLOR[agent.protocol] ?? COLOR.line;
    const body = new THREE.Mesh(shapes[agent.protocol] ?? shapes.a2a, material(color));
    const name = label(candidate ? [agent.name, `match ${candidate.score.toFixed(3)}`] : [agent.name]);
    const line = new THREE.Line(new THREE.BufferGeometry().setFromPoints([new THREE.Vector3(), new THREE.Vector3()]),
      new THREE.LineBasicMaterial({ color, transparent: true }));
    const pillar = new THREE.Mesh(pillarShape, material(color));
    // shortcut: past 12 agents names overlap, so only the shortlist is named; the cards below list everyone.
    name.visible = agents.length <= 12 || rank >= 0;
    mesh.add(body, name, line, pillar);
    return { agent, rank, candidate, chosen: agent.id === trace?.agent_id, body, name, line, pillar };
  });
}

// Where one node sits in one step: [x, y, z, scale, opacity, pillar height].
function place(node, i, step, time) {
  const n = nodes.length;
  const decided = Boolean(window.meshState.trace);
  const size = 0.75 + node.agent.reliability * 0.5;
  if (step === 0) {
    const angle = (i / n) * Math.PI * 2 + time * 0.08;
    const radius = 4.6 + (i % 3) * 0.7;
    return [Math.cos(angle) * radius, Math.sin(angle * 2 + i) * 0.9, Math.sin(angle) * radius, size, 1, 0];
  }
  const y = n > 1 ? 1 - (2 * (i + 0.5)) / n : 0;
  const around = i * 2.39996 + time * 0.04;
  const flat = Math.sqrt(1 - y * y);
  const sphere = [Math.cos(around) * flat * 4.8, y * 4.2, Math.sin(around) * flat * 4.8];
  if (step === 1 || !decided) return [...sphere, size, 1, 0];
  if (node.rank < 0) return [sphere[0] * 1.6, sphere[1] * 1.3, sphere[2] - 7, 0.6, 0.14, 0];
  const column = (node.rank - 1) * 3.1;
  if (step === 2) return [column, -0.6, 3, 1.2, 1, 0];
  const height = 0.4 + node.candidate.reliability * 3.6;
  if (step === 3) return [column, height - 2.6, 3, 1, 1, height];
  if (node.chosen) return [0, -1, 3.5, 1.5, 1, 0];
  // The two that lost go one to each side, so the winner never covers them.
  const chosenRank = window.meshState.trace.candidates.findIndex((c) => c.agent_id === window.meshState.trace.agent_id);
  const side = node.rank - (node.rank > chosenRank ? 1 : 0) ? 1 : -1;
  return [side * 3.9, -2.4, 0, 0.8, 0.45, 0];
}

function scrollStep() {
  const middle = scrollY + innerHeight / 2;
  const at = steps.map((s) => s.offsetTop + s.offsetHeight / 2);
  if (middle <= at[0]) return 0;
  for (let i = 1; i < at.length; i++) {
    if (middle <= at[i]) {
      const f = (middle - at[i - 1]) / (at[i] - at[i - 1]);
      return i - 1 + THREE.MathUtils.smoothstep(f, 0.15, 0.85);
    }
  }
  return at.length - 1;
}

const pointer = { x: 0, y: 0 };
function draw(ms) {
  const time = moving() ? ms / 1000 : 0;
  const step = moving() ? scrollStep() : Math.round(scrollStep());
  const a = Math.floor(step);
  const b = Math.ceil(step);
  const f = step - a;
  const mix = (from, to) => from.map((v, i) => THREE.MathUtils.lerp(v, to[i], f));

  camera.position.set(...mix(CAMERA[a], CAMERA[b]));
  camera.position.x += moving() ? pointer.x * 0.8 : 0;
  camera.position.y -= moving() ? pointer.y * 0.6 : 0;
  camera.lookAt(0, 0, 0);
  // Once there is a shortlist the task moves up and back so it never hides a candidate.
  const lift = window.meshState.trace ? THREE.MathUtils.clamp(step - 1, 0, 1) : 0;
  core.position.set(0, lift * 3.2, lift * -2);
  core.children[0].rotation.set(time * 0.3, time * 0.5, 0);
  cage.rotation.set(-time * 0.1, -time * 0.15, 0);

  let chosen = null;
  nodes.forEach((node, i) => {
    const [x, y, z, scale, opacity, height] = mix(place(node, i, a, time), place(node, i, b, time));
    node.body.position.set(x, y, z);
    node.body.scale.setScalar(scale);
    node.body.rotation.y = time * 0.4 + i;
    node.body.material.opacity = opacity;
    node.body.material.emissive.setHex(node.chosen && step > 3.5 ? 0x662200 : 0);
    node.name.position.set(x, y + scale * 0.55 + 0.5, z);
    node.name.material.opacity = opacity;
    node.line.geometry.attributes.position.setXYZ(0, ...core.position);
    node.line.geometry.attributes.position.setXYZ(1, x, y, z);
    node.line.geometry.attributes.position.needsUpdate = true;
    node.line.material.opacity = opacity * (node.rank >= 0 && step > 0.5 ? 0.9 : 0.25);
    node.pillar.visible = height > 0.05;
    node.pillar.position.set(x, -2.6 - 0.6 * scale, z);
    node.pillar.scale.y = Math.max(height, 0.01);
    node.pillar.material.opacity = 0.5;
    if (node.chosen) chosen = node.body.position;
  });
  pulses.forEach((dot, i) => {
    dot.visible = chosen !== null && step > 3.5;
    if (dot.visible) dot.position.lerpVectors(core.position, chosen, (time * 0.45 + i / pulses.length) % 1);
  });
  renderer.render(scene, camera);
}

let frame = 0;
function loop(ms) {
  frame = 0;
  if (journey.getBoundingClientRect().bottom < 0) return; // covered by the lists: stop drawing
  draw(ms);
  if (moving()) wake();
}
function wake() {
  frame ||= requestAnimationFrame(loop);
}
function resize() {
  const w = canvas.clientWidth;
  const h = canvas.clientHeight;
  renderer.setSize(w, h, false);
  camera.aspect = w / h;
  // Keep the mesh clear of the text: to the right on wide screens, above it on narrow ones.
  if (w > 900) camera.setViewOffset(w, h, -w * 0.22, 0, w, h);
  else camera.setViewOffset(w, h, 0, h * 0.26, w, h);
  camera.fov = w > 900 ? 45 : 70;
  camera.updateProjectionMatrix();
  wake();
}

addEventListener("resize", resize);
addEventListener("scroll", wake, { passive: true });
addEventListener("pointermove", (event) => {
  pointer.x = event.clientX / innerWidth - 0.5;
  pointer.y = event.clientY / innerHeight - 0.5;
});
addEventListener("mesh:motion", wake);
addEventListener("mesh:data", () => { rebuild(); wake(); });
rebuild();
resize();
