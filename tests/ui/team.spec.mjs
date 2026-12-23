// «Η ομάδα μου»: set-up, prices, options, trades and their undo (public edition); the game's team (personal).
import { test, expect } from "@playwright/test";
import { open, checkLayout, checkNoOverlap, buildTeam, stored, option, isPhone } from "./helpers.mjs";

const C = "#team .tm-courtcard";                 // the user's court (the best-team card has another)
const court = (page) => page.locator(`${C} .chip[data-fid]`);
const header = (page) => page.locator("#team .tm-top");
const tradeRows = (page) => page.locator("#team li.tm-item.tm-trade");

// «Undo all», «Save» and the trades left are in «⋯ Επιλογές»; only ↶ stays on the screen
async function fromMenu(page, id) {
  await page.locator("#tmMore").click();
  await page.locator(`#tmMenu #${id}`).click();
}
const undoAll = (page) => fromMenu(page, "mUsed");
// the steps' text, the folded ones included (innerText skips a closed <details>)
const stepsText = async (page) => (await page.locator("#tmTodo li.tm-item").allTextContents()).join("\n");

async function savedTeam(page) {
  await open(page, "public", { tab: "team" });
  await buildTeam(page);
  await page.locator("#tmFinish").click();
  await expect(court(page)).toHaveCount(11);
}

test.describe("public edition", () => {
  test("set-up: a new user starts from the proposed team, swaps a player, saves", async ({ page }) => {
    await open(page, "public", { tab: "team" });
    await page.locator("#tmStartBest").click();
    await expect(page.locator("#team .tm-setchip")).toHaveCount(11);
    await expect(page.locator("#tmStartBest")).toHaveCount(0);
    const best = await page.evaluate(() => P.best_team.team.map((p) => p.id).sort((a, b) => a - b));
    const ids = await page.locator("#team .tm-setchip").evaluateAll((els) => els.map((e) => Number(e.dataset.set)).sort((a, b) => a - b));
    expect(ids).toEqual(best);
    // today's prices are the purchase prices until the user writes his own
    const prices = await page.evaluate(() => P.best_team.team.map((p) => P.players.find((r) => r.fantasy_id === p.id)?.price));
    expect(prices.every((x) => x != null)).toBeTruthy();
    // a player he doesn't have: out, and the place is free again
    await page.locator("#team .tm-setchip").first().click();
    await page.locator("#tmSetRm").click();
    await expect(page.locator("#team .tm-setchip")).toHaveCount(10);
    await expect(page.locator("#tmFinish")).toBeDisabled();
    await page.locator("#team .tm-slot").first().click();
    await page.locator("#sheet [data-p]").first().click();
    await expect(page.locator("#tmFinish")).toBeEnabled();
    await page.locator("#tmFinish").click();
    await expect(court(page)).toHaveCount(11);
  });

  // PR 94: a proposed player who is no longer in the players' list is left out, and the message says how many
  // (before, the team came in short without a word). Expected: the PR 94 description.
  for (const [drop, msg] of [[0, "άλλαξε όσους δεν έχεις"], [1, "1 παίκτης δεν βρέθηκε"], [2, "2 παίκτες δεν βρέθηκαν"]]) {
    test(`set-up: «start from the proposed team» with ${drop} of its players missing from the list`, async ({ page }) => {
      await page.route(/\/predictions\.json(\?|$)/, async (route) => {
        if (route.request().method() !== "GET") return route.continue();   // the refresh check is a HEAD (no body)
        const r = await route.fetch(), j = await r.json();
        const gone = new Set(j.best_team.team.slice(0, drop).map((p) => p.id));
        await route.fulfill({ response: r, json: { ...j, players: j.players.filter((p) => !gone.has(p.fantasy_id)) } });
      });
      await open(page, "public", { tab: "team" });
      await page.locator("#tmStartBest").click();
      await expect(page.locator("#tmtoast")).toContainText(msg);
      await expect(page.locator("#team .tm-setchip")).toHaveCount(11 - drop);
      if (drop) await expect(page.locator("#tmFinish")).toBeDisabled();     // the gaps must be filled first
    });
  }

  test("set-up: empty court, pick 11, purchase price, over-budget warning, remove, save", async ({ page }) => {
    const errors = await open(page, "public", { tab: "team" });
    await expect(page.locator("#team .tm-h")).toHaveText("Φτιάξε την ομάδα σου");
    await expect(page.locator("#tmFinish")).toBeDisabled();
    await buildTeam(page);
    await checkLayout(page, "set-up");
    await checkNoOverlap(page, "#team .tm-setchip", "set-up chips");

    // the offset-20 picks cost more than 100: warned, not blocked
    await expect(page.locator(".tm-over")).toContainText("Πάνω από το budget");
    // purchase price, with a comma, as a Greek keyboard types it
    const chip = page.locator("#team .tm-setchip").first();
    await chip.click();
    await page.locator("#tmSetPrice").fill("abc");
    await page.locator("#tmSetOk").click();
    await expect(page.locator("#tmSetPrice")).toBeVisible();           // invalid: the sheet stays
    await page.locator("#tmSetPrice").fill("4,5");
    await page.keyboard.press("Enter");
    await expect(chip.locator(".cp")).toHaveText(/^4\.5/);
    // every price down to 8: under budget, the warning goes
    for (let i = 0; i < 11; i++) {
      await page.locator("#team .tm-setchip").nth(i).click();
      await page.locator("#tmSetPrice").fill("8");
      await page.keyboard.press("Enter");
    }
    await expect(page.locator(".tm-over")).toHaveCount(0);
    await expect(page.locator("#team .tm-money")).toContainText("Credits 12.0/100");
    // remove one, the slot comes back and saving waits
    await page.locator("#team .tm-setchip").first().click();
    await page.locator("#tmSetRm").click();
    await expect(page.locator("#team .tm-setchip")).toHaveCount(10);
    await expect(page.locator("#tmFinish")).toBeDisabled();
    await page.locator("#team .tm-slot").first().click();
    await page.locator("#tmList .tm-pick").nth(30).click();
    await page.locator("#tmFinish").click();

    await expect(court(page)).toHaveCount(11);
    const t = await stored(page);
    expect(t.players).toHaveLength(11);
    expect(t.players.filter((x) => x.price === 8)).toHaveLength(10);
    expect(errors).toEqual([]);
  });

  test("saved team: game terms, 11 on the court, one CAP, no overlaps", async ({ page }) => {
    await savedTeam(page);
    await expect(header(page)).toContainText(/Credits \d+\.\d\/\d+\.\d/);
    await expect(header(page)).toContainText("Trades 0/4");
    await expect(header(page)).toContainText(/Round \d+/);
    await expect(page.locator(`${C} .lane h3`, { hasText: "Sixth man" })).toBeVisible();
    await expect(page.locator(`${C} .lane h3`, { hasText: "Bench (50% FPT)" })).toBeVisible();
    await expect(page.locator(`${C} .lane h3`, { hasText: "Head Coach" })).toBeVisible();
    await expect(page.locator(`${C} .chip.cap`)).toHaveCount(1);
    await checkNoOverlap(page, `${C} .chip[data-fid]`, "γήπεδο");
    await checkLayout(page, "saved team");
  });

  test("purchase price vs today: ▲/▼ on the chip, gain in the header", async ({ page }) => {
    await savedTeam(page);
    const t = await stored(page);
    t.players[0].price = Math.round((t.players[0].price - 1) * 10) / 10;     // bought 1.0 cheaper
    await page.evaluate((t) => localStorage.setItem("myteam_v1", JSON.stringify(t)), t);
    await page.reload();
    await expect(page.locator(`${C} .chip[data-fid="${t.players[0].id}"] .tm-up`)).toHaveText("▲1.0");
    await expect(header(page)).toContainText("gain");
  });

  test("player sheet: make CAP, change a place, correct the purchase price", async ({ page }) => {
    await savedTeam(page);
    const five = page.locator(`${C} .court .chip[data-fid]:not(.cap)`).first();
    const id = await five.getAttribute("data-fid");
    await five.click();
    await page.locator("#aCap").click();
    await expect(page.locator(`${C} .chip.cap[data-fid="${id}"]`)).toHaveCount(1);
    await expect(page.locator(`${C} .chip.cap`)).toHaveCount(1);

    const before = (await stored(page)).roles;
    await page.locator(`${C} .chip[data-fid="${id}"]`).click();
    await page.locator("#aSwap").click();
    await page.locator("#sheet [data-q]").first().click();
    const after = (await stored(page)).roles;
    expect(after).not.toEqual(before);

    await page.locator(`${C} .chip[data-fid="${id}"]`).click();
    await page.locator("#aPrice").click();
    await page.locator("#tmPrice").fill("3,3");
    await page.locator("#tmPriceOk").click();
    expect((await stored(page)).players.find((x) => String(x.id) === id).price).toBe(3.3);
  });

  test("options: each one works (behind «⋯ Επιλογές» on phone and PC)", async ({ page, context }, testInfo) => {
    await context.grantPermissions(["clipboard-read", "clipboard-write"]);
    await savedTeam(page);
    await expect(page.locator("#mBackup")).toHaveCount(0);           // closed until tapped

    await page.locator("#tmBankEdit").click();                      // Credits ✎, as Trades ✎
    await page.locator("#tmBank").fill("2,5");
    await page.locator("#tmBankOk").click();
    await expect(header(page)).toContainText("Credits 2.5/");

    await option(page, "mEdit");
    await expect(page.locator("#team .tm-h")).toHaveText("Αλλαγή ομάδας");
    await page.locator("#tmCancel").click();
    await expect(court(page)).toHaveCount(11);

    await option(page, "mMail");
    await expect(page.locator("#tmtoast")).toContainText("hello@coachdime.com");

    // backup link -> another device (empty storage) -> the same team
    const team = await stored(page);
    await option(page, "mBackup");
    let link = await page.evaluate(() => navigator.clipboard.readText().catch(() => ""));
    if (!link.includes("#t=")) link = await page.locator("#sheet textarea").inputValue();
    expect(link).toContain("#t=");
    await page.evaluate(() => localStorage.removeItem("myteam_v1"));
    await page.goto(link.replace(/^https?:\/\/[^/]+/, ""));
    await expect(court(page)).toHaveCount(11);
    expect((await stored(page)).players).toEqual(team.players);

    await option(page, "mDel");
    await page.locator("#tmDelOk").click();
    await expect(page.locator("#team .tm-h")).toHaveText("Φτιάξε την ομάδα σου");
    expect(await stored(page)).toBeNull();
  });

  test("backup link opened on another device (empty browser)", async ({ page, browser }, testInfo) => {
    await savedTeam(page);
    const team = await stored(page);
    const code = await page.evaluate(() => TEAM.encode(JSON.parse(localStorage.getItem("myteam_v1"))));
    const other = await browser.newContext(testInfo.project.use);
    const p2 = await other.newPage();
    await open(p2, "public", { tab: "today" });
    await p2.goto(`/public/index.html#t=${code}`);
    await p2.reload();
    await p2.locator(isPhone(testInfo) ? '#bnav button[data-t="team"]' : '#tabs button[data-t="team"]').click();
    await expect(p2.locator(`${C} .chip[data-fid]`)).toHaveCount(11);
    expect((await stored(p2)).players).toEqual(team.players);
    await other.close();
  });

  test("the move to coachdime.com: the old address's data comes along, never the sync code", async ({ page, browser }, testInfo) => {
    await savedTeam(page);
    await expect(page.locator(".movebar")).toHaveCount(0);           // only on <project>.pages.dev
    await page.evaluate(() => { localStorage.setItem("watch", JSON.stringify({ p1: 1 }));
      localStorage.setItem("tm_sync", JSON.stringify({ code: "ABCD2345" })); });
    const team = await stored(page);
    const link = await page.evaluate(() => moveLink());
    expect(link).toMatch(/^https:\/\/coachdime\.com\/#move=[A-Za-z0-9_-]+$/);
    const other = await browser.newContext(testInfo.project.use);
    const p2 = await other.newPage();
    await open(p2, "public", { tab: "today" });
    await p2.goto(`/public/index.html#${link.split("#")[1]}`);
    await p2.reload();
    expect(p2.url()).not.toContain("#move=");
    expect((await stored(p2)).players).toEqual(team.players);
    expect(await p2.evaluate(() => [localStorage.getItem("watch"), localStorage.getItem("tm_sync")]))
      .toEqual([JSON.stringify({ p1: 1 }), null]);
    await expect(p2.locator("#tmtoast")).toContainText("coachdime.com");
    await other.close();
  });

  test("the move backs the team up on the server; the new address and its Home Screen app link to it by themselves", async ({ page, browser }, testInfo) => {
    const store = new Map();
    const server = async (route) => {
      const req = route.request(), code = (new URL(req.url()).pathname.match(/api\/sync\/?(.*)$/)[1] || "").toUpperCase();
      if (req.method() === "POST") { store.set("ABCDEFGHJKMN", { data: req.postDataJSON().data, rev: 1 }); return route.fulfill({ status: 201, json: { code: "ABCDEFGHJKMN", rev: 1 } }); }
      const row = store.get(code);
      if (!row) return route.fulfill({ status: 404, json: { error: "unknown code" } });
      if (req.method() === "GET") return route.fulfill({ json: row });
      store.set(code, { data: req.postDataJSON().data, rev: row.rev + 1 });
      return route.fulfill({ json: { rev: row.rev + 1 } });
    };
    await page.route("**/api/sync**", server);
    await savedTeam(page);
    const team = await stored(page);
    const code = await page.evaluate(() => TEAM.backup());
    expect(code).toBe("ABCDEFGHJKMN");
    expect(store.get(code).data.players).toEqual(team.players);
    expect(await page.evaluate((c) => moveLink(c), code)).toMatch(/#move=[A-Za-z0-9_-]+&sync=ABCDEFGHJKMN$/);

    // the browser on the new address: the code links it and stays in a cookie for the Home Screen app
    const ctx = await browser.newContext(testInfo.project.use);
    const p2 = await ctx.newPage();
    await p2.route("**/api/sync**", server);
    await open(p2, "public", { tab: "team" });
    await p2.goto("/public/index.html#sync=ABCDEFGHJKMN");
    await p2.reload();
    expect(p2.url()).not.toContain("sync=");
    await expect.poll(async () => (await stored(p2))?.players).toEqual(team.players);
    expect(await p2.evaluate(() => JSON.parse(localStorage.getItem("tm_sync")).code)).toBe("ABCDEFGHJKMN");
    expect((await ctx.cookies()).find((c) => c.name === "cd_sync")?.value).toBe("ABCDEFGHJKMN");
    await ctx.close();

    // the Home Screen app: its own empty storage, only the cookie copied from the browser
    const app = await browser.newContext(testInfo.project.use);
    await app.addCookies([{ name: "cd_sync", value: "ABCDEFGHJKMN", url: testInfo.project.use.baseURL }]);
    const p3 = await app.newPage();
    await p3.route("**/api/sync**", server);
    await open(p3, "public", { tab: "team" });
    await expect.poll(async () => (await stored(p3))?.players).toEqual(team.players);
    await app.close();
  });

  test("the old address moves on to coachdime.com by itself, with the team and its backup code", async ({ page, browser }, testInfo) => {
    await savedTeam(page);
    const team = JSON.stringify(await stored(page));
    // the old address served from the local build; the new one only records where the page went
    const base = testInfo.project.use.baseURL;
    const ctx = await browser.newContext(testInfo.project.use);
    await ctx.route("https://hoopslab-beta.pages.dev/**", async (route) => {
      const u = new URL(route.request().url());
      await route.fulfill({ response: await route.fetch({ url: `${base}/public${u.pathname}${u.search}` }) });
    });
    let posted = null;
    await ctx.route("https://hoopslab-beta.pages.dev/api/sync**", async (route) => {
      posted = route.request().postDataJSON().data;
      await route.fulfill({ status: 201, json: { code: "ABCDEFGHJKMN", rev: 1 } });
    });
    await ctx.route("https://coachdime.com/**", (route) => route.fulfill({ body: "moved" }));
    const old = await ctx.newPage();
    await old.addInitScript((t) => { if (!sessionStorage.getItem("seeded")) { sessionStorage.setItem("seeded", "1");
      localStorage.setItem("myteam_v1", t); localStorage.setItem("a2hs", JSON.stringify({ at: Date.now(), never: true })); } }, team);
    await old.goto("https://hoopslab-beta.pages.dev/index.html");
    await expect.poll(() => old.url(), { timeout: 10000 }).toMatch(          // the page's URL keeps the #fragment
      /^https:\/\/coachdime\.com\/#move=[A-Za-z0-9_-]+&sync=ABCDEFGHJKMN$/);
    expect(posted.players).toEqual(JSON.parse(team).players);      // backed up before leaving
    await ctx.close();
  });

  test("the move keeps a different team already there unless the user says so", async ({ page }) => {
    await savedTeam(page);
    const mine = await stored(page);
    const other = { ...mine, bank: (Number(mine.bank) || 0) + 1 };
    const code = await page.evaluate((t) => { let bin = "";
      for (const b of new TextEncoder().encode(JSON.stringify({ myteam_v1: JSON.stringify(t) }))) bin += String.fromCharCode(b);
      return btoa(bin).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, ""); }, other);
    page.once("dialog", (d) => d.dismiss());
    await page.goto(`/public/index.html#move=${code}`);
    await page.reload();
    expect((await stored(page)).bank).toEqual(mine.bank);
  });

  test("restore from a pasted backup link", async ({ page }) => {
    await savedTeam(page);
    const code = await page.evaluate(() => TEAM.encode(JSON.parse(localStorage.getItem("myteam_v1"))));
    const team = await stored(page);
    await page.evaluate(() => localStorage.removeItem("myteam_v1"));
    await page.reload();
    await page.locator("#tmRestore").click();
    await page.locator("#tmLink").fill(`https://example.org/#t=${code}`);
    await page.locator("#tmLinkOk").click();
    await expect(court(page)).toHaveCount(11);
    expect((await stored(page)).players).toEqual(team.players);
  });

  test("trades: done ones count, Trades n/4, undo brings the team back exactly", async ({ page }) => {
    await savedTeam(page);
    await page.locator("#tmConfirm").click();
    const before = await stored(page);
    await expect(tradeRows(page).first()).toBeVisible();
    await tradeRows(page).first().locator(".tm-done").click();
    await tradeRows(page).first().locator(".tm-done").click();
    await expect(header(page)).toContainText("Trades 2/4");
    const mid = await stored(page);
    expect(mid.players.map((x) => x.id)).not.toEqual(before.players.map((x) => x.id));
    // sold at today's price: bank = before + out(today) - in
    expect(mid.bank).not.toBeNaN();

    await undoAll(page);
    await page.locator("#tmUndoOk").click();
    const after = await stored(page);
    for (const k of ["players", "bank", "roles", "captain"]) expect(after[k]).toEqual(before[k]);
    await expect(header(page)).toContainText("Trades 0/4");
  });

  test("✕ as in the game: take players off, empty places, save only when full; cancel leaves the team as it was", async ({ page }) => {
    await savedTeam(page);
    await page.locator("#tmConfirm").click();
    const before = await stored(page);
    const first = page.locator(`${C} .court .chip[data-fid]`).first();
    const outId = Number(await first.getAttribute("data-fid"));
    await first.click();
    await page.locator("#aOut").click();
    await expect(page.locator("#team [data-fill]")).toHaveCount(1);
    await expect(page.locator("#tmSellOk")).toBeDisabled();
    await expect(page.locator("#tmSellOk")).toHaveText("Λείπουν 1");
    expect(await stored(page)).toEqual(before);                         // nothing saved while a place is empty

    await page.locator("#team [data-off]").first().click();             // a second one off
    await expect(page.locator("#team [data-fill]")).toHaveCount(2);
    await page.locator("#tmSellNo").click();                            // cancel: the team as it was
    await expect(court(page)).toHaveCount(11);
    expect(await stored(page)).toEqual(before);

    await page.locator(`${C} .chip[data-fid="${outId}"]`).click();
    await page.locator("#aOut").click();
    await page.locator("#team [data-fill]").click();
    const inId = Number(await page.locator("#tmList [data-n]").first().getAttribute("data-n"));
    await page.locator("#tmList [data-n]").first().click();
    await expect(page.locator("#tmSellOk")).toBeEnabled();
    await page.locator("#tmSellOk").click();
    await expect(court(page)).toHaveCount(11);
    await expect(header(page)).toContainText("Trades 1/4");
    const after = await stored(page);
    expect(after.players.map((x) => x.id)).toContain(inId);
    expect(after.players.map((x) => x.id)).not.toContain(outId);
    expect(after.bank).toBeGreaterThanOrEqual(0);
  });

  test("round started by the clock, no results yet: no trades proposed, «σε εξέλιξη», a note to record the game's trades", async ({ page }) => {
    await savedTeam(page);
    const pred = await page.evaluate(() => P.turns[0]);
    // 10 minutes after Turn 1's first tip-off (Athens time), the data not updated yet
    const t1 = await page.evaluate(([d, hm]) => athensMs(d, hm), [pred.date, pred.first_tip]);
    await page.clock.setFixedTime(new Date(t1 + 10 * 60 * 1000));
    await page.reload();
    await expect(header(page)).toContainText("σε εξέλιξη");
    await expect(tradeRows(page)).toHaveCount(0);
    await expect(page.locator("#team .tm-live")).toContainText("τρέχει");
    // not locked as in the game: a trade made there can still be recorded
    await page.locator(`${C} .court .chip[data-fid]`).first().click();
    await expect(page.locator("#aRep")).toBeEnabled();
    await expect(page.locator("#aOut")).toBeEnabled();
  });

  test("sync: a code links two devices; a change on one reaches the other", async ({ page, browser }, testInfo) => {
    // the server (functions/api/sync) stood in for by a shared in-memory store, as both devices see it
    const store = new Map();
    const server = async (route) => {
      const req = route.request(), code = (new URL(req.url()).pathname.match(/api\/sync\/?(.*)$/)[1] || "").toUpperCase().replace(/[^A-Z0-9]/g, "");
      if (req.method() === "POST") { store.set("ABCDEFGHJKMN", { data: req.postDataJSON().data, rev: 1 }); return route.fulfill({ status: 201, json: { code: "ABCDEFGHJKMN", rev: 1 } }); }
      const row = store.get(code);
      if (!row) return route.fulfill({ status: 404, json: { error: "unknown code" } });
      if (req.method() === "GET") return route.fulfill({ json: row });
      const b = req.postDataJSON();
      if (b.rev !== row.rev) return route.fulfill({ status: 409, json: { ...row, error: "conflict" } });
      store.set(code, { data: b.data, rev: row.rev + 1 });
      return route.fulfill({ json: { rev: row.rev + 1 } });
    };
    await page.route("**/api/sync**", server);
    await savedTeam(page);
    await page.locator("#tmMore").click();
    await page.locator("#mSync").click();
    await page.locator("#tmSyncNew").click();
    await expect(page.locator("#tmSyncShow")).toHaveText("ABCD-EFGH-JKMN");
    await page.locator("#sheet .x").click();

    // the other device: no team yet, joins with the code as a person types it
    const ctx2 = await browser.newContext({ baseURL: testInfo.project.use.baseURL, locale: "el-GR", timezoneId: "Europe/Athens" });
    const p2 = await ctx2.newPage();
    await p2.route("**/api/sync**", server);
    await open(p2, "public", { tab: "team" });
    await p2.locator("#tmSyncSetup").click();
    await p2.locator("#tmSyncCode").fill("abcd-efgh-jkmn");
    await p2.locator("#tmSyncJoin").click();
    await expect(court(p2)).toHaveCount(11);
    expect((await stored(p2)).players).toEqual((await stored(page)).players);

    // a change there goes up a moment later and comes down here when the page is back in view
    const chip = p2.locator(`${C} .court .chip[data-fid]:not(.cap)`).first();
    const id = Number(await chip.getAttribute("data-fid"));
    await chip.click();
    await p2.locator("#aCap").click();
    await expect.poll(() => store.get("ABCDEFGHJKMN").rev, { timeout: 8000 }).toBe(2);
    await page.evaluate(() => document.dispatchEvent(new Event("visibilitychange")));
    await expect.poll(async () => (await stored(page)).captain).toBe(id);
    await expect(page.locator(`${C} .chip.cap[data-fid="${id}"]`)).toHaveCount(1);

    // the watchlist travels with the team: ⭐ there (the players' tab star) shows up here
    const pid = await p2.evaluate(() => { const r = P.players.find((x) => x.person_id); setWatch(r.person_id, true); return r.person_id; });
    await expect.poll(() => store.get("ABCDEFGHJKMN").rev, { timeout: 8000 }).toBe(3);
    expect(Object.keys(store.get("ABCDEFGHJKMN").data.watch || {})).toEqual([pid]);
    await page.evaluate(() => document.dispatchEvent(new Event("visibilitychange")));
    await expect.poll(() => page.evaluate(() => Object.keys(JSON.parse(localStorage.getItem("watch") || "{}")))).toEqual([pid]);
    await ctx2.close();
  });

  test("round under way: no trades proposed (next round's wait for it to end), only swaps and CAP", async ({ page }) => {
    await page.route(/predictions\.json/, async (route) => {
      const res = await route.fetch();
      const p = await res.json();
      for (const x of p.players) if (x.turn === 1) x.actual = 7;       // turn 1 has been played
      p.trade_info = { ...(p.trade_info || {}), round: p.round + 1 };
      await route.fulfill({ response: res, json: p });
    });
    await savedTeam(page);
    await expect(page.locator("#team")).not.toContainText("Trades για το Round");
    await expect(tradeRows(page)).toHaveCount(0);
  });

  test("«Αναίρεση τελευταίας κίνησης»: one step back at a time, down to the round's start", async ({ page }) => {
    await savedTeam(page);
    await page.locator("#tmConfirm").click();
    const start = await stored(page);
    await tradeRows(page).first().locator(".tm-done").click();
    const one = await stored(page);
    await tradeRows(page).first().locator(".tm-done").click();
    await expect(header(page)).toContainText("Trades 2/4");

    await page.locator("#mUndoLast").click();                               // the second trade goes back
    let now = await stored(page);
    for (const k of ["players", "bank", "used"]) expect(now[k]).toEqual(one[k]);
    await expect(header(page)).toContainText("Trades 1/4");
    await page.locator("#mUndoLast").click();                               // the first one
    await page.locator("#mUndoLast").click();                               // the «confirmed» click
    now = await stored(page);
    for (const k of ["players", "bank", "roles", "captain"]) expect(now[k]).toEqual(start[k]);
    await expect(header(page)).toContainText("Trades 0/4");
  });

  test("«Αλλαγή ομάδας» after trades: the count starts again, but undo still brings back the round's team", async ({ page }) => {
    await savedTeam(page);
    await page.locator("#tmConfirm").click();
    const before = await stored(page);
    await tradeRows(page).first().locator(".tm-done").click();
    await tradeRows(page).first().locator(".tm-done").click();
    await expect(header(page)).toContainText("Trades 2/4");

    await option(page, "mEdit");                                   // edit the team, save it as it is
    await expect(page.locator("#team .tm-h")).toHaveText("Αλλαγή ομάδας");
    await page.locator("#tmFinish").click();
    await expect(header(page)).toContainText("Trades 0/4");        // not binding: the count starts again

    await undoAll(page);                                   // …but the undo is still there
    await expect(page.locator("#sheet")).toContainText("Αναίρεση των κινήσεων");
    await page.locator("#tmUndoOk").click();
    const after = await stored(page);
    for (const k of ["players", "bank"]) expect(after[k]).toEqual(before[k]);
  });

  test("«Save»: «Undo all» goes back there, not to the round's start; the count stays", async ({ page }) => {
    await savedTeam(page);
    await page.locator("#tmConfirm").click();
    await tradeRows(page).first().locator(".tm-done").click();              // e.g. last round's trade, recorded late
    const mark = await stored(page);
    await fromMenu(page, "mCp");
    await page.locator("#tmCpOk").click();
    await expect(header(page)).toContainText("Trades 1/4");
    await expect(page.locator("#mUndoLast")).toHaveCount(0);                // nothing to undo at the mark
    await page.locator("#tmMore").click();
    await expect(page.locator("#tmMenu #mCp")).toBeVisible();
    await expect(page.locator("#tmMenu #mUsed")).toHaveCount(0);
    await header(page).locator("h2").click();                               // closes the menu
    await tradeRows(page).first().locator(".tm-done").click();
    await expect(header(page)).toContainText("Trades 2/4");
    await undoAll(page);
    await page.locator("#tmUndoOk").click();
    const now = await stored(page);
    for (const k of ["players", "bank", "roles", "captain"]) expect(now[k]).toEqual(mark[k]);
    await expect(header(page)).toContainText("Trades 1/4");
  });

  test("trades left can be declared (the game counts more than the app saw): the proposals follow", async ({ page }) => {
    await savedTeam(page);
    await expect(page.locator("#tmLeft")).toHaveValue("4");        // at the «same team?» step
    await page.locator("#tmLeft").selectOption("1");
    await expect(header(page)).toContainText("Trades 3/4");
    await page.locator("#tmConfirm").click();
    expect(await tradeRows(page).count()).toBeLessThanOrEqual(1);   // not 4 again

    await expect(page.locator("#tmTrades")).toHaveCount(0);         // the header only shows the count
    await fromMenu(page, "mTrades");                                // and later, from «⋯ Επιλογές»
    await page.locator('#sheet [data-left="0"]').click();
    await expect(header(page)).toContainText("Trades 4/4");
    await expect(tradeRows(page)).toHaveCount(0);
    await fromMenu(page, "mTrades");
    await page.locator('#sheet [data-left="4"]').click();
    await expect(header(page)).toContainText("Trades 0/4");
    await expect(tradeRows(page).first()).toBeVisible();
    await checkLayout(page, "trades left");
  });

  test("tapping a proposed trade opens the two players side by side; a trade the credits can't pay yet is locked", async ({ page }) => {
    await savedTeam(page);
    await page.locator("#tmConfirm").click();
    const row = tradeRows(page).first();
    const [out, inn] = await row.locator(".tm-what > b").allInnerTexts();
    await row.locator(".tm-what > b").first().click();
    await expect(page.locator("#sheet table.h2h")).toBeVisible();
    await expect(page.locator("#sheet h2")).toContainText(`${out} vs ${inn}`);
    await expect(page.locator("#sheet table.h2h thead .tb")).toHaveCount(2);      // the round has 2 turns: each one's T1/T2
    await expect(page.locator("#sheet table.h2h thead .tb").first()).toHaveText(/^T[12]$/);
    await page.keyboard.press("Escape");
    // no credits left: a trade that costs more than it frees waits for the others
    await page.evaluate(() => { const t = JSON.parse(localStorage.getItem("myteam_v1")); t.bank = 0; localStorage.setItem("myteam_v1", JSON.stringify(t)); });
    await page.reload();
    for (const b of await page.locator("#team li.tm-trade .tm-done").all()) {
      if (await b.getAttribute("title")) await expect(b).toBeDisabled();   // greyed: the credits don't reach yet
      else await expect(b).toBeEnabled();
    }
  });

  test("all the proposed trades together fit in the credits left", async ({ page }) => {
    await savedTeam(page);
    await page.locator("#tmConfirm").click();
    for (let n = 0; n < 11 && await tradeRows(page).count(); n++) {
      await tradeRows(page).first().locator(".tm-done").click();
      expect((await stored(page)).bank).toBeGreaterThanOrEqual(-1e-9);
    }
    const t = await stored(page);
    expect(t.used.n).toBeGreaterThan(0);
    expect(t.bank).toBeGreaterThanOrEqual(0);
  });

  test("«Κράτα τον» removes the player's trade and re-plans; undo brings it back", async ({ page }) => {
    await savedTeam(page);
    await page.locator("#tmConfirm").click();
    const first = tradeRows(page).first();
    const out = (await first.locator(".tm-what b").first().innerText()).trim();
    await first.locator("[data-keep]").click();
    await expect(page.locator("#team .tm-kept")).toContainText(out);
    await expect(page.locator('#team li.tm-item.tm-trade .tm-what > b:first-child', { hasText: out })).toHaveCount(0);
    await page.locator("#team [data-unkeep]").first().click();
    await expect(page.locator("#team .tm-kept")).toHaveCount(0);
  });

  test("«Όχι τον X, πρότεινε άλλον» drops that player from the trades and re-plans; undo brings him back", async ({ page }) => {
    await savedTeam(page);
    await page.locator("#tmConfirm").click();
    const btn = page.locator("#team [data-avoid]").first();
    const name = (await btn.getAttribute("title")).match(/Όχι τον (.+), πρότεινε/)[1].trim();
    const before = await tradeRows(page).allInnerTexts();
    await btn.click();
    await expect(page.locator("#team .tm-kept")).toContainText(name);
    const after = await tradeRows(page).allInnerTexts();
    expect(after.some((t) => t.includes(`vs ${name}`))).toBeFalsy();
    expect(after).not.toEqual(before);
    await page.locator("#team [data-unavoid]").first().click();
    await expect(page.locator("#team .tm-kept")).toHaveCount(0);
  });

  test("drag a bench player onto a starter swaps them", async ({ page }, testInfo) => {
    test.skip(isPhone(testInfo), "touch drag is covered by the player sheet's «Αλλαγή θέσης»");
    await savedTeam(page);
    // a starter of the bench player's position, so the five keeps its G/F/C whatever the proposal was
    const bench = page.locator(`${C} .lane.bench .chip[data-fid]`).first();
    const pos = (await bench.locator(".ct span").first().innerText()).trim();
    const starter = page.locator(`${C} .court .chip[data-fid]`).filter({ has: page.locator(".ct span", { hasText: new RegExp(`^${pos}$`) }) }).first();
    const [b, s] = [await bench.getAttribute("data-fid"), await starter.getAttribute("data-fid")];
    await bench.dragTo(starter);
    const roles = (await stored(page)).roles;
    expect(roles[b]).toBe("5άδα");
    expect(roles[s]).not.toBe("5άδα");
  });
});

test.describe("player sheet on the team screen", () => {
  test("tapping a player shows the actions and, below them, his analysis and stats", async ({ page }) => {
    await savedTeam(page);
    await court(page).first().click();
    await expect(page.locator("#aRep")).toBeVisible();
    await expect(page.locator("#tmDetails")).toContainText(/Επόμενος αγώνας|Αγώνας/);
    await expect(page.locator("#tmDetails")).toContainText("Επόμενα 3 παιχνίδια");
    await expect(page.locator("#tmDetails")).not.toContainText("Δεν υπάρχουν προγραμματισμένοι αγώνες");
  });

  test("replacement: only players the credits allow, biggest gain first, and the trade applies", async ({ page }) => {
    await savedTeam(page);
    const t = await stored(page);
    const chip = court(page).first();
    const id = Number(await chip.getAttribute("data-fid"));
    await chip.click();
    await page.locator("#aRep").click();
    const max = await page.evaluate(([bank, id]) => bank + P.players.find((p) => p.fantasy_id === id).price, [t.bank, id]);
    const prices = await page.locator("#tmList [data-n]").evaluateAll((els) => els.map((e) => P.players.find((p) => p.fantasy_id === Number(e.dataset.n)).price));
    expect(prices.length).toBeGreaterThan(0);
    for (const p of prices) expect(p).toBeLessThanOrEqual(max + 1e-9);
    await expect(page.locator("#tmList [disabled]")).toHaveCount(0);
    const pick = Number(await page.locator("#tmList [data-n]").first().getAttribute("data-n"));
    await page.locator("#tmList [data-n]").first().click();
    const after = await stored(page);
    expect(after.players.some((x) => x.id === pick)).toBeTruthy();
    expect(after.bank).toBeGreaterThanOrEqual(0);
  });

  test("tapping NEW on a chip explains it instead of opening the player", async ({ page }) => {
    await savedTeam(page);
    const few = page.locator(`${C} .chip .few`).first();
    test.skip(!(await few.count()), "no newcomer in this team");
    await few.click();
    await expect(page.locator("#tip")).toContainText("Νέος στη EuroLeague");
    await expect(page.locator("#modal")).not.toHaveClass(/\bon\b/);
  });
});

test.describe("personal edition", () => {
  test("a player not registered with his club is marked with the roster icon (not the injury one) on the court", async ({ page }) => {
    await open(page, "personal", { tab: "team" });
    const chip = page.locator(`${C} .chip[data-fid="4061"]`);        // Mantzoukas: unregistered in the fixture
    await expect(chip.locator('use[href="#i-roster"]')).toHaveCount(1);
    await expect(chip.locator('use[href="#i-medic"]')).toHaveCount(0);
  });

  const fids = (page) => page.locator(`${C} .chip[data-fid]`).evaluateAll((els) => els.map((e) => e.dataset.fid).sort());

  test("the game's team: a trade goes into a draft on the court, «Ακύρωση Trades» brings the game's team back", async ({ page }) => {
    await open(page, "personal", { tab: "team" });
    const before = await fids(page);
    await court(page).first().click();
    await expect(page.locator("#aCap")).toHaveCount(0);            // lineup and CAP go through /lineup
    await expect(page.locator("#tmDetails")).toContainText(/Επόμενος αγώνας|Αγώνας/);
    await page.locator("#aRep").click();
    await expect(page.locator("#sheet h2")).toContainText("Αντικατάσταση");
    expect(await page.locator("#tmList [data-n]").count()).toBeGreaterThan(0);
    await page.locator("#tmList [data-n]").first().click();
    expect(await fids(page)).not.toEqual(before);
    await expect(page.locator("#team .tm-courtcard h2")).toContainText("Πρόχειρο");
    await expect(header(page)).toContainText("Trades 1/");
    await page.reload();                                            // the draft stays on this device
    await expect(page.locator("#team .tm-courtcard h2")).toContainText("Πρόχειρο");
    await page.locator("#tmDraftX").click();
    expect(await fids(page)).toEqual(before);
    await expect(page.locator("#tmDraftX")).toHaveCount(0);
    await expect(page.locator("#team .tm-courtcard h2")).not.toContainText("Πρόχειρο");
  });

  // the draft's two rules (owner, 13/10): it stays on this device, and it goes when the game's team changes
  async function draftTrade(page) {
    await court(page).first().click();
    await page.locator("#aRep").click();
    await page.locator("#tmList [data-n]").first().click();
    await expect(page.locator("#team .tm-courtcard h2")).toContainText("Πρόχειρο");
  }

  test("the draft never leaves the device: no request writes anything, nothing goes to the sync keys", async ({ page }) => {
    const writes = [];
    page.on("request", (r) => { if (r.method() !== "GET") writes.push(`${r.method()} ${r.url()}`); });
    await open(page, "personal", { tab: "team" });
    await draftTrade(page);
    await page.reload();
    await expect(page.locator("#team .tm-courtcard h2")).toContainText("Πρόχειρο");
    expect(writes).toEqual([]);
    const keys = await page.evaluate(() => Object.keys(localStorage));
    expect(keys).toContain("tm_draft");
    expect(keys).not.toContain("myteam_v1");          // the public edition's team
    expect(keys).not.toContain("tm_sync");            // the server copy's code
  });

  test("the draft goes by itself when the game's team changes (an update read the trades made there)", async ({ page }) => {
    await open(page, "personal", { tab: "team" });
    const before = await fids(page);
    await draftTrade(page);
    // what a new update looks like to the draft: the game's team (its signature) is no longer the one it was made on
    await page.evaluate(() => {
      const d = JSON.parse(localStorage.getItem("tm_draft"));
      d.sig = `${d.sig},999999`;
      localStorage.setItem("tm_draft", JSON.stringify(d));
    });
    await page.reload();
    await expect(page.locator("#team .tm-courtcard h2")).not.toContainText("Πρόχειρο");
    expect(await fids(page)).toEqual(before);
    expect(await page.evaluate(() => localStorage.getItem("tm_draft"))).toBeNull();
  });

  test("the game's team: ✕ and the trades left work on the draft", async ({ page }) => {
    await open(page, "personal", { tab: "team" });
    const before = await fids(page);
    await page.locator("#tmTrades").click();
    await page.locator("#sheet [data-left='1']").click();
    await expect(header(page)).toContainText(/Trades 3\/4/);
    await court(page).first().click();
    await page.locator("#aOut").click();
    await page.locator("#team [data-fill]").first().click();
    await page.locator("#tmList [data-n]").first().click();
    await page.locator("#tmSellOk").click();
    expect(await fids(page)).not.toEqual(before);
    await expect(header(page)).toContainText(/Trades 4\/4/);
    await page.locator("#tmDraftX").click();
    expect(await fids(page)).toEqual(before);
  });

  test("«Όχι τον X» on the game's team re-plans without him", async ({ page }) => {
    await open(page, "personal", { tab: "team" });
    const btn = page.locator("#team [data-avoid]").first();
    const name = (await btn.getAttribute("title")).match(/Όχι τον (.+), πρότεινε/)[1].trim();
    await btn.click();
    await expect(page.locator("#team .tm-kept")).toContainText(name);
    expect((await stepsText(page)).includes(`vs ${name}`)).toBeFalsy();
  });

  test("«Κράτα τον» re-plans and the expected points with the plan follow", async ({ page }) => {
    await open(page, "personal", { tab: "team" });
    const planned = () => header(page).locator(".tm-planned").innerText();
    const before = await planned();
    const trades = await stepsText(page);
    await page.locator("#team [data-keep]").first().click();
    await expect(page.locator("#team .tm-kept")).toBeVisible();
    expect(await stepsText(page)).not.toEqual(trades);
    expect(await planned()).not.toEqual(before);
    await page.locator("#team [data-unkeep]").first().click();
    await expect(header(page).locator(".tm-planned")).toHaveText(before);
  });

  test("the game's team: 11 on the court, credits from the game, no set-up, ✓ only on trades", async ({ page }) => {
    const errors = await open(page, "personal", { tab: "team" });
    await expect(court(page)).toHaveCount(11);
    await expect(page.locator("#team .tm-setchip")).toHaveCount(0);
    await expect(page.locator("#team li:not(.tm-trade) .tm-done")).toHaveCount(0);   // lineup and CAP go through /lineup
    await expect(header(page)).toContainText(/Credits \d+\.\d\/\d+\.\d/);
    await expect(page.locator(`${C} .chip.cap`)).toHaveCount(1);
    await checkNoOverlap(page, `${C} .chip[data-fid]`, "γήπεδο (προσωπική)");
    await checkLayout(page, "personal team");
    await court(page).first().click();
    await expect(page.locator("#modal")).toHaveClass(/\bon\b/);
    expect(errors).toEqual([]);
  });
});

test("phones: the court comes before the to-do list and the whole squad fits in one screen; PC: HC/6th left, bench right", async ({ page }, testInfo) => {
  await open(page, "personal", { tab: "team" });
  const card = page.locator("#team .tm-courtcard");
  const todo = page.locator("#team .tm-colL .card").first();
  const [c, d] = [await card.boundingBox(), await todo.boundingBox()];
  if (isPhone(testInfo)) {
    expect(c.y, "το γήπεδο πριν από τις προτάσεις").toBeLessThan(d.y);
    const room = await page.evaluate(() => innerHeight - document.querySelector("#bnav").getBoundingClientRect().height);
    expect(c.height, "όλη η ομάδα σε μία οθόνη").toBeLessThanOrEqual(room);
  } else {
    const floor = await page.locator("#team .tm-courtcard .tm-floor").boundingBox();
    for (const lane of ["six", "coach"]) expect((await page.locator(`${C} .tm-floor .lane.${lane}`).boundingBox()).x + 5).toBeLessThan(floor.x);
    expect((await page.locator(`${C} .tm-floor .lane.bench`).boundingBox()).x).toBeGreaterThan(floor.x + floor.width - 5);
  }
  await checkLayout(page, "court first");
  await checkNoOverlap(page, "#team .tm-courtcard .chip", "γήπεδο");
  // the team's summary scrolls away with the page (it isn't the page's sticky header)
  expect(await page.locator("#team .tm-top").evaluate((el) => getComputedStyle(el).position)).not.toBe("sticky");
});

test("a change doesn't throw you back to the top of the page", async ({ page }, testInfo) => {
  await open(page, "public", { tab: "team" });
  await buildTeam(page);
  await page.locator("#tmFinish").click();
  await expect(page.locator("#tmtoast")).not.toHaveClass(/\bon\b/, { timeout: 8000 });   // it would cover the chip
  await page.locator("#tmTodo details.tm-all summary").click();          // all the steps: a page long enough to scroll
  await page.locator("#team .tm-courtcard").scrollIntoViewIfNeeded();
  await page.mouse.wheel(0, 150);
  await page.waitForTimeout(300);
  const chip = page.locator("#team .tm-courtcard .court .chip:not(.cap)").last();   // mid-screen: at an edge Playwright scrolls by itself
  await chip.evaluate((el) => el.scrollIntoView({ block: "center" }));    // at an edge the click would scroll by itself
  const y = await page.evaluate(() => scrollY);
  expect(y).toBeGreaterThan(40);                // scrolled down: a jump to the top would show (centred, the PC page scrolls ~100px)
  await chip.click();
  await page.locator("#aCap").click();
  await expect(page.locator("#modal")).not.toHaveClass(/\bon\b/);
  await page.waitForTimeout(200);
  expect(Math.abs((await page.evaluate(() => scrollY)) - y)).toBeLessThan(5);
});

test("phones: a line above the court says how many steps are left and takes you to them; not on a PC", async ({ page }, testInfo) => {
  await open(page, "personal", { tab: "team" });
  const line = page.locator("#tmSteps");
  if (!isPhone(testInfo)) { await expect(line).toBeHidden(); return; }
  const n = (await page.locator("#tmTodo h2 small").innerText()).trim();     // «6 βήματα»
  await expect(line).toContainText(n);
  const [l, c] = [await line.boundingBox(), await page.locator(C).boundingBox()];
  expect(l.y).toBeLessThan(c.y);
  await line.click();
  await expect(page.locator("#tmTodo details.tm-all")).toHaveAttribute("open", "");   // the folded steps open too
  await expect.poll(() => page.locator("#tmTodo").evaluate((el) => Math.round(el.getBoundingClientRect().top))).toBeLessThan(40);
  await checkLayout(page, "steps line");
});

test("the toolbar keeps only ↶ and Credits ✎; «Undo all», «Save» and the trades left are in «⋯ Επιλογές»", async ({ page }, testInfo) => {
  await savedTeam(page);
  await page.locator("#tmConfirm").click();
  await tradeRows(page).first().locator(".tm-done").click();
  await tradeRows(page).first().locator(".tm-done").click();
  await expect(header(page)).toContainText("Trades 2/4");
  await expect(page.locator("#team .tm-toolbar button")).toHaveCount(1);     // ↶ only
  await expect(page.locator("#tmBankEdit")).toContainText("✎");
  await expect(page.locator("#mBank")).toHaveCount(0);
  if (isPhone(testInfo)) {
    await expect(page.locator("#mUndoLast .tm-ico")).toBeVisible();           // ↶, not the word
    await expect(page.locator("#mUndoLast .tm-lbl")).toBeHidden();
  } else {
    await expect(page.locator("#mUndoLast .tm-lbl")).toBeVisible();           // the word, not ↶
    await expect(page.locator("#mUndoLast .tm-ico")).toBeHidden();
  }
  await page.locator("#mUndoLast").click();
  await expect(header(page)).toContainText("Trades 1/4");
  await page.locator("#tmMore").click();
  for (const id of ["mUsed", "mCp", "mTrades"]) await expect(page.locator(`#tmMenu #${id}`)).toBeVisible();
  await checkLayout(page, "options menu");
  await page.locator("#tmMenu #mUsed").click();
  await page.locator("#tmUndoOk").click();
  await expect(header(page)).toContainText("Trades 0/4");
});

test("To do: the next step in front, the others folded under «+n βήματα ακόμα»; open stays open", async ({ page }) => {
  await savedTeam(page);
  await expect(page.locator("#tmTodo .tm-next-h")).toHaveText(/Επόμενο βήμα/i);
  await expect(page.locator("#tmTodo .tm-next li")).toHaveCount(1);
  await expect(page.locator("#tmTodo .tm-next #tmConfirm")).toBeVisible();   // first: «is it the same team?»
  const all = page.locator("#tmTodo details.tm-all");
  await expect(all).not.toHaveAttribute("open", "");
  await expect(tradeRows(page).first()).toBeHidden();
  await page.locator("#tmConfirm").click();
  await expect(page.locator("#tmTodo .tm-next li.tm-trade")).toHaveCount(1);  // then the first trade
  await all.locator("summary").click();
  await expect(tradeRows(page).nth(1)).toBeVisible();
  await tradeRows(page).first().locator(".tm-done").click();                  // a re-render keeps it open
  await expect(page.locator("#tmTodo details.tm-all")).toHaveAttribute("open", "");
});
