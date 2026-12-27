// The drop of liquid metal at the top, drawn by the graphics card without any library. Each small drop is one real answer
// from the second fair test, in the order they were asked. Kept answers melt in; rejected ones bounce off and burn out.
const DROPS = 4;
const SHAPE = `
precision highp float;
uniform vec2 size; uniform float time; uniform vec2 tilt; uniform vec4 drops[${DROPS}]; uniform vec4 bad; uniform vec4 pulse;
float join(float a, float b, float k) { float h = max(k - abs(a - b), 0.) / k; return min(a, b) - h * h * h * k / 6.; }
mat2 turn(float a) { float c = cos(a), s = sin(a); return mat2(c, -s, s, c); }
float metal(vec3 p) {
  vec3 q = p; q.xz *= turn(time * .16 + tilt.x); q.yz *= turn(time * .11 + tilt.y);
  float wave = sin(q.x * 2.3 + time * .7) * sin(q.y * 2.1 - time * .5) * sin(q.z * 2.5 + time * .6) * .16 + sin(q.x * 1.3 - time * .4 + q.y * 1.7) * .07;
  float d = length(p) - 1.02 - wave;
  d -= pulse.w * .12 * exp(-3. * distance(normalize(p + 1e-4), pulse.xyz));
  for (int i = 0; i < ${DROPS}; i++) if (drops[i].w > .005) d = join(d, length(p - drops[i].xyz) - drops[i].w, .55);
  return d;
}
float ember(vec3 p) { return bad.w > .005 ? length(p - bad.xyz) - bad.w : 9.; }
float scene(vec3 p) { return min(metal(p), ember(p)); }
vec3 slope(vec3 p) { vec2 e = vec2(.002, -.002); return normalize(e.xyy * scene(p + e.xyy) + e.yyx * scene(p + e.yyx) + e.yxy * scene(p + e.yxy) + e.xxx * scene(p + e.xxx)); }
// What the metal reflects: a dark room with a few long, soft lamps
vec3 room(vec3 d) {
  float up = d.y * .5 + .5;
  vec3 c = mix(vec3(.05, .05, .11), vec3(.20, .22, .38), up * up);
  c += vec3(1.) * smoothstep(.72, .98, dot(d, normalize(vec3(-.55, .75, .45)))) * 1.25;
  c += vec3(.75, .82, 1.) * smoothstep(.10, .0, abs(d.x - .62 - d.y * .18)) * smoothstep(-.7, .5, d.y) * .8;
  c += vec3(.55, .5, .9) * smoothstep(.3, .0, abs(d.y + .52)) * .28;
  return c;
}
// The colours a thin layer on hot steel shows: straw, rose, purple, blue
vec3 heat(float t) {
  t = fract(t) * 4.;
  vec3 straw = vec3(1., .74, .36), rose = vec3(.96, .46, .56), purple = vec3(.55, .38, .98), blue = vec3(.30, .68, 1.);
  return t < 1. ? mix(straw, rose, smoothstep(0., 1., t)) : t < 2. ? mix(rose, purple, smoothstep(1., 2., t)) : t < 3. ? mix(purple, blue, smoothstep(2., 3., t)) : mix(blue, straw, smoothstep(3., 4., t));
}
void main() {
  vec2 uv = (gl_FragCoord.xy * 2. - size) / min(size.x, size.y) * 1.72;
  vec3 from = vec3(0., 0., 5.2), ray = normalize(vec3(uv, -5.2));
  float t = 2.6, near = 9.; bool hit = false;
  for (int i = 0; i < 72; i++) {
    float d = scene(from + ray * t); near = min(near, d);
    if (d < .0015) { hit = true; break; }
    t += d * .82; if (t > 8.) break;
  }
  float glow = exp(-max(near, 0.) * 3.2) * .20;
  vec4 back = vec4(vec3(.52, .42, .95) * glow, glow * .2);
  float burn = exp(-max(ember(from + ray * clamp(dot(bad.xyz - from, ray), 0., 9.)), 0.) * 7.) * step(.005, bad.w) * .55;
  back += vec4(vec3(1., .36, .22) * burn, burn * .3);
  vec2 side = abs(gl_FragCoord.xy / size * 2. - 1.);
  back *= smoothstep(1., .62, max(side.x, side.y));  // fades out before the edge of the canvas
  if (!hit) { gl_FragColor = back; return; }
  vec3 p = from + ray * t, n = slope(p), r = reflect(ray, n);
  float facing = max(dot(n, -ray), 0.), rim = pow(1. - facing, 3.);
  vec3 film = heat(facing * .85 + n.y * .22 + n.x * .16 + time * .022);
  vec3 c = room(r) * mix(vec3(1.), film, .72) * 1.5 + film * (.17 + rim * .85) + vec3(1.) * pow(max(dot(r, normalize(vec3(-.5, .8, .6))), 0.), 60.) * .9;
  if (ember(p) < metal(p)) c = mix(vec3(.95, .22, .12), vec3(1., .72, .42), facing) * 1.05;
  c = c / (1. + c * .32);
  float solid = smoothstep(.0, .16, facing);  // soft outline instead of stairs
  gl_FragColor = mix(back, vec4(pow(c, vec3(.80)), 1.), solid);
}`;

export function start(canvas, caption, answers, calm) {
  const gl = canvas.getContext("webgl", { alpha: true, premultipliedAlpha: true, antialias: false });
  if (!gl) throw new Error("no WebGL");
  const program = gl.createProgram();
  for (const [kind, text] of [[gl.VERTEX_SHADER, "attribute vec2 at; void main() { gl_Position = vec4(at, 0., 1.); }"], [gl.FRAGMENT_SHADER, SHAPE]]) {
    const shader = gl.createShader(kind);
    gl.shaderSource(shader, text); gl.compileShader(shader);
    if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(shader));
    gl.attachShader(program, shader);
  }
  gl.linkProgram(program); gl.useProgram(program);
  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
  gl.enableVertexAttribArray(0); gl.bindAttribLocation(program, 0, "at"); gl.vertexAttribPointer(gl.getAttribLocation(program, "at"), 2, gl.FLOAT, false, 0, 0);
  const at = Object.fromEntries(["size", "time", "tilt", "drops", "bad", "pulse"].map((n) => [n, gl.getUniformLocation(program, n)]));

  const [q, v] = caption.children, live = [], drops = new Float32Array(DROPS * 4);
  let time = 2, wait = 0.8, next = 0, bad = [0, 0, 0, 0], pulse = [0, 1, 0, 0], tilt = [0, 0], aim = [0, 0];
  const ease = (t) => t * t * (3 - 2 * t);

  function add() {
    const answer = answers[next++ % answers.length], angle = next * 2.4, tip = Math.sin(next * 1.7) * 0.5;
    live.push({ answer, age: 0, told: false, way: [Math.cos(angle) * Math.cos(tip), Math.sin(angle) * Math.cos(tip), Math.abs(Math.sin(tip))] });
    q.textContent = answer.question; v.textContent = "\u00a0"; v.className = "drop-v";
  }
  function step(dt) {
    time += dt; wait -= dt; pulse[3] *= Math.exp(-dt * 2.6);
    tilt = tilt.map((x, i) => x + (aim[i] - x) * Math.min(1, dt * 3));
    if (wait < 0) { add(); wait = 2.7; }
    drops.fill(0); bad = [0, 0, 0, 0];
    let n = 0;
    for (const d of [...live]) {
      d.age += dt;
      const no = d.answer.final === "wrong", touch = no ? 1.28 : 1.12;
      if (d.age < 1.3) {
        const far = 1.62 + (touch - 1.62) * ease(d.age / 1.3);
        if (n < DROPS) drops.set([...d.way.map((x) => x * far), 0.17 * ease(Math.min(1, d.age * 1.8))], 4 * n++);
        continue;
      }
      if (!d.told) { d.told = true; pulse = [...d.way, no ? 0.6 : 1.6]; v.textContent = no ? "Rejected" : "Kept"; v.classList.toggle("no", no); }
      const t = d.age - 1.3;
      if (no) { const far = 1.3 + 0.32 * (1 - Math.exp(-t * 3)); bad = [d.way[0] * far, d.way[1] * far - t * t * 0.25, d.way[2] * far, 0.17 * Math.max(0, 1 - t / 1.5)]; }
      else if (t < 0.9 && n < DROPS) { const far = touch - 0.7 * ease(t / 0.9); drops.set([...d.way.map((x) => x * far), 0.17], 4 * n++); }
      if (t > 1.6) live.splice(live.indexOf(d), 1);
    }
  }
  function draw() {
    gl.viewport(0, 0, canvas.width, canvas.height);
    gl.uniform2f(at.size, canvas.width, canvas.height); gl.uniform1f(at.time, time); gl.uniform2f(at.tilt, ...tilt);
    gl.uniform4fv(at.drops, drops); gl.uniform4f(at.bad, ...bad); gl.uniform4f(at.pulse, ...pulse);
    gl.drawArrays(gl.TRIANGLES, 0, 3);
  }
  function size() {
    const sharp = Math.min(Math.max(devicePixelRatio, 1.25), 1.75);
    canvas.width = Math.round(canvas.clientWidth * sharp); canvas.height = Math.round(canvas.clientHeight * sharp); draw();
  }
  new ResizeObserver(size).observe(canvas); size();
  if (calm) return; // no motion: one still picture

  let looking = true, last = 0, frame = 0;
  function loop(now) { step(Math.min((now - last) / 1000 || 0, 0.05)); last = now; draw(); frame = requestAnimationFrame(loop); }
  const run = () => { cancelAnimationFrame(frame); if (looking && !document.hidden) { last = performance.now(); frame = requestAnimationFrame(loop); } };
  new IntersectionObserver(([e]) => { looking = e.isIntersecting; run(); }).observe(canvas);
  document.addEventListener("visibilitychange", run);
  addEventListener("pointermove", (e) => { aim = [(e.clientX / innerWidth - 0.5) * 1.1, (e.clientY / innerHeight - 0.5) * 0.7]; }, { passive: true });
  window.metalSkip = (seconds) => { for (let t = 0; t < seconds; t += 1 / 60) step(1 / 60); draw(); }; // for screenshots
}
