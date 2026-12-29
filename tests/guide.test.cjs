const assert=require("node:assert/strict");
const fs=require("node:fs");
const heroes=require("../frontend/abilities/matchups.json");
const records=require("../frontend/abilities/records.json");
const kits=require("../frontend/abilities/kits.json");
const templates=require("../frontend/item-templates.json");
const all=Object.values(records);
assert.equal(all.length,851);
assert.equal(new Set(all.map(x=>x.code)).size,851);
assert.equal(all.filter(x=>x.group==="ability").length,437);
assert.equal(all.filter(x=>x.group==="weapon").length,95);
assert.equal(Object.keys(heroes).length,44);
for(const [id,hero] of Object.entries(heroes)) {
  assert.deepEqual(hero.kit.map(k=>records[k].name),kits[id]);
  assert.equal(hero.kit.length,4);
  for(const k of hero.kit) assert.ok(records[k].effect);
  assert.equal(hero.plan.length,3);
  hero.plan.forEach(([key,tip],index)=>{
    const item=records[key];
    assert.equal(item.group,"shop");
    assert.ok([[800,1600],[3200],[6400]][index].includes(item.cost));
    assert.ok(tip.length>15);
    assert.ok(fs.existsSync("frontend/shop/"+key+".webp"));
  });
}
const scannable=all.filter(x=>x.group==="shop");
assert.deepEqual(new Set(scannable.map(x=>x.code)),new Set(templates.map(x=>x[0])));
for(const item of scannable) {
  assert.ok(item.effect || item.stats);
  const [key,tip]=item.response;
  if(key) assert.equal(records[key].group,"shop");
  assert.ok(tip.length>15);
}
