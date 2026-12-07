# Shivankruti Safety Kit Management Portal

Admin-only Flask application for Shivankruti Contract safety equipment records, with an animated modern UI (dark mode, live clock, animated stats and charts, live search).

## Features
- Admin login with hashed password
- Employee register, search, edit and archive
- Safety stock receiving and current inventory
- Issue several safety items to an employee in one go (tick multiple items)
- Stock item dropdown (or add a brand-new item)
- Data stored permanently in Firebase Firestore
- Stock is reduced automatically when equipment is issued
- Employee/item/date searchable distribution history
- Excel and PDF distribution exports
- Change admin password

## 1. Requirements
- Python 3.10 or newer
- Windows, macOS or Linux

## 2. Setup on Windows PowerShell

Open PowerShell in this folder:

```powershell
py -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
python app.py
```

Open http://127.0.0.1:5000

If PowerShell blocks activation, run:
```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\venv\Scripts\Activate.ps1
```

## 3. First login
Default local-development login:
- Username: `admin`
- Password: `admin12345`

**Immediately log in and change this password** from the Change password menu. Do not deploy with the default password.

For a custom first-run admin account, set environment variables BEFORE the first run:
```powershell
$env:ADMIN_USERNAME="youradmin"
$env:ADMIN_PASSWORD="a-long-unique-password"
$env:SECRET_KEY="a-long-random-secret"
python app.py
```
The admin is created only when the database is first initialized (when the `admins` collection is empty). If you already ran the app, use the Change password page.

## 4. Suggested operating sequence
1. Log in and change the default password.
2. Open Employees and add each worker with a unique Employee ID.
3. Open Stock Management and enter received quantities for aprons, helmets, shoes and glasses.
4. Open Issue Safety Kit, choose the employee, tick every item being issued, and set quantity and size for each.
5. Open Kit History to search distribution records.
6. Open Reports to download Excel or PDF.

Each ticked item is saved as its own history record (own quantity and size). If any item lacks stock, nothing is issued and no stock changes.

## 5. Firebase setup (database)
Data is stored in **Cloud Firestore**, so it survives restarts and redeploys (the old SQLite file was wiped by the host, which is why employee data disappeared after a few minutes).

1. Go to https://console.firebase.google.com and create a project.
2. **Build -> Firestore Database -> Create database**. Choose *Production mode* and a region (for India: `asia-south1` Mumbai).
3. **Project settings (gear icon) -> Service accounts -> Generate new private key**. A JSON file downloads.
4. Give the app that JSON:
   - **Local:** rename it `serviceAccountKey.json` and put it next to `app.py`.
   - **Hosting (Render, Railway, etc.):** add an environment variable `FIREBASE_CREDENTIALS` and paste the **entire contents** of the JSON file as the value.
5. (Recommended) In Firestore -> Rules, paste the contents of `firestore.rules` and Publish. The app uses the Admin SDK on the server, so browsers never need direct access.

Collections created automatically on first run: `admins`, `employees`, `stock_items`, `distributions`.

**Security:** the service-account JSON is a master key to your database. Never commit it to GitHub or share it. `.gitignore` already excludes it.

Firestore backups: use *Firestore -> Import/Export* or scheduled exports in Google Cloud for regular backups.

## 6. Run for deployment
Use a production WSGI server, not Flask's development server:
```bash
gunicorn app:app
```
Set these environment variables on the hosting service:
- `FIREBASE_CREDENTIALS`: full service-account JSON text
- `SECRET_KEY`: long random secret
- `ADMIN_USERNAME`: admin username for first initialization
- `ADMIN_PASSWORD`: strong initial password for first initialization
- `COOKIE_SECURE=1` when served over HTTPS
- `FLASK_DEBUG=0`

Obtain approval from the relevant Tata Steel/Shivankruti IT and security teams before putting any employee data online. Do not enter confidential employee information into an unapproved hosting service.

## 7. Current scope / future improvements
This is a functional first MVP. Before production use, consider:
- Automated Firestore backups
- Password reset and admin account management
- Audit log for stock receipts, edits and reversals
- Prevent editing/deleting distribution records; use correction/reversal entries instead
- Employee acknowledgement/signature
- CSV import for employee onboarding
- Role-based access if storekeepers/supervisors are added
- Configurable replacement due dates and reminders
- Organization-approved branding and deployment domain
