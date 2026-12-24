"""Read-only: downloads one website file and prints it (base64) to the log."""
import base64, hashlib, sys, urllib.request
u = "https://winchesterwi.com/wp-content/uploads/2026/12/Agenda_STBM_20261202.pdf"
b = urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0 (Winchester records review)"}), timeout=90).read()
print("SHA", hashlib.sha256(b).hexdigest(), len(b))
s = base64.b64encode(b).decode()
for i in range(0, len(s), 1000):
    print("F64 " + s[i:i + 1000])
