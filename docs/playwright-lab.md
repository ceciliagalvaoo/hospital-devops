# Lab 12: Automated UI tests with Playwright

Report of Lab 12 (#380, Sprint 4). Tasks 0 to 4 were done in the separate public repository [`ceciliagalvaoo/playwright-demo`](https://github.com/ceciliagalvaoo/playwright-demo) (the Tiny Bookshop), at commit [`1c48782`](https://github.com/ceciliagalvaoo/playwright-demo/tree/1c48782210b1393a8016ea8a5863d0af790575c0) (`1c48782210b1393a8016ea8a5863d0af790575c0`); file names such as `tests/products.spec.ts` or `scripts/explore.mjs` in Tasks 0 to 4 refer to that commit. Task 5, the UI tests of this project, is at the end.

Work done on 2026-12-20.

Environment of Tasks 0 to 4: Windows 11 + WSL2 (Ubuntu), Node.js 24.14.1, npm 11.11.0, `@playwright/test` **1.66.1**,
`@types/node` 24.19.5, TypeScript 7.1.2 (all pinned exactly in `package.json`, locked in `package-lock.json`).
Browsers: Chromium, Firefox and WebKit of Playwright 1.66.1. WebKit needs system libraries that require `sudo`
in WSL, so the WebKit runs (and every visual test) were done in the official image
`mcr.microsoft.com/playwright:v1.66.1-noble`, the same image the CI job runs in.

All terminal outputs and screenshots referred to below are copied into [`lab12-evidence/`](lab12-evidence/); the HTML reports and screenshots of this project's runs (Task 5) are in [`lab12-evidence/project/`](lab12-evidence/project/).

---

## Task 0 — The site, the setup and the tools

### What I did

```bash
npm init -y
npm install --save-dev --save-exact @playwright/test@1.66.1 @types/node@24.19.5
npx playwright install chromium firefox webkit     # WebKit's system libraries: see below
mkdir public tests
npx playwright test                                # → 1 passed
```

- `server.js`, `public/index.html`, `public/app.js`, `public/styles.css`, `playwright.config.ts`, `tests/site.ts`
  and `tests/smoke.spec.ts` exactly as given; `.gitignore` as given.
- npm in WSL refused to run outside a project (`config prefix cannot be changed from project config:
  /mnt/c/Users/Inteli/.npmrc`) because, with no `package.json`, npm treated the Windows home folder as the
  project. Once `package.json` existed in the repository the error disappeared; no global or Windows
  configuration was changed.
- `npx playwright install chromium firefox webkit` downloaded all three browsers but warned that WebKit misses
  system libraries (`libgtk-4-1`, `libgraphene-1.0-0`, `libgstreamer-gl1.0-0`, … — the fix is
  `sudo npx playwright install-deps`). Chromium and Firefox run without them. I used Docker for WebKit instead
  of asking for `sudo` in the middle of the work.
- I added TypeScript (`npm run typecheck` → `tsc --noEmit`, strict mode) because the Playwright runner strips
  types without checking them. CI runs it too.

Smoke test: [`task0-smoke.txt`](lab12-evidence/task0-smoke.txt) — `1 passed`.

### Exploring the site by hand

I walked through the whole "Try / Observe" table with a small script (`scripts/explore.mjs`, which drives a
browser the same way I did by hand and prints what it sees), and checked the API with `curl`.
Outputs: [`task0-exploration.txt`](lab12-evidence/task0-exploration.txt), [`task0-api-curl.txt`](lab12-evidence/task0-api-curl.txt);
screenshots `task0-home.png`, `task0-toast.png`, `task0-cart.png`, `task0-checkout-errors.png`,
`task0-about.png`, `task0-bug-total.png`.

| Try | What I observed |
|-----|-----------------|
| Open the page | "Loading books…", list after **990 ms** (API alone: 0.706 s with `curl`), "6 books" |
| Search `dune` / `martin` / `zzz` | 1 book (Dune) / 2 books (Clean Code, Refactoring — author *Martin* Fowler, Robert C. *Martin*) / "0 books" + "No books found." |
| Sort, "In stock only" | prices sorted both ways; "In stock only" → 5 books, Refactoring gone; Refactoring shows "Out of stock" and a disabled button |
| Add to cart | toast `Added "Dune" to cart`, removed after **3004 ms**; header count 1 |
| Cart, quantities, remove | `+` updates subtotal and total; "Remove" opens `confirm("Remove "Clean Code" from the cart?")` |
| Reload | `localStorage.cart = [{"id":4,"qty":2}]`, cart still there after reload |
| Checkout signed out | redirected to `#/login` with "Please sign in to continue." |
| Wrong / right password | "Invalid email or password"; then back to `#/checkout`, e-mail in the header |
| Invalid checkout | four messages at once; focus on the first invalid field (`name`) |
| Promo `NOPE` / `BOOKS10` | `alert("Invalid promo code")`; total €25.98 → €23.38 (−10 %) |
| Place order | `ORD-1001`, URL `#/done/ORD-1001`, cart count 0 |
| About | modal dialog; `Escape` closes it |
| `?bug=sort` | "Price (high to low)" gives `€9.50 … €44.00` (ascending) |
| `?bug=total` | 2 × Clean Code: the **subtotal column says €69.80, the total says €34.90** |

### Codegen exercise

Codegen needs a display and somebody clicking. To get its answer from this WSL session I used the generator that
codegen and the inspector's *Pick locator* use (exposed as `window.playwright.generateLocator()` when a page runs
with `PWDEBUG=console`), on the elements of the exercise: search "dune", add it to the cart, open the cart
(`scripts/codegen-locators.mjs`, output [`task0-codegen-locators.txt`](lab12-evidence/task0-codegen-locators.txt)):

| Element | Locator chosen by the generator | Would I keep it? |
|---------|---------------------------------|------------------|
| search box | `getByRole('searchbox', { name: 'Search books' })` | yes |
| "Add to cart" of Dune, full list | `getByTestId('book-4').getByRole('button', { name: 'Add to cart' })` | acceptable; I prefer `getByRole('article').filter({ hasText: 'Dune' })` (what the user sees, not an id) |
| "Add to cart" of Dune, after searching "dune" | `getByRole('button', { name: 'Add to cart' })` | **no** — unique only because the search left one card; ambiguous in any other state (6 matches) |
| price of Dune | `getByTestId('book-4').getByText('€')` | **no** — a partial text match on the currency sign |
| cart count | `getByRole('link', { name: 'Cart' })` | **no** — it picked the whole link, not the number; the number needs `getByTestId('cart-count')` |
| "+" in the cart | `getByRole('button', { name: 'Increase quantity of Dune' })` | yes |
| "Remove" | `getByRole('button', { name: 'Remove Dune' })` | yes |
| total | `getByTestId('total')` | yes (no role or label for it) |
| Checkout | `getByRole('link', { name: 'Checkout' })` | yes |

Codegen did not produce a position-based (`nth`) or CSS-class locator for these elements, but two of its choices
depend on the *state* of the page when it was recorded, which is the same kind of fragility.
The lab asks for the answer to this exercise, not for a screenshot of codegen, so no codegen window was captured.

### The three features I expected to be the hardest to test

Written at the end of Task 0, checked after Part 2:

1. **The toast that disappears after 3 s** — timing-dependent. *Checked: right.* It broke a given test: in
   "shipping and the promo code change the total", the `Added "The Hobbit"` toast was still on screen when the
   promo toast appeared, so `getByTestId('toast')` matched 2 elements (strict mode violation). The test
   failed or passed depending on how fast the steps ran (Task 2).
2. **The slow (700 ms) book list** — every test waits for it. *Checked: right.* It is the root of the flaky
   experiment (Task 4.4) and the reason a non-retrying assertion always fails (Task 1.4).
3. **Native `confirm()`/`alert()` dialogs** — they block the page. *Checked: wrong.* With `page.once('dialog')`
   registered before the click they were simple and never flaky.

What I underestimated: **state shared on the server** (the list of orders: Task 4.4) and **text that appears
twice** ("Select a country" is both a validation message and the placeholder option: Task 2).

---

## Task 1 — Locators, actions, assertions and auto-waiting

`tests/products.spec.ts`: the 3 given tests and the 6 TODOs.

| TODO | How |
|------|-----|
| 1 high → low | `selectOption('price-desc')`, `toHaveText([...6 prices descending])` |
| 2 title A–Z | `getByRole('article').getByRole('heading')` — the title *is* the card's heading; also `toHaveValue('name')` on the select |
| 3 in stock | `check()`, "5 books", `toHaveCount(5)`, the Refactoring card `toHaveCount(0)` |
| 4 add a book | card via `filter({ hasText: 'Dune' })`, toast text, `cart-count` = 1, `toBeHidden({ timeout: 5_000 })` |
| 5 out of stock | Refactoring card contains "Out of stock", its button `toBeDisabled()` |
| 6 twice | two toasts: `toHaveText(['Added "Dune" to cart', 'Added "Dune" to cart'])`; count 2 |

```bash
npx playwright test tests/products.spec.ts     # → 9 passed (evidence/task1-products-pass.txt)
```

### 1.4 Break it on purpose

**1. Strict mode violation** ([`task1-break1-strict-mode.txt`](lab12-evidence/task1-break1-strict-mode.txt)):

```
Error: locator.click: Error: strict mode violation: getByRole('button', { name: 'Add to cart' }) resolved to 6 elements:
    1) <button type="button">Add to cart</button> aka getByTestId('book-1').getByRole('button', { name: 'Add to cart' })
    2) <button type="button">Add to cart</button> aka getByTestId('book-4').getByRole('button', { name: 'Add to cart' })
    3) <button disabled type="button">Add to cart</button> aka getByTestId('book-3').getByRole('button', { name: 'Add to cart' })
    ...
```

The locator resolved to **6** elements. The message lists each one and **suggests a unique locator for each**
(`aka getByTestId('book-4').getByRole(...)`), i.e. it suggests narrowing by chaining, not `.first()`.

**2. A fixed sleep** (`await page.waitForTimeout(300)` instead of the web-first wait in `beforeEach`;
`npx playwright test -g "with the list loaded" --repeat-each=10`):

| `beforeEach` | Result | Time | Evidence |
|---|---|---|---|
| `waitForTimeout(300)` | **80 passed** | 1.3 min | [`task1-break2-sleep-300.txt`](lab12-evidence/task1-break2-sleep-300.txt) |
| `waitForTimeout(700)` | 80 passed | 1.1 min | [`task1-break2-sleep-700.txt`](lab12-evidence/task1-break2-sleep-700.txt) |
| original web-first wait | 80 passed | 1.3 min | [`task1-break2-webfirst-baseline.txt`](lab12-evidence/task1-break2-webfirst-baseline.txt) |

Even 300 ms did not fail. The reason is that **every test of the group continues with an auto-waiting action
or a web-first assertion** (`fill` waits for the search box, `toHaveText` retries), so the sleep protects
nothing — it is pure waste. A sleep only "works" when something after it waits anyway; when it is the *only*
wait, it is a race (see experiment 3 and the flaky test of Task 4.4, where 600 ms failed 15 of 20 times and
700 ms still failed 1 of 20). A fixed sleep is always either shorter than the slowest run (flaky on a slow CI
machine) or longer than the typical run (every test pays the worst case). The times here are dominated by
machine noise (the three runs are within ±0.2 min), which is itself an argument against tuning sleeps. The
web-first wait was put back.

**3. A non-retrying assertion** — `expect(await page.getByRole('article').count()).toBe(6)` right after `goto`,
`--repeat-each=5` ([`task1-break3-non-retrying.txt`](lab12-evidence/task1-break3-non-retrying.txt),
screenshot [`task1-break3-non-retrying-failure.png`](lab12-evidence/task1-break3-non-retrying-failure.png)):

```
✘ … (5 of 5)
Error: expect(received).toBe(expected) // Object.is equality
Expected: 6
Received: 0
```

`count()` is evaluated **once**, at the moment `goto` returns (after the `load` event). The books arrive ~0.7 s
later, so it reads 0 every time and `expect(0).toBe(6)` has nothing to retry. The failure screenshot shows
"Loading books…".

### 1.5 The planted sort bug

```bash
BUG=sort npx playwright test tests/products.spec.ts --trace on
```

→ 8 passed, **1 failed**: "sorts by price from high to low" ([`task1-bug-sort-run.txt`](lab12-evidence/task1-bug-sort-run.txt)).

```
Error: expect(locator).toHaveText(expected) failed
Locator: getByRole('article').locator('.price')
- Expected  - 5
+ Received  + 5
  Array [
-   "€44.00", "€39.50", "€34.90", "€18.75", "€12.99",
    "€9.50",
+   "€12.99", "€18.75", "€34.90", "€39.50", "€44.00",
  ]
```

Screenshots: report list [`task1-bug-sort-report-list.png`](lab12-evidence/task1-bug-sort-report-list.png), the
failed test [`task1-bug-sort-report-test.png`](lab12-evidence/task1-bug-sort-report-test.png), trace at the failing
assertion [`task1-bug-sort-trace-initial.png`](lab12-evidence/task1-bug-sort-trace-initial.png) and the DOM after
"Select option" [`task1-bug-sort-trace-select-after.png`](lab12-evidence/task1-bug-sort-trace-select-after.png).
Without `BUG` the same file passes (9 passed).

**Bug report — "Price (high to low)" sorts from low to high**

- *Steps:* open `http://localhost:3000/?bug=sort`; wait for the 6 books; choose "Price (high to low)" in "Sort by".
- *Expected:* €44.00, €39.50, €34.90, €18.75, €12.99, €9.50.
- *Actual:* €9.50, €12.99, €18.75, €34.90, €39.50, €44.00 (ascending, identical to "low to high"), while the
  select shows "Price (high to low)".
- *Found by:* `products.spec.ts` › "sorts by price from high to low" (array form of `toHaveText`).

### 1.6 UI mode

UI mode normally opens a window. Without a display I served it as a web page and drove it with a small script
(`scripts/ui-mode-shots.mjs`):

```bash
npx playwright test --project=chromium --ui-host=127.0.0.1 --ui-port=9324     # UI mode over HTTP
node scripts/ui-mode-shots.mjs
```

- [`task0-ui-mode.png`](lab12-evidence/task0-ui-mode.png): the test tree of UI mode.
- [`task1-ui-mode-timeline.png`](lab12-evidence/task1-ui-mode-timeline.png): "search finds books by title and by
  author" run in UI mode (passed). The `test.step`s "by title", "by author" and "no results" appear as groups. The
  action `Fill "martin"` is selected, with the DOM snapshot (search box highlighted) and its source line.
- [`task1-ui-mode-pick-locator.png`](lab12-evidence/task1-ui-mode-pick-locator.png): **Pick locator** on the search box
  proposes `getByRole('searchbox', { name: 'Search books' })`, with its ARIA snapshot `- searchbox "Search books"`.

That locator is better than the given `getByLabel('Search books')`: role + name is priority 1 and also checks that
the field *is* a search box. I copied it into `ProductsPage.search` and added the test
"search finds a book by its author" to `products.pom.spec.ts`.

### Questions

1. **Why role locators survive a redesign.** A role and an accessible name are what the user perceives
   ("the heading *Dune*", "the button *Add to cart*"); CSS classes and DOM structure are implementation details.
   Example: if the price markup becomes `<p class="card-price">` (a renaming of classes, e.g. moving to a CSS
   framework), or the price is wrapped in a `<data>` element, `.locator('.price')` finds nothing, while
   `getByRole('heading', { name: 'Dune' })` still works as long as the title is a heading — which it must stay
   for screen-reader users anyway.
2. **Strict.** An action on a locator that matches more than one element fails instead of choosing one (as in
   1.4.1: 6 elements). `.first()` makes the test depend on the order and content of the page: after a sort or a
   search, "the first Add to cart" is another book, and the test silently clicks the wrong thing — and passes.
   The cure is to say *which* element: chain/filter by the visible context (the card of Dune).
3. **`await expect(loc).toHaveCount(6)` vs `expect(await loc.count()).toBe(6)`.** The first is a web-first
   assertion: it re-queries the page until there are 6 elements or 5 s pass. The second reads the count once,
   immediately, and then compares a plain number that can never change; on this page it read 0 in 5 of 5 runs.
4. **What the trace showed.** The error only says "expected descending, received ascending". The trace showed
   (a) that the URL was `/?bug=sort`, (b) that "Select option" really selected `price-desc` and the dropdown
   displays "Price (high to low)" in the DOM snapshot — so the test did not mis-click and the UI state is
   correct — and (c) that the cards in the snapshot *after* the selection are ordered ascending. That isolates
   the bug to the sorting logic, not to the select or the test, and gives the steps for the bug report.

---

## Task 2 — Forms, dialogs and state

Files: `tests/helpers.ts`, `tests/login.spec.ts`, `tests/cart.spec.ts`, `tests/checkout.spec.ts`.

| File | TODOs |
|------|-------|
| login | 1 correct login: e-mail in header, "Sign out" visible, "Sign in" hidden, URL `#/products` · 2 sign out → "Sign in" link back · 3 the alert is hidden before submit: `toBeHidden()`, `toHaveCount(0)` by role, but `getByRole('alert', { includeHidden: true })` finds 1 |
| cart | 1 "−" disabled at 1, enabled at 2, disabled again · 2 Sapiens "+" disabled at quantity 4 (and total €75.00) · 3 empty cart message and "Browse books" link back to the list · 4 About dialog: closes with `Escape`, and with the **Close** button (focus returns to "About") |
| checkout | 1 express + `BOOKS10` → total €13.55 → done page · 2 after an order the cart is empty · 3 two more data rows: an address of exactly 4 characters, an e-mail without a dot in the domain |

```bash
npx playwright test tests/login.spec.ts tests/cart.spec.ts tests/checkout.spec.ts   # → 25 passed
```

### Two given tests were fragile — found on the first run

First run: **2 failed, 23 passed** ([`task2-first-run-two-given-tests-fail.txt`](lab12-evidence/task2-first-run-two-given-tests-fail.txt)):

1. **"rejects no country"** (data-driven) — a **fragile test**, deterministic:
   ```
   strict mode violation: getByText('Select a country') resolved to 2 elements:
       1) <option value="">Select a country</option> aka getByLabel('Country')
       2) <p class="error" id="err-country">Select a country</p> aka locator('#err-country')
   ```
   The error message has the same text as the placeholder option. Fix: assert what the user (and a screen
   reader) gets — the message is the **accessible description of the field** (the app sets `aria-describedby`):
   `await expect(page.getByLabel(c.field)).toHaveAccessibleDescription(c.message)`. This is stronger than
   before: it also proves that the message is attached to the right field.
2. **"shipping and the promo code change the total"** — a **timing-dependent** test: `getByTestId('toast')`
   resolved to 2 elements (`Added "The Hobbit" to cart` was still alive — toasts live 3 s — when `Promo applied`
   appeared). It passes whenever the steps take more than 3 s. Fix: pick the toast by its text,
   `getByTestId('toast').filter({ hasText: 'Promo applied' })`.

After the fixes: **25 passed** ([`task2-pass.txt`](lab12-evidence/task2-pass.txt)).

### The planted total bug

```bash
BUG=total npx playwright test tests/cart.spec.ts
```

→ 6 passed, **2 failed** ([`task2-bug-total-run.txt`](lab12-evidence/task2-bug-total-run.txt), screenshot
[`task2-bug-total-failure.png`](lab12-evidence/task2-bug-total-failure.png)):

```
✘ the cart total reflects the quantity
  Locator:  getByTestId('total')   Expected: "€69.80"   Received: "€34.90"
✘ the "+" button of a book with stock 4 is disabled at quantity 4
  Locator:  getByTestId('total')   Expected: "€75.00"   Received: "€18.75"
```

My TODO 2 (Sapiens to quantity 4) catches the same bug independently.

**Bug report — the cart total ignores the quantity**

- *Steps:* open `http://localhost:3000/?bug=total`; add "Clean Code" (€34.90) to the cart; open the cart; press
  "Increase quantity of Clean Code" once.
- *Expected:* quantity 2, subtotal €69.80, **Total €69.80**.
- *Actual:* quantity 2, the row's subtotal shows €69.80, but **Total shows €34.90** (the price of one copy).
  Same with Sapiens × 4: Total €18.75 instead of €75.00. The checkout total is wrong too (it uses the same sum).
- *Found by:* `cart.spec.ts` › "the cart total reflects the quantity" (`toHaveText('€69.80')` on the test id
  `total`) and › "the + button of a book with stock 4…". Severity: high (customers are charged wrongly).

### Questions

1. **Dialog handler before the click; `once`, not `on`.** `confirm()`/`alert()` block the page's JavaScript
   until answered, and Playwright dismisses a dialog automatically *when it opens* if no listener exists. The
   click is what opens it, so a handler registered after the click is too late: the dialog has already been
   dismissed ("Cancel") and the test would assert the wrong state. `page.once` handles exactly one dialog;
   `page.on` stays registered, so in the remove test the first handler (dismiss) would also answer the second
   dialog, and two `on` handlers would both try to answer the same dialog (an error).
2. **Data-driven test.** Playwright reports **7 tests** ("checkout validation › rejects …", one per row; 5 given
   + 2 added). Each row is an independent test with its own name: a failure says exactly which rule broke, the
   other rows still run, they run in parallel, and you can re-run one with `-g`. One long test with five checks
   stops at the first failure and hides the others. Adding a rule costs one line of data, no code (TODO 3).
3. **`expect.poll(() => alertMessage).toBe(...)`** calls the function repeatedly until its value matches or the
   timeout expires — a retrying assertion for a *plain value* instead of a locator. It was needed because
   `alertMessage` is set inside the asynchronous dialog handler; right after `click()` resolves, the handler may
   not have run yet, so a one-shot `expect(alertMessage)` could read `''`.
4. **Reload and `localStorage`.** `toHaveText('1')` after `reload()` proves what the user sees: the cart is
   restored after a reload. Reading `localStorage` proves *why* and *what* is stored (`[{ id: 4, qty: 1 }]`): the
   right item and quantity, in the place the app is designed to keep it. The UI assertion alone could pass with
   wrong stored data (e.g. a wrong id that happens to give count 1); the storage assertion alone would not prove
   that the page reads it back.
5. **Bug report for `total`:** see above.

---

## Task 3 — The network and the API

Files: `tests/network.spec.ts` (given tests + TODOs), `tests/api.spec.ts`.

| TODO | How |
|------|-----|
| 1 payload | `postDataJSON()`: `not.toHaveProperty('terms')`, `toHaveProperty('promo', false)`, `toMatchObject({ name, email, shipping: 'standard' })`, and the exact set of keys `address, country, email, items, name, promo, shipping` |
| 2 slow order | route with a 1.5 s delay. While waiting: button "Placing order…" visible and **disabled**. Because a *successful* order leaves the page (the button disappears), the delayed request answers **503** to see the button come back **enabled** as "Place order", with the error banner. A second test delays the real server and checks it still ends on `#/done/ORD-…` |
| 3 401 | `route.fulfill({ status: 401 })` → URL `#/login`, "Please sign in to continue.", header shows "Sign in", cart kept |
| API `/api/me` | `{ email: null }` signed out → login → `{ email: 'student@example.com' }` → logout → `null` again |
| API parallel orders | 4 tests in `mode: 'parallel'`, each creates an order with a **unique name**; each checks that its order number occurs **exactly once** in `GET /api/orders` and that the order with that number is its own |

```bash
npx playwright test tests/network.spec.ts tests/api.spec.ts    # → 21 passed (evidence/task3-pass.txt)
```

### Questions

1. **Why `route` before `goto`.** The page asks for `/api/products` while it starts (in `init → route →
   withProducts`). A route only intercepts requests made *after* it is registered. Registered after `goto`, the
   real request has already been sent: the test sees the real 6 books (or the route catches nothing until
   something else triggers a new request), and the "empty"/"error" state is never produced.
2. **States only mocks can produce here:** (a) the **error banner + Retry** (the real server never fails),
   (b) the **empty catalogue** "No books found." on first load (the server always returns 6 books),
   (c) a **network failure** (`abort('connectionfailed')`), (d) **an expired session during checkout** (401 from
   `/api/orders` while the page thinks the user is signed in), (e) a **failing order** (500) and a slow order
   (the "Placing order…" state is too short to observe against the local server).
3. **Mocking: pros and cons.** Pros: deterministic, fast, can create any state (errors, slowness, edge-case
   data), independent of server data and of other tests. Cons: the mock can drift from the real API (a renamed
   field passes with the mock and fails in production); it tests the UI against my *assumption* of the server,
   not the integration; too many mocks make tests that test the mocks. So: a few end-to-end tests on the real
   server, mocks for the states the real server cannot easily produce, plus API tests to pin the contract.
4. **`waitForRequest` before the click.** The request is sent *during* the click handler. If the test clicked
   first and then started waiting, the request may already have happened, and the wait would hang until the
   timeout. Creating the promise first starts listening; awaiting it after the click collects the request
   whether it came during or after the click — without a race.
5. **API tests against a production-like environment:** the catalogue shape, `401` for a wrong password, `GET
   /api/me` and the session/cookie flow are read-only or harmless → run everywhere (smoke for a deployment).
   Creating orders (`an order needs a session…`, the parallel-orders tests) writes data, so only on a test or
   staging environment with throw-away data, never on production. Tests that depend on mocked responses (500,
   401, empty list) only make sense against the mock.

---

## Task 4 — Structure, scale and CI

### 4.1 Log in once

`tests/auth.setup.ts` (given), `playwright.config.ts` with the `setup` project and `storageState`;
`goToCheckout` now starts with `page.goto(START_URL)`; `login.spec.ts` and `api.spec.ts` opt out with
`test.use({ storageState: { cookies: [], origins: [] } })` (the `request` fixture also inherits
`storageState`, so the "not signed in → 401" API tests would fail without the opt-out). `isolation.spec.ts`
opts out too.

**Time before and after** (same machine, chromium, `--workers=4`, 3 runs each; and a controlled comparison with
`--workers=1 --repeat-each=3` on the checkout and network files, alternating the two versions):

| Measurement | before (UI login) | after (`storageState`) | evidence |
|---|---|---|---|
| full suite, wall clock (3 runs) | 29.5 / 26.7 / 35.6 s | 32.2 / 33.2 / 29.4 s | `task4-1-time-before-storagestate.txt`, `task4-1-time-after-storagestate.txt` |
| sum of test durations, full suite | 72.1 / 77.7 / 86.4 s | 102.2 / 84.3 / 81.7 s | `task4-1-durations-*.txt` |
| controlled, checkout + network ×3 | 113.7 / 110.5 s | 114.5 / 110.0 s | `task4-1-controlled-comparison.txt` |
| one UI login (median of 10) | 183 ms | — | `task4-1-login-cost.txt` |
| old vs new `goToCheckout` start (median of 10) | 981 ms | 883 ms | `task4-1-login-cost.txt` |

**Result: no measurable saving on this site** — ~0.1 s per checkout test, far below the run-to-run noise.
The UI login here is a local `fetch` (183 ms in total), and both versions pay the same 700 ms products API (the
old helper lands on the book list after logging in; the new one opens the book list directly). With a real
login (password hashing, SSO redirects, 2FA, several seconds) the saving is that time × the number of tests.
The other gains are real anyway: less code in every test, and login failures show up once, in `setup`.

`playwright/.auth/` is ignored because `user.json` contains a **valid session cookie** — committing it would
publish a credential. When the stored session expires (here: whenever the server restarts, since sessions are in
memory), the `setup` project must run again: it does on every `npx playwright test` because the browser
projects depend on it; if a test is run without its dependency (`--no-deps`), delete the file / re-run setup.

### 4.2 Page objects and fixtures

`tests/pages/ProductsPage.ts` (given + `titles()`), `tests/pages/CheckoutPage.ts` (fields, `fill(values)`,
`choose(shipping)`, `applyPromoCode(code)`, `submit()`, `total`, `expectOrderPlaced()`), `tests/fixtures.ts` with
`productsPage` and `checkoutPage` (signed in, "The Hobbit" in the cart, on the checkout page).
Rewritten tests: `products.pom.spec.ts` (sort low→high, in stock only, add to cart, and search by author with the
locator from Pick locator) and
`checkout.pom.spec.ts` (the happy path, and express + promo total) — 6 passed
([`task4-2-page-objects.txt`](lab12-evidence/task4-2-page-objects.txt)). The original versions stay in Task 1/2 files
for comparison.

### 4.3 Browsers, devices and tags

Four projects (`chromium`, `firefox`, `webkit`, `mobile` = Pixel 7), each depending on `setup`.
`@smoke` on 7 tests: home page lists books, loading → books, add to cart, cart total, correct login, place an
order, API order flow (`npx playwright test --grep @smoke --project=chromium` → 8 passed incl. setup,
[`task4-3-smoke.txt`](lab12-evidence/task4-3-smoke.txt)).

**Results per project** (66 tests per project + setup at the time of the CI runs; the Pick-locator test added afterwards makes 67):

| Project | Local WSL | Docker `v1.66.1-noble`, `CI=true` | CI (GitHub Actions) |
|---|---|---|---|
| setup | 1 / 1 | 1 / 1 | 1 / 1 |
| chromium | 61 / 61 passed¹ | 66 / 66 passed | 66 / 66 passed |
| firefox | 61 / 61 passed¹ | 66 / 66 passed | 66 / 66 passed |
| webkit | not runnable (missing system libraries, needs `sudo`) | 66 / 66 passed | 66 / 66 passed |
| mobile (Pixel 7) | 61 / 61 passed¹ | 66 / 66 passed | 66 / 66 passed |

¹ run before the visual, isolation and flaky files existed ([`task4-3-local-chromium-firefox-mobile.txt`](lab12-evidence/task4-3-local-chromium-firefox-mobile.txt));
Docker: [`task4-6-ci-like-docker-run.txt`](lab12-evidence/task4-6-ci-like-docker-run.txt) (265 passed) and
[`task4-3-docker-all-projects.txt`](lab12-evidence/task4-3-docker-all-projects.txt) (245 passed, before the visual files).

**Explaining the differences:**

- **No test fails in only one browser**, so no `test.skip(isMobile, …)` was needed. Things I expected to differ
  but did not: the focus returning to "About" after the native `<dialog>` closes (works in all three engines),
  `Escape` on a modal dialog, `selectOption` on a native select (mobile renders it differently, the API is the
  same), `toHaveAccessibleDescription`.
- The only per-browser *expected* difference is in the **visual baselines**: one image per project
  (`dune-card-chromium-linux.png`, `…-firefox-…`, `…-webkit-…`, `…-mobile-…`) because each engine draws fonts,
  form controls and the select arrow differently. That is a **browser difference**, handled by design.
- The baselines also showed a **site bug** that no text assertion caught: the header buttons "About" and
  "Sign out" have **white text on the default light button background** (`header button { color: #fff; }`
  without a background) — nearly unreadable in all browsers; and the e-mail and "Sign out" touch (no gap).
  On the phone, the fixed toast covers part of the cards (masked in the screenshot).
- The two **fragile tests** were found in Task 2 (both browser-independent).
- Locally, **WebKit could not launch** (environment, not site or test): `browserType.launch: Host system is
  missing dependencies` → it runs in the Docker image and in CI.

### 4.4 Parallelism, isolation, retries and flaky tests

**1. Shared state.** `there are no orders yet` passed **alone** and failed in the **full suite** three times
out of three, with a *different* number each time ([`task4-4-1-shared-state-bad.txt`](lab12-evidence/task4-4-1-shared-state-bad.txt)):

```
alone:        ✓ there are no orders yet                   (2 passed)
full, run 1:  ✘ Expected length: 0   Received length: 6
full, run 2:  ✘ Expected length: 0   Received length: 7
full, run 3:  ✘ Expected length: 0   Received length: 7
```

Fixed in `tests/isolation.spec.ts`: the test creates its own order with a unique name (project, worker, repeat,
retry, timestamp) and asserts `toContainEqual(objectContaining({ orderNumber, name }))` — 3/3 full runs green
([`task4-4-1-shared-state-fixed.txt`](lab12-evidence/task4-4-1-shared-state-fixed.txt)).

**2. Flaky tests.** The whole suite with `--repeat-each=10 --project=chromium`: **621 passed, 0 failed, 0 flaky**
in 3.6 min ([`task4-4-2-repeat-each-10-suite.txt`](lab12-evidence/task4-4-2-repeat-each-10-suite.txt)).

The flaky test on purpose (`goto` → `waitForTimeout(700)` → `expect(await …count()).toBe(6)`):

| Sleep | `--repeat-each=20 --workers=6` | `--workers=12` |
|---|---|---|
| 700 ms (as in the lab) | 0 / 20 failed (and 0/20 on the first run) | **1 / 20 failed** |
| 680 ms | 0 / 20 | 0 / 20 |
| 650 ms | 3 / 20 failed | 3 / 20 failed |
| 600 ms | 15 / 20 failed | 16 / 20 failed |

([`task4-4-2-flaky-repeat-each-20.txt`](lab12-evidence/task4-4-2-flaky-repeat-each-20.txt),
[`task4-4-2-flaky-margin.txt`](lab12-evidence/task4-4-2-flaky-margin.txt); every failure is `Received: 0`.)

Explanation: after `goto` returns, the page asks `/api/me`, then `/api/products`, which answers **700 ms**
later, and then renders. The sleep of 700 ms starts *at about the same moment* as that 700 ms delay, so the
`count()` is taken within a few milliseconds of the cards being drawn: whoever wins the race decides the
result. Anything that delays the page a bit — more workers sharing the CPU (12 workers → 1 failure at 700 ms),
a slower CI machine — tips it over. The margin measurement shows the edge is between 650 and 700 ms on this
computer. Fix: `await expect(page.getByRole('article')).toHaveCount(6)` → **20/20 with 6 and with 12 workers**
([`task4-4-2-flaky-fixed.txt`](lab12-evidence/task4-4-2-flaky-fixed.txt)); it stays in `tests/flaky.spec.ts` with
the history in a comment.

**3. Retries and traces.** I changed one expected text on purpose (`'Could not load the books!'` in "shows an
error when the network fails") and added a temporary test that fails only on its first attempt, then ran
`npx playwright test --project=chromium --retries=1` ([`task4-4-3-retries-run.txt`](lab12-evidence/task4-4-3-retries-run.txt)):
**1 failed, 1 flaky, 63 passed**. Both changes were reverted.

Report: [`task4-4-3-report-failed-flaky.png`](lab12-evidence/task4-4-3-report-failed-flaky.png),
the flaky test with "Run ✘ / Retry #1 ✓" [`task4-4-3-report-flaky-test.png`](lab12-evidence/task4-4-3-report-flaky-test.png).
Trace of the retry (recorded because of `trace: 'on-first-retry'`):

- the failing action: `Expect "toHaveText" getByRole('alert')`, 5.0 s, error badge — [`task4-4-3-trace-failing-action.png`](lab12-evidence/task4-4-3-trace-failing-action.png)
- DOM before/after `Navigate`: [`task4-4-3-trace-dom-before-navigate.png`](lab12-evidence/task4-4-3-trace-dom-before-navigate.png),
  [`task4-4-3-trace-dom-after.png`](lab12-evidence/task4-4-3-trace-dom-after.png), [`task4-4-3-trace-dom-before.png`](lab12-evidence/task4-4-3-trace-dom-before.png)
  — the banner reads "Could not load the books." (with a period), which is the actual cause
- network tab: `products GET canceled … aborted` (the route), `me 200`, `app.js 200` — [`task4-4-3-trace-network.png`](lab12-evidence/task4-4-3-trace-network.png)
- console tab: `Failed to load resource: net::ERR_CONNECTION_FAILED` — [`task4-4-3-trace-console.png`](lab12-evidence/task4-4-3-trace-console.png)

A test that passes on the retry is **not** a good test: it failed once for no change in the code. The retry
keeps the pipeline moving, but the report labels it *flaky* precisely so that it is fixed.

**4. Workers** ([`task4-4-4-workers.txt`](lab12-evidence/task4-4-4-workers.txt)):

| `--project=chromium` | run 1 | run 2 |
|---|---|---|
| `--workers=1` | 64 passed, 1.4 min (92 s wall) | 1.5 min (98 s) |
| `--workers=4` | 64 passed, 31.2 s (38 s wall) | 32.8 s (41 s) |

≈ 2.8× faster with 4 workers. To show the danger, I added a temporary test that assumes "the next order number
is `ORD-(1001 + number of orders)`" (count, do something else for 700 ms, create)
([`task4-4-4-shared-state-workers.txt`](lab12-evidence/task4-4-4-shared-state-workers.txt)):

```
--workers=1 : 3/3 passed   (twice)
--workers=4 : 2 failed — Expected "ORD-1001", Received "ORD-1002" / "ORD-1003" / "ORD-1004"   (twice)
```

With one worker nobody else creates an order between the count and the create; with four, the checkout and API
tests do. (Placed in a file named `tmp-race.spec.ts` it passed even with 4 workers, because alphabetically it was
scheduled last, after all the other order-creating tests had finished: parallel bugs also depend on scheduling.)

### 4.5 Visual comparison

`tests/visual.spec.ts`: the Dune card (`toHaveScreenshot('dune-card.png')`), the full book list with the toast
**masked**, and the optional **ARIA snapshot** of the main navigation (`toMatchAriaSnapshot`, with a regex for
the changing cart count).

```bash
docker run --rm --ipc=host --user $(id -u):$(id -g) -e HOME=/tmp -v "$PWD":/work -w /work \
  mcr.microsoft.com/playwright:v1.66.1-noble npx playwright test tests/visual.spec.ts --project=chromium
#  → ✘ "A snapshot doesn't exist at …/dune-card-chromium-linux.png, writing actual."   (task4-5-first-run-no-baseline.txt)
docker run … npx playwright test tests/visual.spec.ts --update-snapshots      # → 13 passed, 8 baselines
docker run … npx playwright test tests/visual.spec.ts                         # → 13 passed (compare)
```

I looked at the eight baselines before committing them (`tests/visual.spec.ts-snapshots/*-linux.png`) — that is
how the unreadable header buttons were noticed. Only Linux baselines exist: they are what CI checks, and CI runs
in the same image.

Changing `.card { border: 1px solid #ccc }` to `#c33` ([`task4-5-css-change-fails.txt`](lab12-evidence/task4-5-css-change-fails.txt)):

```
✘ the book card looks as expected          812 pixels (ratio 0.02 of all image pixels) are different.
✘ the book list looks as expected, …       4904 pixels (ratio 0.01 of all image pixels) are different.
✓ the main navigation has the expected structure       ← the ARIA snapshot does not care about colours
```

Report with expected / actual / diff: [`task4-5-report-visual-diff.png`](lab12-evidence/task4-5-report-visual-diff.png),
side by side: [`task4-5-report-visual-side-by-side.png`](lab12-evidence/task4-5-report-visual-side-by-side.png); the raw
images `task4-5-dune-card-expected.png`, `-actual.png`, `-diff.png`. The CSS was restored.

### 4.6 CI

`.github/workflows/playwright.yml`. Differences from the lab's file, and why:

- **Action versions checked on 2026-12-20** (`gh api repos/<action>/releases/latest`): `actions/checkout` v7.0.1,
  `actions/setup-node` v7.2.0, `actions/upload-artifact` v7.0.2 → I use `@v7` for all three (the lab had v6/v4/v4).
- The job runs **in the container `mcr.microsoft.com/playwright:v1.66.1-noble`** (`options: --user 1001`), so the
  browsers and system libraries are preinstalled and the screenshots are drawn exactly as in the image that
  produced the baselines. Therefore no `npx playwright install --with-deps` step. The image tag must be changed
  together with `@playwright/test`.
- `node-version: 24` (the current LTS, same as local) instead of `lts/*`, for a reproducible toolchain; `npm ci`;
  `npm run typecheck` before the tests.
- `retries` is 1, `forbidOnly` is on and the server is started fresh because `CI` is set.

Runs:

- **Green run (main, push of `912bd83`):** <https://github.com/ceciliagalvaoo/playwright-demo/actions/runs/50659851257>
  — **265 passed** in 2.9 min: setup 1, chromium 66, firefox 66, webkit 66, mobile 66; the visual baselines
  created in Docker matched on the first CI run. Log: [`task4-6-ci-green-run-log.txt`](lab12-evidence/task4-6-ci-green-run-log.txt),
  page: [`task4-6-ci-green-run.png`](lab12-evidence/task4-6-ci-green-run.png).
- **Red run (failing pull request):** PR <https://github.com/ceciliagalvaoo/playwright-demo/pull/1>
  (branch `demo/failing-test`, one commit changing the smoke test to expect "Dune Messiah"), run
  <https://github.com/ceciliagalvaoo/playwright-demo/actions/runs/50660591279> — **4 failed, 261 passed**: the
  smoke test failed in all four projects, also on its retry:
  ```
  ✘ [chromium] › tests/smoke.spec.ts:4:1 › the home page lists the books @smoke (retry #1)
  Error: expect(locator).toContainText(expected) failed
  Expected substring: "Dune Messiah"
  Received string:    "DuneFrank Herbert€12.9925 in stockAdd to cart"
  ```
  Log: [`task4-6-ci-red-run-log.txt`](lab12-evidence/task4-6-ci-red-run-log.txt); pages:
  [`task4-6-ci-red-run.png`](lab12-evidence/task4-6-ci-red-run.png), [`task4-6-ci-red-pr-checks.png`](lab12-evidence/task4-6-ci-red-pr-checks.png).
- **Downloaded reports** (`gh run download <run id> -n playwright-report -D <folder>`, then
  `npx playwright show-report <folder>/playwright-report`): green [`task4-6-ci-green-report.png`](lab12-evidence/task4-6-ci-green-report.png)
  (265 passed, 0 failed, 0 flaky); red [`task4-6-ci-red-report.png`](lab12-evidence/task4-6-ci-red-report.png) and the
  failed test [`task4-6-ci-red-report-test.png`](lab12-evidence/task4-6-ci-red-report-test.png). Trace of the retry, opened from
  the artifact with `npx playwright show-trace test-results/smoke-the-home-page-lists-the-books-chromium-retry1/trace.zip`:
  [`task4-6-ci-red-trace.png`](lab12-evidence/task4-6-ci-red-trace.png) — the failing `toContainText` on `getByTestId('book-4')`
  with the Dune card highlighted, showing the actual title "Dune".

**Required check:** branch protection on `main` requires the status check **`ui-tests`** (the job name), with
"require branches to be up to date" (`strict: true`). Verified with
`gh api repos/ceciliagalvaoo/playwright-demo/branches/main/protection --jq .required_status_checks` →
`"contexts":["ui-tests"], "strict": true`. With the red run, `gh pr view 1 --json mergeStateStatus` reports
**`BLOCKED`** (check `ui-tests`: `FAILURE`). The PR was not merged.

**Connection to the pipeline of Lab 10.** In `pipeline.yml`, the UI tests belong in the E2E/UI step of the
`image` job, *after* the image has been built and started (e.g. `docker run -d -p 3000:3000 …` and a health
check) and *before* the image is pushed/published: `BASE_URL=http://localhost:3000 npx playwright test`. The
config would read `baseURL: process.env.BASE_URL ?? 'http://localhost:3000'` and drop `webServer` when
`BASE_URL` is set, so the tests exercise the built artefact instead of the source.

### Questions

1. **Time saved by `storageState` / who must not use it.** Measured: ~0.1 s per checkout test, not visible in
   the suite time (details in 4.1) — because logging in to this local toy server costs 183 ms. Tests that must
   *not* use it: everything that tests signing in or being signed out (`login.spec.ts`: wrong password,
   protected checkout, sign in, sign out, the hidden alert) and the API tests that start without a session
   (`api.spec.ts`, `isolation.spec.ts`). Also no test that uses the shared state may **sign out**: the logout
   deletes the session on the server, and every other test using the same cookie would be signed out.
2. **Page objects.** Benefits: one place per page for locators (a UI change = one edit), tests read as user
   intentions (`checkoutPage.fill(validCheckout)`), reusable actions, fixtures can prepare the page. Dangers:
   assertions hidden inside methods (a test that "passes" without saying what it checks), god objects with every
   possible action, an extra layer to read when debugging, and locators that drift from what the test means.
   Overkill for a page used by one or two tests, or for small one-off tests (this lab's login form: three fields).
3. **Projects vs running three times by hand.** One command and one report for all browsers, with the project
   name on every result; per-project settings (device, viewport, touch, `storageState`); dependencies (setup
   runs once before all); the same filters/tags/workers apply to all; parallelism *across* browsers; per-project
   snapshot names and skips; CI configuration in one place.
4. **Shared server state and workers.** With one worker, tests run one after another, so a test that counts or
   assumes "the next order number" sees only what it and its predecessors did — deterministic. With several
   workers, other tests write to the same server *in between* its steps (demonstrated: `ORD-1001` expected,
   `ORD-1002…1004` received). Design: every test creates its own data with unique values, asserts only about
   its own data, never assumes global counts or emptiness, cleans up if needed, and does not destroy shared
   things (e.g. the stored session). Run with `--repeat-each` and several workers to prove it.
5. **Retries.** Acceptable as a safety net for causes outside the test's control (a CI machine hiccup, an
   external service) — with traces recorded, as configured. Not as a fix. The "flaky" mark means: this test failed
   and then passed without a change — open the trace of the failed attempt, find the race or the dependency, and
   fix the test (or the app); treat a growing flaky list as a bug backlog.
6. **Smoke tests.** The 7 tagged: home page lists the books, loading → books, add a book to the cart, the cart
   total, a correct login, placing an order, the API order flow. They cover the critical path of the shop (see,
   buy, pay) in ~13 s. In a pipeline the smoke suite runs first/on every commit and after each deployment: fast
   feedback that the build is usable, and a gate before the slower full suite (all browsers, visual tests).

---

## Task 5 — UI tests of this project

Task 5 was done in this repository, in #378, #379 and the browser test of US-18 (#124), all merged by 2026-12-20. The application renders its pages on the server and its browser tests are written with **Playwright for Python** (1.64.1, with pytest-playwright 0.10.0), the same API as Playwright Test: a saved login instead of a setup project, pytest fixtures instead of Playwright fixtures, and the marker `ui_smoke` instead of a tag.

| Step of Task 5 | Where |
|---|---|
| 1. Plan of three stories (US-04 booking, US-11 rescheduling, US-17 patient deactivation): scenario, preconditions, locators, what makes the test pass | [ui-tests.md](ui-tests.md) §2–§4 |
| 2. Structure: a login once per role saved with `storage_state` (the role of the setup project), page objects (`LoginPage`, `AppointmentsPage`, `AppointmentForm`), fixtures for accounts, doctors, patients and clean-up, `data-testid` only where role, label and text are not enough | [ui-tests.md](ui-tests.md) §1, [`tests/e2e/conftest.py`](../tests/e2e/conftest.py), [`tests/e2e/pages.py`](../tests/e2e/pages.py) |
| 3. Network control and data through the API | [`tests/e2e/test_network_and_api.py`](../tests/e2e/test_network_and_api.py): what the edit form sends (`page.expect_request`), a save answered two seconds late (`page.route`), the stylesheet failing to load (`route.abort`); a patient and an appointment created through the JSON API with `page.request` |
| 4. Two browsers and a smoke subset | every test in Chromium, the `ui_smoke` subset (11 cases) also in Firefox |
| 5. In the CI pipeline with the report as an artifact | the `E2E` job of [ci.yml](../.github/workflows/ci.yml), against the container of the image built for the commit, before the image is published; an HTML report per browser in the artifact `test-results-e2e` on every run, screenshots, videos and traces of failed tests in `playwright-results` ([pipeline.md](pipeline.md)) |
| 6. A bug found by the tests, in the format of Task 2 | [ui-tests.md](ui-tests.md) §5, and below |

The pages send no requests from JavaScript, so there is no loading or empty state of a client to mock, as the lab suggests for a single-page site. Network control is used instead for what a server-rendered page can get wrong: the data a form sends, a slow answer, and a resource that fails.

**Green pipeline with the Playwright report:** the `main` run [50676277848](https://github.com/ceciliagalvaoo/hospital-devops/actions/runs/50676277848) (commit `7bbde66`, the merge of #124), every job successful, including Publish, Verify image and Deploy to test. Its HTML reports are kept in [lab12-evidence/project/](lab12-evidence/project/):

| Browser | Tests | Result | Report |
|---|---|---|---|
| Chromium | every `e2e` test | 58 passed, 1 skipped (the deliberate failure, which runs only on request), in 55 s | [`e2e-chromium.html`](lab12-evidence/project/e2e-chromium.html), [screenshot](lab12-evidence/project/e2e-chromium-report.png) |
| Firefox | `e2e and ui_smoke` | 11 passed, in 23 s | [`e2e-firefox.html`](lab12-evidence/project/e2e-firefox.html), [screenshot](lab12-evidence/project/e2e-firefox-report.png) |
| WebKit | not run | needs system libraries installed with administrator rights, as in Task 0 | |

On the developer's computer the whole suite also passed in Firefox (50 tests, 2026-12-20, before the tests of #379 and #124 were added).

**What changed with the structure of Task 4** ([ui-tests.md](ui-tests.md) §1):

- Logging in once per role: the 50 tests took 115 s before and 84 s after on the developer's computer; in CI, where a login is fast, the tests went from 50.7 s (PR #382) to 47.1 s (PR #383). The same answer as Task 4.1: the saved state saves little when logging in is cheap.
- As in Task 4 (question 1), a test that logs out must not use the saved state: logging out ends the session on the server. The first run with saved logins showed it, when the account test logged out the saved administrator and every later administrator test failed; the tests that log out log in through the form.

**Bug report** (found while extending the small-screen test for #379, fixed in the same pull request):

- **Title:** The appointment list scrolls the whole page horizontally on a 320 px screen when it has appointments.
- **Steps:** Log in as a receptionist on a screen 320 px wide; open *Appointments* with at least one scheduled appointment.
- **Expected:** The page is as wide as the screen; only the table scrolls, inside its region.
- **Actual:** The page is 657 px wide. The hidden texts of the "Change", "Cancel" and "Record consultation" links (`visually-hidden`, absolutely positioned) are not contained by the scrolling region, so they widen the page.
- **Evidence:** the small-screen test visited every page with empty lists only. `test_small_screen.py::test_lists_with_rows_and_actions_fit_a_320_px_screen` fails without the fix ("the appointment list with rows for the receptionist scrolls horizontally") and passes with it.
- **Fix:** `.results { position: relative; }` in `app/static/styles.css`.

A second finding, not a bug: the browser test of the CSV export (#124) showed that browsers submit the line breaks of a text area as CRLF, so consultation notes are saved and exported with CRLF line breaks ([us-18-automated-tests.md](testing/us-18-automated-tests.md)).
