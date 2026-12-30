# Scene definition

Every visible text is a pair `['中文', 'English']`. Units are metres; y is up; the visitor at yaw 0 looks toward -z.

```js
site({
  title, when,                         // shown at the top
  hour: 10,                            // opening time of day (pick a bright one)
  weather: ['clear','cloudy','rain','fog'],   // also 'snow','sand'
  ground: {mat:'dirt', color:'#c39a68', y:-.12, hill:(x,z)=>0, none:false, size:2600},
  surface: 'sand'|'stone'|'snow'..., deck: 'stone',     // footstep sounds on ground / on built floors
  spawn: [x, z, yaw, floorHint],  pitch: .06,  limit: 320,  shadow: 42,  fog: .0011,
  hills: {r, n, h:[min,max], color, green, snow, seed},
  water: [{w, d, x, z, y, color, sea}],
  model: 'name',                       // optional, from src/models/
  build({B, r, group, terrain, walk}) {},       // make the place with the builder B; r is a seeded random
  plants: [{k, n, c:[x,z], r0, r1} | {k, n, area:[x,z,halfW,halfD]} | {k, at:[[x,z]]}],
          // k: palm tree jungle pine cypress olive blossom grass flower scrub rock
  floor: [['rock', 260, 110, [.08,.45]], ...],  // loose stones / scrub near the start
  crowd: [[cx,cz,rx,rz,perRow,rows]],            // far seated crowd (simple shapes)
  sounds: [['crowd'|'fire'|'sea'|'water', x, y, z]],
  lamps: [[x,z,floorHint]], glow: [[x,z,floorHint]], modern: true,   // lamps: torches, or street lamps if modern
  animals: [{k, n, at:[x,z,radius], s, still}],  // camel horse donkey ox llama goat sheep dog cat elephant
  birds: [{n, at:[x,z], r, h, color}],
  people: [{who, n, at:[x,z,radius] | path:[[x,z]..] | pts:[[x,z]..], act, pose, prop, speed, y}],
  guide: {who, name:[..]},  visitor: 'name shown for your own figure',
  hello: [..], chat: [[..], ..],                 // what people say
  stops: [stop(x, z, [lookX,lookY,lookZ], title, text, evidence, floorHint)],
          // evidence 0 established, 1 likely, 2 debated, 3 rejected
  roles: [carry(...), work(...), seek(...), meet(...)],
  things: [{p:[x,z,floorHint], label, to:[x,z,floorHint], yaw, pitch, say, sound, do(walk){}}],  // lifts, posts
  real: [..],                                    // what is real and what is imagined
})
```

**Roles** (from `sites/util.js`): `carry(name, job, wear, label, item, from, to, done, n)`,
`work(name, job, wear, label, spots, verb, anim, done, sound, prop)`, `seek(name, job, wear, label, spots, done)`,
`meet(name, job, wear, label, n, done)`. `from`, `to` and spots are `[x, z, floorHint?]`. Items: jar, basket, block.
Sounds: knock, chime, gong, horn, blip. A floor hint is the height of the floor you mean (upper floors, decks).

**Building blocks** (`B`; y is the **bottom** of the shape): `box(mat,color,w,h,d,x,y,z,ry)`, `cyl(mat,color,rTop,rBot,h,x,y,z,seg)`,
`cone`, `ball`, `dome`, `lathe(mat,color,[[r,y]..],x,y,z,seg)`, `beam(mat,color,from,to,r)`, `tri`, `quad`, `awning`,
`gable(mat,color,w,d,h,x,y,z,ry)`, `hip`, `stairs(mat,color,w,rise,run,n,x,y,z,ry)`, `ladder`, `stall(x,z,ry,cloth,[{c}|{jar}|{bread}|{bolt}])`,
`jar`, `pot`, `basket`, `pile`, `palm`, `tree`, `cypress`, `reeds`, `crop`, `boat`, `beast`, `cart`.
Materials: plain soft plaster mudbrick brick ashlar poly cobble dirt grass thatch tile wood cloth glass rock marble sandstone sand snow metal asphalt concrete paint (see `PAT` in `kit.js`).
Everything built is solid: you can stand on it and bump into it.

**People.** `who` is a maker `(random) => spec` or a spec. Ready makers in `sites/costumes.js` (egyWorker, greek,
roman, ming, maya, inca, medieval, victorian, worker, citizen, modern, guard, engineer and more; `import * as C`).
`one(C.greek, {female:true})` fixes one person. Spec: female, skin, hair, hairStyle, beard, wear
(kilt loin tunic robe gown dress sarong chiton coat trousers chuba armor), top, bottom, trim, drape, collar, belt,
cloak, sleeves, hat (nemes headcloth cap flatcap hardhat helmet conical straw turban tophat bowler fedora bonnet veil
feathers crown wreath chullo mandarin wingcap pelt), hatColor, period (true for old-style trousers).
Poses: stand sitfloor kneel pray hammer sweep haul carry headload point bow photo row write cheer wave.
