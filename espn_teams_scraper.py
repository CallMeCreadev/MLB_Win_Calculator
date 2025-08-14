#!/usr/bin/env python3
import re, time, json
from pathlib import Path
from typing import List, Dict, Optional
import requests
from bs4 import BeautifulSoup

ESPN_TEAMS_URL = "https://www.espn.com/mlb/teams"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome Safari"

OUT_FILE = Path("data/raw/espn/teams_index.json")
OUT_FILE.parent.mkdir(parents=True, exist_ok=True)

sess = requests.Session()
sess.headers.update({"User-Agent": UA, "Accept": "text/html,application/xhtml+xml"})

def fetch_html(url: str, retry: int = 3, backoff: float = 0.6) -> str:
    last = None
    for i in range(retry):
        try:
            r = sess.get(url, timeout=25)
            r.raise_for_status()
            return r.text
        except Exception as e:
            last = e
            time.sleep(backoff * (i + 1))
    raise last

def parse_teams_index(html: str) -> List[Dict]:
    """
    Parses https://www.espn.com/mlb/teams to collect team cards and their links.
    ESPN usually renders anchors like /mlb/team/_/name/ari/arizona-diamondbacks
    """
    soup = BeautifulSoup(html, "lxml")
    out: List[Dict] = []

    # team cards often sit under a section with class 'TeamLinks' or 'mt3'
    # we'll be generous: find any anchor that looks like a team link pattern
    anchors = soup.select('a.AnchorLink[href*="/mlb/team/_/name/"]')
    seen = set()

    for a in anchors:
        href = a.get("href") or ""
        m = re.search(r"/mlb/team/_/name/([a-z]{2,3})/([^/?#]+)", href)
        if not m:
            continue
        slug = m.group(1)  # e.g., 'ari'
        if slug in seen:
            continue
        seen.add(slug)

        team_url = f"https://www.espn.com{href}" if href.startswith("/") else href
        name_text = a.get_text(strip=True) or m.group(2).replace("-", " ").title()

        # construct common subpages
        base = f"https://www.espn.com/mlb/team/_/name/{slug}/{m.group(2)}"
        roster_url = f"https://www.espn.com/mlb/team/roster/_/name/{slug}/{m.group(2)}"
        schedule_url = f"https://www.espn.com/mlb/team/schedule/_/name/{slug}/{m.group(2)}"
        stats_url = f"https://www.espn.com/mlb/team/stats/_/name/{slug}/{m.group(2)}"

        out.append({
            "slug": slug,                 # 'ari', 'bos', ...
            "displayName": name_text,     # human name from the card
            "teamUrl": team_url,
            "rosterUrl": roster_url,
            "scheduleUrl": schedule_url,
            "statsUrl": stats_url,
        })
    return out

def extract_team_id_from_team_page(team_url: str) -> Optional[int]:
    """
    Loads a single team page and hunts for the embedded JSON that carries a numeric teamId.
    We look for ... "teamId":123 ... in any inline script block.
    """
    try:
        html = fetch_html(team_url)
    except Exception:
        return None

    # Fast path: direct regex
    m = re.search(r'"teamId"\s*:\s*(\d+)', html)
    if m:
        return int(m.group(1))

    # Backup: sometimes ESPN stores data on window.__espn.* blobs
    # Extract JSON-looking chunks and scan again
    for script in re.findall(r"<script[^>]*>(.*?)</script>", html, flags=re.S):
        m2 = re.search(r'"teamId"\s*:\s*(\d+)', script)
        if m2:
            return int(m2.group(1))
    return None

def enrich_with_ids(rows: List[Dict], want_ids: bool = True) -> List[Dict]:
    if not want_ids:
        return rows
    for r in rows:
        tid = extract_team_id_from_team_page(r["teamUrl"])
        if tid:
            r["espnTeamId"] = tid
        time.sleep(0.2)  # be polite
    return rows

def main():
    html = fetch_html(ESPN_TEAMS_URL)
    teams = parse_teams_index(html)
    teams = enrich_with_ids(teams, want_ids=True)

    OUT_FILE.write_text(json.dumps(teams, ensure_ascii=False, indent=2))
    print(f"wrote {OUT_FILE} ({len(teams)} teams)")

if __name__ == "__main__":
    main()
