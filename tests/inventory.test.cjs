const fs = require("node:fs");
const vm = require("node:vm");
const assert = require("node:assert/strict");
const ctx = {};
vm.runInNewContext(fs.readFileSync("frontend/inventory.js", "utf8"), ctx);
const templates = require("../frontend/item-templates.json").map(([key,name,raw]) => ({
  key, name, vector:ctx.itemVector(Buffer.from(raw,"base64"),3)
}));
assert.ok(templates.length > 150);
assert.equal(ctx.identifyItem([ctx.itemVector(new Uint8Array(432),3)],templates),null);
for (const name of ["Swift Striker","Improved Spirit","Metal Skin","Toxic Bullets"]) {
  const ref = templates.find(t => t.name === name);
  assert.equal(ctx.identifyItem([ref.vector],templates).name,name);
  assert.equal(ctx.identifyItem([ref.vector],[ref,ref]),null);
}
