/* A complete small scene to copy: an imagined market square. Every visible text is [中文, English]. */
import {stop, carry, meet, one, site} from './util.js';
import * as C from './costumes.js';

export default {
  market: site({
    title: ['集市广场', 'Market square'], when: ['想象的场景', 'An imagined place'],
    hour: 10, surface: 'stone', deck: 'stone',
    ground: {mat: 'ashlar', color: '#c8b48e', y: -.12},
    spawn: [0, 24, 0], limit: 90, shadow: 40,
    hills: {r: 300, n: 14, h: [18, 50], color: '#8a9a5a', green: '#5a7040', seed: 4},
    water: [{w: 7, d: 7, x: 0, z: -2, y: .5}],
    plants: [{k: 'olive', n: 10, c: [0, 0], r0: 32, r1: 55}],
    build({B, r}) {
      /* fountain basin around the water */
      for (const s of [-1, 1]) { B.box('marble', '#e4dcc8', 8, .7, .6, 0, -.1, -2 + s * 3.8); B.box('marble', '#e4dcc8', .6, .7, 7, s * 3.8, -.1, -2); }
      /* a ring of houses with tiled roofs */
      for (let i = 0; i < 14; i++) {
        const a = i / 14 * Math.PI * 2 + .22, x = Math.sin(a) * 27, z = Math.cos(a) * 27 - 2;
        if (z > 18 && Math.abs(x) < 9) continue;                         /* leave the way in open */
        const h = r.range(3.4, 5.2);
        B.box('plaster', r.pick(['#e8c89a', '#d8a070', '#e4dac2', '#c98a5a']), 7, h, 5, x, -.1, z, a);
        B.gable('tile', '#b8583a', 7, 5, 1.6, x, h - .1, z, a, .4);
        B.box('wood', '#5a3a22', 1.2, 2.2, .14, x - Math.sin(a) * 2.52, -.1, z - Math.cos(a) * 2.52, a);
      }
      B.stall(-9, 6, .5, '#a8432b', [{c: '#7d9a3f'}, {c: '#d5a437'}, {c: '#a8432b'}]); B.stall(9, 5, -.5, '#2f6a8a', [{jar: '#b5653a'}, {jar: '#a8603a'}]); B.stall(-10, -9, 2.4, '#d9a53c', [{bread: '#c99a58'}, {bread: '#b98a48'}]);
      for (const [x, z] of [[11, -8], [12.2, -7], [11.4, -6.2]]) B.jar('#a8603a', x, -.1, z, 1.6);
    },
    sounds: [['crowd', -9, 1, 6]],
    hello: ['早上好！', 'Good morning!'],
    chat: [['今天的无花果很甜。', 'The figs are sweet today.'], ['喷泉的水是从山上引来的。', 'The fountain water comes down from the hills.'], ['走一圈看看吧。', 'Take a walk round.']],
    guide: {who: one(C.greek, {female: true}), name: ['向导小禾（虚构）', 'Xiaohe the guide (imagined)']},
    people: [{who: C.greek, n: 9, at: [0, 3, 16]}, {who: C.greek, n: 3, path: [[-14, 12], [14, 12], [14, -14], [-14, -14]]}, {who: C.greek, n: 2, pts: [[-10, 7], [10, 6]], act: 'idle'}],
    animals: [{k: 'dog', n: 2, at: [6, 10, 6]}],
    birds: [{n: 12, at: [0, 0], r: 30, h: 18, color: '#f0f0f0'}],
    stops: [
      stop(0, 9, [0, 1, -2], ['喷泉', 'The fountain'], ['广场中央的水池，人们在这里打水。', 'People draw water from the pool in the middle.'], 1),
      stop(-9, 10, [-9, 1.5, 6], ['水果摊', 'The fruit stall'], ['摊主把货摆在布篷下遮阳。', 'Goods sit under a cloth awning, out of the sun.'], 1),
    ],
    roles: [
      carry(['送水人', 'Water bearer'], ['把泉水送到摊位。', 'Take fountain water to the stalls.'], one(C.greek, {female: false}), ['送到', 'Delivered'], 'jar', [0, 4.5], [-9, 8.5], ['摊主们解渴了！', 'The sellers have water!']),
      meet(['新来的客人', 'Newcomer'], ['和四个人打招呼。', 'Greet four people.'], one(C.greek), ['认识', 'Met'], 4, ['大家都认识你了！', 'Everyone knows you now!']),
    ],
    real: ['这是一个虚构的示范场景。', 'This is an imagined demonstration scene.'],
  }),
};
