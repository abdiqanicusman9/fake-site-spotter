"""Builds index.html from results.json. Run it from the main folder: python docs/build.py"""
import base64
import hashlib
import json
import sys
from html import escape as e
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parent))
from spotter.score import load  # noqa: E402

# Shown as a browser would show it, the name behind it, and a note. The fakes are all on CERT Polska's public warning list.
QUIZ = [
    ("allegrolokalnie.pl-oferta809543.shop", True, "Allegro Lokalnie is a real Polish marketplace, at allegrolokalnie.pl. Here the address goes on after that, and only the end counts."),
    ("login.microsoftonline.com", False, "Strange, but real. This is where Microsoft 365 users sign in."),
    ("allegrolokainie.smart8437912.shop", True, "An i in the place of an l. The real name is allegrolokalnie."),
    ("alębilet.12200h0592.xyz", True, "Look at the third letter. The real ticket shop is alebilet, without the little hook."),
    ("postescanada-canadapost.ca", False, "Two names and a dash look like a trick, but this belongs to Canada Post. The company uses its English and French names in one address."),
    ("lidlpromofr.com", True, "On the warning list since November. The tool gives it 50 points and stays quiet, because a brand with “promo” behind it is often real advertising."),
    ("gls-pakete.de", False, "Looks like a parcel scam, but GLS uses it for private customers in Germany."),
    ("ipko.pl", False, "The real online banking of PKO, the largest bank in Poland."),
    ("aldideals.birchquarrystore.shop", True, "The shop is called birchquarrystore. “aldideals” in front of it is free to choose, and says nothing about who runs it."),
    ("dhl24.com.pl", False, "The real site where shops in Poland order a DHL courier."),
]

CSS = """
:root{color-scheme:light;--page:#f7f6f3;--card:#fff;--ink:#191919;--soft:#666;--line:#e3e1dc;--bar:#257de0;--link:#1a5fb4;--bad:#a8321f;--good:#1d6b3a}
@media (prefers-color-scheme:dark){:root{color-scheme:dark;--page:#121212;--card:#191919;--ink:#efefef;--soft:#9c9c9c;--line:#333;--bar:#338ced;--link:#7fb4f5;--bad:#f08a78;--good:#7fd09a}}
*{box-sizing:border-box}body{margin:0;background:var(--page);color:var(--ink);font:16px/1.55 system-ui,"Segoe UI",sans-serif}
main{max-width:860px;margin:0 auto;padding:36px 24px 60px}a{color:var(--link)}h1{font-size:1.75rem;line-height:1.25;margin:.2em 0}h2{font-size:1.15rem;margin:2.2em 0 .6em}
p{max-width:68ch;margin:.6em 0}.soft{color:var(--soft)}.small{font-size:.86rem}.card{background:var(--card);border:1px solid var(--line);border-radius:6px;padding:18px 20px}
table{border-collapse:collapse;width:100%}th,td{text-align:left;padding:8px 16px 8px 0;border-top:1px solid var(--line);vertical-align:top}tr:first-child td,tr:first-child th{border-top:0}
.num{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap;padding-right:0}
.address{font:600 clamp(1rem,4.2vw,1.45rem)/1.35 ui-monospace,Consolas,monospace;border:1px solid var(--line);border-radius:22px;padding:10px 20px;margin:10px 0 16px;overflow-wrap:anywhere;background:var(--page)}
button{font:inherit;padding:8px 26px;margin-right:10px;border:1px solid var(--ink);border-radius:5px;background:var(--ink);color:var(--card);cursor:pointer}button:focus-visible,a:focus-visible{outline:2px solid var(--link);outline-offset:2px}
.right{color:var(--good);font-weight:600}.wrong{color:var(--bad);font-weight:600}[hidden]{display:none}#quiz{min-height:19rem}
.lead{display:grid;grid-template-columns:minmax(0,17rem) 1fr;gap:6px 16px;align-items:center}.lead code{font-size:.86rem;overflow-wrap:anywhere}.track{display:flex;align-items:center;gap:8px;white-space:nowrap}
.track i{display:block;height:14px;border-radius:0 4px 4px 0;background:var(--bar);min-width:2px}@media (max-width:600px){.lead{grid-template-columns:1fr;gap:2px}.track{margin-bottom:10px}}
"""

SCRIPT = """(()=>{
const q=JSON.parse(document.getElementById('data').textContent),$=i=>document.getElementById(i);let at=0,mine=0,tool=0;
const show=()=>{const d=q[at];$('count').textContent=`Address ${at+1} of ${q.length}`;$('address').textContent=d.name;$('ask').hidden=false;$('answer').hidden=true;$('real').focus({preventScroll:true})};
const pick=fake=>{const d=q[at],ok=fake===d.fake;mine+=ok;tool+=d.alarm===d.fake;
 $('said').className=ok?'right':'wrong';$('said').textContent=(ok?'Right. ':'No. ')+(d.fake?'This one is fake.':'This one is real.');$('note').textContent=d.note;
 const t=$('why');t.replaceChildren();for(const [p,s] of d.reasons){const r=t.insertRow();r.insertCell().textContent=s;const c=r.insertCell();c.className='num';c.textContent=(p>0?'+':'')+p}
 $('score').textContent=d.reasons.length?`The tool gives it ${d.score} points${d.alarm?' and raises an alarm.':'. An alarm needs 60.'}`:'The tool has it on its list of real addresses and says nothing.';
 $('ask').hidden=true;$('answer').hidden=false;$('next').textContent=at+1<q.length?'Next':'See the result';$('next').focus({preventScroll:true})};
$('real').addEventListener('click',()=>pick(false));$('fake').addEventListener('click',()=>pick(true));
$('next').addEventListener('click',()=>{at++;if(at<q.length)return show();$('count').textContent='Done';$('address').textContent=`You: ${mine} of ${q.length}. The tool: ${tool} of ${q.length}.`;$('answer').hidden=true;$('again').hidden=false;$('again').focus({preventScroll:true})});
$('again').addEventListener('click',()=>{at=mine=tool=0;$('again').hidden=true;show()});
show();document.activeElement.blur();
})();"""


def quiz() -> list[dict]:
    spotter, out = load(), []
    for name, fake, note in QUIZ:
        v = spotter.check(".".join(p if p.isascii() else "xn--" + p.encode("punycode").decode() for p in name.split(".")))
        out.append({"name": name, "fake": fake, "note": note, "score": v.score if v else 0, "alarm": bool(v and v.alarm), "reasons": v.reasons if v else []})
    return out


WORDS = ["No", "One", "Two", "Three", "Four", "Five", "Six", "Seven"]


def span(hours: float) -> str:
    return f"{hours * 60:.0f} minutes" if hours < 1 else f"{hours:.0f} hour{'s' if round(hours) != 1 else ''}" if hours < 48 else f"{hours / 24:.0f} days"


def build() -> str:
    r = json.loads((HERE / "results.json").read_text(encoding="utf-8"))
    total = {k: sum(h[k] for h in r["hours"]) for k in ("certificates", "names", "alarms", "listed")}
    caught = sorted((c for h in r["hours"] for c in h["caught"]), key=lambda c: c["hours"])
    ahead = [c for c in caught if c["hours"] > 0]
    rows = []                                           # many hits for one brand in one hour are one campaign, and get one bar
    for h in r["hours"]:
        for brand in dict.fromkeys(c["brand"] for c in h["caught"]):
            same = [c for c in h["caught"] if c["brand"] == brand and c["hours"] > 0]
            if len(same) > 5:
                rows.append((same[0]["hours"], f"{len(same)} similar {brand} addresses", "about "))
            else:
                rows += [(c["hours"], "[.]".join(c["entry"].rsplit(".", 1)), "") for c in same]
    top = max(rows)[0]
    late = f", {len(caught) - len(ahead)} of these only after the listing" if len(caught) > len(ahead) else ""
    bars = "".join(f'<code>{e(name)}</code><div class="track"><i style="width:{68 * hours / top:.1f}%"></i>{word}{span(hours)}</div>' for hours, name, word in sorted(rows))
    data = json.dumps(quiz(), ensure_ascii=False).replace("<", "\\u003c")
    digest = base64.b64encode(hashlib.sha256(SCRIPT.encode()).digest()).decode()
    policy = f"default-src 'none'; style-src 'unsafe-inline'; img-src data:; script-src 'sha256-{digest}'; base-uri 'none'; form-action 'none'"
    b, m = r["blind"], r["listed"]
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="{e(policy)}"><title>Real or fake?</title><link rel="icon" href="data:,"><style>{CSS}</style></head>
<body><main><h1>Real or fake?</h1>
<p>Anyone who builds a fake shop or a fake bank page needs an address that looks right, and a certificate, so the browser shows no warning. Every certificate is written to public logs when it is issued, so the name can be found before anybody reports the site.</p>
<p>fake-site-spotter reads those logs and picks out the names that want to be taken for somebody else. See if you are better at it.</p>
<div class="card" id="quiz"><div class="soft small" id="count" aria-live="polite"></div><div class="address" id="address"></div>
<div id="ask"><button type="button" id="real">Real</button><button type="button" id="fake">Fake</button></div>
<div id="answer" hidden><div id="said" aria-live="polite"></div><p id="note"></p><p class="small soft" id="score"></p><table class="small" id="why"></table><p><button type="button" id="next">Next</button></p></div>
<button type="button" id="again" hidden>Play again</button><noscript>The game needs JavaScript.</noscript></div>
<p class="soft small">The fakes were all reported and are on the public warning list of CERT Polska. Please don't visit them.</p>
<h2>How early it sees them</h2>
<p>{WORDS[len(r["hours"])]} hours from November and December were drawn at random, and every certificate in one log went through the final rules: {total["names"]:,} names, {total["alarms"]} alarms. These are the ones that CERT Polska later put on its warning list, with the time between the alarm and the listing.</p>
<div class="card lead">{bars}</div>
<p>In the same hours {total["listed"]} addresses from the warning list got a certificate. {m["caught"]} of them set off an alarm{late}. {m["no_brand"]} show no brand from my list, {m["hidden"]} got the brand put in front only later, and {m["missed"]} show it and were missed.</p>
<h2>What it catches and what it doesn't</h2>
<div class="card"><table><tr><td>Confirmed fakes that imitate one of the 98 brands on the watch list. Judged by the name alone, before the tool saw them</td><td class="num">{b["caught"]} of {b["fakes"]} caught</td></tr>
<tr><td>Other names from the same warning list, such as invented investment sites</td><td class="num">{b["other_alarms"]} alarms in {b["others"]}</td></tr>
<tr><td>Alarms per hour from all certificates in one large log</td><td class="num">about {total["alarms"] / len(r["hours"]):.0f}</td></tr>
<tr><td>Random alarms from those hours that look like an imitation or a made-up order page, judged by name only. Another {r["sample"]["only_numbers"]} were nothing but numbers</td><td class="num">{r["sample"]["looks_right"]} of {r["sample"]["size"]}</td></tr></table></div>
<p>It only looks at names. A fake shop with an invented name says nothing about anybody, so there is nothing to find. And many gangs hide the brand: one certificate said only <code>482739105[.]cfd</code>, and the warning list had <code>vinted.482739105[.]cfd</code> less than two hours later.</p>
<p><a href="https://github.com/abdiqanicusman9/fake-site-spotter">Code, method and limits</a></p>
<p class="soft small">Certificates: names from the Willow log of Let's Encrypt. Confirmed fakes: CERT Polska warning list. Brand names belong to their owners, who have nothing to do with this project.</p>
</main><script type="application/json" id="data">{data}</script><script>{SCRIPT}</script></body></html>
"""


if __name__ == "__main__":
    (HERE / "index.html").write_text(build(), encoding="utf-8", newline="\n")
