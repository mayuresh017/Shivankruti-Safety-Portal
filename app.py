import os, io, re, json, uuid, hashlib, secrets
from datetime import date, datetime
from functools import wraps

import firebase_admin
from firebase_admin import credentials, firestore
from google.cloud.firestore_v1.base_query import FieldFilter
from flask import Flask, render_template, request, redirect, url_for, session, flash, send_file, abort
from werkzeug.security import generate_password_hash, check_password_hash

BASE_DIR = os.path.abspath(os.path.dirname(__file__))

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "CHANGE-THIS-SECRET-KEY-BEFORE-DEPLOYMENT")
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_SECURE"] = os.environ.get("COOKIE_SECURE", "0") == "1"

DEFAULT_ITEMS = [
    ("Apron", "Piece"), ("Safety Helmet", "Piece"),
    ("Safety Shoes", "Pair"), ("Safety Glasses", "Piece")
]
UNITS = ["Piece", "Pair", "Set", "Box"]


# --------------------------------------------------------------------------
# Firebase / Firestore
# --------------------------------------------------------------------------
def init_firestore():
    """Connect to Firestore.

    Credentials are read, in this order, from:
      1. FIREBASE_CREDENTIALS      - the full service-account JSON as text (best for hosting services)
      2. GOOGLE_APPLICATION_CREDENTIALS - path to the service-account JSON file
      3. serviceAccountKey.json    - file placed next to app.py (local development)
    """
    if not firebase_admin._apps:
        raw = os.environ.get("FIREBASE_CREDENTIALS", "").strip()
        path = os.environ.get("GOOGLE_APPLICATION_CREDENTIALS") or os.path.join(BASE_DIR, "serviceAccountKey.json")
        if raw:
            cred = credentials.Certificate(json.loads(raw))
        elif os.path.exists(path):
            cred = credentials.Certificate(path)
        else:
            raise RuntimeError(
                "Firebase credentials not found. Set FIREBASE_CREDENTIALS (service-account JSON text) "
                "or place serviceAccountKey.json next to app.py. See README section 'Firebase setup'."
            )
        firebase_admin.initialize_app(cred)
    return firestore.client()


fs = init_firestore()
ADMINS = fs.collection("admins")
EMPLOYEES = fs.collection("employees")
STOCK = fs.collection("stock_items")
DISTRIBUTIONS = fs.collection("distributions")


def now_iso():
    return datetime.now().isoformat(timespec="seconds")


def as_dict(snap):
    """Firestore snapshot -> plain dict that also carries its document id as 'id'."""
    data = snap.to_dict() or {}
    data["id"] = snap.id
    return data


def item_doc_id(name):
    """Stable document id for a stock item, so the same item name is never duplicated."""
    slug = re.sub(r"[^a-z0-9]+", "-", name.strip().lower()).strip("-")
    return slug or hashlib.md5(name.strip().lower().encode("utf-8")).hexdigest()


def count_where(query):
    return int(query.count(alias="n").get()[0][0].value or 0)


def sum_field(query, field):
    return int(query.sum(field, alias="total").get()[0][0].value or 0)


def init_db():
    """Create the first admin and the default stock items if the database is empty."""
    if not list(ADMINS.limit(1).stream()):
        username = os.environ.get("ADMIN_USERNAME", "admin")
        password = os.environ.get("ADMIN_PASSWORD", "admin12345")
        ADMINS.document(username).set({"username": username, "password_hash": generate_password_hash(password)})
    if not list(STOCK.limit(1).stream()):
        for name, unit in DEFAULT_ITEMS:
            STOCK.document(item_doc_id(name)).set(
                {"item_name": name, "unit": unit, "quantity": 0, "updated_at": now_iso()})


init_db()


# --------------------------------------------------------------------------
# Auth / CSRF
# --------------------------------------------------------------------------
def login_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if "admin_id" not in session:
            return redirect(url_for("login"))
        return fn(*args, **kwargs)
    return wrapper


@app.before_request
def csrf_protect():
    if request.method == "POST":
        token = session.get("_csrf")
        submitted = request.form.get("_csrf")
        if not token or not submitted or not secrets.compare_digest(token, submitted):
            abort(400, "Invalid or missing security token. Refresh the page and try again.")


@app.context_processor
def inject_globals():
    if "_csrf" not in session:
        session["_csrf"] = secrets.token_urlsafe(32)
    return {"csrf_token": session["_csrf"], "today": date.today().isoformat()}


@app.route("/")
def index():
    return redirect(url_for("dashboard") if "admin_id" in session else url_for("login"))


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        admin = None
        if username and "/" not in username:
            snap = ADMINS.document(username).get()
            admin = snap.to_dict() if snap.exists else None
        if admin and check_password_hash(admin["password_hash"], password):
            session.clear()
            session["admin_id"] = username
            session["username"] = username
            session["_csrf"] = secrets.token_urlsafe(32)
            return redirect(url_for("dashboard"))
        flash("Incorrect username or password.", "danger")
    return render_template("login.html")


@app.route("/logout", methods=["POST"])
@login_required
def logout():
    session.clear()
    flash("You have been logged out.", "success")
    return redirect(url_for("login"))


# --------------------------------------------------------------------------
# Dashboard
# --------------------------------------------------------------------------
@app.route("/dashboard")
@login_required
def dashboard():
    active = EMPLOYEES.where(filter=FieldFilter("active", "==", True))
    employee_count = count_where(active)
    issued_count = sum_field(DISTRIBUTIONS, "quantity")
    recent = [as_dict(s) for s in
              DISTRIBUTIONS.order_by("created_at", direction=firestore.Query.DESCENDING).limit(8).stream()]
    item_stock = sorted((as_dict(s) for s in STOCK.stream()), key=lambda i: i["item_name"].lower())
    stock_count = sum(i["quantity"] for i in item_stock)
    low_stock = [i for i in item_stock if i["quantity"] <= 5]
    return render_template("dashboard.html", employee_count=employee_count, issued_count=issued_count,
                           stock_count=stock_count, recent=recent, low_stock=low_stock, item_stock=item_stock)


# --------------------------------------------------------------------------
# Employees
# --------------------------------------------------------------------------
def employee_code_taken(code, exclude_id=None):
    for snap in EMPLOYEES.where(filter=FieldFilter("employee_code", "==", code)).stream():
        if snap.id != exclude_id:
            return True
    return False


@app.route("/employees", methods=["GET", "POST"])
@login_required
def employees():
    if request.method == "POST":
        code = request.form.get("employee_code", "").strip()
        name = request.form.get("full_name", "").strip()
        if not code or not name:
            flash("Employee ID and full name are required.", "danger")
        elif employee_code_taken(code):
            flash("That Employee ID already exists.", "danger")
        else:
            EMPLOYEES.add({
                "employee_code": code, "full_name": name,
                "department": request.form.get("department", "").strip(),
                "designation": request.form.get("designation", "").strip(),
                "mobile": request.form.get("mobile", "").strip(),
                "joining_date": request.form.get("joining_date", ""),
                "active": True, "created_at": now_iso(),
            })
            flash("Employee added successfully.", "success")
            return redirect(url_for("employees"))
    q = request.args.get("q", "").strip()
    rows = [as_dict(s) for s in EMPLOYEES.where(filter=FieldFilter("active", "==", True)).stream()]
    if q:
        ql = q.lower()
        rows = [r for r in rows if ql in r["employee_code"].lower() or ql in r["full_name"].lower()
                or ql in (r.get("department") or "").lower()]
    rows.sort(key=lambda r: r["full_name"].lower())
    return render_template("employees.html", employees=rows, q=q)


@app.route("/employees/<employee_id>/edit", methods=["GET", "POST"])
@login_required
def edit_employee(employee_id):
    ref = EMPLOYEES.document(employee_id)
    snap = ref.get()
    if not snap.exists or not snap.to_dict().get("active", True):
        abort(404)
    employee = as_dict(snap)
    if request.method == "POST":
        code = request.form.get("employee_code", "").strip()
        name = request.form.get("full_name", "").strip()
        if not code or not name:
            flash("Employee ID and full name are required.", "danger")
        elif employee_code_taken(code, exclude_id=employee_id):
            flash("That Employee ID is already in use.", "danger")
        else:
            ref.update({
                "employee_code": code, "full_name": name,
                "department": request.form.get("department", "").strip(),
                "designation": request.form.get("designation", "").strip(),
                "mobile": request.form.get("mobile", "").strip(),
                "joining_date": request.form.get("joining_date", ""),
            })
            flash("Employee details updated.", "success")
            return redirect(url_for("employees"))
    return render_template("employee_edit.html", employee=employee)


@app.route("/employees/<employee_id>/archive", methods=["POST"])
@login_required
def archive_employee(employee_id):
    ref = EMPLOYEES.document(employee_id)
    if ref.get().exists:
        ref.update({"active": False})
    flash("Employee archived. Existing issue history has been preserved.", "success")
    return redirect(url_for("employees"))


# --------------------------------------------------------------------------
# Issue safety kit (multiple items at once)
# --------------------------------------------------------------------------
class IssueError(Exception):
    pass


@firestore.transactional
def _issue_in_transaction(txn, employee, lines, issue_date, remarks):
    """All-or-nothing: either every selected item is issued and its stock reduced, or nothing changes."""
    refs = [STOCK.document(line["item_id"]) for line in lines]
    snaps = {s.id: s for s in fs.get_all(refs, transaction=txn)}  # all reads first

    problems, stock_rows = [], {}
    for line in lines:
        snap = snaps.get(line["item_id"])
        if snap is None or not snap.exists:
            raise IssueError("One of the selected safety items no longer exists. Refresh the page and try again.")
        row = snap.to_dict()
        stock_rows[line["item_id"]] = row
        if row["quantity"] < line["quantity"]:
            problems.append(f"{row['item_name']} (available {row['quantity']} {row['unit']}, requested {line['quantity']})")
    if problems:
        raise IssueError("Insufficient stock for: " + "; ".join(problems) + ". Nothing was issued.")

    stamp = now_iso()
    batch_id = uuid.uuid4().hex[:12]
    for line in lines:
        row = stock_rows[line["item_id"]]
        txn.update(STOCK.document(line["item_id"]),
                   {"quantity": row["quantity"] - line["quantity"], "updated_at": stamp})
        txn.create(DISTRIBUTIONS.document(), {
            "batch_id": batch_id,
            "employee_id": employee["id"], "employee_code": employee["employee_code"],
            "full_name": employee["full_name"], "department": employee.get("department", ""),
            "item_id": line["item_id"], "item_name": row["item_name"], "unit": row["unit"],
            "quantity": line["quantity"], "item_size": line["item_size"],
            "issue_date": issue_date, "remarks": remarks, "created_at": stamp,
        })


@app.route("/issue", methods=["GET", "POST"])
@login_required
def issue():
    employees_list = sorted(
        (as_dict(s) for s in EMPLOYEES.where(filter=FieldFilter("active", "==", True)).stream()),
        key=lambda e: e["full_name"].lower())
    items = sorted((as_dict(s) for s in STOCK.stream()), key=lambda i: i["item_name"].lower())
    form = {"employee_id": "", "issue_date": date.today().isoformat(), "remarks": "", "selected": {}}

    if request.method == "POST":
        form["employee_id"] = request.form.get("employee_id", "")
        form["issue_date"] = request.form.get("issue_date", "")
        form["remarks"] = request.form.get("remarks", "").strip()
        chosen = list(dict.fromkeys(request.form.getlist("item_ids")))  # unique, keeps order
        for item_id in chosen:
            form["selected"][item_id] = {"qty": request.form.get(f"qty_{item_id}", "1"),
                                         "size": request.form.get(f"size_{item_id}", "").strip()}
        try:
            if not chosen:
                raise IssueError("Select at least one safety item.")
            try:
                date.fromisoformat(form["issue_date"])
            except ValueError:
                raise IssueError("Please enter a valid issue date.")
            emp_snap = EMPLOYEES.document(form["employee_id"]).get() if form["employee_id"] and "/" not in form["employee_id"] else None
            if not emp_snap or not emp_snap.exists or not emp_snap.to_dict().get("active", True):
                raise IssueError("Select a valid employee.")
            valid_ids = {i["id"] for i in items}
            lines = []
            for item_id in chosen:
                if item_id not in valid_ids:
                    raise IssueError("Select valid safety items.")
                try:
                    qty = int(form["selected"][item_id]["qty"])
                except ValueError:
                    qty = 0
                if qty <= 0:
                    raise IssueError("Enter a quantity of at least 1 for every selected item.")
                lines.append({"item_id": item_id, "quantity": qty, "item_size": form["selected"][item_id]["size"]})
            _issue_in_transaction(fs.transaction(), as_dict(emp_snap), lines, form["issue_date"], form["remarks"])
            flash(f"{len(lines)} safety item(s) issued and stock updated.", "success")
            return redirect(url_for("history"))
        except IssueError as exc:
            flash(str(exc), "danger")
            # Refresh stock figures so the page shows current availability.
            items = sorted((as_dict(s) for s in STOCK.stream()), key=lambda i: i["item_name"].lower())
    return render_template("issue.html", employees=employees_list, items=items, form=form)


# --------------------------------------------------------------------------
# History
# --------------------------------------------------------------------------
@app.route("/history")
@login_required
def history():
    q = request.args.get("q", "").strip()
    start = request.args.get("start", "").strip()
    end = request.args.get("end", "").strip()
    query = DISTRIBUTIONS
    if start:
        query = query.where(filter=FieldFilter("issue_date", ">=", start))
    if end:
        query = query.where(filter=FieldFilter("issue_date", "<=", end))
    rows = [as_dict(s) for s in query.stream()]
    if q:
        ql = q.lower()
        rows = [r for r in rows if ql in r["employee_code"].lower() or ql in r["full_name"].lower()
                or ql in r["item_name"].lower()]
    rows.sort(key=lambda r: (r["issue_date"], r["created_at"]), reverse=True)
    return render_template("history.html", records=rows, q=q, start=start, end=end)


# --------------------------------------------------------------------------
# Stock
# --------------------------------------------------------------------------
@app.route("/stock", methods=["GET", "POST"])
@login_required
def stock():
    if request.method == "POST":
        choice = request.form.get("item_choice", "").strip()
        name = request.form.get("new_item_name", "").strip() if choice == "__new__" else choice
        unit = request.form.get("unit", "Piece").strip()
        if unit not in UNITS:
            unit = "Piece"
        try:
            qty = int(request.form.get("quantity", "0"))
            if not name or qty < 0:
                raise ValueError()
        except ValueError:
            flash("Select or enter an item name and a non-negative quantity.", "danger")
        else:
            ref = STOCK.document(item_doc_id(name))

            @firestore.transactional
            def receive(txn):
                snap = ref.get(transaction=txn)
                if snap.exists:
                    txn.update(ref, {"quantity": snap.to_dict()["quantity"] + qty, "unit": unit, "updated_at": now_iso()})
                else:
                    txn.set(ref, {"item_name": name, "unit": unit, "quantity": qty, "updated_at": now_iso()})

            receive(fs.transaction())
            flash("Stock entry saved. Quantity was added to existing stock if the item already existed.", "success")
            return redirect(url_for("stock"))
    items = sorted((as_dict(s) for s in STOCK.stream()), key=lambda i: i["item_name"].lower())
    return render_template("stock.html", items=items, units=UNITS)


# --------------------------------------------------------------------------
# Reports
# --------------------------------------------------------------------------
@app.route("/reports")
@login_required
def reports():
    total_issues = count_where(DISTRIBUTIONS)
    total_employees = count_where(EMPLOYEES.where(filter=FieldFilter("active", "==", True)))
    total_stock = sum_field(STOCK, "quantity")
    return render_template("reports.html", total_issues=total_issues, total_employees=total_employees, total_stock=total_stock)


def report_rows():
    rows = [as_dict(s) for s in DISTRIBUTIONS.stream()]
    rows.sort(key=lambda r: (r["issue_date"], r["created_at"]), reverse=True)
    return rows


@app.route("/reports/excel")
@login_required
def report_excel():
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    wb = Workbook()
    ws = wb.active
    ws.title = "Safety Kit Distribution"
    ws.append(["Issue Date", "Employee ID", "Employee Name", "Department", "Safety Item", "Quantity", "Unit", "Size", "Remarks"])
    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="17324D")
    for r in report_rows():
        ws.append([r["issue_date"], r["employee_code"], r["full_name"], r.get("department", ""), r["item_name"],
                   r["quantity"], r["unit"], r.get("item_size", ""), r.get("remarks", "")])
    for col in ws.columns:
        letter = col[0].column_letter
        ws.column_dimensions[letter].width = min(max(max(len(str(c.value or "")) for c in col) + 2, 12), 32)
    output = io.BytesIO()
    wb.save(output); output.seek(0)
    return send_file(output, as_attachment=True, download_name="shivankruti_safety_distribution.xlsx",
                     mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


@app.route("/reports/pdf")
@login_required
def report_pdf():
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
    from reportlab.lib.styles import getSampleStyleSheet
    output = io.BytesIO()
    doc = SimpleDocTemplate(output, pagesize=landscape(A4), rightMargin=24, leftMargin=24, topMargin=24, bottomMargin=24)
    data = [["Date", "Employee ID", "Employee Name", "Department", "Item", "Qty", "Unit", "Size"]]
    for r in report_rows():
        data.append([r["issue_date"], r["employee_code"], r["full_name"], r.get("department", ""),
                     r["item_name"], str(r["quantity"]), r["unit"], r.get("item_size", "")])
    styles = getSampleStyleSheet()
    story = [Paragraph("Shivankruti Contract - Safety Kit Distribution Report", styles["Title"]),
             Paragraph("Generated: " + datetime.now().strftime("%d-%m-%Y %H:%M"), styles["Normal"]), Spacer(1, 12)]
    table = Table(data, repeatRows=1, colWidths=[65, 70, 110, 85, 90, 35, 40, 45])
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#17324D")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white), ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 7), ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#CBD5E1")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F1F5F9")]),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6)
    ]))
    story.append(table); doc.build(story); output.seek(0)
    return send_file(output, as_attachment=True, download_name="shivankruti_safety_distribution.pdf", mimetype="application/pdf")


# --------------------------------------------------------------------------
# Account
# --------------------------------------------------------------------------
@app.route("/change-password", methods=["GET", "POST"])
@login_required
def change_password():
    if request.method == "POST":
        old = request.form.get("old_password", "")
        new = request.form.get("new_password", "")
        if len(new) < 10:
            flash("New password must contain at least 10 characters.", "danger")
        else:
            ref = ADMINS.document(session["admin_id"])
            admin = ref.get().to_dict()
            if not admin or not check_password_hash(admin["password_hash"], old):
                flash("Current password is incorrect.", "danger")
            else:
                ref.update({"password_hash": generate_password_hash(new)})
                flash("Password changed successfully.", "success")
                return redirect(url_for("dashboard"))
    return render_template("change_password.html")


if __name__ == "__main__":
    app.run(debug=os.environ.get("FLASK_DEBUG", "0") == "1")
