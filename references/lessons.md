# Faults already met, and the fix

**People**
- People built from simple shapes look fake and were rejected. Use the rigged library models; keep simple shapes only for
  far seated crowds and, if you must, statues. Say so when you report.
- Swapping heads left a patch at the collar: cut both meshes on one plane at the neck.
- Skin tint sampled at the neck failed on some faces: take the median of face and hands.
- Collars, drapes and sashes built into the body mesh look jagged and poke through: make them separate lofted bands.
- Neighbours with the same face read as clones: rotate faces, vary skin, hair, height and clothes.
- Sliding feet: match the walk cycle's speed to the movement speed. Cross-fade between motions so nothing pops.
- A carry pose or prop code must not assume a particular skeleton exists (guard it).
- Children are the least convincing; the starter skips `child` specs. If you add them, keep them fully dressed.

**Places**
- Start point, tour stop or job spot inside a rock, pool or stair: check.mjs reports it; move it or give a floor hint.
- Upper floors and decks need the floor hint, or you land on the ground below.
- Mornings and evenings look muddy on phones: open at a brighter hour.
- Far hills look faceted and flat: more segments, a second colour for vegetation.
- A dome or roof can float if its drum is missing: look at every landmark from the ground.

**Page**
- Elements with `display:grid/flex` ignore the `hidden` attribute: keep `[hidden]{display:none!important}`.
- iPhone Safari has no element full screen: the engine also pins the view with CSS. Keep both.
- Keep the bottom-right corner free of buttons (host toolbars sit there).
- Service workers don't run inside a claude.ai artifact; the build skips registration there.

**Testing and speed**
- Run at most about 12 scenes per browser run; 37 in one crashed it.
- Merge geometry by material and use instancing. About 130 draw calls and 2 million triangles was the upper end seen.
- A headless browser has no real GPU: frame rate and heat can only be judged on a phone. Say it was not tried.
- A "role unfinished" in a test can be timing: call the engine's `nearAction()` directly before blaming the scene.
