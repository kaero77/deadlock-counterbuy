const fs = require("node:fs");
const vm = require("node:vm");
const assert = require("node:assert/strict");
const ctx = {atob};
for (const f of ["hud", "inventory"]) vm.runInNewContext(fs.readFileSync("frontend/"+f+".js","utf8"),ctx);
const refs = require("../frontend/hud-templates.json");
const icons = require("../frontend/item-templates.json");
const templates = icons.map(([key,name,raw]) => ({
  key,name,vector:ctx.itemVector(Buffer.from(raw,"base64"),3)
}));
const frame = new Uint8Array(1920*576*4);
assert.equal(ctx.readScoreboard(frame,refs,templates,false).length,0);
function draw(encoded,w,h,x,y,size,height,channels) {
  const src=Buffer.from(encoded,"base64");
  for(let j=0;j<height;j++) for(let i=0;i<size;i++) {
    const p=(Math.floor(j*h/height)*w+Math.floor(i*w/size))*channels;
    const d=((y+j)*1920+x+i)*4;
    for(let c=0;c<3;c++) frame[d+c]=src[p+2-c];
  }
}
const pitch=88.75;
for (const slot of [0,2,5]) {
  const x=Math.round(1106+pitch*slot-31);
  draw(refs[slot][3].at(-1),14,19,x,2,62,84,4);
}
const icon=icons.find(t=>t[1]==="Metal Skin");
draw(icon[2],12,12,1253,334,26,26,3);
const result=ctx.readScoreboard(frame,refs,templates,false);
assert.deepEqual(Array.from(result,h=>h.hero),[refs[0][0],refs[2][0],refs[5][0]]);
assert.deepEqual(Array.from(result[1].items),[icon[0]]);
assert.equal(result[0].items.length+result[2].items.length,0);
assert.equal(ctx.readScoreboard(frame,refs,templates,true).length,0);

assert.throws(()=>ctx.readScoreboard(frame.subarray(1),refs,templates,false));
const policy = require("../src-tauri/tauri.conf.json").app.security.csp;
assert.match(policy,/connect-src [^;]*'self'/);

// Every slot is visited, including the final row in the outermost column.
frame.fill(0);
for(let slot=0;slot<6;slot++) for(let j=0;j<12;j++) {
  const x=Math.round(1106+slot*pitch+(j%2?17.6:-17.6)-13);
  const y=Math.round(346.6+Math.floor(j/2)*35.2-13);
  draw(icons[slot*12+j][2],12,12,x,y,26,26,3);
}
const full=ctx.readScoreboard(frame,refs,templates,false);
assert.equal(full.length,6);
for(const card of full) {
  assert.deepEqual(Array.from(card.items),icons.slice((card.slot-1)*12,card.slot*12).map(t=>t[0]));
}

// A dimmed Shiv behind a red countdown must retain his fourth slot.
frame.fill(0);
const shiv=refs.find(t=>t[2]==="Shiv");
const center=1372;
draw(shiv[3].at(-1),14,19,center-32,0,64,87,4);
for(let y=0;y<88;y++) for(let x=center-32;x<center+32;x++) {
  const index=(y*1920+x)*4;
  const gray=(frame[index]+2*frame[index+1]+frame[index+2])/8;
  frame[index]=frame[index+1]=frame[index+2]=gray;
  if(y>=49 && y<68 && Math.abs(x-center)<7) frame.set([0,45,255,255],index);
}
const countdown=ctx.readScoreboard(frame,refs,templates,false);
assert.deepEqual(Array.from(countdown,c=>[c.slot,c.hero]),[[4,19]]);

const kits=require("../frontend/abilities/kits.json");
assert.deepEqual(kits,require("../backend/live_ids.json").kits);
for(const [id,names] of Object.entries(kits)) {
  names.forEach((name,i)=>{
    const data=fs.readFileSync(`frontend/abilities/${id}-${i}.webp`);
    assert.equal(data.toString("ascii",8,12),"WEBP",name);
  });
}

assert.throws(()=>ctx.scanTeams(frame,refs,templates,true,9999), /locate your hero/);
for(let y=60;y<=72;y++) for(let i=0;i<44;i++) {
  frame.set([0,130,210,255],(y*1920+880+i)*4);
  frame.set([210,120,60,255],(y*1920+998+i)*4);
}
const auto=ctx.scanTeams(frame,refs,templates,false,19);
assert.equal(auto.mine.hero,19);
assert.equal(auto.side,"left");
assert.equal(auto.team,0);
assert.equal(ctx.scanTeams(frame,refs,templates,false,0).team,1);

// Calico shares portrait art with an internal test hero. Only the playable
// hero should compete for this slot. The other columns are empty.
frame.fill(0);
const calico=refs.find(t=>t[2]==="Calico");
draw(calico[3].at(-1),14,19,1340,0,64,87,4);
const melee=icons.find(t=>t[1]==="Melee Lifesteal");
draw(melee[2],12,12,1340,336,27,27,3);
const sparse=ctx.readScoreboard(frame,refs,templates,false);
assert.deepEqual(Array.from(sparse,c=>[c.slot,c.hero,...c.items]),[[4,calico[0],melee[0]]]);

// Exercise every playable hero, including those dimmed by real HUD effects
// in the separate screenshot checks. Here the portraits are unobstructed.
const roster=require("../frontend/abilities/matchups.json");
const pool=refs.filter(t=>roster[t[0]]);
assert.equal(pool.length,Object.keys(roster).length);
for(let n=0;n<pool.length;n+=6) {
  frame.fill(0);
  const chunk=pool.slice(n,n+6);
  chunk.forEach((t,i)=>draw(t[3].at(-1),14,19,1106+88*i-31,2,62,84,4));
  const cards=ctx.readScoreboard(frame,pool,templates,false);
  assert.deepEqual(Array.from(cards,c=>c.hero),chunk.map(t=>t[0]));
}

// A wrapped name can shift just one hero's entire grid down four pixels.
frame.fill(0);
for(let i=0;i<8;i++) draw(icons[i][2],12,12,Math.round(1106+(i%2?17.6:-17.6)-13.5),
  340+35*Math.floor(i/2),27,27,3);
assert.equal(ctx.gridOffset(frame,1106),4);
assert.deepEqual(Array.from(ctx.tabInventory(frame,1106,templates)),icons.slice(0,8).map(t=>t[0]));

// Both columns can shift together after HUD rescaling.
frame.fill(0);
for(let i=0;i<8;i++) draw(icons[i][2],12,12,Math.round(1106+(i%2?17.6:-17.6)-13.5)+4,
  336+35*Math.floor(i/2),27,27,3);
assert.equal(ctx.horizontalOffset(frame,1106,0),4);
assert.deepEqual(Array.from(ctx.tabInventory(frame,1106,templates)),icons.slice(0,8).map(t=>t[0]));

// Event pairs that share identical artwork must not resolve by array order.
const allIcons=icons.concat(require("../frontend/event-templates.json"));
const unique=allIcons.filter(t=>allIcons.filter(u=>u[2]===t[2]).length===1);
assert.equal(unique.length,238);
const allTemplates=allIcons.map(([key,name,raw])=>({
  key,name,vector:ctx.itemVector(Buffer.from(raw,"base64"),3)
}));
for(let start=0;start<allIcons.length;start+=12) {
  frame.fill(0);
  const batch=allIcons.slice(start,start+12);
  batch.forEach((t,i)=>draw(t[2],12,12,Math.round(1106+(i%2?17.6:-17.6)-13.5),
    336+35*Math.floor(i/2),27,27,3));
  assert.deepEqual(Array.from(ctx.tabInventory(frame,1106,allTemplates)),
    batch.filter(t=>unique.includes(t)).map(t=>t[0]));
}

const inventory=["a","b","c","d"];
const owner={hero:7,items:inventory};
assert.equal(ctx.inferOwner([owner,{hero:8,items:["a","d"]}],inventory),7);
assert.throws(()=>ctx.inferOwner([owner],["a","b","b"]),/verify your team/);
assert.throws(()=>ctx.inferOwner([owner,{hero:8,items:["a","b","c"]}],inventory),/verify your team/);
assert.throws(()=>ctx.inferOwner([{...owner,hero:0}],inventory),/verify your team/);
assert.throws(()=>ctx.inferOwner([owner],[...inventory,"e","f"]),/verify your team/);

// Portraits alone are visible during ordinary play. Require the ability row.
frame.fill(0);
assert.equal(ctx.scoreboardVisible(frame),false);
for(const x of [-28,-9,9,28]) for(const y of [309,319])
  frame[(y*1920+1106+x)*4+1]=148;
assert.equal(ctx.scoreboardVisible(frame),true);
frame.fill(120);
assert.equal(ctx.scoreboardVisible(frame),false);
assert.throws(()=>ctx.inferOwner([{...owner,review:inventory.slice(0,3)}],inventory),/verify your team/);
