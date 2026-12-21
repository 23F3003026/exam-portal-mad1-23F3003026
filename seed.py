"""
Seed script for EMP — creates demo data for testing.
Run once:  python seed.py
"""
from datetime import datetime, date, time, timedelta

from app import app
from models import db, User, Course, Examination, Rubric, ExaminationSlot, Booking


def seed():
    with app.app_context():
        db.create_all()

        # ---------- 1. Admin (if not exists) ----------
        if not User.query.filter_by(email="admin@emp.local").first():
            admin = User(
                role="admin", name="Administrator",
                email="admin@emp.local", approved=True, active=True,
            )
            admin.set_password("admin123")
            db.session.add(admin)
            print("[+] Admin created")

        # ---------- 2. Examiners ----------
        examiners_data = [
            ("Dr. Sharma", "sharma@emp.local", "Computer Science"),
            ("Dr. Verma",  "verma@emp.local",  "Mathematics"),
        ]
        examiners = []
        for name, email, dept in examiners_data:
            ex = User.query.filter_by(email=email).first()
            if not ex:
                ex = User(
                    role="examiner", name=name, email=email,
                    department=dept, approved=True, active=True,
                )
                ex.set_password("exam123")
                db.session.add(ex)
                print(f"[+] Examiner: {name}")
            examiners.append(ex)

        # ---------- 3. Students ----------
        students_data = [
            ("Alice Kumar",  "alice@emp.local", "CS"),
            ("Bob Singh",    "bob@emp.local",   "CS"),
            ("Charlie Rao",  "charlie@emp.local", "Math"),
        ]
        students = []
        for name, email, dept in students_data:
            st = User.query.filter_by(email=email).first()
            if not st:
                st = User(
                    role="student", name=name, email=email,
                    department=dept, approved=True, active=True,
                )
                st.set_password("stud123")
                db.session.add(st)
                print(f"[+] Student: {name}")
            students.append(st)

        db.session.flush()

        # ---------- 4. Courses ----------
        courses_data = [
            ("CS101", "Introduction to Computer Science", "Basics of programming"),
            ("CS202", "Data Structures", "Arrays, lists, trees, graphs"),
            ("MA101", "Calculus I", "Limits, derivatives, integrals"),
        ]
        courses = []
        for code, name, desc in courses_data:
            c = Course.query.filter_by(code=code).first()
            if not c:
                c = Course(code=code, name=name, description=desc, status="Active")
                db.session.add(c)
                print(f"[+] Course: {code}")
            courses.append(c)

        db.session.flush()

        # ---------- 5. Examinations ----------
        now = datetime.now()
        exams_data = [
            ("CS101 Midterm Viva",  courses[0], "Viva",     30, 100, "Booking Open"),
            ("CS202 Project Demo",  courses[1], "Project Demo", 45, 50, "Booking Open"),
            ("MA101 Quiz",          courses[2], "Assessment", 20, 25, "Completed"),
        ]
        exams = []
        for name, course, etype, dur, marks, status in exams_data:
            e = Examination.query.filter_by(name=name).first()
            if not e:
                e = Examination(
                    course_id=course.id,
                    name=name,
                    exam_type=etype,
                    duration=dur,
                    max_marks=marks,
                    slot_creation_start=now - timedelta(days=5),
                    slot_creation_end=now - timedelta(days=2),
                    booking_start=now - timedelta(days=1),
                    booking_end=now + timedelta(days=5),
                    status=status,
                )
                db.session.add(e)
                print(f"[+] Exam: {name}")
            exams.append(e)

        db.session.flush()

        # ---------- 6. Rubrics ----------
        rubric_data = {
            exams[0].name: [
                ("Communication",      25, 25.0, "Clarity of speech and explanations"),
                ("Problem Analysis",   40, 40.0, "Depth of technical reasoning"),
                ("Code Quality",       35, 35.0, "Clean, readable solutions"),
            ],
            exams[1].name: [
                ("Functionality",      25, 50.0, "Feature completeness"),
                ("UI/UX",              15, 30.0, "Design and usability"),
                ("Documentation",      10, 20.0, "Code comments, README"),
            ],
        }
        for exam_name, rubrics in rubric_data.items():
            exam = next(e for e in exams if e.name == exam_name)
            if Rubric.query.filter_by(examination_id=exam.id).count() == 0:
                for cname, marks, weight, desc in rubrics:
                    db.session.add(Rubric(
                        examination_id=exam.id, criterion_name=cname,
                        max_marks=marks, weightage=weight, description=desc,
                    ))
                print(f"[+] Rubrics for {exam_name}")

        db.session.flush()

        # ---------- 7. Slots ----------
        slot_count = 0
        for exam in exams[:2]:  # only 2 booking-open exams
            if ExaminationSlot.query.filter_by(examination_id=exam.id).count() == 0:
                for i, hour in enumerate([10, 14, 16]):
                    slot = ExaminationSlot(
                        examination_id=exam.id,
                        examiner_id=examiners[i % len(examiners)].id,
                        date=date.today() + timedelta(days=2 + i),
                        start_time=time(hour, 0),
                        end_time=time(hour + 1, 0),
                        capacity=5,
                        available_seats=5,
                        status="Available",
                    )
                    db.session.add(slot)
                    slot_count += 1
        db.session.flush()
        print(f"[+] {slot_count} slots created")

        # ---------- 8. Sample bookings ----------
        booking_count = 0
        cs_exam = exams[0]
        cs_slots = ExaminationSlot.query.filter_by(examination_id=cs_exam.id).all()
        if cs_slots and Booking.query.filter_by(student_id=students[0].id).count() == 0:
            for i, student in enumerate(students[:2]):
                if i < len(cs_slots):
                    slot = cs_slots[i]
                    if slot.available_seats > 0:
                        db.session.add(Booking(
                            student_id=student.id,
                            slot_id=slot.id,
                            status="Booked",
                        ))
                        slot.available_seats -= 1
                        booking_count += 1
        print(f"[+] {booking_count} sample bookings")

        db.session.commit()

        print("\n" + "=" * 55)
        print("  SEED COMPLETE")
        print("=" * 55)
        print("  Admin:    admin@emp.local   / admin123")
        print("  Examiner: sharma@emp.local  / exam123")
        print("  Student:  alice@emp.local   / stud123")
        print("=" * 55)


if __name__ == "__main__":
    seed()