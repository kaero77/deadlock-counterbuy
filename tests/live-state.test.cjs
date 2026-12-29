const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const context = {TextEncoder};
vm.runInNewContext(fs.readFileSync("frontend/live-state.js", "utf8"), context);

const field = {value: "", dataset: {}};
context.syncMatchField(field, {match_id: 111}, false);
assert.equal(field.value, "111");
field.value = "222";
context.syncMatchField(field, {match_id: 333}, true);
assert.equal(field.value, "222");
field.dataset.editing = "1";
context.syncMatchField(field, {match_id: 333}, false);
assert.equal(field.value, "222");
delete field.dataset.editing;
context.syncMatchField(field, {match_id: 333, stale: true}, false);
assert.equal(field.value, "222");

const log = context.createStatLog(111);
const player = {account_id: 12345, player_name: "Private", hero_id: 3, kills: 0, active_items: []};
assert.ok(log.append([player]));
assert.ok(log.append([player]));
assert.equal(log.lines.length, 1);
assert.doesNotMatch(log.lines[0], /account_id|player_name|Private/);
log.append([{...player, kills: 1, active_items: [{name:"Rapid Recharge"}]}]);
assert.deepEqual(JSON.parse(log.lines[1]).changes, [{slot:1, kills:1, items:["Rapid Recharge"]}]);
log.append([{...player, kills: 1}]);
assert.deepEqual(JSON.parse(log.lines[2]).changes, [{slot:1, items:[]}]);
assert.equal(context.createStatLog(1, 1).append([player]), false);

context.syncMatchField(field, {match_id: 456, local_log:true, stale:true}, false);
assert.equal(field.value, "456");

const goal={cost:3200,name:"Goal",class_name:"a",reasons:[{hero:"Shiv",ability:"Bloodletting"}]};
const other={cost:800,name:"Other",class_name:"b"};
const local={connection_status:"local_game",analysis:{coach:{options:{early:[goal,other]}}},prices:[other]};
assert.equal(context.purchasePlan(local,"early",800).now,other);
assert.equal(context.purchasePlan(local,"early",800).save,2400);
assert.equal(context.purchasePlan(local,"early",3200).detail,"Shiv · Bloodletting");
assert.equal(context.purchasePlan(local,"early",0).save,3200);
assert.equal(context.purchasePlan(local,"early",null).primary,goal);
assert.equal(context.purchasePlan(local,"late",800).primary,other);
assert.equal(context.purchasePlan({...local,stale:true},"early",800).primary,undefined);

const packed={...local,local_context:{owned:Array(12).fill("item")}};
assert.equal(context.purchasePlan(packed,"early",9999).needsSlot,true);
assert.equal(context.purchasePlan(packed,"early",9999).now,undefined);
const upgrade={...other,credit:800};
const withUpgrade={...packed,prices:[upgrade]};
assert.equal(context.purchasePlan(withUpgrade,"early",800).now,upgrade);
assert.equal(context.purchasePlan(withUpgrade,"early",700).save,100);
assert.equal(context.purchasePlan(withUpgrade,"early",700).needsSlot,false);
