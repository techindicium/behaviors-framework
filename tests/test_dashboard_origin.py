"""Both dashboards say, discreetly, where each part comes from: the program's count or the AI's judgment.

- **count** (`▦`): the rates, the counts and the people, which the program computes from the verdicts;
- **AI judgment** (`✦`): the verdicts, the judge's excerpts and rationales, and the new behaviors (discovery).

The c1 dashboard (`dashboard/c1-behaviors.html`) carries a legend at the top and a mark on each section, rendered
here in node with a minimal DOM (skipped without node): each heading must carry the expected mark, and swapping one
fails. The training dashboard (`platform/people/training_dashboard.py`) only shows counts: every view is `count`, and
the page shows the mark and the legend. The legend texts are in `texts/pt.json` and `texts/en.json`.
Made-up data only.
"""

from __future__ import annotations

import importlib.util
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # the sibling modules, also when run alone with -I
from paths import PEOPLE, ROOT

import test_training_dashboard as ttd  # noqa: E402
import training_dashboard  # noqa: E402

HTML = ROOT / "dashboard" / "c1-behaviors.html"
_spec = importlib.util.spec_from_file_location("dashboard_build_origin", ROOT / "dashboard" / "build.py")
build = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(build)
SYMBOL = {"count": "▦", "ai": "✦"}


def _texts(language: str) -> dict:
    return json.loads((PEOPLE / "texts" / f"{language}.json").read_bytes().decode("utf-8"))


# The page's script with a DOM just big enough for it; `__go` (put inside the script's closure) switches the mode
# and opens each kind of detail. Prints [where, mark class, text] for each mark, per view.
_RENDER = r"""
const fs = require("fs");
const html = fs.readFileSync(process.argv[2], "utf8");
const blocks = {};
for (const name of ["texts", "data"]) {
  const open = '<script type="application/json" id="' + name + '">';
  const s = html.indexOf(open) + open.length;
  blocks[name] = html.slice(s, html.indexOf("</script>", s));
}
const script = html.split("<script>").pop().split("</script>")[0];
function El(tag) { this.tagName = tag; this.children = []; this.attrs = {}; this.listeners = {}; this.style = {};
  this.classList = { add() {}, remove() {}, toggle() {}, contains() { return false; } }; this.textContent = ""; }
El.prototype.appendChild = function (c) { this.children.push(c); return c; };
El.prototype.setAttribute = function (k, v) { this.attrs[k] = v; };
El.prototype.getAttribute = function (k) { return this.attrs[k] == null ? null : this.attrs[k]; };
El.prototype.addEventListener = function (k, f) { this.listeners[k] = f; };
El.prototype.removeChild = function (c) { this.children = this.children.filter(x => x !== c); };
El.prototype.replaceChildren = function () { this.children = [...arguments]; };
El.prototype.scrollIntoView = function () {}; El.prototype.focus = function () {};
El.prototype.querySelector = function () { return null; }; El.prototype.querySelectorAll = function () { return []; };
Object.defineProperty(El.prototype, "firstChild", { get() { return this.children[0] || null; } });
const ids = { texts: { textContent: blocks.texts }, data: { textContent: blocks.data }, app: new El("div") };
global.document = { documentElement: new El("html"), title: "", createElement: t => new El(t),
  createElementNS: (_, t) => new El(t), createTextNode: t => ({ text: String(t) }), getElementById: id => ids[id] || null,
  addEventListener() {}, querySelector() { return null; }, activeElement: null };
global.window = { matchMedia: () => ({ matches: false }), scrollTo() {}, scrollY: 0, addEventListener() {} };
global.requestAnimationFrame = f => f(); global.setTimeout = f => f();
const hook = 'global.__go=function(k){if(k==="mapped"){S.modo="mapeados";S.det=null;render()}' +
  'else if(k==="shadow"){S.modo="shadow";S.det=null;render()}' +
  'else if(k==="beh"){S.modo="mapeados";openDetail({t:"beh",id:Object.keys(CAT)[0]})}' +
  'else if(k==="enc"){S.modo="shadow";openDetail({t:"enc",id:shadows()[0].new_behavior_id})}' +
  'else{S.modo="mapeados";openDetail({t:"area",id:Object.keys(DATA.team_names)[0]})}};';
const cut = script.lastIndexOf("}");
eval(script.slice(0, cut) + hook + script.slice(cut));
function text(e) { return e.text != null ? e.text : (e.textContent || "") + (e.children || []).map(text).join(""); }
function own(e) { return (e.children || []).filter(c => !/\bsrc\b/.test(c.className || "")).map(text).join(""); }
function walk(e, out, where) {
  if (!e || !e.children) return;
  if (/\bsrc\b/.test(e.className || "")) out.push([where, e.className, e.textContent, e.attrs.title || ""]);
  const heading = ["h2", "h3", "li"].includes(e.tagName) || ["eyebrow", "kl", "st", "srcleg"].includes(e.className);
  const here = heading ? own(e) : where;
  if (e.tagName === "li") out.push([here, "li", "", ""]);
  if (e.tagName === "td") out.push([here, "td", text(e), e.attrs.title || ""]);
  if (e.className === "srcleg") out.push(["legend", "srcleg", text(e), ""]);
  e.children.forEach(c => walk(c, out, here));
}
const result = {};
for (const k of ["mapped", "shadow", "beh", "enc", "area"]) { __go(k); const out = []; walk(ids.app, out, ""); result[k] = out; }
process.stdout.write(JSON.stringify(result));
"""


def render_c1(html: str) -> dict:
    """{view: [[where, class, text, title]]} of the page, rendered in node."""
    node = shutil.which("node")
    if not node:
        raise unittest.SkipTest("no node on the machine: the c1 page only renders with it")
    with tempfile.TemporaryDirectory() as d:
        script, page = Path(d) / "render.js", Path(d) / "page.html"
        script.write_bytes(_RENDER.encode("utf-8"))
        page.write_bytes(html.encode("utf-8"))
        r = subprocess.run([node, str(script), str(page)], capture_output=True, timeout=120)
    if r.returncode:
        raise AssertionError(r.stderr.decode("utf-8", "replace"))
    return json.loads(r.stdout.decode("utf-8"))


class Texts(unittest.TestCase):
    def test_both_languages_have_the_marks_with_the_same_symbol(self):
        for language in ("pt", "en"):
            t = _texts(language)
            with self.subTest(language=language):
                for k, symbol in SYMBOL.items():
                    self.assertTrue(t["dashboard"][f"src_{k}"].startswith(symbol + " "))
                    self.assertTrue(t["dashboard"][f"src_{k}_help"])
                    # the module's texts go through the mask's check, which reads a word after a symbol as a name:
                    # there the symbol is a key of its own
                    self.assertEqual(t["texts"][f"training_dashboard.origin.{k}_symbol"], symbol)
                    self.assertEqual(t["texts"][f"training_dashboard.origin.{k}"],
                                     t["dashboard"][f"src_{k}"][len(symbol) + 1:])
                    self.assertTrue(t["texts"][f"training_dashboard.origin.{k}_help"])
                self.assertTrue(t["dashboard"]["src_legend"])
        self.assertNotEqual(_texts("pt")["dashboard"]["src_count"], _texts("en")["dashboard"]["src_count"])


class C1Marks(unittest.TestCase):
    """What each heading of the c1 page carries, in every mode and detail."""

    @classmethod
    def setUpClass(cls):
        cls.html = HTML.read_bytes().decode("utf-8").replace("\r\n", "\n")
        cls.tx = _texts("pt")["dashboard"]
        cls.views = render_c1(cls.html)

    def marks(self, view: str) -> dict:
        """{heading: {kinds}}; the kind comes from the class (`src-count` or `src-ai`)."""
        out: dict = {}
        for where, cls, _, _ in self.views[view]:
            if cls.startswith("src "):
                out.setdefault(where, set()).add(cls.split("src-")[1])
        return out

    def kinds_where(self, view: str, text_key: str, **values) -> set:
        heading = self.tx[text_key]
        for k, v in values.items():
            heading = heading.replace("{" + k + "}", str(v))
        found = [kinds for where, kinds in self.marks(view).items() if where.startswith(heading)]
        self.assertTrue(found, f"{view}: no mark under {heading!r}")
        return set().union(*found)

    def test_the_legend_names_both(self):
        for view in self.views:
            [legend] = [t for w, c, t, _ in self.views[view] if c == "srcleg"]
            for k in SYMBOL:
                self.assertIn(self.tx[f"src_{k}"], legend)
                self.assertIn(self.tx[f"src_{k}_help"], legend)

    def test_the_numbers_are_marked_as_count(self):
        for key in ("kpi_cost", "kpi_tokens", "kpi_price", "kpi_practice", "teams_title", "ranking_title",
                    "insights", "rec_title", "agr_title"):
            with self.subTest(key=key):
                self.assertEqual(self.kinds_where("mapped", key), {"count"})
        self.assertEqual(self.kinds_where("mapped", "map_title", n=10), {"count"})
        self.assertEqual(self.kinds_where("beh", "catalog_behavior", d=""), {"count"})
        self.assertEqual(self.kinds_where("area", "team_view"), {"count"})

    def test_the_agreement_block_shows_the_table_numbers(self):
        """The human × AI agreement: one row per behavior of the last audited month, with the table's numbers as
        they are; with few items, no rate and the reason in the title."""
        data = json.loads(build.read_block(self.html, "data"))["queries"]["12_agreement"]
        rows = [dict(zip(data["columns"], r)) for r in data["rows"]]
        last = max(r["month"] for r in rows)
        rows = [r for r in rows if r["month"] == last]
        # two blocks have a table, in page order: this one (4 cells a row), then the actions (7 cells a row)
        every = [(t, title) for _, c, t, title in self.views["mapped"] if c == "td"]
        cells = every[:4 * len(rows)]
        self.assertEqual(len(every), 4 * len(rows) + 7 * len(self.actions()))
        self.assertEqual(sorted(str(r["items_audited"]) for r in rows),
                         sorted(cells[i + 1][0] for i in range(0, len(cells), 4)))
        pcts = [cells[i + 2] for i in range(0, len(cells), 4)]
        self.assertEqual(sorted(t for t, _ in pcts),
                         sorted(self.tx["agr_few"] if r["agreement_pct"] is None else f"{r['agreement_pct']}%"
                                for r in rows))
        few = [title for t, title in pcts if t == self.tx["agr_few"]]
        self.assertTrue(few)
        self.assertTrue(all(title == self.tx["agr_few_help"] for title in few))

    def actions(self) -> list[dict]:
        """The demo's actions up to the dashboard's last month (the mapped view shows the last one)."""
        data = json.loads(build.read_block(self.html, "data"))["queries"]
        rows = [dict(zip(data["13_action_effect"]["columns"], r)) for r in data["13_action_effect"]["rows"]]
        return [r for r in rows if r["action_date"] <= build.MONTHS[-1].isoformat()]

    def test_the_actions_block_shows_the_effect_only_when_measured(self):
        """Actions and effect: the effect of a measured action as the table has it, with its sign; the others with
        their status and its help, and no number."""
        acts = self.actions()
        self.assertEqual({r["status"] for r in acts}, {"measured", "waiting", "too_little_to_conclude"})
        every = [(t, title) for _, c, t, title in self.views["mapped"] if c == "td"]
        cells = every[len(every) - 7 * len(acts):]
        effects = sorted(cells[i + 6] for i in range(0, len(cells), 7))
        expected = sorted(((("+" if r["effect"] > 0 else "") + f"{r['effect']} p.p."), "") if r["status"] == "measured"
                          else (self.tx["act_status_" + r["status"]], self.tx["act_status_" + r["status"] + "_help"])
                          for r in acts)
        self.assertEqual(effects, expected)
        self.assertEqual(self.kinds_where("mapped", "act_title"), {"count"})

    def test_the_ai_judgment_is_marked_as_ai(self):
        self.assertEqual(self.kinds_where("beh", "examples"), {"ai"})  # the judge's verdict, excerpt and rationale
        self.assertEqual(self.kinds_where("shadow", "ranking_shadow_title"), {"ai"})
        self.assertEqual(self.kinds_where("shadow", "alerts_title"), {"ai"})
        self.assertEqual(self.kinds_where("enc", "shadow_behavior"), {"ai"})
        self.assertEqual(self.kinds_where("enc", "example"), {"ai"})
        prefix = self.tx["map_shadow_title"].split("{n}")[0]
        shadow_map = [k for w, k in self.marks("shadow").items() if w.startswith(prefix)]
        self.assertEqual(shadow_map, [{"ai"}])

    def ai_items(self, views: dict) -> list[tuple[str, str, bool]]:
        """(view, item text, has the AI mark) of each list item that names a new behavior or the discovery's alerts:
        the insights and the "What to do now" lines that come from the AI's judgment."""
        data = json.loads(build.read_block(self.html, "data"))["queries"]["06_shadow"]
        titles = [dict(zip(data["columns"], r))["title"] for r in data["rows"]]
        signs = [t for t in titles if t] + [self.tx["ins_alert_title"], self.tx["rec_alert"].split("{")[0],
                                             self.tx["rec_alert_company"].split("{")[0]]
        out = []
        for view, rows in views.items():
            items = {w for w, c, _, _ in rows if c == "li"}
            marked = {w for w, c, _, _ in rows if c == "src src-ai"}
            out += [(view, w, w in marked) for w in sorted(items) if any(s and s in w for s in signs)]
        return out

    def test_list_items_from_the_discovery_carry_the_ai_mark(self):
        items = self.ai_items(self.views)
        self.assertGreaterEqual(len({w for _, w, _ in items}), 3, items)  # the insight, the alert and a recommendation
        self.assertEqual([i for i in items if not i[2]], [])

    def test_a_list_item_without_its_ai_mark_fails(self):
        for before, after in ((',T("ins_alert",{n:al}),"ai"]);', ',T("ins_alert",{n:al})]);'),
                              ('{n:fmt(top.sampled_occurrences)}),"ai"]);', '{n:fmt(top.sampled_occurrences)})]);'),
                              ('/^rec_(alert|shadow)/.test(r[0])?"ai":null', 'null')):
            with self.subTest(after=after):
                broken = self.html.replace(before, after)
                self.assertNotEqual(broken, self.html)
                self.assertTrue([i for i in self.ai_items(render_c1(broken)) if not i[2]])

    def test_the_short_mark_is_the_symbol_with_the_text_in_the_title(self):
        for view in self.views.values():
            for _, cls, text, title in view:
                if cls.startswith("src "):
                    kind = cls.split("src-")[1]
                    self.assertIn(text, (SYMBOL[kind], self.tx[f"src_{kind}"]))
                    self.assertEqual(title, self.tx[f"src_{kind}_help"])

    def test_a_swapped_mark_fails(self):
        """The check reads the page: the same page with the examples marked as a count is caught."""
        swapped = self.html.replace('T("examples"),srcTag("ai")', 'T("examples"),srcTag("count")')
        self.assertNotEqual(swapped, self.html)
        views = render_c1(swapped)
        kinds = {c.split("src-")[1] for w, c, _, _ in views["beh"]
                 if c.startswith("src ") and w.startswith(self.tx["examples"])}
        self.assertEqual(kinds, {"count"})


class TrainingDashboard(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = training_dashboard.build(ttd.tables_with_other_teams(), ttd.CAT_MEASURED, {}, ttd.MONTH)
        cls.template = training_dashboard.TEMPLATE.read_bytes().decode("utf-8")

    def test_every_view_is_a_count_and_the_legend_has_both(self):
        self.assertEqual({v["origin"] for v in self.d["views"]}, {"count"})
        self.assertEqual(set(self.d["origins"]), set(SYMBOL))
        for k, symbol in SYMBOL.items():
            for language in ("pt", "en"):
                self.assertEqual(self.d["origins"][k]["symbol"][language], symbol)
                self.assertTrue(self.d["origins"][k]["label"][language])
                self.assertTrue(self.d["origins"][k]["help"][language])

    def test_no_ai_text_in_a_view(self):
        """A view marked `count` carries no judge text: neither the excerpt nor the rationale."""
        self.assertEqual({"evidence", "rationale", "literal_excerpt", "finding"} & ttd.keys(self.d), set())

    def test_the_page_shows_the_mark_and_the_legend(self):
        self.assertIn("data.origins[v.origin]", self.template)
        self.assertIn('id="origins"', self.template)
        page = training_dashboard.page(self.d)
        self.assertIn(json.dumps(self.d["origins"]["ai"]["label"]["pt"], ensure_ascii=False)[1:-1], page)


if __name__ == "__main__":
    unittest.main()
