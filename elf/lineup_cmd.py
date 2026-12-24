"""Telegram /lineup: propose the best five / sixth man / captain, apply on confirmation.

python -m elf.lineup_cmd preview          -> sends the proposal with ✅/❌ buttons
python -m elf.lineup_cmd apply <nonce>    -> re-computes, checks it is the same proposal,
                                             writes it, reads the roster back to verify

Safety rails (any failure = nothing is written, you get a message saying why):
  * only lineup/captain are written, never trades
  * the proposal is recomputed at apply time and must match the confirmed one (nonce)
  * current roster must decode consistently: its five matches its formation_id and its
    court slots are ordered Guard -> Forward -> Center (our assumption about the layout)
  * players who already played are only moved in ways the game allows
  * after writing, the roster is read back and compared field by field
"""
from __future__ import annotations

import hashlib
import json
import sys
from html import escape

from . import checks, fantasy, notify, optimize
from .config import PUBLIC

POS = {"Guard": 0, "Forward": 1, "Center": 2}
LETTER = {"Guard": "G", "Forward": "F", "Center": "C"}
# league status_id values seen with a refused save (403 "The league status does not
# allow the request"): 2 = games of the round live / being scored
LOCKED_STATUS = {2}
LOCKED_MSG = ("🔒 Το παιχνίδι δεν δέχεται subs αυτή τη στιγμή (κλειδώνει όσο παίζονται ή "
              "βαθμολογούνται αγώνες). Δεν άλλαξε τίποτα — στείλε ξανά /lineup αργότερα, "
              "π.χ. το πρωί μετά το report των 11:00.")


# ------------------------------------------------------------------ telegram

def say(text: str, buttons: list | None = None):
    notify.send(text, buttons)


class Abort(RuntimeError):
    pass


# --------------------------------------------------------------------- state

def load_state():
    cfg = fantasy.config()
    md = cfg["current_matchday"]
    teams = fantasy.my_teams()
    if not teams:
        raise Abort("δεν βρέθηκε ομάδα Classic")
    team = teams[0]
    raw = fantasy.roster(team["id"], md["id"])
    players = raw.get("players") or []
    if len(players) != 11:
        raise Abort(f"το ρόστερ έχει {len(players)} παίκτες αντί για 11")

    pred = json.loads((PUBLIC / "predictions.json").read_text())
    xnow = {p.get("fantasy_id"): p.get("x_now") for p in pred.get("players", [])
            if p.get("fantasy_id") is not None}
    # a player whose team's game of the round is over has played, points or not (a DNP is 0, and the
    # game's rules for played players hold for him): 14/10, a DNP of turn 1 was proposed as captain
    team_of = {p.get("fantasy_id"): p.get("team") for p in pred.get("players", [])}
    done = checks.done_teams(pred)          # one definition for the update's checks and /lineup

    court = sorted([p for p in players if p["position"]["name"] in POS],
                   key=lambda p: p["court_position"])
    coach = [p for p in players if p["position"]["name"] not in POS]
    if len(court) != 10 or len(coach) != 1:
        raise Abort("μη αναμενόμενη σύνθεση ρόστερ (10 παίκτες + coach)")
    roles = {p["id"]: ("5άδα" if i < 5 else "6ος" if i == 5 else "πάγκος")
             for i, p in enumerate(court)}

    # --- sanity: our reading of court_position must agree with the game's formation
    forms = fantasy.formations(raw.get("formation_id"))
    five = court[:5]
    name = "-".join(str(sum(p["position"]["name"] == pos for p in five)) for pos in POS)
    if forms.get(name) != raw.get("formation_id"):
        raise Abort(f"το Starting five που διαβάζω ({name}) δεν ταιριάζει με το formation της ομάδας "
                    f"(id {raw.get('formation_id')}) — δεν αλλάζω τίποτα")
    # slot order inside the five: learn it from the current roster (the game uses C->F->G)
    seq = [POS[p["position"]["name"]] for p in five]
    if seq == sorted(seq, reverse=True):
        direction = -1   # Center, Forward, Guard
    elif seq == sorted(seq):
        direction = 1    # Guard, Forward, Center
    else:
        order = "".join(LETTER[p["position"]["name"]] for p in five)
        raise Abort(f"άγνωστη διάταξη θέσεων στο Starting five ({order}) — δεν αλλάζω τίποτα")

    squad = []
    for p in players:
        # three states: the game locks a player while his match is in progress (he keeps his exact
        # role and slot), and once it is over the played rules apply (valued at his actual points).
        # "in progress" = a live score but the game not over yet (match_played still False and his
        # team not in done); a finished match may show either its match_played flag or a done team.
        finished = bool(p.get("match_played")) or team_of.get(p["id"]) in done
        started = bool(p.get("match_played")) or bool(p.get("pts"))  # the game has him on court
        played = started or finished                         # on court with real points, not xFPT
        pos = p["position"]["name"]
        squad.append({
            "id": p["id"], "position": pos if pos in POS else "Head Coach", "price": 0.0,
            "name": p.get("last_name", ""), "played": played, "locked": started and not finished,
            "x_now": float(p.get("pts") or 0) if played else float(xnow.get(p["id"]) or 0),
            "cur_role": roles.get(p["id"], "coach"), "cur_captain": bool(p.get("is_captain")),
            "court_position": p["court_position"],
            "turn": (p.get("round") or {}).get("number"),
        })
    return {"team": team, "md": md, "raw": raw, "squad": squad, "forms": forms,
            "league_status": cfg.get("status_id"),
            "slots": [p["court_position"] for p in court], "direction": direction,
            "coach": coach[0]}


def _layout(st: dict):
    """The game's formations as counts, and for each played starter the formations he can stay in.
    The five's slots go by position (C -> F -> G here: «Every player must be in the right court
    position», 422 on 14/10) and a played starter keeps his slot: with a formation whose block for
    his position doesn't cover his slot he would have to move, which the game refuses."""
    counts = {name: dict(zip(POS, map(int, name.split("-")))) for name in st["forms"]}
    order = sorted(POS, key=lambda pos: st["direction"] * POS[pos])
    five_slots = sorted(st["slots"][:5])

    def covers(name, pos, k):
        c = counts[name]
        start = sum(c[q] for q in order[:order.index(pos)])
        return start <= k < start + c[pos]
    stay = {p["id"]: {n for n in counts if covers(n, p["position"], five_slots.index(p["court_position"]))}
            for p in st["squad"] if p["played"] and p["cur_role"] == "5άδα"}
    return counts, stay, order, five_slots


def propose(st: dict) -> dict:
    counts, stay, order, five_slots = _layout(st)
    res = optimize.lineup_in_round(st["squad"], formations=counts, stay_forms=stay)
    if not res:
        raise Abort("ο βελτιστοποιητής δεν βρήκε έγκυρο Starting five")
    team, plan = optimize.defer_later_turns(res["team"])

    def name_of(t):
        five = [p for p in t if p["role"] == "5άδα"]
        return "-".join(str(sum(p["position"] == pos for p in five)) for pos in POS)

    def rails(t):
        """What would change, after checking the game's rules for the players who played."""
        new = {p["id"]: p for p in t}
        changes = [p for p in st["squad"] if p["position"] != "Head Coach"
                   and (new[p["id"]]["role"] != p["cur_role"]
                        or new[p["id"]]["captain"] != p["cur_captain"])]
        for p in changes:  # a played player may only leave the starting six for the bench
            n = new[p["id"]]
            if p["played"] and n["role"] != p["cur_role"] and n["role"] != "πάγκος":
                raise Abort(f"ο {p['name']} έχει ήδη παίξει: μπορεί μόνο να πάει στο Bench")
            if p["played"] and n["captain"] and not p["cur_captain"]:
                raise Abort(f"ο {p['name']} έχει ήδη παίξει και δεν μπορεί να γίνει Captain")
        return new, changes

    new, changes = rails(team)
    # the turn plan may change the formation: kept only if the played starters can stay on their slots
    if name_of(team) not in counts or any(p["role"] == "5άδα" and p["id"] in stay
                                          and name_of(team) not in stay[p["id"]] for p in team):
        team, plan = res["team"], []
        new, changes = rails(team)
    res["team"], res["plan"] = team, plan

    # body: played players who keep their role keep their exact slot; the others fill the free
    # slots of their group. The five goes by position blocks (in the game's order), so each
    # position's block is filled around its played starters; then the sixth; then the bench.
    d = st["direction"]
    cur = {p["id"]: p for p in st["squad"]}
    five = [p for p in res["team"] if p["role"] == "5άδα"]
    fname = "-".join(str(sum(p["position"] == pos for p in five)) for pos in POS)
    if fname not in st["forms"]:
        raise Abort(f"το formation {fname} δεν υπάρχει στο παιχνίδι")
    placed, k = [], 0
    for pos in order:
        block = five_slots[k:k + counts[fname][pos]]
        k += counts[fname][pos]
        members = [p for p in five if p["position"] == pos]
        fixed = [p for p in members if cur[p["id"]]["played"] and cur[p["id"]]["cur_role"] == "5άδα"]
        if any(cur[p["id"]]["court_position"] not in block for p in fixed):
            raise Abort("ένας βασικός που έπαιξε θα έπρεπε να αλλάξει θέση στο γήπεδο — δεν αλλάζω τίποτα")
        free = sorted(set(block) - {cur[p["id"]]["court_position"] for p in fixed})
        placed += [(p, cur[p["id"]]["court_position"]) for p in fixed]
        placed += list(zip(sorted((p for p in members if p not in fixed), key=lambda p: p["id"]), free))
    groups = (("6ος", st["slots"][5:6]), ("πάγκος", st["slots"][6:]))
    for role, slots in groups:
        members = [p for p in res["team"] if p["role"] == role]
        fixed = [p for p in members if cur[p["id"]]["played"] and cur[p["id"]]["cur_role"] == role]
        free = sorted(set(slots) - {cur[p["id"]]["court_position"] for p in fixed})
        movable = sorted((p for p in members if p not in fixed),
                         key=lambda p: (d * POS[p["position"]], p["id"]))
        placed += [(p, cur[p["id"]]["court_position"]) for p in fixed]
        placed += list(zip(movable, free))
    body = {"formation_id": st["forms"][fname], "players": [
        {"id": p["id"], "court_position": slot, "is_captain": bool(p["captain"])}
        for p, slot in sorted(placed, key=lambda x: x[1])] + [
        {"id": st["coach"]["id"], "court_position": st["coach"]["court_position"],
         "is_captain": False}]}
    key = json.dumps(body, sort_keys=True)
    nonce = hashlib.sha1(key.encode()).hexdigest()[:12]
    return {"res": res, "changes": changes, "body": body, "nonce": nonce, "formation": fname,
            "new": new}


def describe(st: dict, pr: dict) -> str:
    new = pr["new"]
    lab = lambda p: f"{p['name']} ({LETTER.get(p['position'], 'HC')})"  # noqa: E731
    five = [p for p in pr["res"]["team"] if p["role"] == "5άδα"]
    six = [p for p in pr["res"]["team"] if p["role"] == "6ος"]
    cap = next(p for p in pr["res"]["team"] if p["captain"])
    lines = [f"👥 <b>Πρόταση Starting five</b> ({pr['formation']})",
             ", ".join(lab(p) for p in five), f"6ος: {', '.join(lab(p) for p in six)}",
             f"★ Captain: {cap['name']}", ""]
    for pl in pr["res"].get("plan") or []:
        lines.append(f"🕐 Πριν το T{pl['bench'].get('turn')}: αν ο {pl['start']['name']} φέρει "
                     f"κάτω από {pl['bench']['x_now']:.0f}, βάλε τον {pl['bench']['name']} "
                     "(στείλε ξανά /lineup μετά το προηγούμενο Turn).")
    if pr["res"].get("plan"):
        lines.append("")
    if not pr["changes"]:
        lines.append("✅ Η ομάδα σου είναι ήδη έτσι — τίποτα να αλλάξει.")
        return "\n".join(lines)
    lines.append("<b>Subs:</b>")
    for p in pr["changes"]:
        n = new[p["id"]]
        if n["role"] != p["cur_role"]:
            lines.append(f"• {p['name']}: {p['cur_role']} → {n['role']}")
        if n["captain"] and not p["cur_captain"]:
            lines.append(f"• ★ Captain: {p['name']}")
    return "\n".join(lines)


# ------------------------------------------------------------------ commands

def preview():
    st = load_state()
    pr = propose(st)
    text = describe(st, pr)
    if pr["changes"] and st.get("league_status") in LOCKED_STATUS:
        text = LOCKED_MSG.replace("Δεν άλλαξε τίποτα — ", "Το ✅ μάλλον θα απορριφθεί· ") \
            + "\n\n" + text
    if pr["changes"]:
        say(text + "\n\nΝα εφαρμοστεί στο παιχνίδι;",
            [{"text": "✅ Εφάρμοσε", "callback_data": f"lu:apply:{pr['nonce']}"},
             {"text": "❌ Άκυρο", "callback_data": "lu:cancel"}])
    else:
        say(text)


def apply(nonce: str):
    st = load_state()
    pr = propose(st)
    if pr["nonce"] != nonce:
        raise Abort("η πρόταση άλλαξε από τότε που την είδες (νέα δεδομένα ή αλλαγή στο "
                    "παιχνίδι). Στείλε ξανά /lineup.")
    if not pr["changes"]:
        say("✅ Τίποτα να αλλάξει — η ομάδα είναι ήδη έτσι.")
        return
    r = fantasy.save_roster(st["team"]["id"], st["md"]["id"], pr["body"])
    if r.status_code == 403 and "league status" in r.text.lower():
        raise Abort(LOCKED_MSG + f"\n(league status {st.get('league_status')})")
    if r.status_code >= 400:
        raise Abort(f"το παιχνίδι απέρριψε το sub ({r.status_code}): {r.text[:200]}")
    # read back and verify
    after = fantasy.roster(st["team"]["id"], st["md"]["id"]).get("players") or []
    got = {p["id"]: (p["court_position"], bool(p.get("is_captain"))) for p in after}
    want = {p["id"]: (p["court_position"], p["is_captain"]) for p in pr["body"]["players"]}
    bad = [i for i in want if got.get(i) != want[i]]
    if bad:
        raise Abort(f"η αποθήκευση απάντησε OK αλλά {len(bad)} παίκτες δεν έχουν τη θέση που "
                    "στάλθηκε — έλεγξε την ομάδα στο παιχνίδι.")
    say("✅ <b>Το Starting five εφαρμόστηκε</b> και επιβεβαιώθηκε στο παιχνίδι.\n\n"
        + describe(st, pr).split("\n\n<b>Subs:</b>")[0])


def check():
    """~2 hours before today's first tip-off (the bot triggers it): remind only if the
    lineup in the game differs from the proposal or suggested trades are still pending."""
    pred = json.loads((PUBLIC / "predictions.json").read_text())
    tu = next((t for t in pred.get("turns", []) if t.get("date") == notify.today()), None)
    if not tu:
        print("δεν υπάρχουν αγώνες σήμερα")
        return
    st = load_state()
    notes = []
    if tu["turn"] == 1:  # trades are only possible before the round starts
        owned = {p["id"] for p in st["squad"]}
        pending = [t for t in (pred.get("my_team") or {}).get("transfers") or []
                   if t.get("out_id") in owned]
        if pending:
            notes += ["🔁 <b>Εκκρεμούν Trades</b> που πρότεινα (γίνονται μόνο στο app):"]
            notes += [f"• {t['out']} ➜ {t['in']}" for t in pending]
            notes.append("")
    pr = propose(st)
    if not pr["changes"] and not notes:
        print("όλα εντάξει — καμία υπενθύμιση")
        return
    head = (f"⏰ <b>Σε ~2 ώρες κλείνει το Turn {tu['turn']}</b> "
            f"(1ο τζάμπολ {tu['first_tip']})\n\n")
    if pr["changes"]:
        say(head + "\n".join(notes) + describe(st, pr) + "\n\nΝα εφαρμοστεί στο παιχνίδι;",
            [{"text": "✅ Εφάρμοσε", "callback_data": f"lu:apply:{pr['nonce']}"},
             {"text": "❌ Άκυρο", "callback_data": "lu:cancel"}])
    else:
        say(head + "\n".join(notes) + "✅ Το Starting five σου στο παιχνίδι είναι ήδη το προτεινόμενο.")


def main(argv: list[str]) -> int:
    mode = argv[0] if argv else "preview"
    try:
        if mode == "apply":
            apply(argv[1])
        elif mode == "check":
            check()
        else:
            preview()
    except (Abort, fantasy.TokenError) as e:
        say(f"⛔ /lineup: {escape(str(e), quote=False)}")   # may quote the game's HTML error page
        return 0 if isinstance(e, Abort) else 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
