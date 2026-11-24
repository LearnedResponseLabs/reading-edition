/* DOM-only rendering of Lean values. No HTML parsing, scripts, or widget components. */
(function (root, factory) {
  const api = factory();
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.ReadingLive = api;
})(typeof globalThis !== 'undefined' ? globalThis : this, function () {
  'use strict';
  const SVG = new Set(['svg', 'g', 'circle', 'line', 'path', 'rect', 'text', 'polygon', 'polyline', 'ellipse', 'defs', 'marker', 'title', 'desc']);
  const HTML = new Set(['div', 'span', 'p', 'table', 'thead', 'tbody', 'tr', 'td', 'th', 'caption', 'strong', 'em', 'br']);
  const ATTRS = new Set(['width', 'height', 'viewBox', 'x', 'y', 'x1', 'x2', 'y1', 'y2', 'cx', 'cy', 'r', 'rx', 'ry', 'd', 'points',
    'fill', 'stroke', 'opacity', 'transform', 'id', 'refX', 'refY', 'markerWidth', 'markerHeight', 'orient', 'role', 'aria-label']);
  const REACT = {strokeWidth:'stroke-width', strokeOpacity:'stroke-opacity', fillOpacity:'fill-opacity',
    markerEnd:'marker-end', markerStart:'marker-start', textAnchor:'text-anchor', dominantBaseline:'dominant-baseline',
    fontSize:'font-size', fontWeight:'font-weight', strokeDasharray:'stroke-dasharray', strokeLinecap:'stroke-linecap',
    strokeLinejoin:'stroke-linejoin', className:'class'};
  const STYLES = {display:new Set(['flex','block','inline-block']), flexWrap:new Set(['wrap','nowrap']),
    alignItems:new Set(['flex-start','center','stretch']), gap:/^\d+(?:\.\d+)?(?:px|em|rem)$/};
  let serial = 0;
  function element(doc, tag, text) {
    const el=doc.createElement(tag);
    if (text !== undefined) el.textContent=String(text);
    return el;
  }
  function picture(doc, value, prefix, depth=0, budget={n:0}) {
    if (++budget.n>20000 || depth>80) throw new Error('picture exceeds its rendering limit');
    if (typeof value==='string') return doc.createTextNode(value);
    if (!value || typeof value!=='object' || Array.isArray(value) || !SVG.has(value.t) && !HTML.has(value.t))
      throw new Error('unsupported picture element');
    const el=SVG.has(value.t) ? doc.createElementNS('http://www.w3.org/2000/svg',value.t) : doc.createElement(value.t);
    if (!value.a || Array.isArray(value.a) || typeof value.a!=='object' || !Array.isArray(value.c)) throw new Error('invalid picture');
    for (const [key,v] of Object.entries(value.a)) {
      if (key==='style') {
        if (!v || typeof v!=='object' || Array.isArray(v)) throw new Error('style must be an object');
        for (const [k,s] of Object.entries(v)) {
          const rule=STYLES[k];
          if (!rule || typeof s!=='string' || !(rule instanceof Set ? rule.has(s) : rule.test(s))) throw new Error('unsupported style');
          el.style[k]=s;
        }
        continue;
      }
      if (!ATTRS.has(key) && !Object.hasOwn(REACT,key)) throw new Error('unsupported attribute');
      if (typeof v!=='string' && typeof v!=='number') throw new Error('invalid attribute value');
      let text=String(v);
      if (/url\(/i.test(text)) {
        if (!['markerEnd','markerStart','fill','stroke'].includes(key) || !/^url\(#[A-Za-z][\w-]*\)$/.test(text))
          throw new Error('external picture reference');
        text=text.replace('url(#','url(#'+prefix);
      }
      if (key==='id') {
        if (!/^[A-Za-z][\w-]*$/.test(text)) throw new Error('invalid picture id');
        text=prefix+text;
      }
      el.setAttribute(REACT[key] || key,text);
    }
    for (const c of value.c) el.append(picture(doc,c,prefix,depth+1,budget));
    return el;
  }
  function output(doc, answer) {
    if (!answer || !['html','table','text'].includes(answer.kind)) throw new Error('missing precomputed output');
    const box=element(doc,'div');box.className='live-output';
    if (answer.kind==='html') box.append(picture(doc,answer.value,'live-'+(++serial)+'-'));
    if (answer.kind==='text') box.append(element(doc,'pre',answer.value));
    if (answer.kind==='table') {
      if (!Array.isArray(answer.value)) throw new Error('invalid table');
      for (const data of answer.value) {
        const table=element(doc,'table');table.append(element(doc,'caption',data.title));
        const head=element(doc,'tr');head.append(element(doc,'th','Row'));
        for (const c of data.columns) head.append(element(doc,'th',c));
        table.append(head);
        data.rows.forEach((row,i)=>{
          if (row.length!==data.columns.length) throw new Error('invalid row');
          const tr=element(doc,'tr');tr.append(element(doc,'th',data.labels[i]));
          for (const cell of row) tr.append(element(doc,'td',cell));
          table.append(tr);
        });
        box.append(table);
      }
      if (typeof answer.equal==='boolean') box.append(element(doc,'pre','P*D*M = B: '+answer.equal));
    }
    return box;
  }
  function linkedCode(doc, section) {
    const code=element(doc,'code'),chars=Array.from(section.text);
    let at=0;
    for (const link of [...section.links].sort((a,b)=>a.start-b.start)) {
      if (link.start<at || link.end<=link.start || link.end>chars.length) throw new Error('invalid code link');
      code.append(doc.createTextNode(chars.slice(at,link.start).join('')));
      const a=element(doc,'a',chars.slice(link.start,link.end).join(''));
      a.setAttribute('href','#'+link.item);a.setAttribute('title',link.constant+' → '+link.item);
      a.addEventListener('click',()=>doc.dispatchEvent(new CustomEvent('reading-playground-link',{detail:link.item})));
      code.append(a);at=link.end;
    }
    code.append(doc.createTextNode(chars.slice(at).join('')));
    const pre=element(doc,'pre');pre.append(code);return pre;
  }
  function pilot(doc, id, name, declaration, fetcher, prose) {
    const box=element(doc,'section');box.className='live-pilot';
    box.append(element(doc,'h4',declaration.title));
    const expression=element(doc,'details');expression.append(element(doc,'summary','Expression at the defaults'),
      element(doc,'pre',declaration.default_command || ''));box.append(expression);
    const note=element(doc,'p');note.className='live-note';note.append(...prose(declaration.notice));box.append(note);
    const controls=element(doc,'div');controls.className='live-controls';box.append(controls);
    const status=element(doc,'p');status.setAttribute('role','status');status.setAttribute('aria-live','polite');box.append(status);
    const result=element(doc,'div');box.append(result);
    const origin=element(doc,'small');box.append(origin);
    const values=Object.fromEntries(Object.entries(declaration.controls).map(([k,c])=>[k,structuredClone(c.default)]));
    let generation=0,timer=null;
    const client='reader-'+(++serial)+'-'+Math.random().toString(36).slice(2);
    function show(answer,caption) {
      result.replaceChildren(output(doc,answer.output));
      origin.textContent='Lean evaluation '+Number(answer.evaluation_ms).toFixed(1)+' ms';
      status.textContent=caption;
    }
    function fallback() { show(declaration.precomputed,'Live evaluation is off. Showing the precomputed default.'); }
    fallback();
    // While a request waits, ask the server what Lean is doing, so a cold start reads as one and not as a hang.
    function watch(ticket) {
      const poll=setInterval(async()=>{
        if (ticket!==generation) { clearInterval(poll);return; }
        try {
          const r=await fetcher('api/live/status');
          if (!r.ok || ticket!==generation) return;
          const s=await r.json();
          if (ticket!==generation) return;
          const where=s.where && s.where!=='local' ? ' on '+s.where : '';
          if (s.state==='starting') status.textContent='Starting Lean'+where+': loading the original takes about a '+
            'minute ('+s.seconds+' s so far). The previous output remains below.';
          else if (s.queued>0) status.textContent='Computing… '+s.queued+' more '+(s.queued===1?'request':'requests')+
            ' queued. The previous output remains below.';
          else status.textContent='Computing… The previous output remains below.';
        } catch (_) {}
      },1000);
      return poll;
    }
    async function request() {
      const ticket=++generation;
      status.textContent='Computing… The previous output remains below.';
      const controller=new AbortController(),timeout=setTimeout(()=>controller.abort(),600000);
      const poll=watch(ticket);
      try {
        const r=await fetcher('api/live',{method:'POST',headers:{'Content-Type':'application/json'},
          body:JSON.stringify({item:id,pilot:name,values:structuredClone(values),client}),signal:controller.signal});
        if (ticket!==generation) return;
        if (!r.ok) { fallback();return; }
        const answer=await r.json();
        if (ticket!==generation) return;
        if (answer.source_sha256!==declaration.precomputed.source_sha256 ||
            answer.recipe_sha256!==declaration.precomputed.recipe_sha256) throw new Error('source changed');
        show(answer,'Live output for the selected controls.');
      } catch (_) { if (ticket===generation) fallback(); }
      finally {clearTimeout(timeout);clearInterval(poll);}
    }
    function changed() {
      ++generation;clearTimeout(timer);
      markStart();
      status.textContent='Computing… The previous output remains below.';
      timer=setTimeout(request,150);
    }
    // Compact controls: each control is one
    // small group; groups sit side by side and wrap. A vector is a row of short vertical sliders, a small integer
    // range is a dropdown, a permutation is one row of dropdowns, label sets are checkbox chips.
    const plain=(text)=>String(text).replace(/\$([^$]*)\$/g,'$1').replace(/\\pi/g,'π').replace(/\\[A-Za-z]+/g,'').replace(/[{}]/g,'');
    function group(c) {
      const g=element(doc,'fieldset');g.className='lc';
      const legend=element(doc,'legend');legend.append(...prose(c.label));g.append(legend);return g;
    }
    function steps(c) { return Math.round((Number(c.max)-Number(c.min))/Number(c.step))+1; }
    // A choice of starting example: a button sets every control and shows that example's pinned output at once.
    const presets=declaration.presets || [],startButtons=[];
    const starts=presets.length?group({label:'Start from'}):null;
    if (starts) {
      const row=element(doc,'div');row.className='lc-row';
      for (const preset of presets) {
        const button=element(doc,'button',preset.label);button.type='button';button.className='lc-start';
        button.addEventListener('click',()=>{
          ++generation;clearTimeout(timer);
          for (const key of Object.keys(declaration.controls)) values[key]=structuredClone(preset.values[key]);
          drawControls();
          show(preset.precomputed || declaration.precomputed,'Precomputed output for '+preset.label+'.');
        });
        startButtons.push([button,preset]);row.append(button);
      }
      starts.append(row);
    }
    function markStart() {
      for (const [button,preset] of startButtons) button.setAttribute('aria-pressed',String(Object.keys(declaration.controls)
        .every(key=>JSON.stringify(values[key])===JSON.stringify(preset.values[key]))));
    }
    function follow(key,number) {
      // Controls whose size is another control's value follow it.
      for (const [other,p] of Object.entries(declaration.controls)) {
        if (!['permutation','subset','labels'].includes(p.type) || p.count!==key) continue;
        if (p.type==='permutation') values[other]=Array.from({length:number},(_,j)=>j+1);
        else {
          values[other]=values[other].filter(x=>x<=number);
          for (let j=1;values[other].length<(p.min_size || 0) && j<=number;j++)
            if (!values[other].includes(j)) values[other].push(j);
          values[other]=values[other].slice(0,p.max_size ?? number);
        }
      }
    }
    function setNumber(key,c,i,number) {
      if (c.type==='numbers') values[key][i]=number;else values[key]=number;
      follow(key,number);
      if (Object.values(declaration.controls).some(p=>p.count===key)) drawControls();
      changed();
    }
    function drawControls() {
      controls.replaceChildren();
      if (starts) controls.append(starts);
      markStart();
      for (const [key,c] of Object.entries(declaration.controls)) {
        if (c.type==='number' && steps(c)<=24) {
          const g=group(c),select=element(doc,'select');select.setAttribute('aria-label',plain(c.label));
          for (let j=0;j<steps(c);j++) {
            const x=Number((Number(c.min)+j*Number(c.step)).toFixed(10));
            const o=element(doc,'option',x);o.value=String(x);select.append(o);
          }
          select.value=String(values[key]);
          select.addEventListener('change',()=>setNumber(key,c,0,Number(select.value)));
          g.append(select);controls.append(g);
        } else if (c.type==='number' || c.type==='numbers') {
          const g=group(c);g.classList.add('lc-vec');const cells=element(doc,'div');cells.className='lc-cells';
          const vals=c.type==='numbers'?values[key]:[values[key]];
          vals.forEach((v,i)=>{
            const cell=element(doc,'div');cell.className='lc-cell';
            const val=element(doc,'output',v);
            const input=element(doc,'input');input.type='range';input.min=c.min;input.max=c.max;input.step=c.step;input.value=v;
            input.setAttribute('aria-label',plain(c.label)+(c.type==='numbers'?' '+(i+1):''));
            input.addEventListener('input',()=>{const number=Number(input.value);val.textContent=String(number);setNumber(key,c,i,number);});
            cell.append(val,input);
            if (c.type==='numbers') {const idx=element(doc,'span',i+1);idx.className='lc-idx';cell.append(idx);}
            cells.append(cell);
          });
          g.append(cells);controls.append(g);
        } else if (c.type==='permutation') {
          const g=group(c),row=element(doc,'div');row.className='lc-row';
          values[key].forEach((v,i)=>{
            const select=element(doc,'select');select.setAttribute('aria-label','Position '+(i+1));
            values[key].forEach((_,j)=>{const o=element(doc,'option',j+1);o.value=String(j+1);select.append(o);});
            select.value=String(v);
            select.addEventListener('change',()=>{
              const other=values[key].indexOf(Number(select.value));
              [values[key][i],values[key][other]]=[values[key][other],values[key][i]];
              drawControls();changed();
            });row.append(select);
          });g.append(row);controls.append(g);
        } else if (c.type==='subset' || c.type==='labels') {
          const g=group(c),row=element(doc,'div');row.className='lc-row';
          const n=typeof c.count==='string'?values[c.count]:c.count;
          const lo=c.min_size || 0,hi=c.max_size ?? n;
          for (let j=1;j<=n;j++) {
            const chip=element(doc,'label');chip.className='lc-chip';
            const input=element(doc,'input');input.type='checkbox';
            input.checked=values[key].includes(j);
            // At a fixed size a new pick takes the place of the last label, so the selection can still change.
            const exchange=lo===hi;
            input.disabled=input.checked?values[key].length<=lo:(values[key].length>=hi && !exchange);
            input.addEventListener('change',()=>{
              if (input.checked && !values[key].includes(j)) {
                if (values[key].length<hi) values[key].push(j);
                else if (exchange) values[key][values[key].length-1]=j;
              } else if (!input.checked && values[key].length>lo) values[key]=values[key].filter(x=>x!==j);
              if (c.type==='subset') values[key].sort((a,b)=>a-b);
              drawControls();changed();
            });chip.append(input,String(j));row.append(chip);
          }
          g.append(row);
          if (c.type==='labels') {
            // The order: each label as a chip with buttons to move it earlier or later.
            const order=element(doc,'div');order.className='lc-row lc-order';
            values[key].forEach((v,i)=>{
              const chip=element(doc,'span');chip.className='lc-chip';
              for (const [delta,text,title] of [[-1,'‹','Move earlier'],[1,'›','Move later']]) {
                const button=element(doc,'button',text);button.type='button';
                button.setAttribute('aria-label',title+' label '+v);button.title=title;
                button.disabled=i+delta<0 || i+delta>=values[key].length;
                button.addEventListener('click',()=>{
                  if (button.disabled) return;
                  [values[key][i],values[key][i+delta]]=[values[key][i+delta],values[key][i]];
                  drawControls();changed();
                });
                if (delta<0) chip.append(button,element(doc,'strong',v));else chip.append(button);
              }
              order.append(chip);
            });
            g.append(order);
          }
          controls.append(g);
        } else if (c.type==='choice') {
          const g=group(c),select=element(doc,'select');select.setAttribute('aria-label',plain(c.label));
          c.options.forEach(o=>{const opt=element(doc,'option',o.label);opt.value=o.id;select.append(opt);});select.value=values[key];
          select.addEventListener('change',()=>{values[key]=select.value;changed();});g.append(select);controls.append(g);
        }
      }
      controls.append(reset);
    }
    const reset=element(doc,'button','Reset');reset.type='button';reset.className='lc-reset';reset.title='Reset the controls';
    reset.addEventListener('click',()=>{
      for (const [key,c] of Object.entries(declaration.controls)) values[key]=structuredClone(c.default);
      drawControls();changed();
    });
    drawControls();
    return {box,request,fallback,values};
  }
  function dropdown(doc,data,id,playLink,prose,fetcher) {
    const sections=(data.playground_sections || {})[id] || [],live=data.live;
    const names=live && live.attachments[id] || [];
    if (!sections.length && !names.length) return null;
    const details=element(doc,'details');details.className='panel aid live-playground';
    details.append(element(doc,'summary','Lean playground'));
    const pilots=names.map(name=>pilot(doc,id,name,live.pilots[name],fetcher,prose));
    for (const p of pilots) details.append(p.box);
    for (const s of sections) {
      details.append(element(doc,'h4',s.source.split('/').pop()+' · line '+s.line));
      const chip=playLink(s.playground,s.line,'Open this section in VS Code');if(chip) details.append(chip);
      details.append(linkedCode(doc,s));
    }
    let opened=false;
    details.addEventListener('toggle',()=>{if(details.open&&!opened){opened=true;pilots.forEach(p=>p.request());}});
    return details;
  }
  // live.evaluate: false: the pinned Lean output of each pilot (and of its presets), with its notice, and nothing to run.
  function outputs(doc,data,id,prose) {
    const live=data.live,names=live && live.static && live.attachments[id] || [];
    if (!names.length) return null;
    const box=element(doc,'section');box.className='panel aid lean-outputs';
    const head=element(doc,'h3','Lean output');head.className='sub';box.append(head);
    for (const name of names) {
      const d=live.pilots[name],one=element(doc,'section');one.className='live-pilot';
      // A title written as an exercise ("Try S001: edit both matrices") invites an edit this page no longer offers.
      if (!/^Try\b/.test(d.title)) one.append(element(doc,'h4',d.title));
      const note=element(doc,'p');note.className='live-note';note.append(...prose(d.notice));one.append(note);
      one.append(output(doc,d.precomputed.output));
      for (const p of (d.presets || []).filter(p=>p.precomputed && p.precomputed!==d.precomputed && !p.default)) {
        one.append(element(doc,'h5',p.label));one.append(output(doc,p.precomputed.output));
      }
      box.append(one);
    }
    const foot=element(doc,'p','Computed by Lean at the values shown when the edition was built.');foot.className='aid-note';box.append(foot);
    return box;
  }
  return {picture,output,linkedCode,pilot,dropdown,outputs};
});
