## PutraFlow — Smarter Campus Bus Experience
PutraFlow is a web-based campus transport prototype developed for Universiti Putra Malaysia (UPM) for the ILMUcode: Jom Bina Hackathon 2026. It helps students see campus bus routes, share voluntary queue and occupancy updates, submit transport requests, report road obstacles, and use a browser-local Lost & Found feature. Authorized dispatchers can review shared information and manage selected transport operations.
Try PutraFlow online
- Student application: https://putraflow.up.railway.app/index-v2.html
- Dispatcher console: https://putraflow.up.railway.app/driver-v2.html
- Source code: https://github.com/llexunn/PutraFlow
PutraFlow is a responsive website, so users can open it in a phone browser. No APK installation is required. Dispatcher sign-in requires an authorized Supabase account; students do not need an account.

## Key features
Feature	What it does
Campus routes and stops	Displays stop sequences and a campus map for planning journeys; these are not GPS-tracked live bus locations.
Student queue check-ins	Students can indicate they are waiting at a selected stop. Dispatchers see shared check-in counts, updated approximately every five seconds.
Shared bus occupancy	Students can report boarding or leaving; authorized dispatchers can adjust the passenger count. Updates are shared through the Python server.
Road obstacle reports	Students can report a fallen tree or road closure; dispatchers can review and clear reports. Reports are unverified until independently checked.
Transport requests	Students can submit requests; authorized dispatchers can accept or decline them. A submitted request is not a confirmed booking until accepted.
Lost & Found	Students can create a report with a photo, item details, and contact information. Reports are currently saved only in that browser, not synchronized between users or devices.
Dispatcher authentication	Email/password sign-in through Supabase Auth. The Python backend verifies dispatcher authorization for protected actions.


Important: Queue and occupancy counts are based on voluntary reports, not automatic passenger detection or verified physical counts. PutraFlow does not provide a real-time GPS position or a guaranteed arrival time.
Campus routes
The prototype includes two stop-order loops:
- KTP / KPZ loop: KTP/KPZ → K12/K14 (Serumpun) → FBMK → FSKTM → FS (Fakulti Sains) → PSAS → FSTM → KTP/KPZ.
- Serumpun loop: K12/K14 → FBMK → FSKTM → FS (Fakulti Sains) → PSAS → FSTM → KTAG → K12/K14.
KTP and KPZ represent the same terminal. K17 is not an active stop; K10 is not yet included in the defined routes. Route diagrams show stop sequences, not live vehicle tracking.
Run locally (Windows + VS Code)
1. Download or clone this repository and open the folder containing server.py, index-v2.html, and driver-v2.html in VS Code.
2. Create a Supabase project and an authorized dispatcher account. See [SETUP.md](SETUP.md) for instructions. Set the user's app_metadata.role to dispatcher using trusted administrator controls.
3. In a PowerShell terminal, configure the project-specific public values (replace both placeholders):
   $env:SUPABASE_URL = "https://YOUR-PROJECT.supabase.co"
   $env:SUPABASE_PUBLISHABLE_KEY = "sb_publishable_YOUR_KEY"
   py server.py
4. Open the student page at http://localhost:8000/index-v2.html and the dispatcher page at http://localhost:8000/driver-v2.html. If port 8000 is occupied, stop the earlier server or set STOPLESS_PORT to another port before starting.
5. Students can use the student page without signing in. Dispatchers sign in with an authorized Supabase email and password.
Use py server.py, not py -m http.server. Only the project server provides the shared APIs needed by bookings, queues, road reports, occupancy, and dispatcher authorization. The $env: settings are local to the current PowerShell terminal session.
Suggested functionality tests
1. Queue: From the student page, choose a stop and tap I am Waiting at this Stop. Confirm the driver's queue dashboard updates, then cancel the check-in.
2. Occupancy: Report a boarding or exit from the student page and check that the driver page shows the same passenger count. Student boarding updates are rate-limited; exits are not blocked by that boarding cooldown.
3. Transport request: Submit a fictional test request from the student page. Sign in to the dispatcher page, accept or decline it, and confirm the updated status appears to the student.
4. Road report: Submit a clearly fictional test obstacle, verify it appears on the dispatcher page, and clear it. Do not create misleading real-world hazard alerts.
5. Persistence: If administering Railway, verify the volume is mounted at /data; create a test request, restart the service, and confirm the request is still available.
6. Lost & Found: Create a fictional sample report with a sample photo in one browser. The report is local to that browser and should not be presented as a cross-device shared service.
Technology and third-party acknowledgments
- ILMUcode: AI-assisted application development during the hackathon.
- Python standard library + SQLite: HTTP backend and operational data storage.
- HTML, JavaScript, Tailwind CSS, Font Awesome: Responsive interfaces and UI assets.
- Leaflet and Esri map tiles: Campus map presentation; map tiles require network access and may be unavailable intermittently.
- Supabase Auth: Dispatcher email/password authentication.
- Railway: Public HTTPS application hosting and a persistent volume for the SQLite database.
All third-party components and services remain subject to their respective terms and licenses.
Deployment and data handling
The public prototype is deployed on Railway. Production environment variables are configured in Railway, rather than committed to Git. On Railway, the application uses a mounted persistent volume (configured at /data) for SQLite; local development stores database files outside the public web folder.

Do not commit .env files, dispatcher passwords, Supabase secret/service-role keys, access tokens, or local database files. The Supabase sb_publishable_ key is a public client identifier and is not a dispatcher password.

Privacy and security limitations: This is a hackathon demonstration, not a production-ready campus transport service. Student features are anonymous; users can submit unverified information. The current booking read API is public, so never enter real personal or sensitive details in demonstration bookings or notes. Lost & Found reports may contain contact information and must be treated carefully even though they are browser-local. Further access controls, moderation, abuse prevention, and privacy review are required before any real-world operational use.
Hackathon submission
This project was created for ILMUcode: Jom Bina Hackathon 2026. The submission includes a public Work Link, the GitHub repository with its commit history, a demonstration video of no more than two minutes, and real-user testing evidence collected with the participant's permission.

PutraFlow — Less Waiting. Better Journeys.
