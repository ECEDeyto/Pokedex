"""Test cases for the Pokedex Hub web app. They run in a real Chromium browser (Playwright).

PokeAPI is replaced by a stand-in (page.route) that answers like pokeapi.co, so the tests need no internet.
Run from the pokedex_web folder:   python3 -m unittest tests.test_pwa -v
"""
import copy
import functools
import http.server
import json
import os
import threading
import unittest
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIXTURES = json.load(open(os.path.join(ROOT, "tests", "fixtures.json")))["pokemon"]
CORS = {"access-control-allow-origin": "*", "content-type": "application/json"}
PORT = None
SERVER = None
PW = None
BROWSER = None


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def setUpModule():
    global PORT, SERVER, PW, BROWSER
    handler = functools.partial(Quiet, directory=ROOT)
    SERVER = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    PORT = SERVER.server_address[1]
    threading.Thread(target=SERVER.serve_forever, daemon=True).start()
    PW = sync_playwright().start()
    BROWSER = PW.chromium.launch()


def tearDownModule():
    BROWSER.close()
    PW.stop()
    SERVER.shutdown()
    SERVER.server_close()


class FakePokeApi:
    """Answers GET https://pokeapi.co/api/v2/pokemon and /pokemon/{name} like the real API."""

    def __init__(self):
        self.pokemon = copy.deepcopy(FIXTURES)
        self.no_types = copy.deepcopy(FIXTURES[0])
        self.no_types.update(id=900, name="no-types", types=[])
        self.fail = False
        self.hits = {}

    def handle(self, route):
        path = urlparse(route.request.url).path
        self.hits[path] = self.hits.get(path, 0) + 1
        if self.fail:
            return route.fulfill(status=503, headers=CORS, body="{}")
        if path == "/api/v2/pokemon":
            names = [p["name"] for p in self.pokemon] + ["no-types", "gone", "Bad Name!"]
            results = [{"name": n, "url": f"https://pokeapi.co/api/v2/pokemon/{n}/"} for n in names]
            return route.fulfill(headers=CORS, body=json.dumps({"count": len(results), "results": results}))
        name = path.rsplit("/", 1)[-1]
        if name == "no-types":
            return route.fulfill(headers=CORS, body=json.dumps(self.no_types))
        for p in self.pokemon:
            if p["name"] == name:
                return route.fulfill(headers=CORS, body=json.dumps(p))
        return route.fulfill(status=404, headers=CORS, body='{"detail":"Not found."}')


class BrowserCase(unittest.TestCase):
    viewport = {"width": 1100, "height": 700}

    def setUp(self):
        self.api = FakePokeApi()
        self.context = BROWSER.new_context(viewport=self.viewport)
        self.context.route("https://pokeapi.co/**", self.api.handle)
        self.context.route("https://raw.githubusercontent.com/**", lambda r: r.abort())  # sprites: no internet here
        self.page = self.context.new_page()
        self.base = f"http://127.0.0.1:{PORT}"

    def tearDown(self):
        self.context.close()

    def js(self, body, arg=None):
        """Run an async JavaScript function inside the page."""
        return self.page.evaluate(body, arg)

    def wait_for(self, expression, timeout=10.0):
        """Poll a JavaScript expression until it is truthy. (page.wait_for_function would need 'unsafe-eval',
        which the app's Content-Security-Policy correctly forbids.)"""
        import time
        end = time.time() + timeout
        while time.time() < end:
            if self.page.evaluate("() => " + expression):
                return
            time.sleep(0.05)
        raise AssertionError("Timed out waiting for: " + expression)

    def open_blank(self):
        self.page.goto(self.base + "/tests/blank.html")

    def open_app(self):
        self.page.goto(self.base + "/index.html")
        self.page.wait_for_selector("#status")
        self.wait_for("document.getElementById('status').textContent !== 'Loading...'")


# JavaScript snippets used by the logic tests (each test uses its own fresh IndexedDB database).
SETUP = """
const {openStore} = await import('/js/store.js');
const {syncAll} = await import('/js/sync.js');
const store = openStore('t-' + crypto.randomUUID());
"""


class ValidationTests(BrowserCase):
    def validate(self, record):
        return self.js("""async (p) => { const {validate} = await import('/js/validate.js');
            try { validate(p); return null; } catch (e) { return e.message; } }""", record)

    def setUp(self):
        super().setUp()
        self.open_blank()

    def test_TC01_valid_record_is_accepted(self):
        self.assertIsNone(self.validate(FIXTURES[3]))

    def test_TC02_malformed_name_is_rejected(self):
        bad = copy.deepcopy(FIXTURES[3]); bad["name"] = "Pika Chu!"
        self.assertEqual(self.validate(bad), "Invalid name format")

    def test_TC03_record_without_types_is_rejected(self):
        bad = copy.deepcopy(FIXTURES[3]); bad["types"] = []
        self.assertEqual(self.validate(bad), "Missing required field: types")

    def test_TC04_mapping_flattens_nested_fields(self):
        row = self.js("""async (p) => { const {mapPokemon} = await import('/js/validate.js'); return mapPokemon(p); }""", FIXTURES[0])
        self.assertEqual((row["id"], row["name"]), (1, "bulbasaur"))
        self.assertEqual(row["types"], ["grass", "poison"])
        self.assertEqual(row["abilities"], [{"name": "overgrow", "is_hidden": False}, {"name": "chlorophyll", "is_hidden": True}])
        self.assertEqual(row["stats"][0], {"name": "hp", "value": 45})
        self.assertEqual(len(row["stats"]), 6)

    def test_TC05_non_https_image_is_not_stored(self):
        p = copy.deepcopy(FIXTURES[3])
        p["sprites"]["other"]["official-artwork"]["front_default"] = "javascript:alert(1)"
        row = self.js("""async (p) => { const {mapPokemon} = await import('/js/validate.js'); return mapPokemon(p); }""", p)
        self.assertIsNone(row["sprite_url"])


class SyncTests(BrowserCase):
    def setUp(self):
        super().setUp()
        self.open_blank()

    def sync(self, extra=""):
        return self.js("async () => {" + SETUP + f"window.s = store; return await syncAll({{store{extra}}}); " + "}")

    def test_TC06_sync_saves_valid_and_skips_invalid(self):
        r = self.sync()
        self.assertEqual((r["received"], r["saved"], r["cached"], r["skipped"]), (11, 8, 0, 3))
        stored = self.js("async () => { const l = await window.s.list(); let n = 0; "
                         "for (const p of l) n += (await window.s.get(p.id)).stats.length; return [l.length, n]; }")
        self.assertEqual(stored, [8, 48])

    def test_TC07_second_sync_uses_the_local_copy(self):
        self.sync()
        before = self.api.hits.get("/api/v2/pokemon/pikachu")
        r = self.js("async () => await (await import('/js/sync.js')).syncAll({store: window.s})")
        self.assertEqual((r["saved"], r["cached"]), (0, 8))
        self.assertEqual(self.api.hits.get("/api/v2/pokemon/pikachu"), before)  # no new request for stored Pokemon

    def test_TC08_refresh_updates_changed_records_without_duplicates(self):
        self.sync()
        pikachu = next(p for p in self.api.pokemon if p["name"] == "pikachu")
        pikachu["stats"][5]["base_stat"] = 99
        pikachu["abilities"][0]["ability"]["name"] = "static-renamed"
        r = self.js("async () => await (await import('/js/sync.js')).syncAll({store: window.s, refresh: true})")
        self.assertEqual(r["saved"], 8)
        detail = self.js("async () => { const p = await window.s.get(25); return [p.stats[5].value, p.abilities[0].name, (await window.s.list()).length]; }")
        self.assertEqual(detail, [99, "static-renamed", 8])

    def test_TC09_upstream_outage_raises_error_and_keeps_old_data(self):
        self.sync()
        self.api.fail = True
        message = self.js("""async () => { try { await (await import('/js/sync.js')).syncAll({store: window.s}); return null; }
            catch (e) { return e.message; } }""")
        self.assertIn("HTTP 503", message)
        self.assertEqual(self.js("async () => (await window.s.list()).length"), 8)

    def test_TC10_status_reports_counts_and_last_sync(self):
        before = self.js("async () => {" + SETUP + " window.s = store; return await store.status(); }")
        self.assertEqual((before["pokemon"], before["last_sync"]), (0, None))
        self.js("async () => await (await import('/js/sync.js')).syncAll({store: window.s})")
        after = self.js("async () => await window.s.status()")
        self.assertEqual((after["pokemon"], after["last_saved"], after["last_skipped"]), (8, 8, 3))
        self.assertIsNotNone(after["last_sync"])

    def test_TC28_failed_local_save_is_logged_and_old_data_is_kept(self):
        self.sync()
        result = self.js("""async () => {
            const broken = Object.assign({}, window.s, {saveMany: async () => { throw new Error("storage full"); }});
            let message = null;
            try { await (await import('/js/sync.js')).syncAll({store: broken, refresh: true}); }
            catch (e) { message = e.message; }
            const log = await window.s.log();
            return {message, last: log[log.length - 1], stored: (await window.s.list()).length}; }""")
        self.assertEqual(result["message"], "storage full")
        self.assertEqual((result["last"]["status"], result["last"]["message"]), ("failed", "storage full"))
        self.assertEqual(result["stored"], 8)


class QueryTests(BrowserCase):
    def setUp(self):
        super().setUp()
        self.open_blank()
        self.js("async () => {" + SETUP + " window.s = store; await syncAll({store}); }")

    def names(self, opts):
        return self.js("async (o) => (await window.s.list(o)).map((p) => p.name)", opts)

    def test_TC11_list_returns_all_saved_in_pokedex_order(self):
        self.assertEqual(self.names({}), ["bulbasaur", "charmander", "squirtle", "pikachu", "jigglypuff", "gengar", "eevee", "snorlax"])

    def test_TC12_filter_by_type_uses_either_type_slot(self):
        self.assertEqual(self.names({"type": "poison"}), ["bulbasaur", "gengar"])

    def test_TC13_search_by_name_ignores_case(self):
        self.assertEqual(self.names({"q": "PIKA"}), ["pikachu"])

    def test_TC14_detail_returns_converted_units_abilities_and_stats(self):
        p = self.js("async () => await window.s.get('25')")
        self.assertEqual((p["name"], p["height_m"], p["weight_kg"]), ("pikachu", 0.4, 6))
        self.assertEqual([(a["name"], a["is_hidden"]) for a in p["abilities"]], [("static", False), ("lightning-rod", True)])
        self.assertEqual([s["name"] for s in p["stats"]], ["hp", "attack", "defense", "special-attack", "special-defense", "speed"])

    def test_TC15_unknown_id_gives_nothing(self):
        self.assertIsNone(self.js("async () => await window.s.get(9999)"))

    def test_TC16_malformed_id_is_rejected(self):
        for bad in ["abc", "0", "-1", "1.5", "25; DROP"]:
            message = self.js("""async (b) => { try { await window.s.get(b); return null; } catch (e) { return e.message; } }""", bad)
            self.assertEqual(message, "Invalid id", bad)

    def test_TC17_types_summary_counts_pokemon_per_type(self):
        counts = {t["type"]: t["count"] for t in self.js("async () => await window.s.typesSummary()")}
        self.assertEqual((counts["normal"], counts["poison"], counts["fire"]), (3, 2, 1))

    def test_TC18_special_characters_in_search_are_plain_text(self):
        for text in [".*", "%", "_", "' OR 1=1 --", "<script>", "["]:
            self.assertEqual(self.names({"q": text}), [], text)
        self.assertEqual(len(self.names({})), 8)


class InterfaceTests(BrowserCase):
    def sync_in_ui(self):
        self.page.click("#sync")
        self.page.wait_for_selector(".banner:not([hidden])")
        self.wait_for("document.querySelectorAll('.card').length > 0")

    def test_TC19_empty_state_is_shown_before_the_first_sync(self):
        self.open_app()
        self.assertIn("Nothing stored yet", self.page.inner_text("#status"))
        self.assertIn("No Pokémon to show", self.page.inner_text("#grid"))

    def test_TC20_sync_button_stores_and_shows_the_pokemon(self):
        self.open_app()
        self.sync_in_ui()
        self.assertIn("8 saved, 0 already stored, 3 skipped out of 11 received", self.page.inner_text("#banner"))
        self.assertEqual(self.page.locator(".card").count(), 8)

    def test_TC21_search_and_type_filter_work_in_the_page(self):
        self.open_app()
        self.sync_in_ui()
        self.page.select_option("#type", "poison")
        self.wait_for("document.querySelectorAll('.card').length === 2")
        self.page.fill("#search", "gen")
        self.wait_for("document.querySelectorAll('.card').length === 1")
        self.assertIn("gengar", self.page.inner_text("#grid").lower())

    def test_TC22_detail_panel_shows_abilities_and_six_stat_bars(self):
        self.open_app()
        self.sync_in_ui()
        self.page.click(".card >> text=pikachu")
        self.page.wait_for_selector("#detail:not([hidden])")
        self.assertEqual(self.page.locator(".stat").count(), 6)
        self.assertIn("lightning rod", self.page.inner_text("#detail").lower())
        self.assertIn("hidden", self.page.inner_text("#detail"))

    def test_TC23_hostile_text_from_the_api_is_shown_as_text_only(self):
        evil = copy.deepcopy(FIXTURES[3])
        evil.update(id=666, name="evil")
        evil["abilities"][0]["ability"]["name"] = '<img src=x onerror="window.__pwned=1">'
        self.api.pokemon.append(evil)
        self.open_app()
        self.sync_in_ui()
        self.page.click(".card >> text=evil")
        self.page.wait_for_selector("#detail:not([hidden])")
        self.assertEqual(self.page.locator("#detail img[src='x']").count(), 0)
        self.assertIsNone(self.page.evaluate("() => window.__pwned"))
        self.assertIn("<img", self.page.text_content("#detail"))

    def test_TC24_data_stays_after_reload_and_without_internet(self):
        self.open_app()
        self.sync_in_ui()
        self.page.evaluate("() => navigator.serviceWorker.ready.then(() => true)")
        self.page.reload()
        self.wait_for("navigator.serviceWorker.controller !== null")
        self.context.set_offline(True)
        self.page.reload()
        self.wait_for("document.querySelectorAll('.card').length === 8")
        self.assertIn("8 Pokémon stored", self.page.inner_text("#status"))

    def test_TC25_api_outage_shows_an_error_and_keeps_the_data(self):
        self.open_app()
        self.sync_in_ui()
        self.api.fail = True
        self.page.click("#sync")
        self.wait_for("document.getElementById('banner').textContent.includes('Sync failed')")
        self.assertIn("showing the data already stored", self.page.inner_text("#banner"))
        self.assertEqual(self.page.locator(".card").count(), 8)

    def test_TC26_app_can_be_installed_manifest_and_service_worker(self):
        self.open_app()
        self.assertEqual(self.page.get_attribute("link[rel=manifest]", "href"), "manifest.webmanifest")
        manifest = self.page.evaluate("() => fetch('manifest.webmanifest').then(r => r.json())")
        self.assertEqual((manifest["display"], manifest["short_name"]), ("standalone", "Pokédex"))
        self.wait_for("navigator.serviceWorker.getRegistration().then(r => !!r)")


class PhoneTests(BrowserCase):
    viewport = {"width": 390, "height": 760}

    def test_TC27_phone_layout_has_no_sideways_scroll_and_big_touch_targets(self):
        self.open_app()
        self.page.click("#sync")
        self.wait_for("document.querySelectorAll('.card').length === 8")
        self.page.click(".card >> text=gengar")
        self.page.wait_for_selector("#detail:not([hidden])")
        self.assertLessEqual(self.page.evaluate("() => document.documentElement.scrollWidth"), 390)
        top = self.page.evaluate("() => document.querySelector('#detail').getBoundingClientRect().top")
        self.assertEqual(top, 0, "detail must open on screen, not below the list")
        for selector in ["#sync", "#search", "#type", ".card", "#close"]:
            height = self.page.evaluate("(s) => document.querySelector(s).getBoundingClientRect().height", selector)
            self.assertGreaterEqual(height, 44, selector)


if __name__ == "__main__":
    unittest.main(verbosity=2)
