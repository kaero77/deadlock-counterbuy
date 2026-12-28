const fs = require("node:fs");
const vm = require("node:vm");
const assert = require("node:assert/strict");
const context = {document:{addEventListener(){}}};
vm.runInNewContext(fs.readFileSync("frontend/shop/icons.js","utf8")+";this.icon=shopIcon;",context);
const catalog=require("../backend/live_ids.json").items;
const rows=require("../frontend/item-templates.json").concat(require("../frontend/event-templates.json"));
const unique=new Set();
for(const [key,name] of rows) {
  const id=Object.keys(catalog).find(id=>catalog[id][0]===key);
  assert.ok(id,name);
  const byName=context.icon({name});
  assert.equal(byName,context.icon({class_name:key}));
  assert.equal(byName,context.icon({item_id:Number(id)}));
  assert.ok(byName.includes('src="shop/'+id+'.webp"'));
  const data=fs.readFileSync("frontend/shop/"+id+".webp");
  assert.equal(data.toString("ascii",8,12),"WEBP");
  unique.add(id);
}
assert.equal(unique.size,242);
assert.equal(context.icon({name:"<unknown>"}),"");
assert.equal(context.icon({class_name:"../private"}),"");
