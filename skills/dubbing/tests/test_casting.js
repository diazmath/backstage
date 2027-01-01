// Run with node --test tests/test_casting.js. No browser or user data needed.
const { test } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const shared = fs.readFileSync(path.join(__dirname, "../assets/studio/commun.js"), "utf8");
const { tirerAuSort, partParole } = vm.runInNewContext(shared + "\n({tirerAuSort, partParole})",
  { window: {}, document: { addEventListener() {} }, location: { pathname: "/" } });

function scene(ids) {
  return {
    personnages: [...new Set(ids)].map(id => ({ id })),
    repliques: [...ids].map((perso, start) => ({ perso, start, end: start + 1 })),
  };
}

test("alternate characters in scene order, even when some roles recur", () => {
  for (let i = 0; i < 25; i++) {
    const projet = scene("ABABCDCDAB");
    projet.repliques.reverse();
    tirerAuSort(projet, ["1", "2"]);
    const [a, b, c, d] = projet.personnages.map(p => p.doubleur);
    assert.ok(a && b && c && d);
    assert.equal(a, c);
    assert.equal(b, d);
    assert.notEqual(a, b);
  }
});

test("fill a vacancy without changing the existing cast", () => {
  const projet = scene("ACB");
  const [a, c, b] = projet.personnages;
  a.doubleur = "1";
  b.doubleur = "2";
  tirerAuSort(projet, ["1", "2", "3"], [c]);
  assert.deepEqual([a.doubleur, b.doubleur, c.doubleur], ["1", "2", "3"]);
});

test("unavoidable conflicts and solo dubbing keep every role", () => {
  for (const team of [["1", "2"], ["1"]]) {
    const projet = scene("AABCA");
    tirerAuSort(projet, team);
    assert.equal(new Set(projet.personnages.map(p => p.doubleur)).size, team.length);
  }
});

test("percentages measure dialogue duration and ignore the gaps", () => {
  const projet = scene("AB");
  projet.repliques[1] = { perso: "B", start: 60, end: 63 };
  assert.equal(partParole(projet, [projet.repliques[0]]), "25%");
  assert.equal(partParole(projet, [projet.repliques[1]]), "75%");
  assert.equal(partParole(scene(""), []), "0%");
});
