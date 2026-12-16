/* Narrated tracks over one statement: boxes on the written and Lean sides, and the live explainer driven by message. */
(function(){
'use strict';
// A phone (Safari on iOS) lets a media element with sound start without a tap only once a tap has started that same
// element: a new element is refused again. Each item's narration made its own, so after "Go on" the next item's voice was
// refused. So the narrations in a reading edition's page share one voice element and one piano element
// (inline() below), and the first tap or key anywhere in the page starts and stops each new element at once, which is
// what the phone counts; going on to the next item then swaps only their sources. A voice still refused stops the
// narration at its beat and asks for Play (tapToPlay), whose tap starts it.
const UNLOCK=new Set(),UNLOCKED=new WeakSet();
function unlock(){for(const el of [...UNLOCK]){UNLOCK.delete(el);UNLOCKED.add(el);if(!el.paused)continue;const p=el.play();el.pause();
 if(p&&p.catch)p.catch(e=>{if(e&&e.name==='NotAllowedError')relock(el);});}}   // the pause rejects it as aborted; refused, the next tap tries again
const relock=el=>{UNLOCKED.delete(el);UNLOCK.add(el);};
for(const type of ['click','touchend','keydown'])document.addEventListener(type,e=>{if(e.isTrusted&&UNLOCK.size)unlock();},true);
const toUnlock=el=>{if(!UNLOCKED.has(el))UNLOCK.add(el);};
// Lean text laid out for the width it has. A page's Lean text carries line breaks chosen for one width; in a narrower
// pane the browser broke each of those lines again, at any space and with no indent, and the nesting was lost. This
// sets the text again for `cols` characters: only white space changes, every other character stays in order. A piece
// that does not fit its line breaks at its loosest operators first (a chain of ∧ or ∨ one part to a line, the others
// filled), a binder's body goes under its binder, and each level of nesting indents by two. Returns the text and, for
// each character of the source, its place in it (a beat's Lean spans are places in the source).
const LEAN_HEAD=/^(?:variable|theorem|lemma|def|abbrev|noncomputable|instance|structure|class|inductive|example|open|namespace|section|end|universe|axiom|set_option|private|protected|local|scoped|@\[|\/--|\/-|--)/;
const LEAN_BINDER=/^(?:fun|λ|∀|∃!?|∑'?|∏'?|⨆|⨅|⋃|⋂|∫)/u,LEAN_OPEN='([{⟨⟦⌊⌈',LEAN_CLOSE=')]}⟩⟧⌋⌉';
// Propositions that open a statement after a chain of lets, where a page's text joined the two lines.
const LEAN_PROP=/^(?:Has(?:Strict)?(?:F?Deriv|Gradient)At|(?:Strict)?(?:Convex|Concave|Mono|Anti)On|Is(?:Open|Closed|Compact)|Continuous(?:On|At)?|Topology\.Is\w+|Set\.(?:InjOn|BijOn|SurjOn|MapsTo)|Function\.(?:In|Sur|Bi)jective)$/;
const LEAN_OPS=[[';'],[','],['↔'],['∨'],['∧'],['→'],['=','≠','≤','<','≥','>','∈','∉','⊆','⊂','≃','≃ₜ','≃ₗ','≡','∣','≪','⟶','=ᶠ','≤ᵐ','=ᵐ'],['∪','∩','\\','⊔','⊓'],['+','-','++','::'],['*','/','•','∘','×','×ˢ','⬝ᵥ','*ᵥ','ᵥ*','%','//']];
function leanLayout(src,cols){
 const chunks=[];   // atoms, then runs without white space between them
 for(const m of src.matchAll(/\S+/g)){const pre=src.slice(chunks.length?chunks[chunks.length-1].to:0,m.index);chunks.push({s:m[0],from:m.index,to:m.index+m[0].length,nl:(pre.match(/\n/g)||[]).length,col:m.index-src.lastIndexOf('\n',m.index-1)-1});}
 const at=new Int32Array(src.length+1).fill(-1);let out='',col=0,lineInd=0;
 const W=s=>[...s].length;   // a character beyond the first plane is one column
 const put=(s,from)=>{for(let i=0;i<s.length;i++)at[from+i]=out.length+i;out+=s;col+=W(s);};
 const nl=ind=>{out=out.replace(/ +$/,'')+'\n'+' '.repeat(ind);col=lineInd=ind;},sp=()=>{out+=' ';col++;};
 // The tree: a sequence of runs, each a list of words and groups; a group is a bracket and its sequence.
 function tree(list){
  const root={seq:[]},stack=[root];
  for(const c of list){let run=null,word='',wf=0;
   const top=()=>stack[stack.length-1],need=()=>{if(!run){run={parts:[],nl:c.nl,col:c.col,first:c.from};top().seq.push(run);}return run;};
   const flush=()=>{if(word){need().parts.push({w:word,from:wf});word='';}};
   for(let i=0;i<c.s.length;i++){const ch=c.s[i];
    if(LEAN_OPEN.includes(ch)){flush();const g={open:ch,from:c.from+i,seq:[],close:'',to:0,up:need()};run.parts.push(g);stack.push(g);run=null;}
    else if(LEAN_CLOSE.includes(ch)&&stack.length>1){flush();const g=stack.pop();g.close=ch;g.to=c.from+i;run=g.up;}
    else{if(!word)wf=c.from+i;word+=ch;}}
   flush();}
  return stack.length===1?root.seq:null;   // brackets that do not match: not for us
 }
 const wOf=x=>x.width??(x.width=x.w!=null?W(x.w):1+seqW(x.seq)+(x.close?1:0)),runW=r=>r.width??(r.width=r.parts.reduce((t,p)=>t+wOf(p),0));
 const seqW=q=>q.reduce((t,r,i)=>t+runW(r)+(i?1:0),0);
 const word=r=>r&&r.parts.length===1&&r.parts[0].w!=null?r.parts[0].w:null,last=r=>{const p=r.parts[r.parts.length-1];return p.w!=null?p.w:'';};
 const isLet=r=>/^(?:let|letI|haveI)$/.test(word(r)||'');
 const head=r=>r.parts[0].w||'',binder=r=>LEAN_BINDER.test(head(r))&&(!/^fun./.test(head(r))),op=r=>{const w=word(r);return w!=null&&LEAN_OPS.some(l=>l.includes(w));};
 const flatPart=p=>{if(p.w!=null)put(p.w,p.from);else{put(p.open,p.from);flat(p.seq);if(p.close)put(p.close,p.to);}};
 const flatRun=r=>r.parts.forEach(flatPart),flat=q=>q.forEach((r,i)=>{if(i)sp();flatRun(r);});
 const cap=ind=>Math.min(ind,Math.floor(cols*0.45)),fits=(q,tail)=>!hard(q)&&col+seqW(q)+tail<=cols;
 const hard=q=>q.hard??(q.hard=q.some((r,i)=>(i&&starts(q,i))||r.parts.some(p=>p.seq&&hard(p.seq))));
 // A line that must start at run i: a `let` after something, and what follows a chain of lets (its own line, no
 // deeper than the let, in the source, after a complete term), or a ∀ or ∃ where no term can take one.
 function starts(q,i){const r=q[i],w=word(r),pr=q[i-1];
  const f=q.findIndex(x=>word(x)==='if');   // past an `if`, only a line no deeper than the let before it: the rest is in a branch
  if(f>=0&&i>f){const k=q.slice(0,f).findIndex(isLet);return k>=0&&r.nl>0&&r.col<=q[k].col&&!/^(?:then|else)$/.test(w||'')&&!op(r)&&!op(pr);}
if(isLet(q[i])||w==='have'&&q.slice(0,i).some(isLet))return true;
  let k=i-1;while(k>=0&&!isLet(q[k]))k--;if(k<0||/[;,]$/.test(last(pr)))return k>=0&&/;$/.test(last(pr));
  if(op(pr)||op(r)||/^(?::=|:|=>|↦|\||then|else|from)$/.test(word(pr)||'')||/^(?::=|:|=>|↦|\||then|else)$/.test(word(r)||''))return false;
  return (/^[∀∃]/u.test(head(r))||w==='if'||LEAN_PROP.test(w||''))&&word(pr)!=='¬'||r.nl>0&&r.col<=q[k].col&&q[k].nl>0;}
 // `ind` is where a continuation line goes. A group's content goes two further in; a piece that starts a line has its own
 // continuations two further in; a piece that stays on its line keeps the line's.
 function run(r,ind,tail){   // one run: its words as they are, its groups opened as needed
  if(col+runW(r)+tail<=cols&&!r.parts.some(p=>p.seq&&hard(p.seq))){flatRun(r);return;}
  r.parts.forEach((p,i)=>{const after=r.parts.slice(i+1).reduce((t,x)=>t+(x.w!=null?W(x.w):1),0);
   if(p.w!=null){put(p.w,p.from);return;}
   put(p.open,p.from);seq(p.seq,cap(Math.max(ind,lineInd+2)+(lineInd+2>ind?0:lineInd===ind?2:0)),after+tail+1);if(p.close)put(p.close,p.to);});
 }
 // How much of a piece must stand on the line it starts on: up to the end of a binder's head, else its first word.
 function lead(q){
  if(!q.length)return 0;const r=q[0];
  if(binder(r)){const e=headEnd(q);return e>=0?seqW(q.slice(0,e+1)):runW(r);}
  let w=0;for(const p of r.parts){if(p.w!=null){w+=W(p.w);continue;}return w+1+lead(p.seq);}
  return w;
 }
 const headEnd=q=>q.findIndex(r=>/^(?:fun|λ)/.test(head(q[0]))?/^(?:=>|↦)$/.test(word(r)||''):last(r).endsWith(','));
 // Where the loosest split of a sequence is: after each operator of the loosest level outside a binder's body.
 function split(q){
  let stop=q.length;for(let i=0;i<q.length;i++)if(binder(q[i])||word(q[i])==='if'||isLet(q[i])){stop=i;break;}
  for(const [lv,ops] of LEAN_OPS.entries()){const cut=[];
   for(let i=0;i<Math.min(stop,q.length-1);i++)if(lv<2?last(q[i]).endsWith(ops[0]):ops.includes(word(q[i])))cut.push(i+1);
   if(cut.length)return {cut,all:lv===0||lv===2||lv===3||lv===4};}
  return {cut:q.map((_,i)=>i).slice(1,stop+1).filter(i=>i<q.length),all:false};
 }
 const body=(q,ind,tail,own)=>{   // what follows a binder, a colon or := : on the line if it fits, else under it
  if(!q.length)return;if(fits(q,tail+1)){sp();flat(q);return;}
  if(own||(ind+seqW(q)+tail<=cols&&!hard(q))||col+1+lead(q)>cols||col>cols*0.7)fresh(q,ind,tail);else{sp();seq(q,ind,tail);}};
 const fresh=(q,ind,tail)=>{if(col===ind&&lineInd===ind&&/\n *$/.test(out)){seq(q,cap(ind+2),tail);return;}nl(ind);seq(q,cap(ind+2),tail);};
 function seq(q,ind,tail){
  if(!q.length)return;if(fits(q,tail)){flat(q);return;}
  if(word(q[0])==='if'){const th=q.findIndex(r=>word(r)==='then');let e=-1,n=0;
   for(let i=1;i<q.length;i++){const w=word(q[i]);if(w==='if')n++;else if(w==='else'){if(!n){e=i;break;}n--;}}
   if(th>0&&e>th){const c=q.slice(0,e),b=col>lineInd&&!/\s$/.test(out)?Math.min(col,ind):ind;if(!hard(c)&&col+seqW(c)<=cols)flat(c);else{seq2(q.slice(0,th),b,0);nl(b);seq(q.slice(th,e),b,0);}nl(b);seq(q.slice(e),b,tail);return;}}
  const at0=q.map((_,i)=>i).filter(i=>i&&starts(q,i));   // lines that must start anew
  if(at0.length){const inl=out!==''&&!/[\s]$/.test(out),base=lineInd===col?col:inl&&isLet(q[0])?Math.min(col,ind):ind;if(col!==lineInd&&!inl&&isLet(q[0]))nl(base);
   let a=0;for(const b of [...at0,q.length]){if(a)nl(base);const p=q.slice(a,b);p.hard=p.some(r=>r.parts.some(x=>x.seq&&hard(x.seq)));seq(p,cap(base+2),b===q.length?tail:0);a=b;}return;}
  if(q.length>1&&op(q[q.length-1])){const o=q[q.length-1];seq(q.slice(0,-1),ind,runW(o)+1+tail);sp();flatRun(o);return;}   // an operator stays with what it follows
  const w0=word(q[0])||'';
  if(binder(q[0])){const end=headEnd(q);if(end>=0){const n=out.lastIndexOf('\n');fill(q.slice(0,end+1),ind,0);body(q.slice(end+1),ind,tail,out.lastIndexOf('\n')!==n);return;}}
  if(isLet(q[0])||w0==='have'){const e=q.findIndex(r=>word(r)===':=');if(e>0&&e<q.length-1){fill(q.slice(0,e+1),ind,0);body(q.slice(e+1),ind,tail,false);return;}}
  if(w0==='then'||w0==='else'){flatRun(q[0]);body(q.slice(1),cap(ind+2),tail,false);return;}
  const k=q.findIndex((r,i)=>i&&i<q.length-1&&/^(?::|\||:=|\/\/)$/.test(word(r)||'')&&!q.slice(0,i).some(x=>binder(x)||op(x)&&!/^[→×]$/.test(word(x))));
  if(k>0){fill(q.slice(0,k+1),ind,0);body(q.slice(k+1),ind,tail,false);return;}
  const {cut,all}=split(q);if(!cut.length){q.forEach((r,i)=>{if(i)sp();run(r,ind,i===q.length-1?tail:0);});return;}
  const app=!all&&!op(q[cut[0]-1])&&!/[;,]$/.test(last(q[cut[0]-1]));let a=0,bent=false;
  for(const b of [...cut,q.length]){const p=q.slice(a,b),t=b===q.length?tail:0,w=seqW(p)+t,far=col+1+lead(p)>cols||col>cols*0.6;
   const was=out.lastIndexOf('\n');if(a){if(all||hard(p)||bent&&!app&&col+1+w>cols){fresh(p,ind,t);a=b;continue;}
    if(app&&b<q.length){const rest=q.slice(a),v=seqW(rest)+tail;if(!hard(rest)&&col+1+v>cols&&ind+v<=cols&&v<cols*0.5){nl(ind);flat(rest);return;}}   // the last arguments stay together
    if(col+1+w>cols||hard(p)){if(far||ind+w<=cols&&!hard(p)){fresh(p,ind,t);a=b;continue;}}sp();}
   else if(col>lineInd&&col-lineInd>cols*0.3&&col+w>cols&&ind+w<=cols&&ind<col&&!hard(p)){if(out.endsWith(' ')){fresh(p,ind,t);a=b;continue;}}
   seq(p,ind,t);bent=out.lastIndexOf('\n')!==was;a=b;}
 }
 const seq2=(q,ind,tail)=>{flatRun(q[0]);sp();seq(q.slice(1),cap(ind+2),tail);};   // `if` and its condition
 const fill=(q,ind,tail)=>q.forEach((r,i)=>{if(i){const t=i===q.length-1?tail:/^(?:=>|↦|:|:=)$/.test(word(q[i+1])||'')?1+runW(q[i+1]):0;if(col+1+runW(r)+t<=cols||ind+runW(r)+t>cols&&col+1+lead([r])<=cols&&col<cols*0.6)sp();else nl(ind);}run(r,ind,i===q.length-1?tail:0);});
 // One declaration: its name, its binders at four, its statement at two.
 function decl(q){
  const c=q.findIndex((r,i)=>i&&word(r)===':'),e=q.findIndex((r,i)=>i&&word(r)===':='),end=c>0&&(e<0||c<e)?c:e>0?e:q.length;
  const name=q.findIndex((r,i)=>i>0&&!/^(?:noncomputable|private|protected|theorem|lemma|def|abbrev|instance|example|variable)$/.test(word(r)||''));
  const h=q.slice(0,end),bs=Math.max(1,name+(word(q[0])==='variable'||!h[name]||h[name].parts[0].seq?0:1));
  fill(h.slice(0,bs),4,0);
  h.slice(bs).forEach((r,i,l)=>{const t=i===l.length-1&&end<q.length?1+runW(q[end]):0,w=runW(r);if(i===0?w+h.slice(bs).length*1+seqW(h.slice(bs))+col>cols:(col+1+w+t>cols||l[i-1].wide)){nl(4);}else sp();r.wide=col+w+t>cols;run(r,4,t);});
  if(end>=q.length)return;sp();flatRun(q[end]);
  const rest=q.slice(end+1),z=end===c?rest.findLastIndex(r=>word(r)===':='):-1,letAt=rest.some((r,i)=>i<z&&isLet(r));
  const st=z>=0&&(!letAt||z===rest.length-1)?rest.slice(0,z):rest,tl=z>=0&&st.length===z?rest.slice(z):[];
  if(st.length)body(st,2,tl.length===1?3:0,true);
  if(tl.length){sp();flatRun(tl[0]);body(tl.slice(1),2,0,true);}
 }
 // Declarations: from a line that starts one to the next. Text whose lines mean something (comments, fields, match
 // arms, tactic blocks) keeps its lines, each long one continued under itself.
 const lines=[];for(const c of chunks){if(!lines.length||c.nl)lines.push([]);lines[lines.length-1].push(c);}
 const blocks=[];for(const l of lines){const b=blocks[blocks.length-1];if(!b||l[0].nl>1||l[0].col===0&&LEAN_HEAD.test(l[0].s)||b.open)blocks.push({lines:[l]});else b.lines.push(l);const n=blocks[blocks.length-1];n.open=/^@\[/.test(l[0].s)&&n.lines.length===1&&l.length===1;}
 let first=true;
 for(const b of blocks){if(!first){out+='\n'.repeat(b.lines[0][0].nl-1);nl(0);}first=false;
  const wide=b.lines.some(l=>l[0].col+(l[l.length-1].to-l[0].from)>cols),list=b.lines.flat(),q=tree(list);
  const keeps=!q||/^(?:\/-|--)/.test(list[0].s)||b.lines.some(l=>/^(?:\||·|--)/.test(l[0].s)&&l[0].s!=='||')||list.some(c=>/^(?:structure|class|inductive|where|by|do|calc|match|--|\/-)/.test(c.s)&&/^(?:structure|class|inductive|where|by|do|calc|match|--.*|\/-.*)$/.test(c.s));
  // packed: many lines at one or two indents, which hide the nesting even where they fit
  const packed=b.lines.length>=8&&new Set(b.lines.map(l=>l[0].col)).size<=2;
  if((wide||packed)&&!keeps){decl(q);continue;}
  if(wide&&/^\/-/.test(list[0].s)&&/-\/$/.test(list[list.length-1].s)){list.forEach((c,j)=>{if(j){if(col+1+W(c.s)>cols)nl(0);else sp();}put(c.s,c.from);});continue;}   // a comment is prose
  b.lines.forEach((l,i)=>{const ind=wide?cap(l[0].col):l[0].col;if(i)nl(ind);else if(ind){out+=' '.repeat(ind);col=lineInd=ind;}
   l.forEach((c,j)=>{if(j){const gap=c.from-l[j-1].to;if(wide&&col+gap+W(c.s)>cols)nl(cap(ind)+2);else{out+=' '.repeat(gap);col+=gap;}}put(c.s,c.from);});});
 }
 // white space: the place after the character before it
 let p=0;for(let i=0;i<=src.length;i++){if(at[i]<0)at[i]=p;else p=at[i]+1;}
 return {text:out,at};
}
// mount(R, P, O): R is the document (a narrated page of its own) or a shadow root that inline() fills inside a reading
// edition's page (O.host, O.base for relative paths, O.onState in place of messages to the embedding frame).
function mount(R,P,O){
const SA=!O.host,$=id=>R.getElementById(id),Q=sel=>R.querySelector(sel);
const B=SA?document.body:Q('.nr-shell'),V=SA?document.documentElement:B,url=rel=>O.base?new URL(rel,O.base).href:rel;
let dead=false;const offs=[],obs=[];
function on(target,type,fn,opt){target.addEventListener(type,fn,opt);offs.push(()=>target.removeEventListener(type,fn,opt));}
// The edition's version joins the explainer's own query (embed=1&fit=1) as one more parameter. Appended as a second "?",
// it made fit read "1?v=…", and the explainer showed its full page: its prose, and its sliders under the fold.
const EXPLAINER=(()=>{const u=new URL(url(P.explainer),location.href);if(!SA)for(const [k,v] of new URLSearchParams(VQ))u.searchParams.set(k,v);
 u.hash='scene='+P.scene;return SA?url(P.explainer).split(/[?#]/)[0]+u.search+u.hash:u.href;})();  // not #id: a fragment that names an element scrolls the embedding page too
// Two state models (docs/NARRATED.md, The figure). 'sliders', the general one: a flat state per scene, the page's
// P.initial, changed by name. 'sitting1' is one figure's own model (n, k, t, the turned column and the angles), kept
// for the pages written for it; every ONE below belongs to it.
// A beat may name another scene of the same figure page (drive.scene); P.scenes gives each
// such scene's initial state and sliders, and the item's own scene is P.scene. A beat's scene holds until another names one.
const SCENES=Object.assign({},P.scenes||{},{[P.scene]:{initial:P.initial,sliders:P.sliders}});
const ONE=P.mode==='sitting1',STEPS=Object.fromEntries(Object.entries(SCENES).map(([id,m])=>[id,Object.fromEntries((m.sliders||[]).map(([key,,,,step])=>[key,step]))]));
const round=(key,v,sc)=>{const s=(STEPS[sc||P.scene]||{})[key];return s==='any'||!s?Math.round(v*1000)/1000:Math.round(v/s)*s;};
const PAUSE=650,SWEEP_MAX=2400;
const frame=$('explainer'),audio=$('audio'),boxes=$('boxes');
if(O.shared){audio.pause();audio.onended=null;}toUnlock(audio);
let queue=[],at=0,playing=false,token=0,current=null,state=null,lit=null,ready,startOffset=0,clock=null,pausedPos=0;
const sleep=ms=>new Promise(f=>setTimeout(f,ms)),nextFrame=()=>new Promise(f=>requestAnimationFrame(f));

// Page text.
if(SA){$('title').textContent=P.title;document.title=P.title+' · narrated';}$('sitting').textContent=P.sitting;
// A note under a statement is a hover or a click away, not a paragraph, so the statements stay in view: a small ⓘ shows
// it as its title, and a click opens it
// in place, for a touch screen.
function info(after,note,text){note.hidden=true;if(!text)return;note.textContent=text;
 const b=document.createElement('button');b.type='button';b.className='info';b.textContent='i';b.title=text;b.setAttribute('aria-expanded','false');b.setAttribute('aria-label','Note: '+text);
 b.addEventListener('click',()=>{note.hidden=!note.hidden;b.setAttribute('aria-expanded',String(!note.hidden));});after.append(' ',b);}
$('w-tag').textContent=P.written_tag;$('written').innerHTML=P.written;info($('w-tag'),$('w-note'),P.written_note);
if(P.lean_tag)$('l-tag').textContent=P.lean_tag;
const leanText=document.createTextNode(P.lean);$('lean').appendChild(leanText);let leanAt=null,leanCols=0;
$('l-where').textContent=P.lean_where;{const n=document.createElement('span');n.className='more';$('l-where').append(n);info($('l-where'),n,P.lean_note);$('l-where').append(n);}
// The Lean text is laid out for the columns its pane has (leanLayout), and again when they change. leanRects is a
// beat's Lean span, a place in P.lean, as the rectangles of its lines as laid out, each without its indent.
function columns(pre){
 const s=document.createElement('span');s.textContent='0'.repeat(40);s.style.cssText='position:absolute;visibility:hidden;white-space:pre';pre.append(s);const w=s.getBoundingClientRect().width/40;s.remove();
 const cs=getComputedStyle(pre),room=pre.clientWidth-(parseFloat(cs.paddingLeft)||0)-(parseFloat(cs.paddingRight)||0);return w>0&&room>0?Math.max(24,Math.floor(room/w+0.01)):0;
}
function layLean(){
 const pre=$('lean');if(ROWS||!pre.getClientRects().length)return;const n=columns(pre);if(!n||n===leanCols)return;leanCols=n;
 leanAt=layInto(pre,leanText,P.lean,n).at;
}
// A symbol from a fallback font can be wider than a column, so the layout is tried a few columns narrower until no line
// wraps. A word longer than the pane never fits: the first layout then stands, and the browser breaks that word.
function layInto(pre,node,src,n){
 const set=r=>{if(node.data!==r.text)node.data=r.text;return r;},first=set(leanLayout(src,n));let r=first;
 const ws=pre.style.whiteSpace;pre.style.whiteSpace='pre';
 for(let k=1;k<=5&&pre.scrollWidth>pre.clientWidth;k++)r=set(leanLayout(src,n-k));
 if(pre.scrollWidth>pre.clientWidth)r=set(first);pre.style.whiteSpace=ws;return r;
}
function leanRects(x,y){
 const t=leanText.data;let a=leanAt?leanAt[x]:x,b=y>x?(leanAt?leanAt[y-1]:y-1)+1:a;const out=[],r=document.createRange();
 while(a<b){while(a<b&&/\s/.test(t[a]))a++;let e=t.indexOf('\n',a);if(e<0||e>b)e=b;if(e>a){r.setStart(leanText,a);r.setEnd(leanText,e);out.push(...rectsOf(r));}a=e+1;}
 return out;
}
// One Lean text longer than the screen (P.lean_box, an item's opt-in, 2026-11-25). Except on a touch screen, the Lean
// text sits in a box of its own that scrolls, sized so that the written statement and the box are on screen together:
// within the Lean pane on a wide page of its own, within the window on a page laid out narrow (an edition's frame).
// A beat's Lean spans are grouped into views, each as much as the box shows. The beat opens at its first view; while
// it plays, the box moves to each next view at an equal share of the voice, in one smooth step, and never moves on its
// own otherwise. Stepped to, a beat shows its first view; paused, the box stays; either way the reader may scroll it.
// Boxes are drawn only on what the box shows, and a mark at its edge says when the beat's boxes go on above or below.
// A phone or a tablet keeps the page scrolling, as for every other item.
const LB=!!P.lean_box&&!P.rows,lb={on:false,views:[{top:0,spans:[]}],k:0},lbMarks={},REDUCED=matchMedia('(prefers-reduced-motion:reduce)');
if(LB){const pre=$('lean'),w=document.createElement('div');w.className='lb-wrap';pre.before(w);
 for(const d of ['up','down']){const m=document.createElement('span');m.className='lb-more '+d;m.setAttribute('aria-hidden','true');
  m.textContent=d==='up'?'▲ more boxes above':'▼ more boxes below';m.hidden=true;lbMarks[d]=m;}
 w.append(lbMarks.up,pre,lbMarks.down);   // the marks have rows of their own, above and below the box, and cover no text
 on(pre,'scroll',()=>paint());}
const leanSpans=beat=>[...(beat.lean||[]),...((beat.alone||{}).lean||[])];
function leanClip(){const pre=$('lean'),r=pre.getBoundingClientRect();return {top:r.top+pre.clientTop,bottom:r.top+pre.clientTop+pre.clientHeight};}
// A written statement taller than its pane, where the pane itself scrolls (on a page of its own at desktop width, beside
// a long Lean statement, 2026-12-02): the statement sits in a box of its own between its tag and its note, and the box
// follows the beat's written boxes by the Lean box's rules. Its boxes are grouped into views, each as much as the box
// shows; the beat opens at its first view; while it plays, the box moves to each next view at an equal share of the
// voice, in one smooth step, and never moves on its own otherwise. Boxes are drawn only on what the box shows, and a
// mark at its edge says when the beat's boxes go on above or below. A pane that holds its statement is left as it was.
const WB=!P.rows,wb={on:false,views:[{top:0,spans:[]}],k:0},wbMarks={};
if(WB){const wr=$('written');
 for(const d of ['up','down']){const m=document.createElement('span');m.className='wb-more '+d;m.setAttribute('aria-hidden','true');
  m.textContent=d==='up'?'▲ more boxes above':'▼ more boxes below';m.hidden=true;wbMarks[d]=m;}
 wr.before(wbMarks.up);wr.after(wbMarks.down);   // rows of their own, shown only while the box is on (player.css, inline.css)
 on(wr,'scroll',()=>paint());}
const writtenSpans=beat=>[...(beat.written||[]),...((beat.alone||{}).written||[])];
const writtenEls=k=>[...R.querySelectorAll('#written .wseg[data-k="'+k+'"], #written .wk-'+k)];
function writtenClip(){const wr=$('written'),r=wr.getBoundingClientRect();return {top:r.top+wr.clientTop,bottom:r.top+wr.clientTop+wr.clientHeight};}
// Not on a touch screen, nor in a window too small to hold eight lines beside the rest.
const lbActive=()=>LB&&!TOUCH.matches&&innerWidth>=600&&innerHeight>=560&&!!Q('.lean-panel').getClientRects().length;
// The Lean text's lines: their height, the box's padding and border, and how many lines the text has as laid out.
function lineGeom(){
 const pre=$('lean'),cs=getComputedStyle(pre),px=v=>parseFloat(v)||0,lh=px(cs.lineHeight)||20,pads=px(cs.paddingTop)+px(cs.paddingBottom);
 return {lh,pads,padTop:px(cs.paddingTop),borders:px(cs.borderTopWidth)+px(cs.borderBottomWidth),lines:Math.round((pre.scrollHeight-pads)/lh)};
}
// The box's height, a whole number of lines: on a page of its own at desktop width, what the Lean pane leaves beside
// its tag, note and definitions; elsewhere what the window leaves between the statements' top and its foot. Never
// under the tallest Lean span a beat boxes and a line above it, so that every span shows whole in its view (planViews
// starts a long span's view on the line above), nor under four lines: a tall written statement then keeps the box
// beside it on screen, and the beat shows more views. The text keeps its size (fitLean does not shrink a boxed text).
function fitBox(){
 if(!LB)return;const pre=$('lean');pre.style.removeProperty('max-height');B.classList.remove('lean-box');lb.on=false;
 for(const d of R.querySelectorAll('#defs .def')){d.style.removeProperty('line-height');d.style.removeProperty('font-size');}
 if(!lbActive())return;
 B.classList.add('lean-box');layLean();   // with the scroll bar's gutter, which narrows the text
 const pane=Q('.lean-panel');let over;
 if(SA&&!narrow())over=pane.scrollHeight-pane.clientHeight;
 else{const top=Math.min(...[Q('.written-panel'),pane].filter(e=>e.getClientRects().length).map(e=>e.getBoundingClientRect().top));
  over=pane.getBoundingClientRect().bottom-top-(visibleBottom()-16);}
 const g=lineGeom(),m=Math.max(4,tallestSpan(g)+1,Math.floor((pre.clientHeight-over-2-g.pads)/g.lh));
 if(over<=1||m>=g.lines){B.classList.remove('lean-box');layLean();return;}
 pre.style.maxHeight=(m*g.lh+g.pads+g.borders)+'px';lb.on=true;
 // On a page of its own at desktop width the page does not scroll: definition cards still too tall for what the pane
 // leaves beside the box at its least height are set closer, line height 1.5 down to 1.3, then smaller, down to 11 px,
 // as fitLean sets a Lean text with no box (a card of 19 lines wraps to 31 in a compare pane and needs 61 px more).
 // Only beside a box that holds its height: a pane that overflows for want of it is the box's fault, not the cards'.
 if(SA&&!narrow()&&pre.style.maxHeight){const pane=Q('.lean-panel'),cards=[...R.querySelectorAll('#defs .def')],over=()=>pane.scrollHeight>pane.clientHeight+1;
  if(cards.length&&over()){let lh=1.5,fs=parseFloat(getComputedStyle(cards[0]).fontSize)||12.5;
   while(over()&&lh>1.3){lh=Math.max(1.3,Math.round((lh-0.05)*100)/100);for(const d of cards)d.style.lineHeight=String(lh);}
   while(over()&&fs>11){fs=Math.max(11,fs-0.5);for(const d of cards)d.style.fontSize=fs+'px';}}}
}
// The tallest Lean span of any beat, in lines as the text is laid out in the box.
function tallestSpan(g){
 const pre=$('lean'),y0=pre.getBoundingClientRect().top+pre.clientTop-pre.scrollTop+g.padTop;let t=0;
 for(const tr of P.tracks)for(const b of tr.beats)for(const [x,y] of leanSpans(b)){
  const ls=leanRects(x,y).map(q=>Math.floor(((q.top+q.bottom)/2-y0)/g.lh));if(ls.length)t=Math.max(t,Math.max(...ls)-Math.min(...ls)+1);}
 return t;
}
// The beat's Lean spans as the lines they cover, grouped in order into views of the box's lines less one line of margin
// at each end, each view centred on its group and starting on a line. A view is a scroll position and the spans it
// shows whole (a span longer than the box is its own view, from the line above it).
function planViews(beat){
 lb.k=0;lb.views=[{top:0,spans:leanSpans(beat).map((_,i)=>i)}];if(!lb.on)return;
 const pre=$('lean'),g=lineGeom(),m=Math.round((pre.clientHeight-g.pads)/g.lh),max=pre.scrollHeight-pre.clientHeight,cap=Math.max(1,m-2),
  y0=pre.getBoundingClientRect().top+pre.clientTop-pre.scrollTop+g.padTop,line=y=>Math.floor((y-y0)/g.lh);
 const ss=leanSpans(beat).map(([x,y],i)=>{const ls=leanRects(x,y).map(q=>line((q.top+q.bottom)/2));
  return ls.length?{i,a:Math.min(...ls),b:Math.max(...ls)}:null;}).filter(Boolean).sort((p,q)=>p.a-q.a);
 const groups=[];
 for(const s of ss){const q=groups[groups.length-1];if(q&&Math.max(q.b,s.b)-q.a+1<=cap){q.b=Math.max(q.b,s.b);q.spans.push(s.i);}else groups.push({a:s.a,b:s.b,spans:[s.i]});}
 const views=[];
 for(const q of groups){const n=Math.max(0,Math.min(g.lines-m,q.b-q.a+1<=cap?Math.round((q.a+q.b+1-m)/2):q.a-1)),t=Math.min(max,Math.round(n*g.lh));
  const v=views.find(v=>Math.abs(v.top-t)<2);if(v)v.spans.push(...q.spans);else views.push({top:t,n,spans:q.spans.slice()});}
 for(const v of views)for(const s of ss)if(!v.spans.includes(s.i)&&s.a>=v.n&&s.b<=v.n+m-1)v.spans.push(s.i);
 if(views.length)lb.views=views;
}
function leanView(k,smooth){
 if(!lb.on)return;lb.k=Math.max(0,Math.min(lb.views.length-1,k));const pre=$('lean'),t=lb.views[lb.k].top;
 if(Math.abs(pre.scrollTop-t)>1)pre.scrollTo({top:t,behavior:smooth&&!REDUCED.matches?'smooth':'auto'});paint();
}
// A beat's box: fitted (its definitions and the window decide), planned, and at the view its start or offset falls in.
// The scroll position is kept across the fitting, so a box already where the beat wants it does not move. The written
// box likewise.
function boxFor(q,offset){
 writtenFor(q,offset);
 if(!LB)return;const pre=$('lean'),keep=pre.scrollTop;fitBox();if(lb.on)pre.scrollTop=keep;planViews(q.b);
 const n=lb.views.length,share=q.b.seconds/n;leanView(share>0?Math.min(n-1,Math.floor(offset/share)):0,true);
}
// The written box is on where the written pane, laid out as before, is taller than it shows and scrolls: never on a
// narrow page, nor inside an edition, where the pane grows with its statement.
function fitWritten(){
 if(!WB)return;const pane=Q('.written-panel');if(B.classList.contains('written-box'))B.classList.remove('written-box');wb.on=false;
 if(!pane.getClientRects().length||pane.scrollHeight<=pane.clientHeight+1||!/auto|scroll/.test(getComputedStyle(pane).overflowY))return;
 B.classList.add('written-box');const wr=$('written');
 if(wr.scrollHeight<=wr.clientHeight+1){B.classList.remove('written-box');return;}
 wb.on=true;
}
// The beat's written boxes as the heights they cover in the box, grouped in order into views of the box less a margin
// at each end, each view centred on its group (a group taller than that is its own view, from the margin above it). A
// view is a scroll position and the written spans it shows whole.
function planWritten(beat){
 const ks=writtenSpans(beat);wb.k=0;wb.views=[{top:0,spans:ks.map((_,i)=>i)}];if(!wb.on)return;
 const wr=$('written'),h=wr.clientHeight,max=wr.scrollHeight-h,M=Math.min(12,h/8),cap=h-2*M,y0=wr.getBoundingClientRect().top+wr.clientTop-wr.scrollTop;
 const ss=ks.map((k,i)=>{const rs=writtenEls(k).flatMap(el=>elRects(el)).filter(r=>r.width>1&&r.height>1);
  return rs.length?{i,a:Math.min(...rs.map(r=>r.top))-y0,b:Math.max(...rs.map(r=>r.bottom))-y0}:null;}).filter(Boolean).sort((p,q)=>p.a-q.a);
 const groups=[];
 for(const s of ss){const q=groups[groups.length-1];if(q&&Math.max(q.b,s.b)-q.a<=cap){q.b=Math.max(q.b,s.b);q.spans.push(s.i);}else groups.push({a:s.a,b:s.b,spans:[s.i]});}
 const views=[];
 for(const q of groups){const t=Math.round(Math.max(0,Math.min(max,q.b-q.a<=cap?(q.a+q.b-h)/2:q.a-M)));
  const v=views.find(v=>Math.abs(v.top-t)<2);if(v)v.spans.push(...q.spans);else views.push({top:t,spans:q.spans.slice()});}
 for(const v of views)for(const s of ss)if(!v.spans.includes(s.i)&&s.a>=v.top-0.5&&s.b<=v.top+h+0.5)v.spans.push(s.i);
 if(views.length)wb.views=views;
}
function writtenView(k,smooth){
 if(!wb.on)return;wb.k=Math.max(0,Math.min(wb.views.length-1,k));const wr=$('written'),t=wb.views[wb.k].top;
 if(Math.abs(wr.scrollTop-t)>1)wr.scrollTo({top:t,behavior:smooth&&!REDUCED.matches?'smooth':'auto'});paint();
}
function writtenFor(q,offset){
 if(!WB)return;const wr=$('written'),keep=wr.scrollTop;fitWritten();if(wb.on)wr.scrollTop=keep;planWritten(q.b);
 const n=wb.views.length,share=q.b.seconds/n;writtenView(share>0?Math.min(n-1,Math.floor(offset/share)):0,true);
}
function writtenSchedule(q,mine,offset){
 const n=wb.views.length;if(!wb.on||n<2||!(q.b.seconds>0))return;const share=q.b.seconds/n;
 for(let k=Math.floor(offset/share)+1;k<n;k++)setTimeout(()=>{if(mine===token&&current===q)writtenView(k,true);},Math.max(0,k*share-offset)*1000);
}
function refitWritten(){if(!WB||!current)return;const k=wb.k,wr=$('written'),keep=wr.scrollTop;fitWritten();if(wb.on)wr.scrollTop=keep;planWritten(current.b);writtenView(Math.min(k,wb.views.length-1),false);}
function paintWrittenMarks(){
 if(!WB)return;let up=false,down=false;
 if(wb.on&&current&&Q('.written-panel').getClientRects().length){const c=writtenClip();
  for(const k of writtenSpans(current.b))for(const el of writtenEls(k))for(const q of mergeLines(elRects(el).filter(r=>r.width>1&&r.height>1))){
   const seen=Math.min(q.bottom,c.bottom)-Math.max(q.top,c.top);if(seen<(q.bottom-q.top)/2){if((q.top+q.bottom)/2<c.top)up=true;else down=true;}}}
 wbMarks.up.hidden=!up;wbMarks.down.hidden=!down;
}
function boxSchedule(q,mine,offset){
 const n=lb.views.length;if(!lb.on||n<2||!(q.b.seconds>0))return;const share=q.b.seconds/n;
 for(let k=Math.floor(offset/share)+1;k<n;k++)setTimeout(()=>{if(mine===token&&current===q)leanView(k,true);},Math.max(0,k*share-offset)*1000);
}
function refitBox(){if(!LB||!current)return;const k=lb.k,pre=$('lean'),keep=pre.scrollTop;fitBox();if(lb.on)pre.scrollTop=keep;planViews(current.b);leanView(Math.min(k,lb.views.length-1),false);}
function paintMarks(){
 if(!LB)return;let up=false,down=false;
 if(lb.on&&current&&Q('.lean-panel').getClientRects().length){const c=leanClip();
  for(const [x,y] of leanSpans(current.b)){
   for(const q of mergeLines(leanRects(x,y))){const seen=Math.min(q.bottom,c.bottom)-Math.max(q.top,c.top);
    if(seen<(q.bottom-q.top)/2){if((q.top+q.bottom)/2<c.top)up=true;else down=true;}}}}
 lbMarks.up.hidden=!up;lbMarks.down.hidden=!down;
}
// An item compared row by row (P.rows): the statements on the left move to the next row as the narration plays, while
// the explainer on the right stays fixed. Each row is a written statement beside
// its Lean, and a beat names its row. Inside an edition the rows are the edition's own, with their check boxes and
// links (O.left: {root, row(name)}); on a page of its own the player draws them from P.rows.
const ROWS=!!P.rows,LEFT=!ROWS?null:O.left||ownRows();
if(ROWS){B.classList.add('rows');if(!O.left)$('rows').hidden=false;}
function ownRows(){
 const root=$('rows'),el=(tag,cls,text)=>{const e=document.createElement(tag);if(cls)e.className=cls;if(text!=null)e.textContent=text;return e;};
 const head=el('div','row-head');head.append(el('span','side','Written'),el('span','side','Lean'));root.append(head);
 for(const r of P.rows){
  const row=el('div','row'),w=el('div','r-written'),l=el('div','r-lean'),prose=el('div','r-prose');
  row.dataset.decls=r.lean.map(d=>d.name).join(' ');prose.innerHTML=r.written;const lab=el('p','r-label',r.label_html?null:r.label);if(r.label_html)lab.innerHTML=r.label_html;w.append(lab,prose);
  for(const d of r.lean){const b=el('div','r-block');b.append(el('p','r-where',d.name+' · '+d.where),el('pre','r-code',d.code));l.append(b);}
  row.append(w,l);root.append(row);
 }
 return {root,row(name){const e=[...root.querySelectorAll('.row')].find(x=>x.dataset.decls.split(' ').includes(name));
  return e?{row:e,written:e.querySelector('.r-prose'),lean:e.querySelector('.r-lean')}:null;}};
}
// A beat's words on a row, as in its script: Lean text verbatim in the row's code; written text as its source has it,
// `code` spans and $…$ mathematics included (a typeset span carries its TeX), with runs of white space as one space.
function flatten(root,written){
 let flat='';const at=[];
 const put=(str,where)=>{for(let i=0;i<str.length;i++){flat+=str[i];at.push(where(i));}};
 (function walk(n){
  if(n.nodeType===3){
   if(!written){put(n.nodeValue,i=>[n,i]);return;}
   for(let i=0;i<n.nodeValue.length;i++){const c=n.nodeValue[i];
    if(/\s/.test(c)){if(flat&&!flat.endsWith(' ')){flat+=' ';at.push([n,i]);}}else{flat+=c;at.push([n,i]);}}
   return;
  }
  if(n.nodeType!==1)return;
  if(written&&n.dataset&&n.dataset.tex!=null){put('$'+n.dataset.tex+'$',()=>[n]);return;}
  if(written&&n.tagName==='CODE'){put('`'+n.textContent+'`',()=>[n]);return;}
  if(!written&&n.tagName==='PRE'&&flat)put('\n\n',()=>null);
  if(written&&n.tagName==='P'&&flat&&!flat.endsWith(' ')){flat+=' ';at.push(null);}
  for(const c of n.childNodes)walk(c);
 })(root);
 return {flat,at};
}
function spanRects(root,[needle,occ],written){
 if(!root)return [];const {flat,at}=flatten(root,written);if(written)needle=needle.replace(/\s+/g,' ');
 let i=-1;for(let k=0;k<=(occ||0);k++){i=flat.indexOf(needle,i+1);if(i<0)return [];}
 const out=[],els=new Set();let range=null,last=null;
 const close=()=>{if(range){out.push(...rectsOf(range));range=null;}};
 for(let j=i;j<i+needle.length;j++){const a=at[j];if(!a)continue;
  if(a.length===1){close();if(!els.has(a[0])){els.add(a[0]);out.push(...elRects(a[0]));}continue;}
  if(range&&last===a[0])range.setEnd(a[0],a[1]+1);else{close();range=document.createRange();range.setStart(a[0],a[1]);range.setEnd(a[0],a[1]+1);}
  last=a[0];
 }
 close();return mergeLines(out.filter(r=>r.width>1&&r.height>1));
}
// Compare boxes come in pairs, so the boxes on the two sides correspond: written[i] beside
// lean[i], one colour and number per pair; a written entry repeated pairs it with a second Lean span. A span with no
// counterpart (beat.alone) gets a dashed box of its own.
// A span repeated on either side joins its pairs into one group: one colour, one number (several written clauses
// beside one Lean span, or one clause beside several Lean spans).
function pairOf(beat,i){
 const w=beat.written,l=beat.lean;if(!beat.pairs||w.length!==l.length)return 0;
 if(!beat.groups){const up=w.map((_,j)=>j),find=j=>up[j]===j?j:(up[j]=find(up[j]));
  for(const side of [w,l])side.forEach((x,j)=>{const f=side.findIndex(y=>JSON.stringify(y)===JSON.stringify(x));up[find(j)]=find(f);});
  const roots=[...new Set(w.map((_,j)=>find(j)))].sort((a,b)=>a-b);beat.groups=w.map((_,j)=>roots.indexOf(find(j)));}
 return beat.groups[i];
}
const tag=(rs,pair,alone,side)=>rs.map(r=>({left:r.left,top:r.top,right:r.right,bottom:r.bottom,width:r.width,height:r.height,pair,alone,side}));
function rowRects(beat){
 const r=LEFT.row(beat.row);if(!r)return [];const a=beat.alone||{};
 return [...beat.lean.flatMap((s,i)=>tag(spanRects(r.lean,s,false),pairOf(beat,i),false,'l')),...beat.written.flatMap((s,i)=>tag(spanRects(r.written,s,true),pairOf(beat,i),false,'w')),
  ...(a.lean||[]).flatMap(s=>tag(spanRects(r.lean,s,false),0,true)),...(a.written||[]).flatMap(s=>tag(spanRects(r.written,s,true),0,true))];
}

// The explainer and its drive messages. Replies are matched by id and must come from the frame itself.
let nextId=1;const waiting=new Map();
on(window,'message',e=>{
 if(e.source!==frame.contentWindow||!e.data)return;
 // The reader moved one of the figure's sliders: the lit box follows its element, or goes if the element is gone.
 if(e.data.kind==='cp-changed'){clearTimeout(relightTimer);relightTimer=setTimeout(()=>relight(true),60);return;}
 if(e.data.kind!=='cp-state')return;
 const w=waiting.get(e.data.id);if(w){waiting.delete(e.data.id);w(e.data);}
});
function drive(msg){
 return ready.then(()=>new Promise((resolve,reject)=>{
  const id=nextId++,t=setTimeout(()=>{waiting.delete(id);reject(Error('The explainer did not answer.'));},3000);
  waiting.set(id,r=>{clearTimeout(t);r.error?reject(Error(r.error)):resolve(r);});
  frame.contentWindow.postMessage(Object.assign({kind:'cp-drive',id},msg,{scene:msg.scene||P.scene}),'*');
 }));
}
ready=new Promise(resolve=>{frame.addEventListener('load',()=>resolve(),{once:true});frame.src=EXPLAINER;});

// Tracks and the queue. Each beat carries the explainer's whole state, carried forward from its track's start, so a
// beat reached by skipping shows what its narration describes.
const regular=n=>Array.from({length:n},(_,j)=>j/n);
function apply(st,set,sc){
 if(!ONE){st=Object.assign({},set.initial?SCENES[sc||P.scene].initial:st);for(const [k,v] of Object.entries(set))if(k!=='initial')st[k]=v;return st;}
 st=Object.assign({},st,{angles:st.angles.slice()});
 if('n' in set){st.n=set.n;st.angles=regular(set.n);st.k=Math.min(st.k,set.n);st.selected=Math.min(st.selected,set.n);}
 if('k' in set)st.k=set.k;if('t' in set)st.t=set.t;if('selected' in set)st.selected=set.selected;
 if('angles' in set)st.angles=set.angles.slice();if(set.regular)st.angles=regular(st.n);
 return st;
}
// A beat also carries its steps (general model): the sets its track has applied to that scene since the track's start
// or its last set.initial, each a beat's own set or a sweep's end. A figure whose sliders move one another replays them
// through its own rule, so the beat shows the state the track reached; the flat state stays for figures that do not.
const all=P.tracks.flatMap((t,ti)=>{
 let sc=P.scene;const sts={},stp={};
 return t.beats.map((b,bi)=>{
  const d=b.drive||{};if(!ONE&&d.scene)sc=d.scene;
  let st=sts[sc]||(ONE?{n:4,k:2,t:0,selected:2,angles:regular(4)}:Object.assign({},SCENES[sc].initial)),steps=stp[sc]||[];
  if(!ONE){const own=Object.assign({},d.set||{});if(own.initial)steps=[];delete own.initial;if(Object.keys(own).length)steps=steps.concat([own]);}
  st=apply(st,d.set||{},sc);const q={t,ti,b,bi,state:st,scene:sc,steps};
  if(d.sweep){st=apply(st,ONE&&d.sweep.key==='angle'?{angles:st.angles.map((a,j)=>j===d.sweep.column-1?d.sweep.to:a)}:{[d.sweep.key]:d.sweep.to},sc);
   if(!ONE)steps=steps.concat([{[d.sweep.key]:d.sweep.to}]);}
  sts[sc]=st;stp[sc]=steps;return q;
 });
});
const trackButtons=[];
function addButton(label,goal,onclick){const b=document.createElement('button');b.type='button';b.setAttribute('aria-pressed','false');b.textContent=label;b.title=goal;b.addEventListener('click',onclick);$('tracks').appendChild(b);trackButtons.push(b);return b;}
P.tracks.forEach((t,ti)=>addButton(t.label,t.goal,()=>start(all.filter(q=>q.ti===ti),trackButtons[ti])));
addButton('Autoplay',P.tracks.length===3?'All three tracks in order.':P.tracks.length===1?'The one track.':'Both tracks in order.',()=>start(all,trackButtons[P.tracks.length]));
function start(list,button){
 trackButtons.forEach(b=>b.setAttribute('aria-pressed',String(b===button)));
 token++;audio.pause();queue=list;at=0;startOffset=0;timeline();playing=true;run();
}

// The seek bar: the queue laid end to end, each beat its voiced length plus the pause after it. A tick marks each claim
// and a taller one each track's start. Seeking lands inside a beat: its state is set and the voice starts part way.
let line=[],total=0;
const beatLength=q=>q.b.seconds+PAUSE/1000;
function timeline(){
 let t=0;line=queue.map(q=>{const s=t;t+=beatLength(q);return s;});total=t;
 const host=$('seek-ticks');host.textContent='';
 queue.forEach((q,i)=>{if(!i)return;const d=document.createElement('div');d.className='seek-tick'+(q.bi===0?' track':'');d.style.left=(100*line[i]/total)+'%';host.appendChild(d);});
 $('seek').setAttribute('aria-valuemax',String(Math.round(total)));
}
function position(){
 const i=queue.indexOf(current);if(i<0)return pausedPos;
 if(!playing||!clock||clock.q!==current)return pausedPos;
 const e=current.b.audio&&!audio.paused&&audio.src===new URL(url(current.b.audio),location.href).href?audio.currentTime:(performance.now()-clock.t0)/1000;
 return line[i]+Math.min(beatLength(current),Math.max(0,e));
}
const mmss=s=>Math.floor(s/60)+':'+String(Math.floor(s%60)).padStart(2,'0');
function seekTo(T){
 T=Math.max(0,Math.min(total-0.01,T));let i=line.length-1;while(i>0&&line[i]>T)i--;
 const off=Math.min(Math.max(0,T-line[i]),Math.max(0,queue[i].b.seconds-0.05));
 pausedPos=line[i]+off;at=i;
 if(playing){token++;audio.pause();startOffset=off;run();}else{startOffset=off;show(queue[i],{hold:false});}
}
const seek=$('seek');
function seekAt(e){const r=seek.getBoundingClientRect();seekTo(total*Math.max(0,Math.min(1,(e.clientX-r.left)/r.width)));}
seek.addEventListener('pointerdown',e=>{seek.setPointerCapture(e.pointerId);seekAt(e);});
seek.addEventListener('pointerup',e=>{if(seek.hasPointerCapture(e.pointerId))seek.releasePointerCapture(e.pointerId);});
seek.addEventListener('keydown',e=>{if(e.key==='ArrowRight'||e.key==='ArrowLeft'){e.preventDefault();e.stopPropagation();seekTo(position()+(e.key==='ArrowRight'?5:-5));}});

// Music (P.music): one of the page's pieces, chosen at random on each visit, under the voice and quieter while it
// speaks. Every piece outlasts the autoplay, and its place follows
// the autoplay's time line, so a track or a seek starts the piece where that beat sits in the whole.
const music=O.music||new Audio(),allStart=new Map(),UP=1,DUCK=P.music?10**(P.music.duck_db/20):1;  // the pieces are rendered at their playing loudness; P.music.duck_db lowers them under the voice
const piece=P.music?P.music.pieces[Math.floor(Math.random()*P.music.pieces.length)]:null;
{let t=0;for(const q of all){allStart.set(q,t);t+=beatLength(q);}}
music.pause();toUnlock(music);
if(piece){music.src=url(piece.audio);music.preload='auto';music.volume=UP;$('credit').textContent=P.music.credit||'';if(P.music.label&&$('music-label'))$('music-label').textContent=P.music.label;$('credit').title='Piece '+piece.n+' of '+P.music.pieces.length;}else $('music-option').hidden=true;
// The voice's credit (P.voice.credit) beside the music's, so a page names the software that made its sound.
// Each credit is its own piece, side by side, so a phone puts them on two lines and never breaks inside one.
// A page with no voiced beat has no Voice option.
const VOICED=all.some(q=>q.b.audio);if(!VOICED)$('voice').closest('label').hidden=true;
if(VOICED&&P.voice&&P.voice.credit){const c=$('credit'),parts=[c.textContent,P.voice.credit].filter(Boolean);
 c.replaceChildren(...parts.map(s=>{const e=document.createElement('span');e.className='cr';e.textContent=s;return e;}));}
function musicFollow(q,offset){
 if(!P.music||!$('music').checked||!playing){music.pause();return;}
 const T=(allStart.get(q)??0)+offset;
 if(Math.abs(music.currentTime-T)>1.5&&T<piece.seconds)music.currentTime=T;
 if(music.paused&&T<piece.seconds)music.play().catch(()=>{});
}
$('voice').addEventListener('change',()=>{audio.muted=!$('voice').checked;});
$('music').addEventListener('change',()=>{if(!$('music').checked)music.pause();else if(current&&playing)musicFollow(current,position()-line[queue.indexOf(current)]);});
(function tick(){
 if(dead)return;const p=position();
 $('seek-fill').style.width=(total?100*p/total:0)+'%';$('seek-knob').style.left=(total?100*p/total:0)+'%';
 $('time').textContent=mmss(p)+' / '+mmss(total);seek.setAttribute('aria-valuenow',String(Math.round(p)));seek.setAttribute('aria-valuetext',mmss(p));
 const target=!audio.paused&&!audio.muted?DUCK:UP;music.volume+=(target-music.volume)*.08;
 requestAnimationFrame(tick);
})();

// Boxes: teal on the statements, amber on the figure. Positions are document coordinates, so scrolling keeps them.
function rectsOf(range){return [...range.getClientRects()].filter(r=>r.width>1&&r.height>1);}
// An element's rectangles with its tall parts: an inline span's own rectangles are one text line high, so a fraction,
// script, root or accent inside it (a vlist table) or a whole formula (.base) would stand out of its box (a box on a
// quotient cut through the fraction). Its glyphs' text boxes are added too, so a
// large operator, a big delimiter or an accent's glyph stays inside; the hidden MathML copy is skipped.
function elRects(el){
 const out=[...el.getClientRects(),...[...el.querySelectorAll('.katex-html .base, .vlist-t, svg')].map(k=>k.getBoundingClientRect())];
 const w=document.createTreeWalker(el,NodeFilter.SHOW_TEXT,{acceptNode:n=>n.parentElement&&n.parentElement.closest('.katex-mathml')?NodeFilter.FILTER_REJECT:NodeFilter.FILTER_ACCEPT}),r=document.createRange();
 for(let n=w.nextNode();n;n=w.nextNode())if(n.data.trim()){r.selectNodeContents(n);out.push(...r.getClientRects());}
 return out;
}
// Rectangles that overlap vertically are one line; a tall fraction joins the line it sits on.
function mergeLines(rs){
 const lines=[],over=(a,b)=>Math.min(a.bottom,b.bottom)-Math.max(a.top,b.top)>0.4*Math.min(a.bottom-a.top,b.bottom-b.top);
 for(const r of rs){const l=lines.find(x=>over(x,r));
  if(l){l.left=Math.min(l.left,r.left);l.right=Math.max(l.right,r.right);l.top=Math.min(l.top,r.top);l.bottom=Math.max(l.bottom,r.bottom);}
  else lines.push({left:r.left,right:r.right,top:r.top,bottom:r.bottom});}
 return lines;
}
function statementRects(beat){
 if(ROWS)return rowRects(beat);
 const out=[],a=beat.alone||{};
 // with the Lean box, a line is boxed where the box shows at least half of it, and only that part
 const C=lb.on?leanClip():null,clip=rs=>!C?rs:rs.flatMap(q=>{const t=Math.max(q.top,C.top),b=Math.min(q.bottom,C.bottom);return b-t>=(q.bottom-q.top)/2?[{left:q.left,right:q.right,top:t,bottom:b}]:[];});
 // with the written box, the same for the written lines
 const W=wb.on?writtenClip():null,wclip=rs=>!W?rs:rs.flatMap(q=>{const t=Math.max(q.top,W.top),b=Math.min(q.bottom,W.bottom);return b-t>=(q.bottom-q.top)/2?[{left:q.left,right:q.right,top:t,bottom:b}]:[];});
 const lean=([x,y],pair,alone)=>{out.push(...tag(clip(mergeLines(leanRects(x,y))),pair,alone,'l'));};
 const written=(k,pair,alone)=>{
  const els=[...R.querySelectorAll('#written .wseg[data-k="'+k+'"], #written .wk-'+k)];
  for(const el of els)out.push(...tag(wclip(mergeLines(elRects(el).filter(r=>r.width>1&&r.height>1))),pair,alone,'w'));
 };
 beat.lean.forEach((s,i)=>lean(s,pairOf(beat,i)));beat.written.forEach((k,i)=>written(k,pairOf(beat,i)));
 (a.lean||[]).forEach(s=>lean(s,0,true));(a.written||[]).forEach(k=>written(k,0,true));
 if(beat.defs.length)for(const el of R.querySelectorAll('#defs .def'))out.push(el.getBoundingClientRect());
 return out;
}
// The statements' boxes for scrolling the page. With the Lean box, the box and its marks stand for its spans, and the
// written panel, whole, for its boxes: the box was sized so that both fit the window together.
function scrollRects(beat){
 if(!lb.on||!leanSpans(beat).length)return statementRects(beat);
 const a=beat.alone||{},R=e=>{const c=e.getBoundingClientRect();return {left:c.left,top:c.top,right:c.right,bottom:c.bottom};},w=Q('.written-panel');
 const written=(beat.written||[]).length+(a.written||[]).length&&w.getClientRects().length?[R(w)]:[];
 return [...written,...statementRects({written:[],lean:[],defs:beat.defs||[],alone:{}}),R(Q('.lb-wrap'))];
}
function figureRect(){
 if(!lit)return null;const f=frame.getBoundingClientRect(),x=f.left+frame.clientLeft+lit.x,y=f.top+frame.clientTop+lit.y;
 const left=Math.max(f.left,x),top=Math.max(f.top,y),right=Math.min(f.right,x+lit.width),bottom=Math.min(f.bottom,y+lit.height);
 return right>=left&&bottom>=top?{left,top,right,bottom}:null;
}
// On a narrow screen the caption, and a popped-out figure, cover the bottom of the page: statement boxes stop above them.
// Inside an edition on a wide screen the caption bar is at the window's foot while something plays.
const capH=()=>SA||narrow()?0:Q('.nr-caption').offsetHeight;
function visibleBottom(){
 if(!narrow())return SA?Infinity:innerHeight-capH()-4;
 return B.classList.contains('pop')&&narrow()?$('explainer').getBoundingClientRect().top-4:Q('.foot').getBoundingClientRect().top-4;
}
// The figure's box is drawn inside the figure, so it moves with it when the figure is pinned and the page scrolls.
const figBox=document.createElement('div');figBox.className='box fig';figBox.style.opacity='0';Q('.figure').appendChild(figBox);
// A hidden box is parked, once it has faded, at the figure's corner with no size: kept where the last lit part was,
// it sat past the window's edge when the next track drew the figure narrower, and widened the page (2026-11-25).
let figPark=0;
function hideFigure(){
 figBox.style.opacity='0';clearTimeout(figPark);
 figPark=setTimeout(()=>{if(figBox.style.opacity!=='0')return;figBox.style.transition='none';
  figBox.style.left=figBox.style.top='0px';figBox.style.width=figBox.style.height='0px';figBox.style.borderWidth='0';},300);
}
function paintFigure(pad){
 if(!lit){hideFigure();return;}
 const x0=frame.offsetLeft+frame.clientLeft,y0=frame.offsetTop+frame.clientTop;
 const left=Math.max(x0,x0+lit.x),top=Math.max(y0,y0+lit.y),right=Math.min(x0+frame.clientWidth,x0+lit.x+lit.width),bottom=Math.min(y0+frame.clientHeight,y0+lit.y+lit.height);
 // a flat shape (a horizontal or vertical arrow) has a zero side; the padding still frames it
 if(right<left||bottom<top){hideFigure();return;}
 clearTimeout(figPark);
 const parked=figBox.style.transition==='none';
 figBox.style.left=(left-pad)+'px';figBox.style.top=(top-pad)+'px';
 figBox.style.width=(right-left+2*pad)+'px';figBox.style.height=(bottom-top+2*pad)+'px';
 // from the parked state the box appears in place and fades in, rather than growing out of the corner
 if(parked){figBox.style.borderWidth='';void figBox.offsetWidth;figBox.style.transition='';}
 figBox.style.opacity='1';
}
// Inside an edition on a wide screen the explainer is as tall as its drawing, its values and its sliders need, and no
// taller than the window leaves beside the controls under it, rather than a fixed, overlong box. Within an
// item it only grows, so a beat that redraws does not make the column jump.
let fitH=0;
function fitFigure(){
 if(SA)return;if(narrow()){fitH=0;V.style.removeProperty('--fith');return;}
 let d;try{d=frame.contentDocument;}catch(e){return;}
 const sec=d&&d.querySelector('#episodes>section:not([hidden])'),svg=sec&&sec.querySelector('.cp-picture>svg'),m=sec&&sec.querySelector('.cp-metrics'),c=sec&&sec.querySelector('.cp-controls');
 if(!svg||!m||!c)return;
 const vb=(svg.getAttribute('viewBox')||'').split(/[ ,]+/).map(Number);if(!(vb[2]>0&&vb[3]>0))return;
 const kids=[...c.children].filter(k=>k.offsetParent),ct=kids.length?Math.max(...kids.map(k=>k.getBoundingClientRect().bottom))-c.getBoundingClientRect().top:0;
 // The sliders beside the drawing (a wide frame) or under its values (a narrow one, where the drawing gives way to them).
 const under=c.getBoundingClientRect().top>=m.getBoundingClientRect().bottom-1,svgH=svg.clientWidth*vb[3]/vb[2];
 const need=Math.ceil((under?svgH+8+m.offsetHeight+4+ct:Math.max(svgH+8+m.offsetHeight,ct))+8+2+4);
 fitH=Math.max(fitH,need);
 const room=innerHeight-16-Q('.foot').offsetHeight-8-capH(),h=Math.max(240,Math.min(fitH,room));
 if(V.style.getPropertyValue('--fith')!==h+'px')V.style.setProperty('--fith',h+'px');
}
function paint(){
 if(!current)return;
 fitFigure();
 if(!SA&&B.classList.contains('pop'))V.style.setProperty('--popb',Math.max(6,innerHeight-Q('.foot').getBoundingClientRect().top+6)+'px');
 // A figure popped out inside an edition goes back in when its section leaves the screen.
 if(!SA&&B.classList.contains('pop')){const s=B.getBoundingClientRect();if(s.bottom<80||s.top>innerHeight-80){setPop(false);popChoice=null;}}
 // Boxes sit in document coordinates on a page of its own, and in the shell's inside an edition.
 const pad=3,o=SA?{left:-window.scrollX,top:-window.scrollY}:B.getBoundingClientRect(),sx=-o.left,sy=-o.top,limit=visibleBottom();paintFigure(pad);paintMarks();paintWrittenMarks();
 const rs=statementRects(current.b).filter(r=>r.top+4<limit).map(r=>({r:{left:r.left,top:r.top,right:r.right,bottom:Math.min(r.bottom,limit-pad)},fig:false,pair:r.pair||0,alone:!!r.alone,side:r.side}));
 // numbers only when a beat has two pairs or more, so a single pair reads as before
 const many=new Set(rs.filter(x=>!x.alone).map(x=>x.pair)).size>1;
 // one number per pair on each side, on its first box (a wrapped or repeated span keeps one badge)
 const badged=new Set();for(const x of rs)if(!x.alone&&!badged.has(x.pair+x.side)){badged.add(x.pair+x.side);x.badge=true;}
 while(boxes.children.length<rs.length){const d=document.createElement('div');d.className='box';boxes.appendChild(d);}
 [...boxes.children].forEach((d,i)=>{
  const it=rs[i];if(!it){d.style.opacity='0';return;}
  d.className='box'+(it.fig?' fig':'')+(it.alone?' alone':' p'+(it.pair%4));d.style.opacity='1';
  if(many&&it.badge)d.dataset.n=it.pair+1;else delete d.dataset.n;
  d.style.left=(it.r.left+sx-pad)+'px';d.style.top=(it.r.top+sy-pad)+'px';
  d.style.width=(it.r.right-it.r.left+2*pad)+'px';d.style.height=(it.r.bottom-it.r.top+2*pad)+'px';
 });
}
// A long statement on a page of its own: at desktop the page does not scroll, so a Lean text too long for its pane is
// set smaller, half a pixel at a time down to 11 px, until the pane holds it (a statement of 1,620 characters needs
// 34 lines of 50 where the compare pane holds 26). It is fitted once per track and on resize, so the size does not
// change from beat to beat. Inside an edition, and on a phone, the pane grows with its text instead. A text still too
// long at 11 px has its lines set closer, from 1.6 down to 1.3 at most, keeping the font (a statement of 42 lines needs
// 851 px at 11 px where a desktop pane holds 776, and packing it shorter would break it badly).
let fitTrack=null;
function fitLean(){
 const pre=$('lean'),pane=Q('.lean-panel');if(!pre||!pane)return;
 pre.style.removeProperty('font-size');pre.style.removeProperty('line-height');layLean();
 if(!SA||narrow()||!pane.getClientRects().length||lbActive())return;   // a Lean box keeps the text's size and scrolls instead
 let fs=parseFloat(getComputedStyle(pre).fontSize),lh=1.6;
 while(pane.scrollHeight>pane.clientHeight+1&&fs>11){fs=Math.max(11,fs-0.5);pre.style.fontSize=fs+'px';layLean();}
 while(pane.scrollHeight>pane.clientHeight+1&&lh>1.3){lh=Math.max(1.3,Math.round((lh-0.05)*100)/100);pre.style.lineHeight=String(lh);}
}
on(window,'resize',()=>{fitH=0;fitTrack=null;if(current){fitTrack=current.t.id;fitLean();}footHeight();paint();});on(document,'scroll',paint,true);
// When the figure changes size (resized by hand, popped out, a phone's toolbar), the explainer redraws to fit, so the
// lit element is asked for again.
let relightTimer=null;
function relight(changed){
 const q=current,L=q&&(q.b.drive||{}).light;if(!L||(!lit&&!changed))return;
 drive({scene:q.scene,set:{},light:L}).then(r=>{if(current===q){lit=r.lit||null;paint();}}).catch(()=>{if(current===q){lit=null;paint();}});
}
function observe(el,fn){if(!window.ResizeObserver)return;const o=new ResizeObserver(fn);o.observe(el);obs.push(o);}
observe(frame,()=>{clearTimeout(relightTimer);paint();relightTimer=setTimeout(relight,150);});
let leanW=0;observe(Q('.lean-panel'),()=>{const w=Q('.lean-panel').clientWidth;if(w===leanW)return;leanW=w;layLean();layDefs();paint();});   // the pane's width alone: a new layout changes its height
observe(Q('.foot'),()=>{footHeight();paint();});if(!SA){observe(Q('.nr-left'),paint);if(O.left)observe(O.left.root,paint);observe(B,()=>{placeCaption();paint();});observe(Q('.nr-caption'),paint);queueMicrotask(placeCaption);}   // once narrow() is defined below
// On a phone the caption is the controls' first line; on a wide screen it is the bar under the stage.
function placeCaption(){const n=narrow(),c=$('caption');B.classList.toggle('narrow',n);
 if(n&&c.parentNode!==Q('.foot'))Q('.foot').prepend(c);else if(!n&&c.parentNode!==Q('.nr-caption'))Q('.nr-caption').append(c);}

// Narrow screens: the explainer can be popped out, pinned above the caption, so a box on a statement and the figure
// are on screen together. Beats that move or light the figure pop it out unless the viewer has chosen.
// Inside an edition the section's own width decides, since the edition's index takes part of the window.
const wide=matchMedia('(max-width:1000px)'),narrow=()=>SA?wide.matches:B.clientWidth<760;let popChoice=null;
// Not on a touch screen: on a phone the popped-out figure takes too much of the screen, and the reader scrolls between
// the statements and the figure instead. A narrow desktop window keeps it. The button is hidden there (inline.css, player.css), and no beat pops the figure out.
const TOUCH=matchMedia('(hover:none) and (pointer:coarse)');
// A variant's page has the compare track alone, which then drives the figure as the math track would.
const HAS_MATH=P.tracks.some(t=>t.id==='math');
// The introduction is not shown; each track's button says what it does as its title, and a variant says
// which item explains its notation there.
if(!HAS_MATH&&P.base)trackButtons[0].title+=' This item is a variant of '+P.base+'; its notation is explained with '+P.base+'.';
function footHeight(){V.style.setProperty('--foot',Q('.foot').offsetHeight+'px');refitBox();refitWritten();}
function setPop(on){on=on&&!TOUCH.matches;B.classList.toggle('pop',on);$('popout').setAttribute('aria-pressed',String(on));$('popout').textContent=on?'Close figure':'Pop out figure';footHeight();}
// The pinned figure's height is the viewer's: drag its grip (or use the arrow keys on it). It is kept for the next visit.
const FIGH='lecture-figure-height';
function setFigure(h,save){
 const max=Math.max(160,innerHeight-Q('.foot').offsetHeight-90);h=Math.round(Math.max(140,Math.min(max,h)));
 V.style.setProperty('--figh',h+'px');if(save)try{localStorage.setItem(FIGH,String(h));}catch(e){}
}
try{const h=parseFloat(localStorage.getItem(FIGH));if(h>0)setFigure(h,false);}catch(e){}
if($('grip')){const grip=$('grip');let drag=null;
 grip.addEventListener('pointerdown',e=>{drag={y:e.clientY,h:Q('.figure').offsetHeight};grip.setPointerCapture(e.pointerId);e.preventDefault();});
 grip.addEventListener('pointermove',e=>{if(drag)setFigure(drag.h+drag.y-e.clientY,false);});
 const end=()=>{if(drag){drag=null;setFigure(Q('.figure').offsetHeight,true);}};
 grip.addEventListener('pointerup',end);grip.addEventListener('pointercancel',end);
 grip.addEventListener('keydown',e=>{const d=e.key==='ArrowUp'?32:e.key==='ArrowDown'?-32:0;if(d){e.preventDefault();setFigure(Q('.figure').offsetHeight+d,true);}});}
$('popout').addEventListener('click',()=>{popChoice=!B.classList.contains('pop');setPop(popChoice);paint();});
// The figure pops out by itself in the math track, where it is the subject; elsewhere the viewer's button decides. The
// page scrolls to the side the track is about: the written statement in math, the Lean and its definitions in Lean,
// both in compare (the written side first when both do not fit).
// A row-by-row item: the left column follows the narration. The track shows its own column only (math the written, lean
// the Lean), the beat's row is marked, and when the beat moves to another row, or its boxes are out of sight, the row
// scrolls to the top of the window (its boxes to the middle when the row is taller than the window).
let onRow=null;
function rowView(q,look){
 LEFT.root.dataset.track=q.t.id;const r=LEFT.row(q.b.row);
 if(onRow&&(!r||onRow!==r.row))onRow.classList.remove('nr-on');
 if(!r)return;r.row.classList.add('nr-on');const moved=onRow!==r.row;onRow=r.row;
 if(!look)return;
 if(!SA){const s=B.getBoundingClientRect();if(s.bottom<0||s.top>innerHeight)return;}
 if(narrow())setPop(popChoice!==null?popChoice:q.t.id==='math'||!HAS_MATH);
 const room=Math.min(innerHeight,visibleBottom()),rr=r.row.getBoundingClientRect(),bx=statementRects(q.b);
 const seen=bx.length?bx.every(b=>b.top>=8&&b.bottom<=room):rr.top>=8&&rr.bottom<=room;
 if(!moved&&seen)return;
 // On a page of its own on a wide screen the rows scroll inside their panel; elsewhere the window scrolls.
 const box=$('rows'),inner=SA&&!O.left&&box.scrollHeight>box.clientHeight+2&&/auto|scroll/.test(getComputedStyle(box).overflowY);
 const top=inner?box.getBoundingClientRect().top:0;let dy=rr.height<=room-top-24||!bx.length?rr.top-top-12:bx[0].top-top-Math.max(12,(room-top)/3);
 // Inside an edition the explainer stays fixed only while the section reaches below it, so the last rows stop short.
 if(!SA&&!narrow()){const f=Q('.nr-right');if(f)dy=Math.min(dy,Math.max(0,B.getBoundingClientRect().bottom-(8+f.offsetHeight)-8));}
 (inner?box:window).scrollBy({top:dy,behavior:'smooth'});
}
function bringIntoView(q,look=true){
 if(ROWS)return rowView(q,look);
 if(!narrow()){if(!SA&&playing)keepInView(q);return;}
 if(!SA&&!playing)return;   // inside an edition the page moves, and the figure pops out, only while it plays
 setPop(popChoice!==null?popChoice:q.t.id==='math'||!HAS_MATH);
 const side=q.t.id==='lean'?{written:[],lean:q.b.lean,defs:q.b.defs}:q.t.id==='math'?{written:q.b.written,lean:[],defs:[]}:q.b;
 let r=scrollRects(side);if(!r.length)return;
 const top=Math.min(...r.map(x=>x.top)),bottom=Math.max(...r.map(x=>x.bottom));
 const room=innerHeight-(B.classList.contains('pop')?$('explainer').getBoundingClientRect().height+12:0)-Q('.foot').offsetHeight;
 if(bottom-top>room-16&&q.t.id==='compare'){r=statementRects({written:q.b.written,lean:[],defs:[]});if(!r.length)r=statementRects(side);}
 const t2=Math.min(...r.map(x=>x.top)),b2=Math.max(...r.map(x=>x.bottom));
 if(t2<8||b2>room)window.scrollBy(0,t2-Math.max(8,(room-(b2-t2))/2));
}
// Inside an edition, starting to play shows the whole right column, the explainer and the controls under it.
let revealed=0;
function reveal(){
 if(narrow())return;const r=Q('.nr-right').getBoundingClientRect(),d=Math.min(r.bottom-(innerHeight-8-capH()),r.top-8);
 if(d>2){revealed=performance.now();window.scrollBy({top:d,behavior:'smooth'});}
}
// Inside an edition on a wide screen the figure stays put while the statements scroll beside it: a playing beat whose
// boxes are out of sight scrolls them into the window, if the section is on screen.
// It scrolls as little as it can, and not while the start of play is still scrolling the explainer into view.
function keepInView(q){
 if(performance.now()-revealed<1500)return;
 const r=scrollRects(q.b);if(!r.length)return;const s=B.getBoundingClientRect(),room=innerHeight-capH();
 if(s.bottom<0||s.top>innerHeight)return;
 const top=Math.min(...r.map(x=>x.top)),bottom=Math.max(...r.map(x=>x.bottom));
 let d=bottom>room-8?bottom-(room-8):0;if(top-d<8)d=top-8;
 if(Math.abs(d)>2)window.scrollBy({top:d,behavior:'smooth'});
}

function definitions(names){
 const host=$('defs');host.textContent='';
 for(const n of names){const d=P.defs[n];
  const w=document.createElement('p');w.className='def-where';w.textContent=n+' · '+d.file+', line '+d.line;
  const pre=document.createElement('pre');pre.className='def';pre.dataset.def=n;pre.textContent=d.text;host.append(w,pre);}
 layDefs();
}
// The definition cards' Lean, laid out for their width as the statement's is.
function layDefs(){for(const pre of R.querySelectorAll('#defs .def')){const d=P.defs[pre.dataset.def],n=d&&pre.getClientRects().length?columns(pre):0;if(n)layInto(pre,pre.firstChild,d.text,n);}}

// The explainer's part of a beat: a state, an optional sweep of t or one column's angle, and what to light.
async function driveBeat(q,mine){
 const drv=q.b.drive||{},{n,k,t,selected,angles}=q.state,seconds=q.b.seconds;
 let r=await drive({scene:q.scene,set:ONE?{n,k,t,selected,angles}:Object.assign({},q.state),steps:ONE?undefined:q.steps,light:drv.sweep?null:drv.light||null});
 // A figure that replayed the steps answers with the state its rule reached: the beat's own keys must hold there.
 // One that did not must answer with every key at the flat value sent.
 if(!ONE){const asked=r.replayed?Object.keys(drv.set||{}).filter(k=>k!=='initial'):Object.keys(q.state);
  const off=asked.filter(k=>Math.abs(r.state[k]-q.state[k])>1e-9);if(off.length)throw Error('the explainer did not take '+off.join(', ')+' as asked');}
 if(drv.sweep){
  const s=drv.sweep,span=Math.min(SWEEP_MAX,seconds*500),t0=performance.now();
  for(;;){
   if(mine!==token)return r;
   const u=Math.min(1,(performance.now()-t0)/span),v=s.from+(s.to-s.from)*(u<.5?2*u*u:1-2*(1-u)*(1-u));
   // t moves in the explainer's steps of 0.01; an angle in steps of 0.001, so its printed value stays short.
   const step=!ONE?{[s.key]:round(s.key,v,q.scene)}:s.key==='angle'?{angles:r.state.angles.map((a,j)=>j===s.column-1?Math.round(v*1000)/1000:a)}:{[s.key]:Math.round(v*100)/100};
   r=await drive({scene:q.scene,set:step,light:drv.light||null});lit=r.lit;paint();
   if(u>=1)break;await new Promise(f=>requestAnimationFrame(f));
  }
 }
 return r;
}
// A wiggle: during the voice, t or the turned column's angle goes out to a value and back, so the sliders move while
// the narration runs. It ends on the state it started from, so nothing the beat states changes.
async function wiggle(q,mine,{delay,span}={}){
 const w=q.b.wiggle;if(!w||!state)return null;
 const base=state,col=base.selected-1,from=!ONE?base[w.key]:w.key==='angle'?base.angles[col]:base.t,light=(q.b.drive||{}).light||null;
 delay=delay??Math.min(1500,q.b.seconds*250);span=span??Math.min(3600,q.b.seconds*600);
 await sleep(delay);if(mine!==token)return null;
 let moved=0;const t0=performance.now();
 try{
  for(;;){
   if(mine!==token)return null;
   const u=Math.min(1,(performance.now()-t0)/span),v=from+(w.to-from)*Math.sin(Math.PI*u)**2;
   const set=!ONE?{[w.key]:round(w.key,v,q.scene)}:w.key==='angle'?{angles:base.angles.map((a,j)=>j===col?Math.round(v*1000)/1000:a)}:{t:Math.round(v*100)/100};
   const r=await drive({scene:q.scene,set,light});lit=r.lit;paint();
   moved=Math.max(moved,Math.abs((!ONE?r.state[w.key]:w.key==='angle'?r.state.angles[col]:r.state.t)-from));
   if(u>=1)break;await nextFrame();
  }
  const r=await drive({scene:q.scene,set:ONE?{t:base.t,angles:base.angles}:{[w.key]:from},light});lit=r.lit;state=r.state;paint();
  return {moved,state:r.state,error:''};
 }catch(err){return {moved,state:null,error:err.message};}
}
// A beat may state what it expects of the scene's computed numbers (beat.expect): a value (near), or one number below or equal
// to another.
function checkNumbers(expect,st){
 const N=st.numbers||{},bad=[],tol=v=>1e-9*Math.max(1,Math.abs(v));
 for(const [k,v] of Object.entries(expect.near||{}))if(!(k in N)||Math.abs(N[k]-v)>Math.max(tol(v),expect.tol||0))bad.push(k+' should be '+v+', is '+N[k]);
 for(const [a,b] of expect.less||[])if(!(N[a]<N[b]-1e-9))bad.push(a+' should be below '+b);
 for(const [a,b] of expect.equal||[])if(!(a in N&&b in N)||Math.abs(N[a]-N[b])>tol(N[b]))bad.push(a+' should equal '+b);
 return bad;
}
function check(expect,st){
 if(!expect||!st)return [];
 if(!ONE)return checkNumbers(expect,st);
 const bad=[],tol=1e-9*Math.max(1,st.bound);
 if(expect.equal&&Math.abs(st.part-st.bound)>tol)bad.push('Part should equal the bound');
 if(expect.below&&!(st.bound-st.part>1e-6))bad.push('Part should be below the bound');
 if(expect.positive&&!(st.least>0))bad.push('every minor should be positive');
 if(expect.zero&&st.least!==0)bad.push('some minor should be exactly 0');
 if(expect.minors&&st.minors!==expect.minors)bad.push(expect.minors+' minors expected');
 return bad;
}

// Inside an edition, a beat's change of layout (its track's panels shown or hidden, its definitions, the boxes fitted)
// must not move the page. The browser's scroll anchoring would: on a switch from the Lean track, the written panel
// appears above the Lean panel it anchors on, and the window scrolls down by the panel's height, leaving the written
// statement above it, as Lemma 4.5 showed at 1280 x 800 on 2026-12-02. So anchoring is off on the host page's scroller
// while the layout changes, and its own value is back two frames later, once the new layout has been laid out and painted.
let anchorHeld=0,anchorWas='';
function holdAnchor(){
 if(SA)return;const s=document.scrollingElement||document.documentElement;
 if(!anchorHeld++){anchorWas=s.style.overflowAnchor;s.style.overflowAnchor='none';}
 requestAnimationFrame(()=>requestAnimationFrame(()=>{if(!--anchorHeld)s.style.overflowAnchor=anchorWas;}));
}

// One beat: caption, boxes, the explainer, then the voice (or its length, with the voice off, or for a beat with no
// audio: a silent beat, its caption shown for its seconds).
async function show(q,{voice=true,hold=true,offset=0,look=true}={}){
 const mine=++token;current=q;audio.pause();holdAnchor();
 $('caption').textContent=q.b.say;B.dataset.track=q.t.id;
 $('where').textContent=q.t.label+' · '+(q.bi+1)+' of '+q.t.beats.length;
 $('status').textContent='';definitions(q.b.defs);if(fitTrack!==q.t.id){fitTrack=q.t.id;fitLean();}boxFor(q,hold?offset:0);lit=null;bringIntoView(q,look);paint();
 let r=null,problems=[];
 try{r=await driveBeat(q,mine);}catch(err){problems.push(err.message);}
 if(mine!==token)return null;
 if(r){state=r.state;lit=r.lit;}
 problems.push(...check(q.b.expect,state));paint();
 if(problems.length)$('status').textContent='Explainer: '+problems.join('; ');
 const result={state,lit,problems,boxes:statementRects(q.b).length,figure:!!figureRect()};
 if(!hold)return result;
 clock={q,t0:performance.now()-offset*1000};musicFollow(q,offset);boxSchedule(q,mine,offset);writtenSchedule(q,mine,offset);
 wiggle(q,mine);
 let spoke=false;
 if(voice&&q.b.audio){
  audio.onended=null;audio.src=url(q.b.audio);audio.muted=!$('voice').checked;
  try{   // after each wait, this beat may be over: the element may be the next item's by then
   if(offset){await new Promise(f=>audio.addEventListener('loadedmetadata',f,{once:true}));if(mine!==token)return null;audio.currentTime=offset;}
   await audio.play();if(mine!==token)return null;spoke=true;await new Promise(f=>{audio.onended=f;});
  }catch(e){
   if(mine!==token)return null;
   if(e&&e.name==='NotAllowedError'){tapToPlay(q,offset);return null;}
   $('status').textContent='The voice did not play here; the caption goes on.';
  }
 }
 if(!spoke)await sleep(Math.max(0,q.b.seconds-offset)*1000);
 if(mine!==token)return null;
 await new Promise(f=>setTimeout(f,PAUSE));
 return mine===token?result:null;
}
// While a narration plays on a narrow screen, the caption and every control but Pause are hidden, for the space;
// pausing shows them again.
let wasPlaying=false;
// The browser refused the voice: the narration stops at this beat, Play is marked, and its press plays the beat again.
function tapToPlay(q,offset){
 const i=queue.indexOf(q);pausedPos=(line[i]||0)+offset;startOffset=offset;
 playing=false;token++;audio.pause();music.pause();relock(audio);relock(music);B.classList.add('tap');setPlaying();
 $('status').textContent='Press Play to hear the voice.';
}
function setPlaying(){if(playing)B.classList.remove('tap');$('play').textContent=playing?'Pause':'Play';B.classList.toggle('playing',playing);footHeight();paint();
 if(!SA&&!ROWS&&playing&&!wasPlaying)reveal();wasPlaying=playing;tellHost(false);}
// In a reading edition, a row-by-row narration may hold where it leaves a row until the reader has ticked the row's Lean
// blocks ("Wait for my check", which also holds at the end of the item). The edition decides: O.left.held(row, track) gives null to go on, or a
// promise. The player pauses as its own Pause does, at the next beat, and plays on from it when the promise resolves
// true, unless the reader has played, paused or moved since.
function rowHold(){
 const a=queue[at-1],b=queue[at],H=O.left&&O.left.held;
 if(!ROWS||typeof H!=='function'||!a||!b||a.b.row===b.b.row)return false;
 const w=H(a.b.row,a.t.id);if(!w)return false;
 const mine=++token,i=at;pausedPos=line[at]||0;startOffset=0;playing=false;audio.pause();music.pause();setPlaying();
 $('status').textContent='Waiting for your check of this row.';
 w.then(on=>{if(on&&!dead&&!playing&&token===mine&&at===i&&queue[at]===b){playing=true;run();}});
 return true;
}
async function run(){
 setPlaying();
 while(playing&&at<queue.length){
  const offset=startOffset;startOffset=0;
  const done=await show(queue[at],{offset});
  if(!done)return;at++;
  if(at<queue.length&&rowHold())return;
 }
 if(at>=queue.length&&playing){playing=false;music.pause();pausedPos=total;setPlaying();$('status').textContent='End of '+(queue.length===all.length?'autoplay':queue[0].t.label)+'.';tellHost(true);}
}
function jump(d){if(!queue.length)queue=all;at=Math.max(0,Math.min(queue.length-1,at+d));startOffset=0;pausedPos=line[at]||0;if(playing){token++;audio.pause();run();}else show(queue[at],{hold:false});}
$('play').addEventListener('click',()=>{
 if(playing){pausedPos=position();const i=queue.indexOf(current);startOffset=i===at?Math.max(0,Math.min(pausedPos-line[i],current.b.seconds-0.05)):0;
  playing=false;token++;audio.pause();music.pause();setPlaying();return;}
 if(at>=queue.length){at=0;startOffset=0;}playing=true;run();
});
$('prev').addEventListener('click',()=>jump(-1));$('next').addEventListener('click',()=>jump(1));
on(SA?document:R,'keydown',e=>{
 if(e.target.closest&&e.target.closest('button,input,.seek'))return;
 if(e.key===' '){e.preventDefault();$('play').click();}else if(e.key==='ArrowRight')jump(1);else if(e.key==='ArrowLeft')jump(-1);
});

// In a reading edition's narrated panel (?embed=1) the page tells the edition when it plays and when its queue ends,
// and which track that was, so the edition can go on to the next item in the same track; it takes a track to play
// from the address (?play=compare, ?play=all) or by message, from the edition only.
const U=new URLSearchParams(location.search),HOST=window.parent,EMBED=SA&&U.has('embed')&&HOST!==window;
if(EMBED)document.body.classList.add('embed');
const trackOf=()=>queue===all?'all':queue[0]?queue[0].t.id:'all';
function tellHost(ended){const m={kind:'nr-state',item:P.item,playing,ended,track:trackOf()};if(EMBED)HOST.postMessage(m,location.origin);else if(!SA&&O.onState)O.onState(m);}
function playTrack(id){const ti=P.tracks.findIndex(t=>t.id===id);if(ti<0)start(all,trackButtons[P.tracks.length]);else start(all.filter(q=>q.ti===ti),trackButtons[ti]);}
on(window,'message',e=>{
 if(!EMBED||e.source!==HOST||e.origin!==location.origin||!e.data||e.data.kind!=='nr-cmd')return;
 if(e.data.play)playTrack(e.data.play);else if(e.data.pause&&playing)$('play').click();
});

// Nothing plays until asked; the first beat is shown so the page is never empty. Inside an edition that beat is the
// comparison's first, with Compare cued for Play, so the Lean statement is on screen from the start; otherwise a
// reader would not see it until they chose that track.
// Compare is cued at once, and its first beat shown when the explainer has loaded. Until then the reader may already
// have pressed Play, a track or a step: that comes first, and the first beat, or the track the page asked for, is
// skipped. (A Play pressed while the explainer was still loading was once overridden by the cue, which left the
// player on Pause with no voice; a phone, slower to load the explainer, meets that more often.)
function cue(ti){trackButtons.forEach((b,i)=>b.setAttribute('aria-pressed',String(i===ti)));queue=all.filter(q=>q.ti===ti);at=0;startOffset=0;pausedPos=0;timeline();}
const CMP=P.tracks.findIndex(t=>t.id==='compare');
queue=all;timeline();const first=EMBED?U.get('play'):SA?null:O.play;if(!first&&!SA&&CMP>=0)cue(CMP);
const untouched=token;ready.then(()=>{if(dead||token!==untouched)return;if(first)playTrack(first);else show(queue[0],{hold:false,look:false});});
// A reading edition goes on to the next item at a narration's end: it asks for a pause, then a countdown in the caption
// bar, which the viewer can take at once or stop, so the move is not abrupt. Any other use of the player stops
// it. countdown({label, seconds, pause}) resolves true to go on, false to stay.
let ending=null;
function endCountdown(go){if(!ending)return;const e=ending;ending=null;clearTimeout(e.timer);B.classList.remove('ending');if(e.el.isConnected)e.el.remove();e.done(go);}
function countdown(o){
 endCountdown(false);
 return new Promise(done=>{
  const secs=Math.max(1,Math.round(o.seconds||5)),el=document.createElement('div'),text=document.createElement('span'),n=document.createElement('b');
  const go=document.createElement('button'),stay=document.createElement('button'),bar=document.createElement('span'),fill=document.createElement('span');
  el.className='cd';text.className='cd-text';text.append('Next: '+o.label+' in ',n,' s');
  go.type=stay.type='button';go.textContent='Go now';stay.textContent='Stay here';go.onclick=()=>endCountdown(true);stay.onclick=()=>endCountdown(false);
  bar.className='cd-bar';fill.className='cd-fill';bar.append(fill);el.append(text,go,stay,bar);
  const e=ending={done,el,timer:0};
  const tick=k=>{if(ending!==e)return;if(k<=0){endCountdown(true);return;}n.textContent=String(k);e.timer=setTimeout(()=>tick(k-1),1000);};
  e.timer=setTimeout(()=>{if(ending!==e)return;$('caption').replaceChildren(el);B.classList.add('ending');footHeight();
   fill.getBoundingClientRect();fill.style.transition='width '+secs+'s linear';fill.style.width='100%';tick(secs);},Math.max(0,o.pause==null?2000:o.pause*1000));
 });
}
on(B,'click',e=>{if(ending&&!(e.target.closest&&e.target.closest('.cd')))endCountdown(false);},true);
on(SA?document:R,'keydown',()=>{if(ending)endCountdown(false);},true);
function destroy(){endCountdown(false);dead=true;playing=false;token++;
 if(!O.shared||OWNER===O.shared){audio.pause();audio.onended=null;music.pause();}   // shared: kept, with their sources, for the next item
 if(!O.shared){audio.removeAttribute('src');music.removeAttribute('src');UNLOCK.delete(audio);UNLOCK.delete(music);}
 offs.forEach(f=>f());obs.forEach(o=>o.disconnect());clearTimeout(relightTimer);}
return {ONE,all,show,drive,paint,wiggle,seekTo,position,playTrack,destroy,countdown,pause(){if(playing)$('play').click();},
 timeline:()=>({line,total}),get at(){return at;},get token(){return token;},get playing(){return playing;},
 // the Lean box's views for the beat shown (each the indices of the Lean spans it shows whole; none without the box)
 leanViews:()=>lb.on?lb.views.map(v=>v.spans.slice()):[],leanView:k=>{leanView(k,false);return new Promise(f=>requestAnimationFrame(()=>requestAnimationFrame(f)));},
 // the written box's views likewise (each the indices of the beat's written spans, its alone ones after its own)
 writtenViews:()=>wb.on?wb.views.map(v=>v.spans.slice()):[],writtenView:k=>{writtenView(k,false);return new Promise(f=>requestAnimationFrame(()=>requestAnimationFrame(f)));}};
}

// Inside a reading edition: the player and its page's data fill a shadow root on host, so neither page's styles reach
// the other. O.page is the item's narrated page (its data.js beside it); O.play a track to start; O.onState hears it.
const HERE=document.currentScript?document.currentScript.src:location.href;
// The edition loads this script with a version (?v=, the copied files' hash), so a rebuild reaches a browser that cached
// the old one. Its stylesheets and the explainer take it too.
const VQ=(()=>{try{return new URL(HERE).search;}catch(e){return '';}})();
const SHELL=`<link rel="stylesheet" href="${new URL('katex/katex.min.css'+VQ,HERE).href}"><link rel="stylesheet" href="${new URL('inline.css'+VQ,HERE).href}">
<div class="nr-shell">
 <div class="nr-bar"><div class="tracks" role="group" aria-label="Tracks" id="tracks"></div><span id="sitting" class="muted"></span></div>
  <div class="stage">
  <div class="nr-left">
   <section class="panel written-panel"><p class="tag" id="w-tag"></p><div class="written" id="written"></div><p class="note" id="w-note"></p></section>
   <section class="panel lean-panel"><div class="lean-main"><p class="tag" id="l-tag">Lean</p><pre class="lean" id="lean"></pre><p class="note" id="l-where"></p></div><div id="defs" class="defs" aria-live="polite"></div></section>
   <div id="rows" class="rows" hidden></div><slot name="left"></slot>
  </div>
  <div class="nr-right">
  <section class="figure" aria-label="Live explainer"><div class="grip" id="grip" role="separator" aria-orientation="horizontal" aria-label="Drag to resize the figure" tabindex="0"></div><iframe id="explainer" title="Live explainer"></iframe></section>
  <footer class="foot">
  <div class="seekrow"><div class="seek" id="seek" role="slider" tabindex="0" aria-label="Position in the narration" aria-valuemin="0"><div class="seek-fill" id="seek-fill"></div><div id="seek-ticks"></div><div class="seek-knob" id="seek-knob"></div></div><span class="time" id="time"></span></div>
  <nav class="controls" aria-label="Playback">
   <button type="button" id="prev" aria-label="Previous beat">◀</button><button type="button" id="play">Play</button><button type="button" id="next" aria-label="Next beat">▶</button>
   <label><input type="checkbox" id="voice" checked> Voice</label><label id="music-option"><input type="checkbox" id="music" checked> <span id="music-label">Music</span></label>
   <button type="button" id="popout" aria-pressed="false" title="Pin the explainer above the caption">Pop out figure</button>
   <span id="where" class="muted"></span><span id="status" class="status" role="status"></span>
  </nav>
  <p id="credit" class="credit"></p>
  </footer>
  </div>
 </div>
 <div class="nr-caption"><div class="caption" id="caption" aria-live="polite"></div></div>
 <div id="boxes" class="boxes" aria-hidden="true"></div>
 <audio id="audio" preload="auto"></audio>
</div>`;
// The page's one voice and one piano element, made by the first narration and handed to each newer one; a narration that
// a newer one overtook while it loaded keeps elements of its own, and the edition destroys it.
let SHARED=null,GEN=0,OWNER=0;
// Made at once, before any wait, so that even a tap while the first item loads starts and stops them.
function shared(){if(!SHARED){const v=document.createElement('audio');v.id='audio';v.preload='auto';SHARED={voice:v,music:new Audio()};toUnlock(SHARED.voice);toUnlock(SHARED.music);}return SHARED;}
// The shell's stylesheets, loaded or failed, or ms gone. A sheet the browser already holds in memory is there as soon as
// the shell is written, and WebKit (Safari, and every browser on iOS) then fires no load event for it: waiting for the
// event alone left every item after the first a blank shell on a phone, once the sheets were in memory. So a sheet already there counts, the sheets are looked at again every 100 ms, and the wait ends after ms.
function sheets(root,ms){
 const links=[...root.querySelectorAll('link[rel="stylesheet"]')],done=new Set(),t0=performance.now();
 return new Promise(f=>{
  const look=()=>{if(links.every(l=>done.has(l)||l.sheet)||performance.now()-t0>ms){clearInterval(iv);f();}};
  for(const l of links)for(const ev of ['load','error'])l.addEventListener(ev,()=>{done.add(l);look();},{once:true});
  const iv=setInterval(look,100);look();
 });
}
async function inline(host,O){
 shared();
 const gen=++GEN,page=new URL(O.page,location.href),r=await fetch(new URL('data.js',page),{cache:'no-cache'});
 if(!r.ok)throw Error('no narration data at '+page.pathname);
 const js=(await r.text()).trim(),P=JSON.parse(js.slice(js.indexOf('=')+1).replace(/;$/,''));
 const root=host.shadowRoot||host.attachShadow({mode:'open'});root.innerHTML=SHELL;
 try{
  // The shell's Play shows before its stylesheets have loaded and the player exists: a press then is kept, and plays
  // once the player is mounted (without this, one fresh page in ten took a prompt Play and did nothing).
  let early=false;const pb=root.getElementById('play'),tapped=()=>{early=true;};pb.addEventListener('click',tapped);
  await sheets(root,5000);
  const own=gen===GEN;
  if(own){
   root.getElementById('audio').replaceWith(shared().voice);OWNER=gen;
  }
  const api=mount(root,P,{host,base:page.href,play:O.play,onState:O.onState,left:P.rows&&O.left?O.left:null,music:own?SHARED.music:null,shared:own?gen:0});
  pb.removeEventListener('click',tapped);if(early)pb.click();   // the tap's own press already unlocked the sound
  return api;
 }catch(e){
  root.innerHTML='<slot></slot>';   // the edition's notice of the failure goes in the host itself: show it, not a dead shell
  throw e;
 }
}
window.NarratedPlayer={inline};
// A narrated page of its own: its data.js sets window.NARRATION (or window.PILOT, the name the first pages used); the
// mounted player is window.PILOT_PLAYER, for checks that drive the page.
{const D=window.NARRATION||window.PILOT;if(D&&document.getElementById('caption'))window.PILOT_PLAYER=mount(document,D,{});}
})();
