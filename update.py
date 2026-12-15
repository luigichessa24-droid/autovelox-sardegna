import re, io, json, os, datetime as dt, requests
from zoneinfo import ZoneInfo
import pdfplumber
from bs4 import BeautifulSoup

PAGE = "https://www.poliziadistato.it/articolo/autovelox-e-tutor-dove-sono"
FALLBACK = "https://www.poliziadistato.it/statics/76/sardegna.pdf"
H = {"User-Agent": "Mozilla/5.0"}
STATE = "state.json"

DATE = re.compile(r"\b(\d{2})/(\d{2})/(\d{4})\b")
ROAD = re.compile(r"\bS\.?S\.?\s*/?\s*(729|291|131)\b(.*)", re.I)
OTHER_PROV = re.compile(r"\b(OR|CA|NU|SU)\s*$")


def pdf_url():
    try:
        s = BeautifulSoup(requests.get(PAGE, headers=H, timeout=30).text, "html.parser")
        for a in s.find_all("a", href=True):
            h = a["href"].lower()
            if h.endswith(".pdf") and "sardegna" in h + a.get_text().lower():
                return requests.compat.urljoin(PAGE, a["href"])
    except Exception as e:
        print("page error", e)
    return FALLBACK


def read_lines(data):
    lines = []
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        for p in pdf.pages:
            lines += (p.extract_text() or "").splitlines()
    return [re.sub(r"\s+", " ", l).strip() for l in lines]


def parse(lines):
    out, cur = {}, None
    for l in lines:
        m = DATE.search(l)
        if m:
            cur = dt.date(int(m[3]), int(m[2]), int(m[1]))
            continue
        r = ROAD.search(l)
        if not (cur and r):
            continue
        num, rest = r[1], r[2]
        if num in ("729", "291"):
            ok = True
        elif re.search(r"Centrale\s*Nuorese", rest, re.I):
            ok = True
        elif re.search(r"Carlo\s*Felice", rest, re.I):
            ok = not OTHER_PROV.search(l.strip())
        else:
            ok = False
        if ok:
            out.setdefault(cur.isoformat(), []).append(l)
    return out


def build_ics(events):
    rome = ZoneInfo("Europe/Rome")
    now = dt.datetime.now(dt.timezone.utc)
    f = lambda d: d.astimezone(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    L = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Autovelox SS//IT",
         "X-WR-CALNAME:Autovelox Sardegna", "REFRESH-INTERVAL;VALUE=DURATION:PT12H",
         "X-PUBLISHED-TTL:PT12H"]
    for d, rows in sorted(events.items()):
        day = dt.date.fromisoformat(d)
        s = dt.datetime(day.year, day.month, day.day, 12, 0, tzinfo=rome)
        desc = "\\n".join(x.replace(",", "\\,") for x in rows)
        L += ["BEGIN:VEVENT", f"UID:autovelox-{d}@sardegna", f"DTSTAMP:{f(now)}",
              f"DTSTART:{f(s)}", f"DTEND:{f(s + dt.timedelta(hours=1))}",
              "SUMMARY:Autovelox su strade statali", f"DESCRIPTION:{desc}",
              "BEGIN:VALARM", "ACTION:DISPLAY", "DESCRIPTION:Autovelox oggi",
              "TRIGGER:PT0S", "END:VALARM", "END:VEVENT"]
    L.append("END:VCALENDAR")
    open("autovelox.ics", "w", encoding="utf-8").write("\r\n".join(L) + "\r\n")


def main():
    url = pdf_url()
    data = requests.get(url, headers=H, timeout=60).content
    lines = read_lines(data)
    print("URL:", url, "| righe:", len(lines))
    dates = sorted({DATE.search(l).group(0) for l in lines if DATE.search(l)},
                   key=lambda s: s[6:] + s[3:5] + s[:2])
    print("date nel PDF:", dates[:1], dates[-1:])
    new_events = parse(lines)
    print("eventi:", json.dumps(new_events, indent=1, ensure_ascii=False))
    old = json.load(open(STATE)) if os.path.exists(STATE) else {}
    last_new = dates[-1] if dates else ""
    if old.get("last_date") == last_new and os.path.exists("autovelox.ics"):
        print("PDF non aggiornato: nessuna modifica")
        return
    cutoff = (dt.date.today() - dt.timedelta(days=14)).isoformat()
    events = {k: v for k, v in old.get("events", {}).items() if k >= cutoff}
    events.update(new_events)
    build_ics(events)
    json.dump({"last_date": last_new, "events": events},
              open(STATE, "w"), ensure_ascii=False)


main()
