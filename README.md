# Examination Management Portal (EMP)

A Flask-based examination management system with role-based access for **Admin**, **Examiners**, and **Students**.

## Tech Stack

- **Backend:** Flask 3, Flask-SQLAlchemy, Flask-Login
- **Database:** SQLite (native `emp.db` file)
- **Frontend:** Jinja2, Bootstrap 5, Chart.js (visualization only)
- **Security:** Werkzeug password hashing, role-based access control, CSRF via SameSite cookies

## Quick Start

```bash
# 1. Setup
python -m venv venv
venv\Scripts\activate          # Windows
# source venv/bin/activate      # Mac/Linux

# 2. Install dependencies
pip install -r requirements.txt

# 3. (Optional) Seed demo data
python seed.py

# 4. Run
python app.py