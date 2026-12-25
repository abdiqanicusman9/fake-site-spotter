# fake-site-spotter

Finds website names that imitate a known company, seconds after they get a certificate.

Anyone who builds a fake shop or a fake bank page needs an address that looks right and a certificate, so the browser shows no warning. Every certificate is written to public logs when it is issued, so the name of the fake site is public hours or days before somebody reports it.

This tool follows the logs, compares every new name with a list of 98 brands and explains each alarm in plain sentences.

**[Real or fake? Try ten addresses yourself](https://abdiqanicusman9.github.io/fake-site-spotter/)**

![One round of the game](docs/img/game.png)

## Try it

Python 3.10 or newer, no other packages.

```
pip install git+https://github.com/abdiqanicusman9/fake-site-spotter
spotter check allegrolokalnie.pl-oferta809543.shop
```

```
allegrolokalnie.pl-oferta809543[.]shop  100/100  ALARM, looks like Allegro
   +40  uses the name allegrolokalnie, in front of somebody else's domain pl-oferta809543.shop
   +25  starts with the real address allegrolokalnie.pl, but doesn't end there
   +20  bait: oferta
   +15  ends in .shop, which fakes use far more than ordinary sites
   +20  a long number where a company name should be
```

The other commands:

```
spotter live                              # new certificates, as they are issued
spotter live --brands mine.json --json    # only your own company, as JSON lines for a SIEM
spotter past 2026-11-07T18 --minutes 60   # an earlier time, in UTC (20 to 40 MB per hour)
```

`mine.json` has the same form as [brands.json](spotter/data/brands.json): the name, how it is written in addresses, and the real domains, so those are never reported.

Live, it reads about 1 MB a minute and was 7 seconds behind the logs in a short test. The names it prints are written with `[.]`, so nobody opens one by accident.

## How it decides

Every name gets points for and against. From 60 points it raises an alarm.

For: the brand in front of somebody else's domain, a letter swapped or missing, foreign letters that look like ours (`alębilet`), words like login, payment or parcel, a long number where a company name should be, endings like .sbs or .cfd that fakes use at least five times as often as other sites.

Against: the brand is also an ordinary word (every hotel has a `booking.`), the name talks about the brand instead of posing as it, the site is among the million most visited, the certificate is shared with dozens of others.

The rules are in [score.py](spotter/score.py), in the order they are applied.

Three things that only showed up in the real data:

- **One in eleven domains in the first hour I looked at ended in .ph.** The registry of the Philippines answers even for names that nobody registered, and [people have noticed certificates being issued for such names](https://community.letsencrypt.org/t/br-violation-report-lets-encrypt-certificate-issued-for-an-unregistered-domain-ph/248420). So a .ph certificate doesn't show that anybody bought the domain. My first version raised hundreds of alarms there. Now a .ph name loses 40 points.
- **Many gangs hide the brand.** One certificate said only `482739105[.]cfd`, and less than two hours later `vinted.482739105[.]cfd` was on the warning list. So there is a second kind of alarm for domains that are built like a page for one fake order, even with no brand in them.
- **A whole real address in front of a private domain, like `cache.netflix.com.example.com`, is often not phishing.** Many of these look like VPN tunnels, where a famous name in front helps to get past filters.

## Does it work?

The rules were written with fakes reported before November and two practice hours. An earlier test with 400 other names caught 86%, and the rules changed after it. The numbers below come from names and hours that were kept aside until the rules were final.

**Confirmed fakes.** 400 random names from the CERT Polska list, reported in November and December, were first sorted by eye, by name only. 103 of them imitate one of the 98 brands. The tool caught 91 (88%). There were also 7 made-up order pages without a brand, of which it caught 4. The remaining 290 names set off no alarm.

**Whole hours.** Six random hours from the same two months, every certificate in the Willow log:

| | |
|---|---:|
| Different names, added up per hour | 5,495,502 |
| Alarms per hour | 126 to 173 |
| Addresses from the warning list that got a certificate | 458 |
| of these: set off an alarm | 22 |
| of these: show no brand from the list | 417 |
| of these: brand put in front only later | 14 |
| of these: show a brand and were missed | 5 |

21 of these 22 alarms came before the address was on the warning list, between 1 hour and 7 days earlier. 10 of them belong to one campaign of fake Aldi shops in a single hour. Counting that campaign once, half of the alarms came at least 10 hours earlier. That is a small number of cases, so take it as an impression, not as a promise.

Most alarms are not on that list. It covers what was reported in Poland, and a fake Trezor wallet page in English rarely is. In a random sample of 100 alarms that are not on it, 59 look like an imitation or a made-up order page by their name, 16 are only numbers, and 25 are something else or unclear, such as furniture shops, hobby projects and VPN servers. Nobody checked what is behind the names, so this is not a hit rate.

The numbers and the confirmed names are in [results.json](docs/results.json).

## What it can't do

- It only sees names. A fake shop with an invented name, or a hacked website, gives it nothing to go on.
- It knows the brands on the list, and the list leans towards Poland, because the public list of confirmed fakes I tested against is Polish. The bait words are mostly Polish and English.
- An alarm is a reason to look, not a proof. Some alarms are companies using their own name on a new domain. Check before you accuse or block anybody.
- It reads only the logs that offer files with nothing but names, which keeps it small. I took 749 certificates from Google's log on 25 December to see what that costs: 729 of them (97%) were also in the three logs that `spotter live` reads. The single log used for the test hours above had 80%.

If you find a fake site, report it to the company, to the hosting provider, or to [CERT Polska](https://incydent.cert.pl/) if it targets people in Poland.

## Similar tools

[phishing_catcher](https://github.com/x0rz/phishing_catcher) had this idea in 2017 and scores names by keywords. [openSquat](https://github.com/atenreiro/opensquat) checks lists of newly registered domains, and [dnstwist](https://github.com/elceef/dnstwist) makes up lookalikes of one domain and tests which exist. This project shares no code with them. What it adds is an explanation for every point, a check against confirmed fakes, and the small names-only files, which need about a twentieth of the data.

## Data

- [Certificate logs](https://certificate.transparency.dev/) of Let's Encrypt and IPng Networks
- [Warning list](https://cert.pl/en/warning-list/) of CERT Polska, for the tests only
- [Tranco list](https://tranco-list.eu/) of 24 December 2026, for the names in popular.txt
- [Public Suffix List](https://publicsuffix.org/), included under the Mozilla Public License 2.0

The code is under the MIT license. Brand names belong to their owners, who have nothing to do with this project.
