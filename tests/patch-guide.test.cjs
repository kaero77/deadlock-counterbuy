const vm=require("node:vm");
const fs=require("node:fs");
const assert=require("node:assert/strict");
const ctx={document:{addEventListener(){}},esc:String,portrait:()=>"",shopIcon:()=>""};
vm.runInNewContext(fs.readFileSync("frontend/abilities/guide.js","utf8"),ctx);
const heroes=require("../frontend/abilities/matchups.json");
const records=require("../frontend/abilities/records.json");
const shiv=heroes["19"];
const [[early],[mid]]=shiv.plan;
const skill=shiv.kit[0];
ctx.mergeGuidePatch(heroes,records,{
  removed:[early],retired:["1"],affected:[],
  heroes:{19:{name:"Shiv",kit:shiv.kit}},
  records:{[mid]:{name:"Updated",code:records[mid].code,group:"special",cost:5000}}
});
const markup=ctx.heroGuide(19,heroes[19],records,[]);
assert.equal(markup.match(/Patch review pending/g).length,2);
assert.equal(records[mid].cost,5000);
assert.equal(heroes[1],undefined);
assert.equal(records[early],undefined);
assert.ok(markup.includes(records[skill].name));
