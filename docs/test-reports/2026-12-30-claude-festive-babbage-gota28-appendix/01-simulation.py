import json, base64, random, bisect
from elf import fantasy
N = 200000
def run(seed, corr, cap):
    rnd = random.Random(seed)
    tot = [rnd.gauss(2200, 350) for _ in range(N)]
    md = [corr * (t - 2200) / 350 + (1 - corr**2) ** .5 * rnd.gauss(0, 1) for t in tot]
    board = [tot[i] for i in sorted(range(N), key=lambda i: -md[i])]
    srt = sorted(tot, reverse=True)
    def get(path, params=None, **k):
        pos = json.loads(base64.b64decode(params["cursor"]))["tms.position"] if params and "cursor" in params else 0
        if cap and pos >= cap: return []
        return [{"position": i + 1, "total_pts": board[i]} for i in range(pos, min(pos + 25, N))]
    fantasy.get = get
    out = []
    for mp in (60000, 90000):
        e = fantasy.estimate_rank(srt[mp - 1], srt[29999], 30000, 7, 1, N)
        out.append("None" if e is None else f"{100*(e-mp)/mp:+.1f}%")
    return out
for corr, cap in ((0.5, None), (0.0, 19875), (0.15, 19875)):
    print(f"corr {corr} cap {cap}:", [run(s, corr, cap) for s in range(1, 6)])
