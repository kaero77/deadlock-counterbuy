import json,re,html,sys
from pathlib import Path
heroes,items=[json.loads(Path(f).read_text("utf8")) for f in sys.argv[1:]]
root=Path("frontend/abilities")
sys.path.insert(0,str(Path.cwd()))
from backend.patches import fingerprint
templates=json.loads(Path("frontend/item-templates.json").read_text("utf8"))
codes={x["class_name"]:x for x in items}
shop={x["name"]:x for x in items if x.get("shopable")}
kits=json.loads((root/"kits.json").read_text("utf8"))
plans={}
for line in (Path(__file__).with_name("matchups.txt")).read_text("utf8").splitlines():
    key,*pairs=line.split("|")
    assert len(pairs)==6
    plans[key]=[]
    for n in range(3):
        pick=shop[pairs[2*n]]
        assert pick["cost"] in ((800,1600),(3200,),(6400,))[n]
        plans[key].append([pick["id"],pairs[2*n+1]])
playable={str(h["id"]):h for h in heroes if h["player_selectable"] and not h["disabled"]}
assert set(playable)==set(plans)
roster={}
for key,h in playable.items():
    kit=[codes[h["items"][f"signature{j}"]] for j in range(1,5)]
    assert [x["name"] for x in kit]==kits[key]
    roster[key]=dict(name=h["name"],kit=[x["id"] for x in kit],plan=plans[key])
def clean(s):
    s=re.sub(r"<svg\b.*?</svg>"," ",s,flags=re.S|re.I)
    s=re.sub(r"<br\s*/?>"," ",s)
    return " ".join(html.unescape(re.sub("<[^>]*>","",s)).split())
extra={"Rake":"An umbrella strike punishes missing health and heals Mina on kills.",
       "Boot Kick":"Silver rushes forward, kicks the first enemy and rebounds.",
       "Develop Queen":"Watch the marked tiles for stuns and the low-health checkmate.",
       "Borrowed Decree":"A destructible gravestone keeps spawning ghouls until stopped."}
tips={}
for line in Path(__file__).with_name("item-responses.txt").read_text("utf8").splitlines():
    names,pick,tip=line.split("|")
    for name in names.split(";"):
        key=shop[name]["class_name"]
        assert key not in tips
        tips[key]=[shop[pick]["id"] if pick else None,tip]
assert set(tips)=={x[0] for x in templates}
records={}
for x in items:
    code=x["class_name"]
    d=x.get("description") or {}
    desc=" ".join(clean(d[k]) for k in ("desc","desc2","passive","active") if d.get(k))
    name=x["name"] or code
    if name==code:
        name=re.sub(r"^(citadel_)?(upgrade|ability|weapon)_","",code).replace("_"," ").title()
    record=dict(name=name,code=code,group=x["type"])
    if x["type"]=="upgrade":
        record["group"]="shop" if code in tips else "special" if x.get("shopable") else "inactive"
        stats={re.sub(r"(?<=[a-z])(?=[A-Z])"," ",k):v["value"]
               for k,v in (x.get("properties") or {}).items()
               if v.get("value") not in (None,"0","","0.0","0m")
               and not k.startswith("Ability") and k!="ChannelMoveSpeed"}
        if stats:
            record["stats"]=stats
        if code in tips:
            record["response"]=tips[code]
        if x.get("shopable") and x.get("cost")!=9999:
            record["cost"]=x["cost"]
        if x.get("item_slot_type"):
            record["slot"]=x["item_slot_type"]
    if x["type"]=="ability" and not x.get("heroes"):
        for key,h in playable.items():
            if h["class_name"].removeprefix("hero_")+"_" in code and not code.startswith("ability_melee"):
                record["related"]=int(key)
                break
    if x.get("heroes"):
        record["heroes"]=x["heroes"]
    if desc or d.get("quip") or name in extra:
        record["effect"]=desc or clean(d.get("quip") or extra[name])
    records[x["id"]]=record
assert len(records)==len(items)
for h in roster.values():
    assert all(records[k].get("effect") for k in h["kit"])
for file,data in [("matchups",roster),("records",records)]:
    (root/(file+".json")).write_text(json.dumps(data,ensure_ascii=False,indent=1)+"\n","utf8")
(root/"fingerprints.json").write_text(json.dumps({x["id"]:fingerprint(x) for x in items},indent=1)+"\n","utf8")
