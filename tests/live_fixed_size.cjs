/* A label selector whose minimum and maximum sizes are equal: a new pick takes the place of the last label. */
const assert=require('node:assert/strict'),path=require('node:path');
const api=require(path.resolve(process.argv[2]||path.join(__dirname,'../reading_edition/live.js')));
class Node {
 constructor(tag,text=''){this.tag=tag;this.children=[];this.attrs={};this.style={};this._text=String(text);
  this.handlers={};this.classList={add(){}};this.disabled=false;}
 append(...xs){this.children.push(...xs.map(x=>typeof x==='string'?new Node('#text',x):x));}
 replaceChildren(...xs){this.children=[];this.append(...xs);}
 setAttribute(k,v){this.attrs[k]=String(v);}
 addEventListener(name,fn){(this.handlers[name]??=[]).push(fn);}
 dispatch(name){if(this.disabled)throw Error('disabled');for(const fn of this.handlers[name]||[])fn();}
 set textContent(v){this._text=String(v);this.children=[];}
 get textContent(){return this._text+this.children.map(x=>x.textContent).join('');}
}
const doc={createElement:t=>new Node(t),createElementNS:(ns,t)=>new Node(t),createTextNode:t=>new Node('#text',t)};
const walk=n=>[n,...n.children.flatMap(walk)];
const declaration=(kind,lo,hi)=>({title:'t',notice:'n',expression:'e {xs}',controls:{xs:{label:'Labels',type:kind,count:5,min_size:lo,max_size:hi,default:[5,1,3]}},
 precomputed:{output:{kind:'text',value:'x'}}});
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
async function run(kind,lo,hi){
 const requests=[];
 const fetcher=async(url,o)=>{if(o?.method==='POST')requests.push(JSON.parse(o.body));return {ok:true,json:async()=>declaration(kind,lo,hi).precomputed};};
 const p=api.pilot(doc,'x','item_x',declaration(kind,lo,hi),fetcher,x=>[doc.createTextNode(x)]);
 const boxes=()=>walk(p.box).filter(x=>x.tag==='input'&&x.type==='checkbox');
 return {requests,boxes};
}
(async()=>{
 for (const kind of ['labels','subset']) {
  const {requests,boxes}=await run(kind,3,3);
  assert.equal(boxes().length,5);
  assert.equal(boxes().filter(b=>b.checked).every(b=>b.disabled),true,'a picked label cannot be dropped below the size');
  const two=boxes()[1];assert.equal(two.disabled,false,'at a fixed size an unpicked label stays selectable');
  two.checked=true;two.dispatch('change');await sleep(180);
  assert.equal(requests.length,1);
  assert.deepEqual(requests[0].values.xs,kind==='labels'?[5,1,2]:[1,2,5]);
  assert.equal(boxes().filter(b=>b.checked).length,3,'the size is kept');
 }
 // a range keeps its old behaviour: at the top of the range an unpicked label is disabled
 const {boxes}=await run('labels',1,3);
 assert.equal(boxes()[1].disabled,true);
 console.log('FIXED_SIZE_OK');
})().catch(e=>{console.error(e.message);process.exit(1);});
