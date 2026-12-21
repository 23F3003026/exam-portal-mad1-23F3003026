import os
import csv
import io
from datetime import datetime, date, time, timedelta
from functools import wraps
from sqlalchemy import or_
from flask import (
    Flask, render_template, redirect, url_for, request, flash, abort
)
from flask_login import (
    LoginManager, login_user, logout_user, login_required, current_user
)

from models import (
    db, User, Course, Examination, Rubric,
    ExaminationSlot, Booking, Evaluation
)

# ==================== APP SETUP ====================

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get(
    "SECRET_KEY",
    "dev-secret-change-in-production"
)
app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///emp.db"
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

db.init_app(app)

login_manager = LoginManager(app)
login_manager.login_view = "login"
login_manager.login_message_category = "warning"


@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))


def role_required(*roles):
    def decorator(f):
        @wraps(f)
        @login_required
        def wrapper(*args, **kwargs):
            if current_user.role not in roles:
                abort(403)
            return f(*args, **kwargs)
        return wrapper
    return decorator


# ==================== AUTH ROUTES ====================

@app.route("/")
def index():
    if current_user.is_authenticated:
        return redirect(url_for(f"{current_user.role}_dashboard"))
    return redirect(url_for("login"))


@app.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return redirect(url_for("index"))

    if request.method == "POST":
        role = request.form.get("role")
        if role not in ("student", "examiner"):
            flash("Invalid role selected.", "danger")
            return redirect(url_for("register"))

        email = request.form.get("email", "").strip().lower()
        if User.query.filter_by(email=email).first():
            flash("Email already registered.", "danger")
            return redirect(url_for("register"))

        user = User(
            role=role,
            name=request.form.get("name", "").strip(),
            email=email,
            department=request.form.get("department"),
            contact=request.form.get("contact"),
            approved=(role == "student"),
        )
        user.set_password(request.form["password"])
        db.session.add(user)
        db.session.commit()

        if role == "examiner":
            flash("Registered. Please wait for admin approval.", "warning")
        else:
            flash("Registered successfully. Please log in.", "success")
        return redirect(url_for("login"))

    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("index"))

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        user = User.query.filter_by(email=email).first()
        if not user or not user.check_password(password):
            flash("Invalid email or password.", "danger")
            return redirect(url_for("login"))

        if not user.active:
            flash("Your account has been deactivated.", "warning")
            return redirect(url_for("login"))

        if user.role == "examiner" and not user.approved:
            flash("Your examiner account is pending admin approval.", "warning")
            return redirect(url_for("login"))

        login_user(user)
        flash(f"Welcome, {user.name}!", "success")
        return redirect(url_for(f"{user.role}_dashboard"))

    return render_template("login.html")


@app.route("/logout")
@login_required
def logout():
    logout_user()
    flash("Logged out.", "success")
    return redirect(url_for("login"))


# ==================== PROFILE ====================

@app.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    if request.method == "POST":
        form_type = request.form.get("form_type")

        if form_type == "details":
            current_user.name = request.form.get("name", "").strip()
            current_user.department = request.form.get("department", "").strip()
            current_user.contact = request.form.get("contact", "").strip()
            db.session.commit()
            flash("Profile updated successfully.", "success")
            return redirect(url_for("profile"))

        elif form_type == "password":
            old_password = request.form.get("old_password", "")
            new_password = request.form.get("new_password", "")
            confirm = request.form.get("confirm_password", "")

            if not current_user.check_password(old_password):
                flash("Current password is incorrect.", "danger")
                return redirect(url_for("profile"))

            if len(new_password) < 6:
                flash("New password must be at least 6 characters.", "danger")
                return redirect(url_for("profile"))

            if new_password != confirm:
                flash("New passwords do not match.", "danger")
                return redirect(url_for("profile"))

            current_user.set_password(new_password)
            db.session.commit()
            flash("Password changed successfully.", "success")
            return redirect(url_for("profile"))

    return render_template("profile.html")


# ==================== ADMIN DASHBOARD ====================

@app.route("/admin/dashboard")
@role_required("admin")
def admin_dashboard():
    stats = {
        "courses": Course.query.count(),
        "examinations": Examination.query.count(),
        "examiners": User.query.filter_by(role="examiner").count(),
        "students": User.query.filter_by(role="student").count(),
        "slots": ExaminationSlot.query.count(),
        "bookings": Booking.query.count(),
    }
    pending_examiners = User.query.filter_by(
        role="examiner", approved=False
    ).order_by(User.created_at.desc()).all()

    all_examiners = User.query.filter_by(
        role="examiner", approved=True
    ).order_by(User.created_at.desc()).all()

    return render_template(
        "admin/dashboard.html",
        stats=stats,
        pending_examiners=pending_examiners,
        all_examiners=all_examiners,
    )


# ==================== COURSE CRUD ====================

@app.route("/admin/courses")
@role_required("admin")
def admin_courses():
    courses = Course.query.order_by(Course.code).all()
    return render_template("admin/courses.html", courses=courses)


@app.route("/admin/courses/new", methods=["GET", "POST"])
@role_required("admin")
def admin_course_new():
    if request.method == "POST":
        code = request.form.get("code", "").strip().upper()
        name = request.form.get("name", "").strip()

        if not code or not name:
            flash("Course code and name are required.", "danger")
            return redirect(url_for("admin_course_new"))

        if Course.query.filter_by(code=code).first():
            flash(f"Course code '{code}' already exists.", "danger")
            return redirect(url_for("admin_course_new"))

        course = Course(
            code=code,
            name=name,
            description=request.form.get("description", "").strip() or None,
            status=request.form.get("status", "Active"),
        )
        db.session.add(course)
        db.session.commit()
        flash(f"Course '{course.code} — {course.name}' created.", "success")
        return redirect(url_for("admin_courses"))

    return render_template("admin/course_form.html", course=None)


@app.route("/admin/courses/<int:course_id>/edit", methods=["GET", "POST"])
@role_required("admin")
def admin_course_edit(course_id):
    course = db.session.get(Course, course_id)
    if not course:
        abort(404)

    if request.method == "POST":
        code = request.form.get("code", "").strip().upper()
        name = request.form.get("name", "").strip()

        if not code or not name:
            flash("Course code and name are required.", "danger")
            return redirect(url_for("admin_course_edit", course_id=course.id))

        existing = Course.query.filter_by(code=code).first()
        if existing and existing.id != course.id:
            flash(f"Course code '{code}' is already used by another course.", "danger")
            return redirect(url_for("admin_course_edit", course_id=course.id))

        course.code = code
        course.name = name
        course.description = request.form.get("description", "").strip() or None
        course.status = request.form.get("status", "Active")
        db.session.commit()
        flash(f"Course '{course.code}' updated.", "success")
        return redirect(url_for("admin_courses"))

    return render_template("admin/course_form.html", course=course)


@app.route("/admin/courses/<int:course_id>/delete", methods=["POST"])
@role_required("admin")
def admin_course_delete(course_id):
    course = db.session.get(Course, course_id)
    if not course:
        abort(404)

    if course.examinations:
        flash(
            f"Cannot delete '{course.code}' — it has {len(course.examinations)} examination(s) attached.",
            "danger",
        )
        return redirect(url_for("admin_courses"))

    code = course.code
    db.session.delete(course)
    db.session.commit()
    flash(f"Course '{code}' deleted.", "success")
    return redirect(url_for("admin_courses"))

# ==================== EXAMINATION CRUD ====================

def _validate_exam_dates(sc_start, sc_end, b_start, b_end):
    """Return (ok, message). All params are datetime or None."""
    if not all([sc_start, sc_end, b_start, b_end]):
        return False, "All four date/time fields are required."

    if sc_start >= sc_end:
        return False, "Slot creation start must be BEFORE slot creation end."

    if sc_end > b_start:
        return False, "Slot creation end must be BEFORE booking start."

    if b_start >= b_end:
        return False, "Booking start must be BEFORE booking end."

    return True, None


@app.route("/admin/examinations")
@role_required("admin")
def admin_examinations():
    exams = Examination.query.order_by(Examination.id.desc()).all()
    return render_template("admin/exams.html", exams=exams)


@app.route("/admin/examinations/new", methods=["GET", "POST"])
@role_required("admin")
def admin_exam_new():
    courses = Course.query.filter_by(status="Active").order_by(Course.code).all()

    if not courses:
        flash("Create at least one Active course before adding an examination.", "warning")
        return redirect(url_for("admin_courses"))

    if request.method == "POST":
        name = request.form.get("name", "").strip()
        course_id = request.form.get("course_id")
        exam_type = request.form.get("exam_type")
        duration = request.form.get("duration")
        max_marks = request.form.get("max_marks")

        sc_start = request.form.get("slot_creation_start")
        sc_end = request.form.get("slot_creation_end")
        b_start = request.form.get("booking_start")
        b_end = request.form.get("booking_end")

        errors = []
        if not name:
            errors.append("Exam name is required.")
        if not course_id:
            errors.append("Course is required.")
        if not db.session.get(Course, int(course_id)) if course_id else True:
            errors.append("Selected course does not exist.")
        if exam_type not in ("Viva", "Practical", "Project Demo", "Assessment"):
            errors.append("Invalid exam type.")
        try:
            duration = int(duration)
            if duration <= 0:
                errors.append("Duration must be positive.")
        except (TypeError, ValueError):
            errors.append("Duration must be a whole number.")
        try:
            max_marks = int(max_marks)
            if max_marks <= 0:
                errors.append("Max marks must be positive.")
        except (TypeError, ValueError):
            errors.append("Max marks must be a whole number.")

        try:
            sc_start_dt = datetime.fromisoformat(sc_start) if sc_start else None
            sc_end_dt = datetime.fromisoformat(sc_end) if sc_end else None
            b_start_dt = datetime.fromisoformat(b_start) if b_start else None
            b_end_dt = datetime.fromisoformat(b_end) if b_end else None
        except ValueError:
            errors.append("Invalid date/time format.")
            sc_start_dt = sc_end_dt = b_start_dt = b_end_dt = None

        if not errors:
            ok, msg = _validate_exam_dates(sc_start_dt, sc_end_dt, b_start_dt, b_end_dt)
            if not ok:
                errors.append(msg)

        if errors:
            for e in errors:
                flash(e, "danger")
            return render_template(
                "admin/exam_form.html",
                exam=None,
                courses=courses,
                form=request.form,
            )

        exam = Examination(
            course_id=int(course_id),
            name=name,
            exam_type=exam_type,
            duration=duration,
            max_marks=max_marks,
            slot_creation_start=sc_start_dt,
            slot_creation_end=sc_end_dt,
            booking_start=b_start_dt,
            booking_end=b_end_dt,
            status=request.form.get("status", "Draft"),
        )
        db.session.add(exam)
        db.session.commit()
        flash(f"Examination '{exam.name}' created.", "success")
        return redirect(url_for("admin_examinations"))

    return render_template("admin/exam_form.html", exam=None, courses=courses, form={})


@app.route("/admin/examinations/<int:exam_id>/edit", methods=["GET", "POST"])
@role_required("admin")
def admin_exam_edit(exam_id):
    exam = db.session.get(Examination, exam_id)
    if not exam:
        abort(404)

    courses = Course.query.filter_by(status="Active").order_by(Course.code).all()

    if request.method == "POST":
        name = request.form.get("name", "").strip()
        course_id = request.form.get("course_id")
        exam_type = request.form.get("exam_type")
        duration = request.form.get("duration")
        max_marks = request.form.get("max_marks")

        sc_start = request.form.get("slot_creation_start")
        sc_end = request.form.get("slot_creation_end")
        b_start = request.form.get("booking_start")
        b_end = request.form.get("booking_end")

        errors = []
        if not name:
            errors.append("Exam name is required.")
        if not course_id:
            errors.append("Course is required.")
        if exam_type not in ("Viva", "Practical", "Project Demo", "Assessment"):
            errors.append("Invalid exam type.")
        try:
            duration = int(duration)
            if duration <= 0:
                errors.append("Duration must be positive.")
        except (TypeError, ValueError):
            errors.append("Duration must be a whole number.")
        try:
            max_marks = int(max_marks)
            if max_marks <= 0:
                errors.append("Max marks must be positive.")
        except (TypeError, ValueError):
            errors.append("Max marks must be a whole number.")

        try:
            sc_start_dt = datetime.fromisoformat(sc_start) if sc_start else None
            sc_end_dt = datetime.fromisoformat(sc_end) if sc_end else None
            b_start_dt = datetime.fromisoformat(b_start) if b_start else None
            b_end_dt = datetime.fromisoformat(b_end) if b_end else None
        except ValueError:
            errors.append("Invalid date/time format.")
            sc_start_dt = sc_end_dt = b_start_dt = b_end_dt = None

        if not errors:
            ok, msg = _validate_exam_dates(sc_start_dt, sc_end_dt, b_start_dt, b_end_dt)
            if not ok:
                errors.append(msg)

        if errors:
            for e in errors:
                flash(e, "danger")
            return render_template(
                "admin/exam_form.html",
                exam=exam,
                courses=courses,
                form=request.form,
            )

        exam.name = name
        exam.course_id = int(course_id)
        exam.exam_type = exam_type
        exam.duration = duration
        exam.max_marks = max_marks
        exam.slot_creation_start = sc_start_dt
        exam.slot_creation_end = sc_end_dt
        exam.booking_start = b_start_dt
        exam.booking_end = b_end_dt
        exam.status = request.form.get("status", exam.status)
        db.session.commit()
        flash(f"Examination '{exam.name}' updated.", "success")
        return redirect(url_for("admin_examinations"))

    return render_template("admin/exam_form.html", exam=exam, courses=courses, form={})


@app.route("/admin/examinations/<int:exam_id>/delete", methods=["POST"])
@role_required("admin")
def admin_exam_delete(exam_id):
    exam = db.session.get(Examination, exam_id)
    if not exam:
        abort(404)

    if exam.slots:
        flash(
            f"Cannot delete '{exam.name}' — it has {len(exam.slots)} slot(s) created.",
            "danger",
        )
        return redirect(url_for("admin_examinations"))

    name = exam.name
    db.session.delete(exam)
    db.session.commit()
    flash(f"Examination '{name}' deleted.", "success")
    return redirect(url_for("admin_examinations"))


# ==================== RUBRIC CRUD ====================

@app.route("/admin/examinations/<int:exam_id>/rubrics")
@role_required("admin")
def admin_rubrics(exam_id):
    exam = db.session.get(Examination, exam_id)
    if not exam:
        abort(404)

    rubrics = Rubric.query.filter_by(examination_id=exam.id).order_by(Rubric.id).all()
    total_weight = sum(r.weightage for r in rubrics)
    total_max = sum(r.max_marks for r in rubrics)

    return render_template(
        "admin/rubrics.html",
        exam=exam,
        rubrics=rubrics,
        total_weight=total_weight,
        total_max=total_max,
    )


@app.route("/admin/examinations/<int:exam_id>/rubrics/new", methods=["GET", "POST"])
@role_required("admin")
def admin_rubric_new(exam_id):
    exam = db.session.get(Examination, exam_id)
    if not exam:
        abort(404)

    if request.method == "POST":
        criterion_name = request.form.get("criterion_name", "").strip()
        max_marks_raw = request.form.get("max_marks", "").strip()
        weightage_raw = request.form.get("weightage", "").strip()
        description = request.form.get("description", "").strip()

        errors = []
        if not criterion_name:
            errors.append("Criterion name is required.")

        try:
            max_marks = int(max_marks_raw)
            if max_marks <= 0:
                errors.append("Maximum marks must be positive.")
        except (TypeError, ValueError):
            errors.append("Maximum marks must be a whole number.")

        try:
            weightage = float(weightage_raw)
            if weightage <= 0 or weightage > 100:
                errors.append("Weightage must be a number between 0 and 100.")
        except (TypeError, ValueError):
            errors.append("Weightage must be a number.")

        if errors:
            for e in errors:
                flash(e, "danger")
            return render_template(
                "admin/rubric_form.html",
                exam=exam,
                rubric=None,
                form=request.form,
            )

        rubric = Rubric(
            examination_id=exam.id,
            criterion_name=criterion_name,
            max_marks=max_marks,
            weightage=weightage,
            description=description or None,
        )
        db.session.add(rubric)
        db.session.commit()
        flash(f"Rubric '{rubric.criterion_name}' added.", "success")
        return redirect(url_for("admin_rubrics", exam_id=exam.id))

    return render_template("admin/rubric_form.html", exam=exam, rubric=None, form={})


@app.route("/admin/rubrics/<int:rubric_id>/edit", methods=["GET", "POST"])
@role_required("admin")
def admin_rubric_edit(rubric_id):
    rubric = db.session.get(Rubric, rubric_id)
    if not rubric:
        abort(404)

    exam = rubric.examination

    if request.method == "POST":
        criterion_name = request.form.get("criterion_name", "").strip()
        max_marks_raw = request.form.get("max_marks", "").strip()
        weightage_raw = request.form.get("weightage", "").strip()
        description = request.form.get("description", "").strip()

        errors = []
        if not criterion_name:
            errors.append("Criterion name is required.")

        try:
            max_marks = int(max_marks_raw)
            if max_marks <= 0:
                errors.append("Maximum marks must be positive.")
        except (TypeError, ValueError):
            errors.append("Maximum marks must be a whole number.")

        try:
            weightage = float(weightage_raw)
            if weightage <= 0 or weightage > 100:
                errors.append("Weightage must be a number between 0 and 100.")
        except (TypeError, ValueError):
            errors.append("Weightage must be a number.")

        if errors:
            for e in errors:
                flash(e, "danger")
            return render_template(
                "admin/rubric_form.html",
                exam=exam,
                rubric=rubric,
                form=request.form,
            )

        rubric.criterion_name = criterion_name
        rubric.max_marks = max_marks
        rubric.weightage = weightage
        rubric.description = description or None
        db.session.commit()
        flash(f"Rubric '{rubric.criterion_name}' updated.", "success")
        return redirect(url_for("admin_rubrics", exam_id=exam.id))

    return render_template("admin/rubric_form.html", exam=exam, rubric=rubric, form={})


@app.route("/admin/rubrics/<int:rubric_id>/delete", methods=["POST"])
@role_required("admin")
def admin_rubric_delete(rubric_id):
    rubric = db.session.get(Rubric, rubric_id)
    if not rubric:
        abort(404)

    exam_id = rubric.examination_id
    name = rubric.criterion_name
    db.session.delete(rubric)
    db.session.commit()
    flash(f"Rubric '{name}' deleted.", "success")
    return redirect(url_for("admin_rubrics", exam_id=exam_id))

# ==================== CHART DATA (JSON APIs) ====================

@app.route("/api/stats/bookings-by-exam")
@role_required("admin")
def api_bookings_by_exam():
    """JSON: number of bookings per examination."""
    from sqlalchemy import func

    rows = db.session.query(
        Examination.name,
        func.count(Booking.id).label("booking_count"),
    ).join(
        ExaminationSlot, ExaminationSlot.examination_id == Examination.id
    ).join(
        Booking, Booking.slot_id == ExaminationSlot.id
    ).filter(
        Booking.status.in_(["Booked", "Completed"])
    ).group_by(
        Examination.id
    ).order_by(
        func.count(Booking.id).desc()
    ).limit(10).all()

    return {
        "labels": [row[0] for row in rows],
        "data": [row[1] for row in rows],
    }


@app.route("/api/stats/examiner-workload")
@role_required("admin")
def api_examiner_workload():
    """JSON: number of slots per examiner."""
    from sqlalchemy import func

    rows = db.session.query(
        User.name,
        func.count(ExaminationSlot.id).label("slot_count"),
    ).join(
        ExaminationSlot, ExaminationSlot.examiner_id == User.id
    ).filter(
        User.role == "examiner"
    ).group_by(
        User.id
    ).order_by(
        func.count(ExaminationSlot.id).desc()
    ).limit(10).all()

    return {
        "labels": [row[0] for row in rows],
        "data": [row[1] for row in rows],
    }


@app.route("/api/stats/exam-status")
@role_required("admin")
def api_exam_status():
    """JSON: count of exams per status."""
    from sqlalchemy import func

    rows = db.session.query(
        Examination.status,
        func.count(Examination.id).label("count"),
    ).group_by(
        Examination.status
    ).all()

    return {
        "labels": [row[0] for row in rows],
        "data": [row[1] for row in rows],
    }



# ==================== ADMIN SEARCH ====================

@app.route("/admin/search")
@role_required("admin")
def admin_search():
    q = request.args.get("q", "").strip()
    students = []
    examiners = []
    examinations = []

    if q:
        try:
            search_id = int(q)
        except ValueError:
            search_id = None

        # ---- Students ----
        student_query = User.query.filter(User.role == "student")
        if search_id is not None:
            student_query = student_query.filter(
                or_(
                    User.id == search_id,
                    User.name.ilike(f"%{q}%"),
                    User.email.ilike(f"%{q}%"),
                )
            )
        else:
            student_query = student_query.filter(
                or_(
                    User.name.ilike(f"%{q}%"),
                    User.email.ilike(f"%{q}%"),
                )
            )
        students = student_query.order_by(User.name).all()

        # ---- Examiners ----
        examiner_query = User.query.filter(User.role == "examiner")
        if search_id is not None:
            examiner_query = examiner_query.filter(
                or_(
                    User.id == search_id,
                    User.name.ilike(f"%{q}%"),
                    User.email.ilike(f"%{q}%"),
                )
            )
        else:
            examiner_query = examiner_query.filter(
                or_(
                    User.name.ilike(f"%{q}%"),
                    User.email.ilike(f"%{q}%"),
                )
            )
        examiners = examiner_query.order_by(User.name).all()

        # ---- Examinations ----
        exam_query = Examination.query
        if search_id is not None:
            exam_query = exam_query.filter(
                or_(
                    Examination.id == search_id,
                    Examination.name.ilike(f"%{q}%"),
                )
            )
        else:
            exam_query = exam_query.filter(
                Examination.name.ilike(f"%{q}%")
            )
        examinations = exam_query.order_by(Examination.name).all()

    return render_template(
        "admin/search.html",
        q=q,
        students=students,
        examiners=examiners,
        examinations=examinations,
    )

# ==================== SLOT & BOOKING MANAGEMENT ====================

@app.route("/admin/slots")
@role_required("admin")
def admin_slots():
    slots = ExaminationSlot.query.order_by(
        ExaminationSlot.date.desc(), ExaminationSlot.start_time
    ).all()
    examiners = User.query.filter_by(
        role="examiner", approved=True, active=True
    ).order_by(User.name).all()
    return render_template("admin/slots.html", slots=slots, examiners=examiners)


@app.route("/admin/bookings")
@role_required("admin")
def admin_bookings():
    bookings = Booking.query.order_by(Booking.booking_date.desc()).all()
    all_slots = ExaminationSlot.query.filter_by(status="Available").all()
    return render_template(
        "admin/bookings.html", bookings=bookings, all_slots=all_slots
    )


@app.route("/admin/bookings/<int:booking_id>/reschedule", methods=["POST"])
@role_required("admin")
def admin_reschedule_booking(booking_id):
    booking = db.session.get(Booking, booking_id)
    if not booking:
        abort(404)

    if booking.status != "Booked":
        flash("Only active bookings can be rescheduled.", "warning")
        return redirect(url_for("admin_bookings"))

    new_slot_id = request.form.get("slot_id")
    if not new_slot_id:
        flash("Please select a slot.", "danger")
        return redirect(url_for("admin_bookings"))

    new_slot = db.session.get(ExaminationSlot, int(new_slot_id))
    if not new_slot:
        flash("Selected slot not found.", "danger")
        return redirect(url_for("admin_bookings"))

    if new_slot.examination_id != booking.slot.examination_id:
        flash("New slot must be for the same examination.", "danger")
        return redirect(url_for("admin_bookings"))

    if new_slot.id == booking.slot.id:
        flash("Booking is already in this slot.", "warning")
        return redirect(url_for("admin_bookings"))

    if new_slot.status != "Available" or new_slot.available_seats <= 0:
        flash("Selected slot has no available seats.", "danger")
        return redirect(url_for("admin_bookings"))

    old_slot = booking.slot
    old_slot.available_seats += 1
    if old_slot.status == "Full":
        old_slot.status = "Available"

    new_slot.available_seats -= 1
    if new_slot.available_seats == 0:
        new_slot.status = "Full"

    booking.slot_id = new_slot.id
    db.session.commit()
    flash(f"Booking #{booking.id} rescheduled successfully.", "success")
    return redirect(url_for("admin_bookings"))


@app.route("/admin/slots/<int:slot_id>/reassign", methods=["POST"])
@role_required("admin")
def admin_slot_reassign_examiner(slot_id):
    slot = db.session.get(ExaminationSlot, slot_id)
    if not slot:
        abort(404)

    examiner_id = request.form.get("examiner_id")
    if not examiner_id:
        flash("Please select an examiner.", "danger")
        return redirect(url_for("admin_slots"))

    examiner = db.session.get(User, int(examiner_id))
    if not examiner or examiner.role != "examiner" or not examiner.approved or not examiner.active:
        flash("Invalid examiner.", "danger")
        return redirect(url_for("admin_slots"))

    if examiner.id == slot.examiner_id:
        flash("That examiner is already assigned to this slot.", "warning")
        return redirect(url_for("admin_slots"))

    old_name = slot.examiner.name
    slot.examiner_id = examiner.id
    db.session.commit()
    flash(f"Slot #{slot.id} reassigned from {old_name} to {examiner.name}.", "success")
    return redirect(url_for("admin_slots"))


@app.route("/admin/dev-seed", methods=["POST"])
@role_required("admin")
def admin_dev_seed():
    """Temporary helper: creates test slots & bookings for UI testing."""
    exam = Examination.query.order_by(Examination.id.desc()).first()
    examiner = User.query.filter_by(
        role="examiner", approved=True, active=True
    ).first()
    students = User.query.filter_by(role="student", active=True).limit(2).all()

    if not exam:
        flash("Create an examination first (M2.2).", "danger")
        return redirect(url_for("admin_dashboard"))
    if not examiner:
        flash("Approve at least one examiner first (M1).", "danger")
        return redirect(url_for("admin_dashboard"))
    if len(students) < 2:
        flash("Need at least 2 registered students. Register 2 via /register.", "danger")
        return redirect(url_for("admin_dashboard"))

    if ExaminationSlot.query.filter_by(examination_id=exam.id).count() > 0:
        flash(f"'{exam.name}' already has slots — skipping seed.", "warning")
        return redirect(url_for("admin_dashboard"))

    exam.status = "Booking Open"

    created_slots = []
    for hour in (10, 12, 14):
        slot = ExaminationSlot(
            examination_id=exam.id,
            examiner_id=examiner.id,
            date=date.today(),
            start_time=time(hour, 0),
            end_time=time(hour + 1, 0),
            capacity=2,
            available_seats=2,
            status="Available",
        )
        db.session.add(slot)
        created_slots.append(slot)
    db.session.flush()

    for i, student in enumerate(students[:2]):
        slot = created_slots[i]
        booking = Booking(
            student_id=student.id,
            slot_id=slot.id,
            status="Booked",
        )
        slot.available_seats -= 1
        db.session.add(booking)

    db.session.commit()
    flash(
        f"Seeded '{exam.name}' with 3 slots and 2 bookings for testing.",
        "success",
    )
    return redirect(url_for("admin_dashboard"))




# ==================== EXAMINER MANAGEMENT ====================

@app.route("/admin/examiners/<int:user_id>/approve", methods=["POST"])
@role_required("admin")
def approve_examiner(user_id):
    user = db.session.get(User, user_id)
    if not user or user.role != "examiner":
        abort(404)

    user.approved = True
    user.active = True
    db.session.commit()
    flash(f"Examiner '{user.name}' approved successfully.", "success")
    return redirect(url_for("admin_dashboard"))


@app.route("/admin/examiners/<int:user_id>/deactivate", methods=["POST"])
@role_required("admin")
def deactivate_examiner(user_id):
    user = db.session.get(User, user_id)
    if not user or user.role != "examiner":
        abort(404)

    user.active = False
    db.session.commit()
    flash(f"Examiner '{user.name}' deactivated.", "warning")
    return redirect(url_for("admin_dashboard"))


@app.route("/admin/examiners/<int:user_id>/reactivate", methods=["POST"])
@role_required("admin")
def reactivate_examiner(user_id):
    user = db.session.get(User, user_id)
    if not user or user.role != "examiner":
        abort(404)

    user.active = True
    db.session.commit()
    flash(f"Examiner '{user.name}' reactivated.", "success")
    return redirect(url_for("admin_dashboard"))


# ==================== EXAMINER DASHBOARD (placeholder for M3) ====================

@app.route("/examiner/dashboard")
@role_required("examiner")
def examiner_dashboard():
    my_slots = ExaminationSlot.query.filter_by(
        examiner_id=current_user.id
    ).order_by(ExaminationSlot.date.desc(), ExaminationSlot.start_time).all()

    assigned_exam_ids = {slot.examination_id for slot in my_slots}
    assigned_exams = Examination.query.filter(
        Examination.id.in_(assigned_exam_ids)
    ).order_by(Examination.name).all() if assigned_exam_ids else []

    now = datetime.now()
    open_for_slots = Examination.query.filter(
        Examination.status == "Slot Creation",
        Examination.slot_creation_start <= now,
        Examination.slot_creation_end >= now,
    ).order_by(Examination.name).all()

    total_bookings = Booking.query.join(ExaminationSlot).filter(
        ExaminationSlot.examiner_id == current_user.id,
        Booking.status.in_(["Booked", "Completed"]),
    ).count()

    pending_evals_list = Booking.query.join(ExaminationSlot).filter(
        ExaminationSlot.examiner_id == current_user.id,
        Booking.status == "Booked",
    ).order_by(Booking.booking_date.desc()).all()

    return render_template(
        "examiner/dashboard.html",
        my_slots=my_slots,
        assigned_exams=assigned_exams,
        open_for_slots=open_for_slots,
        total_bookings=total_bookings,
        pending_evals=len(pending_evals_list),
        pending_evals_list=pending_evals_list,
    )
# ==================== EXAMINER SLOT CREATION ====================

@app.route("/examiner/examinations/<int:exam_id>/slots/new", methods=["GET", "POST"])
@role_required("examiner")
def examiner_slot_new(exam_id):
    exam = db.session.get(Examination, exam_id)
    if not exam:
        abort(404)

    now = datetime.now()
    if exam.status != "Slot Creation":
        flash("This examination is not open for slot creation.", "warning")
        return redirect(url_for("examiner_dashboard"))
    if not (exam.slot_creation_start <= now <= exam.slot_creation_end):
        flash("Slot creation window is not open right now.", "warning")
        return redirect(url_for("examiner_dashboard"))

    if request.method == "POST":
        date_str = request.form.get("date", "").strip()
        start_str = request.form.get("start_time", "").strip()
        end_str = request.form.get("end_time", "").strip()
        capacity_str = request.form.get("capacity", "").strip()

        errors = []
        slot_date = slot_start = slot_end = None
        capacity = 0

        try:
            slot_date = datetime.strptime(date_str, "%Y-%m-%d").date()
            if slot_date < date.today():
                errors.append("Slot date cannot be in the past.")
        except (ValueError, TypeError):
            errors.append("Invalid date.")

        try:
            slot_start = datetime.strptime(start_str, "%H:%M").time()
        except (ValueError, TypeError):
            errors.append("Invalid start time.")

        try:
            slot_end = datetime.strptime(end_str, "%H:%M").time()
        except (ValueError, TypeError):
            errors.append("Invalid end time.")

        try:
            capacity = int(capacity_str)
            if capacity <= 0:
                errors.append("Capacity must be at least 1.")
            elif capacity > 50:
                errors.append("Capacity cannot exceed 50 per slot.")
        except (TypeError, ValueError):
            errors.append("Capacity must be a whole number.")

        if slot_start and slot_end and slot_start >= slot_end:
            errors.append("Start time must be before end time.")

        if not errors:
            overlap = ExaminationSlot.query.filter_by(
                examiner_id=current_user.id,
                date=slot_date,
            ).filter(
                ExaminationSlot.start_time < slot_end,
                ExaminationSlot.end_time > slot_start,
            ).first()
            if overlap:
                errors.append(
                    f"You already have a slot overlapping "
                    f"{overlap.start_time.strftime('%H:%M')}–{overlap.end_time.strftime('%H:%M')} "
                    f"on {overlap.date.strftime('%Y-%m-%d')}."
                )

        if errors:
            for e in errors:
                flash(e, "danger")
            return render_template("examiner/slot_form.html", exam=exam, form=request.form)

        slot = ExaminationSlot(
            examination_id=exam.id,
            examiner_id=current_user.id,
            date=slot_date,
            start_time=slot_start,
            end_time=slot_end,
            capacity=capacity,
            available_seats=capacity,
            status="Available",
        )
        db.session.add(slot)
        db.session.commit()
        flash(
            f"Slot created: {slot_date.strftime('%Y-%m-%d')} "
            f"{slot_start.strftime('%H:%M')}–{slot_end.strftime('%H:%M')}.",
            "success",
        )
        return redirect(url_for("examiner_dashboard"))

    return render_template("examiner/slot_form.html", exam=exam, form={})


# ==================== EXAMINER SLOT EDIT/DELETE ====================

@app.route("/examiner/slots/<int:slot_id>/edit", methods=["GET", "POST"])
@role_required("examiner")
def examiner_slot_edit(slot_id):
    slot = db.session.get(ExaminationSlot, slot_id)
    if not slot:
        abort(404)
    if slot.examiner_id != current_user.id:
        abort(403)

    exam = slot.examination
    if datetime.now() >= exam.booking_start:
        flash("Slots cannot be edited after the booking window starts.", "warning")
        return redirect(url_for("examiner_dashboard"))

    if request.method == "POST":
        date_str = request.form.get("date", "").strip()
        start_str = request.form.get("start_time", "").strip()
        end_str = request.form.get("end_time", "").strip()
        capacity_str = request.form.get("capacity", "").strip()

        errors = []
        slot_date = slot_start = slot_end = None
        capacity = 0

        try:
            slot_date = datetime.strptime(date_str, "%Y-%m-%d").date()
            if slot_date < date.today():
                errors.append("Slot date cannot be in the past.")
        except (ValueError, TypeError):
            errors.append("Invalid date.")

        try:
            slot_start = datetime.strptime(start_str, "%H:%M").time()
        except (ValueError, TypeError):
            errors.append("Invalid start time.")

        try:
            slot_end = datetime.strptime(end_str, "%H:%M").time()
        except (ValueError, TypeError):
            errors.append("Invalid end time.")

        try:
            capacity = int(capacity_str)
            if capacity <= 0:
                errors.append("Capacity must be at least 1.")
            elif capacity > 50:
                errors.append("Capacity cannot exceed 50 per slot.")
        except (TypeError, ValueError):
            errors.append("Capacity must be a whole number.")

        if slot_start and slot_end and slot_start >= slot_end:
            errors.append("Start time must be before end time.")

        booked_count = sum(1 for b in slot.bookings if b.status == "Booked")
        if capacity and capacity < booked_count:
            errors.append(
                f"Capacity cannot be reduced below {booked_count} "
                f"(currently booked students)."
            )

        if not errors:
            overlap = ExaminationSlot.query.filter(
                ExaminationSlot.examiner_id == current_user.id,
                ExaminationSlot.date == slot_date,
                ExaminationSlot.id != slot.id,
                ExaminationSlot.start_time < slot_end,
                ExaminationSlot.end_time > slot_start,
            ).first()
            if overlap:
                errors.append(
                    f"You have another slot overlapping "
                    f"{overlap.start_time.strftime('%H:%M')}–{overlap.end_time.strftime('%H:%M')} "
                    f"on {overlap.date.strftime('%Y-%m-%d')}."
                )

        if errors:
            for e in errors:
                flash(e, "danger")
            return render_template("examiner/slot_form.html", exam=exam, slot=slot, form=request.form)

        slot.date = slot_date
        slot.start_time = slot_start
        slot.end_time = slot_end
        slot.capacity = capacity
        slot.available_seats = capacity - booked_count
        if slot.available_seats > 0 and slot.status == "Full":
            slot.status = "Available"
        elif slot.available_seats == 0:
            slot.status = "Full"

        db.session.commit()
        flash("Slot updated.", "success")
        return redirect(url_for("examiner_dashboard"))

    return render_template("examiner/slot_form.html", exam=exam, slot=slot, form={})


@app.route("/examiner/slots/<int:slot_id>/delete", methods=["POST"])
@role_required("examiner")
def examiner_slot_delete(slot_id):
    slot = db.session.get(ExaminationSlot, slot_id)
    if not slot:
        abort(404)
    if slot.examiner_id != current_user.id:
        abort(403)

    exam = slot.examination
    if datetime.now() >= exam.booking_start:
        flash("Slots cannot be deleted after the booking window starts.", "warning")
        return redirect(url_for("examiner_dashboard"))

    active = sum(1 for b in slot.bookings if b.status == "Booked")
    if active > 0:
        flash(
            f"Cannot delete slot — {active} student(s) are actively booked. "
            f"Ask admin to reschedule them first.",
            "danger",
        )
        return redirect(url_for("examiner_dashboard"))

    db.session.delete(slot)
    db.session.commit()
    flash("Slot deleted.", "success")
    return redirect(url_for("examiner_dashboard"))


# ==================== EXAMINER VIEW STUDENTS + EVALUATE ====================

@app.route("/examiner/slots/<int:slot_id>/students")
@role_required("examiner")
def examiner_slot_students(slot_id):
    slot = db.session.get(ExaminationSlot, slot_id)
    if not slot:
        abort(404)
    if slot.examiner_id != current_user.id:
        abort(403)

    return render_template("examiner/slot_students.html", slot=slot)


@app.route("/examiner/bookings/<int:booking_id>/evaluate", methods=["GET", "POST"])
@role_required("examiner")
def evaluate_booking(booking_id):
    booking = db.session.get(Booking, booking_id)
    if not booking:
        abort(404)
    if booking.slot.examiner_id != current_user.id:
        abort(403)

    if booking.status not in ("Booked", "Completed"):
        flash("This booking cannot be evaluated.", "danger")
        return redirect(url_for("examiner_dashboard"))

    exam = booking.slot.examination
    rubrics = Rubric.query.filter_by(examination_id=exam.id).order_by(Rubric.id).all()

    if request.method == "POST":
        marks_str = request.form.get("marks", "").strip()
        remarks = request.form.get("remarks", "").strip()
        published = bool(request.form.get("published"))

        errors = []
        marks = None
        try:
            marks = float(marks_str)
            if marks < 0:
                errors.append("Marks cannot be negative.")
            elif marks > exam.max_marks:
                errors.append(f"Marks cannot exceed {exam.max_marks}.")
        except (TypeError, ValueError):
            errors.append("Marks must be a number.")

        if errors:
            for e in errors:
                flash(e, "danger")
            return render_template(
                "examiner/evaluate.html",
                booking=booking, exam=exam, rubrics=rubrics, form=request.form,
            )

        evaluation = booking.evaluation
        if evaluation is None:
            evaluation = Evaluation(
                booking_id=booking.id,
                examiner_id=current_user.id,
                marks=marks,
            )
            db.session.add(evaluation)
        else:
            evaluation.marks = marks
            evaluation.examiner_id = current_user.id

        evaluation.remarks = remarks or None
        evaluation.published = published
        evaluation.evaluated_at = datetime.utcnow()
        booking.status = "Completed"

        db.session.commit()
        flash(
            f"Evaluation saved for {booking.student.name} "
            f"({'published' if published else 'saved as draft'}).",
            "success",
        )
        return redirect(url_for("examiner_dashboard"))

    return render_template(
        "examiner/evaluate.html",
        booking=booking, exam=exam, rubrics=rubrics, form={},
    )


# ==================== EXAMINER DEV SEED (FOR TESTING) ====================

@app.route("/examiner/dev-seed-bookings", methods=["POST"])
@role_required("examiner")
def examiner_dev_seed_bookings():
    """Dev helper: books up to 2 students on your latest slot with free seats."""
    slot = ExaminationSlot.query.filter_by(
        examiner_id=current_user.id
    ).filter(
        ExaminationSlot.available_seats > 0
    ).order_by(ExaminationSlot.id.desc()).first()

    if not slot:
        flash("You have no slots with available seats. Create a slot first.", "danger")
        return redirect(url_for("examiner_dashboard"))

    students = User.query.filter_by(role="student", active=True).limit(2).all()
    if len(students) < 2:
        flash("Need at least 2 registered students. Register at /register.", "danger")
        return redirect(url_for("examiner_dashboard"))

    booked = 0
    for student in students:
        already = Booking.query.join(ExaminationSlot).filter(
            Booking.student_id == student.id,
            Booking.status == "Booked",
            ExaminationSlot.examination_id == slot.examination_id,
        ).first()
        if already:
            continue
        if slot.available_seats <= 0:
            break

        booking = Booking(student_id=student.id, slot_id=slot.id, status="Booked")
        slot.available_seats -= 1
        db.session.add(booking)
        booked += 1

    if slot.available_seats == 0:
        slot.status = "Full"

    db.session.commit()
    if booked:
        flash(f"Seeded {booked} booking(s) on slot #{slot.id} for testing.", "success")
    else:
        flash("No new bookings added (students already booked elsewhere).", "warning")
    return redirect(url_for("examiner_dashboard"))


# ==================== STUDENT DASHBOARD (placeholder for M4) ====================

@app.route("/student/dashboard")
@role_required("student")
def student_dashboard():
    now = datetime.now()

    available_exams = Examination.query.filter(
        Examination.status == "Booking Open",
        Examination.booking_start <= now,
        Examination.booking_end >= now,
    ).order_by(Examination.booking_end).all()

    my_bookings = Booking.query.filter_by(
        student_id=current_user.id
    ).order_by(Booking.booking_date.desc()).all()

    active_bookings = [b for b in my_bookings if b.status == "Booked"]
    completed_bookings = [b for b in my_bookings if b.status == "Completed"]
    cancelled_bookings = [b for b in my_bookings if b.status == "Cancelled"]

    booked_exam_ids = {b.slot.examination_id for b in active_bookings}
    bookable_exams = [e for e in available_exams if e.id not in booked_exam_ids]

    exam_slots = {}
    for exam in bookable_exams:
        exam_slots[exam.id] = ExaminationSlot.query.filter_by(
            examination_id=exam.id, status="Available"
        ).filter(
            ExaminationSlot.available_seats > 0
        ).order_by(
            ExaminationSlot.date, ExaminationSlot.start_time
        ).all()

    published_results = Evaluation.query.join(Booking).filter(
        Booking.student_id == current_user.id,
        Evaluation.published.is_(True),
    ).order_by(Evaluation.evaluated_at.desc()).all()

    return render_template(
        "student/dashboard.html",
        bookable_exams=bookable_exams,
        exam_slots=exam_slots,
        active_bookings=active_bookings,
        completed_bookings=completed_bookings,
        cancelled_bookings=cancelled_bookings,
        published_results=published_results,
        now=now,
    )

# ==================== STUDENT BOOKING ====================

@app.route("/student/slots/<int:slot_id>/book", methods=["POST"])
@role_required("student")
def book_slot(slot_id):
    slot = db.session.get(ExaminationSlot, slot_id)
    if not slot:
        abort(404)

    exam = slot.examination
    now = datetime.now()

    if exam.status != "Booking Open":
        flash("This examination is not open for booking.", "warning")
        return redirect(url_for("student_dashboard"))

    if not (exam.booking_start <= now <= exam.booking_end):
        flash("Booking window is not open right now.", "warning")
        return redirect(url_for("student_dashboard"))

    if slot.status != "Available" or slot.available_seats <= 0:
        flash("This slot is no longer available.", "danger")
        return redirect(url_for("student_dashboard"))

    existing = Booking.query.join(ExaminationSlot).filter(
        Booking.student_id == current_user.id,
        Booking.status == "Booked",
        ExaminationSlot.examination_id == exam.id,
    ).first()

    if existing:
        flash("You already have an active booking for this examination.", "warning")
        return redirect(url_for("student_dashboard"))

    booking = Booking(
        student_id=current_user.id,
        slot_id=slot.id,
        status="Booked",
    )
    slot.available_seats -= 1
    if slot.available_seats == 0:
        slot.status = "Full"

    db.session.add(booking)
    db.session.commit()
    flash(
        f"Booked: {exam.name} on "
        f"{slot.date.strftime('%Y-%m-%d')} "
        f"{slot.start_time.strftime('%H:%M')}.",
        "success",
    )
    return redirect(url_for("student_dashboard"))


@app.route("/student/bookings/<int:booking_id>/cancel", methods=["POST"])
@role_required("student")
def cancel_booking(booking_id):
    booking = db.session.get(Booking, booking_id)
    if not booking:
        abort(404)
    if booking.student_id != current_user.id:
        abort(403)

    if booking.status != "Booked":
        flash("Only active bookings can be cancelled.", "warning")
        return redirect(url_for("student_dashboard"))

    exam = booking.slot.examination
    if datetime.now() > exam.booking_end:
        flash("Booking deadline has passed. Contact admin to reschedule.", "warning")
        return redirect(url_for("student_dashboard"))

    slot = booking.slot
    slot.available_seats += 1
    if slot.status == "Full":
        slot.status = "Available"

    booking.status = "Cancelled"
    db.session.commit()
    flash("Booking cancelled. You can book another slot for this exam.", "success")
    return redirect(url_for("student_dashboard"))


# ==================== STUDENT DEV SETUP (FOR TESTING) ====================

@app.route("/student/dev-setup-booking", methods=["POST"])
@role_required("student")
def student_dev_setup_booking():
    """Dev helper: opens the latest exam for booking and seeds a few slots."""
    exam = Examination.query.order_by(Examination.id.desc()).first()
    if not exam:
        flash("No exams exist yet. Create one as admin first (M2.2).", "danger")
        return redirect(url_for("student_dashboard"))

    examiner = User.query.filter_by(
        role="examiner", approved=True, active=True
    ).first()
    if not examiner:
        flash("Need an approved examiner first (M1).", "danger")
        return redirect(url_for("student_dashboard"))

    now = datetime.now()
    exam.status = "Booking Open"

    if exam.booking_start > now:
        exam.booking_start = now - timedelta(hours=1)
    if exam.booking_end < now:
        exam.booking_end = now + timedelta(days=7)

    if exam.slot_creation_end > now:
        exam.slot_creation_end = now - timedelta(minutes=1)

    if ExaminationSlot.query.filter_by(examination_id=exam.id).count() == 0:
        for hour in (10, 14, 16):
            new_slot = ExaminationSlot(
                examination_id=exam.id,
                examiner_id=examiner.id,
                date=date.today() + timedelta(days=1),
                start_time=time(hour, 0),
                end_time=time(hour + 1, 0),
                capacity=5,
                available_seats=5,
                status="Available",
            )
            db.session.add(new_slot)

    db.session.commit()
    flash(
        f"Setup complete: '{exam.name}' is Booking Open with slots available.",
        "success",
    )
    return redirect(url_for("student_dashboard"))

# ==================== STUDENT BROWSE & HISTORY ====================

@app.route("/student/exams")
@role_required("student")
def student_exams():
    q = request.args.get("q", "").strip()
    exam_type = request.args.get("type", "").strip()
    status_filter = request.args.get("status", "").strip()

    query = Examination.query.filter(
        Examination.status.in_(["Booking Open", "Closed", "Completed"])
    )

    if q:
        query = query.join(Course).filter(
            or_(
                Examination.name.ilike(f"%{q}%"),
                Course.code.ilike(f"%{q}%"),
                Course.name.ilike(f"%{q}%"),
            )
        )

    if exam_type and exam_type in ("Viva", "Practical", "Project Demo", "Assessment"):
        query = query.filter(Examination.exam_type == exam_type)

    if status_filter and status_filter in ("Booking Open", "Closed", "Completed"):
        query = query.filter(Examination.status == status_filter)

    exams = query.order_by(Examination.booking_end.desc()).all()

    return render_template(
        "student/exams.html",
        exams=exams,
        q=q,
        exam_type=exam_type,
        status_filter=status_filter,
    )


@app.route("/student/exams/<int:exam_id>")
@role_required("student")
def student_exam_detail(exam_id):
    exam = db.session.get(Examination, exam_id)
    if not exam:
        abort(404)

    if exam.status not in ("Booking Open", "Closed", "Completed"):
        flash("This examination is not visible to students yet.", "warning")
        return redirect(url_for("student_exams"))

    rubrics = Rubric.query.filter_by(
        examination_id=exam.id
    ).order_by(Rubric.id).all()

    now = datetime.now()
    exam_open = exam.status == "Booking Open" and exam.booking_start <= now <= exam.booking_end

    slots = ExaminationSlot.query.filter_by(
        examination_id=exam.id
    ).order_by(ExaminationSlot.date, ExaminationSlot.start_time).all()

    my_booking = Booking.query.join(ExaminationSlot).filter(
        Booking.student_id == current_user.id,
        Booking.status == "Booked",
        ExaminationSlot.examination_id == exam.id,
    ).first()

    return render_template(
        "student/exam_detail.html",
        exam=exam,
        rubrics=rubrics,
        slots=slots,
        my_booking=my_booking,
        exam_open=exam_open,
        now=now,
    )


@app.route("/student/history")
@role_required("student")
def student_history():
    status_filter = request.args.get("status", "").strip()

    query = Booking.query.filter_by(student_id=current_user.id)

    if status_filter and status_filter in ("Booked", "Completed", "Cancelled"):
        query = query.filter(Booking.status == status_filter)

    bookings = query.order_by(Booking.booking_date.desc()).all()

    counts = {
        "all": Booking.query.filter_by(student_id=current_user.id).count(),
        "Booked": Booking.query.filter_by(student_id=current_user.id, status="Booked").count(),
        "Completed": Booking.query.filter_by(student_id=current_user.id, status="Completed").count(),
        "Cancelled": Booking.query.filter_by(student_id=current_user.id, status="Cancelled").count(),
    }

    return render_template(
        "student/history.html",
        bookings=bookings,
        status_filter=status_filter,
        counts=counts,
        now=datetime.now(),
    )

# ==================== STUDENT CSV SCORECARD ====================

@app.route("/student/scorecard.csv")
@role_required("student")
def student_scorecard_csv():
    """Download all published results as a CSV file."""
    results = Evaluation.query.join(Booking).filter(
        Booking.student_id == current_user.id,
        Evaluation.published.is_(True),
    ).order_by(Evaluation.evaluated_at.desc()).all()

    output = io.StringIO()
    writer = csv.writer(output)

    # Header
    writer.writerow([
        "Examination",
        "Course Code",
        "Course Name",
        "Exam Type",
        "Marks Obtained",
        "Max Marks",
        "Percentage",
        "Remarks",
        "Examiner",
        "Evaluated On",
    ])

    # Rows
    for ev in results:
        exam = ev.booking.slot.examination
        percentage = round((ev.marks / exam.max_marks) * 100, 2) if exam.max_marks else 0
        writer.writerow([
            exam.name,
            exam.course.code,
            exam.course.name,
            exam.exam_type,
            ev.marks,
            exam.max_marks,
            f"{percentage}%",
            ev.remarks or "",
            ev.examiner.name if ev.examiner else "",
            ev.evaluated_at.strftime("%Y-%m-%d %H:%M"),
        ])

    # Summary line
    if results:
        total_marks = sum(ev.marks for ev in results)
        total_max = sum(ev.booking.slot.examination.max_marks for ev in results)
        overall_pct = round((total_marks / total_max) * 100, 2) if total_max else 0
        writer.writerow([])
        writer.writerow(["Overall Total", "", "", "", total_marks, total_max, f"{overall_pct}%", "", "", ""])

    # Response
    filename = f"scorecard_{current_user.name.replace(' ', '_').lower()}.csv"
    response = app.response_class(
        output.getvalue(),
        mimetype="text/csv",
        headers={
            "Content-Disposition": f"attachment; filename={filename}"
        },
    )
    return response


# ==================== ERROR HANDLERS ====================

@app.errorhandler(403)
def forbidden(e):
    return render_template("base.html", error_code=403,
                           error_msg="You do not have permission to access this page."), 403


@app.errorhandler(404)
def not_found(e):
    return render_template("base.html", error_code=404,
                           error_msg="Page not found."), 404


# ==================== INIT ====================

def init_db():
    with app.app_context():
        db.create_all()
        if not User.query.filter_by(email="admin@emp.local").first():
            admin = User(
                role="admin",
                name="Administrator",
                email="admin@emp.local",
                approved=True,
                active=True,
            )
            admin.set_password("admin123")
            db.session.add(admin)
            db.session.commit()
            print("[INIT] Admin account created: admin@emp.local / admin123")


init_db()

if __name__ == "__main__":
    app.run(debug=True)

