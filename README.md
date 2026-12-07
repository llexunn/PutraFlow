## PutraFlow — Smarter Campus Bus Experience

PutraFlow is a web-based campus transportation prototype developed for Universiti Putra Malaysia as part of the ILMUcode: Jom Bina Hackathon 2026. It helps students view bus routes, indicate waiting demand, report boarding and road obstacles, and submit transport requests. Authorized dispatchers can monitor shared information and manage transport requests.

## Get started (Windows + VS Code)

1. Back up your previous PutraFlow folder. Extract this ZIP into **a new folder**.
2. In VS Code, open the folder containing `index-v2.html`, `driver-v2.html`, and `server.py`.
3. In **Terminal → New Terminal**, run:

   ```powershell
   py server.py
   ```

4. Open two browser windows:
   - **Student:** http://localhost:8000/index-v2.html
   - **Driver:** http://localhost:8000/driver-v2.html
5. **Do not use** `py -m http.server 8000`. That command does not support the queue, road-alert, or booking APIs. Stop your previous server with **Ctrl+C** first if port 8000 is occupied.

### Verify student queue sync

1. The driver page initially displays **0 checked in** at each stop when the database has no active check-ins.
2. In Student → **Take Bus**, select **Fakulti Sains** as pickup and **FSTM** as drop-off.
3. Press **I am Waiting at this Stop**. Confirm the student page says the check-in was saved.
4. Check the Driver → **Student Queue Demand by Stop** section. Within about **5 seconds**, Fakulti Sains shows **1 checked in**. Other stops stay at 0.
5. Back on Student, press **Cancel Waiting** or **Ride Bus**. The check-in disappears from the driver queue.
6. Multiple students using different browsers/devices can check in at the same stop and the shared count increases accordingly. Double-clicking with one browser/session does not add a second person.

The queue count is a **voluntary check-in estimate**, not an exact physical queue or a measure of people standing *ahead* of the student. A check-in expires after **45 minutes** unless the page renews it while open. The status is not a verified GPS/location record. If the API is unavailable, the interface says **not connected**, instead of fabricating a zero count.

### Verify road reports

1. Initially Driver → **Active Road Obstacles** says **No active road obstacles reported by students**.
2. On Student → **Report**, choose a nearby campus stop and optionally add details, e.g. **Fakulti Sains / tree blocking lane**.
3. Press **Fallen Tree** or **Road Closure**, then confirm the report.
4. Within about **5 seconds**, Driver displays the incident location, time, and details. Reports remain displayed for **up to 2 hours** unless marked cleared.
5. Authorized dispatchers can mark road obstacle reports as cleared after signing in through the PutraFlow Driver Console using their Supabase email and password. All protected dispatcher actions are verified by the Python backend. The student report also disappears on the next refresh.

There is **no prepopulated fake fallen-tree alert**. Please only report real observations when testing outside a fictional demonstration. Do not interpret reports as verified road closures; independent confirmation is required before operational action. The prototype has only minimal duplicate protection and **is not safe for public deployment**.

### MRT-style route display

Student → Take Bus → **Which bus route serves my stop?** now shows **two side-by-side vertical stop-order lines**, like an MRT diagram. Select a pickup and destination to highlight the stations and see which route serves them. The loops are:

**KPZ / KTP loop:** KPZ → KTAG  → K12/K14 → FBMK → FSKTM → Fakulti Sains → PSAS → FSTM → KPZ.

**Serumpun loop:** K12/K14 → FBMK → FSKTM → Fakulti Sains → PSAS → FSTM → KTAG → K12/K14.

KTP/KPZ is **one stop**. K10 is excluded. K17 remains in the menus as **route unconfirmed**. The diagram shows **stop sequence only**, not live bus position or an arrival ETA. The separate geographic map remains available.

### Driver page changes

- Per-stop queue counts now come from the shared SQLite server; removed hard-coded Engineering/SGS/KMR values and the simulated crowd button.
- Road obstacles now appear only after student reports arrive; removed the sample fallen-tree alert and fake reroute button.
- Removed the **Bus Route Progress** driver section completely.
- Event booking inbox remains unchanged.
- **Bus occupancy is now shared across devices** when running `server.py`. The driver console reads/writes `/api/occupancy` (dispatcher PIN required for changes), the student board/drop-off buttons send ±1 via `/api/occupancy/student` (validated anonymous session, one change per 30 seconds per device), and all student pages poll the same count every 5 seconds. Without the Python server it falls back to the old browser-local demo.

## Test with real phones

Keep the Python server running. Put your computer and phones on the same Wi-Fi. Look up your computer's local IPv4 address (Windows: `ipconfig`) and use `http://YOUR_COMPUTER_IP:8000/index-v2.html` on the phone. A second phone or laptop can open the **driver** page at the same IP. Windows Firewall may ask for permission on private networks. **Do not expose this development server on the internet.**

## Important hackathon notes

- The Python server writes queue check-ins, road reports, and bookings into SQLite in `~/.PutraFlow_demo_data/bookings.sqlite3`, outside the web folder. Previous booking data in that file are preserved.
- Student sessions are anonymous browser-specific IDs. Counts cannot distinguish real students perfectly, and can be manipulated without secure accounts. Real deployment needs authentication, rate limits, and consent-aware data handling.
- Dispatcher authentication is managed through Supabase Auth. Authorized dispatchers must sign in using their registered email and password to accept or decline bookings, clear road obstacle reports, update route status, and manually adjust bus occupancy. Student features remain accessible without login.
- Leaflet map and tile backgrounds require network access to third-party servers. An external tile outage can hide the map background without affecting the MRT-style stop diagram.
- The page still uses third-party CSS/JS CDNs and requires internet for those assets.
- Run the work through **ILMUcode** as required by the competition; preserve GitHub commit history and test with a real student. The current local server is **not** a live internet deployment and by itself does not fulfil the competition's live-URL requirement.


Version v6 updates:
- Removed K17 from active options.
- Renamed stops: KTP/KPZ, FS - Fakulti Sains, K12/K14.
- Simplified map UI: tap markers directly, no pin-correction panel.
- Driver can manually change occupancy demo with +1 / -1 / Reset.
