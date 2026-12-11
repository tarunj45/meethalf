// The data overlay uses the same road paths returned by the recommendation engine.
const paper = '#20281f';
const lime = '#d6fa89';
const reduce = matchMedia('(prefers-reduced-motion: reduce)');

export function drawAtlas(container, data, candidate, options = {}) {
  const canvas = container.querySelector('canvas');
  const context = canvas.getContext('2d');
  let frame, project, active = 0, begin = performance.now(), size;
  const origins = data?.participants?.filter(p => p.point) || [];
  const graph = data?.network;
  const geo = graph ? Object.values(graph.nodes) : [...origins.map(p => p.point), ...(data?.candidates || []).map(v => v.point)];
  const all = geo.length ? geo : [[26.895,75.770],[26.930,75.810]];
  const minLat = Math.min(...all.map(p => p[0])), maxLat = Math.max(...all.map(p => p[0]));
  const minLon = Math.min(...all.map(p => p[1])), maxLon = Math.max(...all.map(p => p[1]));
  const mapCenter = [(minLat+maxLat)/2,(minLon+maxLon)/2];

  function stroke(points, tint, width, dash = []) {
    if (points.length < 2) return;
    context.beginPath();
    points.forEach(([x,y], index) => index ? context.lineTo(x,y) : context.moveTo(x,y));
    context.lineWidth = width;
    context.strokeStyle = tint;
    context.setLineDash(dash);
    context.lineJoin = 'round';
    context.lineCap = 'round';
    context.stroke();
    context.setLineDash([]);
  }

  function dot(x, y, radius, color, line, width = 1) {
    context.beginPath();
    context.arc(x,y,radius,0,Math.PI*2);
    if (color) { context.fillStyle=color; context.fill(); }
    if (line) { context.lineWidth=width; context.strokeStyle=line; context.stroke(); }
  }

  function label(value, x, y, color = '#7a8570', px = 10) {
    context.font = '600 '+px+'px ui-monospace, Consolas, monospace';
    context.fillStyle = color;
    context.fillText(String(value),x,y);
  }

  function backdrop(w, h) {
    context.fillStyle = paper;
    context.fillRect(0,0,w,h);
    // Inset contours and projected survey grid add texture outside the playable network.
    const tint = '#364134';
    for (let line = -3; line < 17; line++) {
      const coords = [];
      for (let x = -30; x <= w+30; x += 12) {
        const y = line*38 + Math.sin(x/74+line*.38)*12 + Math.sin(x/205+line*.21)*24;
        coords.push([x,y]);
      }
      stroke(coords, tint, .55);
    }
    for (let x = 24; x < w; x += 52) stroke([[x,0],[x,h]],'#bdcf9d13',1,[2,7]);
    for (let y = 24; y < h; y += 52) stroke([[0,y],[w,y]],'#bdcf9d13',1,[2,7]);
    if (!graph) return;
    graph.edges.forEach(([a,b]) => {
      if (a > b) return;
      const start = project(graph.nodes[a]), end = project(graph.nodes[b]);
      const main = a % 9 === 3 && b % 9 === 3 || a / 9 >= 4 && a / 9 < 5 && b / 9 >= 4 && b / 9 < 5;
      const angle = (a+b) * .9;
      const bend = [(start[0]+end[0])/2+Math.sin(angle)*5,(start[1]+end[1])/2+Math.cos(angle)*5];
      stroke([start,bend,end], main ? '#7e816753' : '#777f6050',main ? 2.7 : 1.25);
      if ((a+b)%3 === 0) {
        stroke([[start[0]-9,start[1]+10],[bend[0]-8,bend[1]+8],[end[0]-7,end[1]+9]],'#6b775733',.7);
      }
    });
    for (let i=0;i<graph.edges.length;i+=7) {
      const [a,b]=graph.edges[i], p=project(graph.nodes[a]), q=project(graph.nodes[b]);
      const x=(p[0]+q[0])/2,y=(p[1]+q[1])/2;
      stroke([[x-5,y+6],[x+2,y+12],[x+9,y+7],[x+1,y+1],[x-5,y+6]],'#6c805451',.8);
    }
  }

  function routeLine(points, color, fraction) {
    const pixels = points.map(project);
    if (pixels.length < 2) return;
    const lengths = pixels.slice(1).map((p,i) => Math.hypot(p[0]-pixels[i][0],p[1]-pixels[i][1]));
    let left = lengths.reduce((a,b) => a+b,0)*fraction;
    const partial = [pixels[0]];
    for (let i=0;i<lengths.length && left>0;i++) {
      const f = Math.min(1,left/lengths[i]);
      partial.push([pixels[i][0]+(pixels[i+1][0]-pixels[i][0])*f,pixels[i][1]+(pixels[i+1][1]-pixels[i][1])*f]);
      left -= lengths[i];
    }
    stroke(pixels,color+'45',2,[3,6]);
    stroke(partial,'#1a201c',7);
    stroke(partial,color,3);
  }

  function paint(t) {
    const {w,h,dpr} = size;
    if (w < 1 || h < 1) return;
    context.setTransform(dpr,0,0,dpr,0,0);
    const sx = (w*.71)/Math.max(.006,maxLon-minLon);
    const sy = (h*.70)/Math.max(.006,maxLat-minLat);
    const scale = Math.min(sx,sy*1.4);
    project = point => {
      const dx = (point[1]-mapCenter[1])*scale, dy = (mapCenter[0]-point[0])*scale*.83;
      return [w*.5+dx+dy*.21,h*.52+dy-dx*.14];
    };
    backdrop(w,h);
    const fraction = reduce.matches ? 1 : Math.min(1, Math.max(0,(t-begin)/1650));
    const phase = 1-Math.pow(1-fraction,2);
    if (candidate?.routes) candidate.routes.forEach((route,i) => routeLine(route,origins[i]?.color || lime,phase));
    (data?.candidates || []).filter(v => v.id !== candidate?.id).forEach(v => {
      const [x,y] = project(v.point);
      dot(x,y,4,'#485343','#adb59b');
    });
    origins.forEach((p,i) => {
      const [x,y] = project(p.point);
      dot(x,y,15,'#21271f',p.color+'54',1);
      dot(x,y,8,p.color,'#171e17',2);
      if (w > 420 || options.hero) {
        const txt = options.hero ? p.label.toUpperCase() : p.name;
        const shift = [10,10,10,-10,-10][i%5];
        context.font='600 10px ui-monospace,Consolas,monospace';
        const left = shift < 0 ? x-context.measureText(txt).width-12 : x+shift+4;
        label(txt, Math.max(7,Math.min(w-context.measureText(txt).width-7,left)), y-11,p.color);
      }
    });
    if (candidate) {
      const [x,y] = project(candidate.point);
      dot(x,y,33,'#b9ef6712','#c7f58729');
      dot(x,y,22,'#b9ef671d','#c7f5876b');
      dot(x,y,12,lime,'#151b16',3);
      dot(x,y,3,'#232a1c');
      const title = options.hero ? 'COMMON GROUND' : candidate.name;
      context.font='600 10px ui-monospace,Consolas,monospace';
      const length = context.measureText(title).width;
      const x0 = Math.min(w-length-20, Math.max(10,x+23));
      context.fillStyle='#1a211b';
      context.fillRect(x0-5,y-11,length+12,20);
      label(title,x0,y+3,lime);
    }
    label('N',w-34,60,'#c3c9b4',12);
    stroke([[w-30,69],[w-30,91]],'#959f87',1);
    stroke([[w-34,74],[w-30,69],[w-26,74]],'#959f87',1);
    if (fraction < 1 && candidate?.routes) frame = requestAnimationFrame(paint);
  }

  function resize() {
    if (!container.isConnected) return;
    const {width,height} = canvas.getBoundingClientRect(), dpr = Math.min(devicePixelRatio || 1, 2);
    size = {w:width,h:height,dpr};
    canvas.width = Math.round(width*dpr);
    canvas.height = Math.round(height*dpr);
    cancelAnimationFrame(frame);
    frame = requestAnimationFrame(paint);
  }
  const observer = new ResizeObserver(resize);
  observer.observe(canvas);
  resize();
  const replay = container.querySelector('[data-replay]');
  const onReplay = () => { begin=performance.now(); cancelAnimationFrame(frame); frame=requestAnimationFrame(paint); };
  replay?.addEventListener('click',onReplay);
  canvas.addEventListener('pointerdown', event => {
    if (!project || !options.drag) return;
    const rect = canvas.getBoundingClientRect();
    const closest = origins.findIndex(p => {
      const [x,y] = project(p.point);
      return Math.hypot(event.clientX-rect.left-x,event.clientY-rect.top-y) < 25;
    });
    if (closest >= 0) { active=closest+1; canvas.setPointerCapture(event.pointerId); }
  });
  canvas.addEventListener('pointerup', event => {
    if (!active || !project) return;
    const rect = canvas.getBoundingClientRect();
    const distance = p => { const [x,y] = project(p); return Math.hypot(event.clientX-rect.left-x,event.clientY-rect.top-y); };
    const at = active-1;
    active = 0;
    const closest = Object.entries(graph.nodes).filter(([i]) => +i < 81).sort((a,b) => distance(a[1])-distance(b[1]))[0][0];
    options.drag(at,+closest);
  });
  canvas.addEventListener('pointercancel', () => { active=0; });
  return () => { cancelAnimationFrame(frame); observer.disconnect(); replay?.removeEventListener('click',onReplay); };
}
