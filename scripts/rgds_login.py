"""Re-authorise RGDS (Spotify) without a browser on this machine. Run from the repo root: python scripts/rgds_login.py"""
import base64, json, os, urllib.parse, requests
from dotenv import load_dotenv
load_dotenv('.env')
cid, sec, redirect = (os.getenv(k, '') for k in ('RGDS_CLIENT_ID', 'RGDS_CLIENT_SECRET', 'RGDS_REDIRECT_URI'))
url = 'https://accounts.spotify.com/authorize?' + urllib.parse.urlencode(
    {'client_id': cid, 'response_type': 'code', 'redirect_uri': redirect, 'scope': 'user-read-playback-position'})
print('\n1. Open this in a browser and click Agree:\n\n' + url)
print("\n2. The next page will say 'can't connect' - that's fine. Copy the FULL address from the address bar")
print('   (it starts with ' + redirect + '?code=...) and paste it here.\n')
pasted = input('Pasted URL: ').strip()
code = urllib.parse.parse_qs(urllib.parse.urlparse(pasted).query).get('code', [None])[0]
if not code:
    raise SystemExit('No code= found in what you pasted')
r = requests.post('https://accounts.spotify.com/api/token',
                  data={'grant_type': 'authorization_code', 'code': code, 'redirect_uri': redirect},
                  headers={'Authorization': 'Basic ' + base64.b64encode(f'{cid}:{sec}'.encode()).decode()}, timeout=30)
print('Spotify replied', r.status_code, '' if r.ok else r.text[:200])
r.raise_for_status()
os.makedirs('.cache/RGDS', exist_ok=True)
json.dump({'refresh_token': r.json()['refresh_token']}, open('.cache/RGDS/auth.json', 'w'))
print('Saved .cache/RGDS/auth.json')
