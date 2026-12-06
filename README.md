# Pokedex Hub (mobile web app)

Machine Experiment No. 8 (INTE 301) - Bartolome and Deyto.

Joins three systems: the public REST API https://pokeapi.co, a database stored on the device (IndexedDB), and a phone-friendly web app.
Plain HTML, CSS and JavaScript. No backend server, no libraries, no build step.

## Put it online (GitHub Pages) so the phone can open it by link
1. Open your GitHub repository that serves your site (the one behind ecedeyto.github.io/Web-Development).
2. Click **Add file > Upload files**.
3. Drag these into the box (keep the folders): `index.html`, `style.css`, `manifest.webmanifest`, `sw.js`, the `js` folder and the `icons` folder.
   The upload works best if you first make the folder path in the file name box, for example `Projects/Pokedex/` .
   (You can leave out `tests` and this README.)
4. Click **Commit changes**. Wait about a minute.
5. On the phone, open `https://ecedeyto.github.io/Web-Development/Projects/Pokedex/` (change the path if you used another folder).
6. Tap **Sync from pokeapi.co**. The first sync loads the first 151 Pokemon, so give it a short while.
7. Browser menu > **Add to Home screen** (Chrome: "Install app"). It opens like an app, also without internet.

## Try it on a computer
In this folder run `python3 -m http.server 8000` (on Windows: the full path to python.exe, then `-m http.server 8000`) and open http://localhost:8000.

## Test
Needs Python with Playwright and Chromium installed:
    python3 -m unittest tests.test_pwa -v
(28 test cases; PokeAPI is replaced by a stand-in, so no internet is needed.)

## Files
index.html, style.css - page and styles
js/app.js - user interface
js/sync.js, js/api.js, js/validate.js - integration layer (sync, requests, validation, mapping)
js/store.js - data access (IndexedDB)
sw.js, manifest.webmanifest, icons/ - offline use and install
tests/ - automated tests and sample data
