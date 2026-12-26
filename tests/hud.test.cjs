const fs = require("node:fs");
const vm = require("node:vm");
const assert = require("node:assert/strict");
const ctx = { atob };
vm.runInNewContext(fs.readFileSync("frontend/hud.js", "utf8"), ctx);
const refs = JSON.parse(fs.readFileSync("frontend/hud-templates.json"));
const pixels = new Uint8Array(960*70*4);
assert.equal(ctx.matchHud(pixels, refs).length, 0);
function paint(ref, x, y, w, h) {
  const image = Buffer.from(ref[3].at(-1), "base64");
  for (let j=0; j<h; j++) for (let i=0; i<w; i++) {
    const offset = (Math.floor(j*19/h)*14 + Math.floor(i*14/w))*4;
    pixels.set(image.subarray(offset, offset+4), ((y+j)*960 + x+i)*4);
  }
}
const team = refs.slice(0,4);
team.forEach((hero, i) => paint(hero, 580+43*i, 5, 35, 48));
paint(refs[5], 200, 6, 36, 49);
assert.deepEqual(Array.from(ctx.matchHud(pixels,refs), x=>x.id), team.map(t=>t[0]));
assert.deepEqual(Array.from(ctx.matchHud(pixels,refs,true), x=>x.id), [refs[5][0]]);
