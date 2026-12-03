"""Sign up, log in, log out, password reset and email verification."""
import time
from datetime import datetime

from flask import Blueprint, flash, redirect, render_template, request, session
from werkzeug.security import check_password_hash, generate_password_hash

from core import generate_token, get_db, get_user_by_email, get_user_by_id, login_required, login_user, send_email, verify_token
from extensions import limiter

bp = Blueprint("auth", __name__)

# ── Platform: Auth ────────────────────────────────────────────────

@bp.route("/")
def landing():
    if session.get("user_id"):
        return redirect("/dashboard")
    return render_template("landing.html")

@bp.route("/login", methods=["GET", "POST"])
@limiter.limit("10 per minute", methods=["POST"])
def login_page():
    if session.get("user_id"):
        return redirect("/dashboard")
    err = None
    form_ts = str(int(time.time()))
    if request.method == "POST":
        # Honeypot
        if request.form.get("website_url", ""):
            err = "Invalid email or password."
            return render_template("login.html", err=err, form_ts=form_ts)
        # Time trap
        ts = request.form.get("_ts", "0")
        try:
            if time.time() - int(ts) < 1.5:
                err = "Invalid email or password."
                return render_template("login.html", err=err, form_ts=form_ts)
        except (ValueError, TypeError):
            pass

        user = get_user_by_email(request.form.get("email", ""))
        if user and check_password_hash(user["password_hash"], request.form.get("password", "")):
            login_user(user)
            return redirect("/dashboard")
        err = "Invalid email or password."
    return render_template("login.html", err=err, form_ts=form_ts)

@bp.route("/register", methods=["GET", "POST"])
@limiter.limit("5 per minute", methods=["POST"])
def register_page():
    if session.get("user_id"):
        return redirect("/dashboard")
    err = None
    name = ""
    email = ""
    form_ts = str(int(time.time()))
    if request.method == "POST":
        # Honeypot — bots fill this hidden field, humans don't
        if request.form.get("website_url", ""):
            err = "Registration failed."
            return render_template("register.html", err=err, name="", email="", form_ts=form_ts)

        # Time trap — reject forms submitted in under 2 seconds
        ts = request.form.get("_ts", "0")
        try:
            elapsed = time.time() - int(ts)
            if elapsed < 2:
                err = "Please slow down and try again."
                return render_template("register.html", err=err, name="", email="", form_ts=form_ts)
        except (ValueError, TypeError):
            pass

        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        password_confirm = request.form.get("password_confirm", "")

        if not name or not email or not password:
            err = "All fields are required."
        elif len(password) < 8:
            err = "Password must be at least 8 characters."
        elif password != password_confirm:
            err = "Passwords do not match."
        elif get_user_by_email(email):
            err = "An account with that email already exists."
        else:
            db = get_db()
            db.execute(
                "INSERT INTO users (name, email, password_hash, created) VALUES (?, ?, ?, ?)",
                (name, email, generate_password_hash(password), datetime.utcnow().isoformat())
            )
            db.commit()
            user = get_user_by_email(email)
            login_user(user)
            # Send verification email
            token = generate_token(user["id"], salt="email-verify")
            verify_url = request.host_url.rstrip("/") + f"/verify-email/{token}"
            send_email(
                to=email,
                subject="Verify your email - Community",
                html_body=f"""
                <div style="font-family:sans-serif;max-width:480px;margin:0 auto;padding:32px;">
                    <h2 style="color:#333;">Welcome to Community!</h2>
                    <p style="color:#666;">Hi {name},</p>
                    <p style="color:#666;">Please verify your email address to get full access.</p>
                    <p style="margin:24px 0;">
                        <a href="{verify_url}" style="background:#000;color:#fff;padding:12px 24px;border-radius:4px;text-decoration:none;font-weight:500;">Verify Email</a>
                    </p>
                </div>
                """
            )
            flash("Welcome! Check your email to verify your account.", "success")
            return redirect("/dashboard")
    return render_template("register.html", err=err, name=name, email=email, form_ts=form_ts)

@bp.route("/logout")
def logout():
    session.clear()
    return redirect("/")

# ── Password Reset ───────────────────────────────────────────────

@bp.route("/forgot-password", methods=["GET", "POST"])
@limiter.limit("3 per minute", methods=["POST"])
def forgot_password():
    sent = False
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        user = get_user_by_email(email)
        if user:
            token = generate_token(user["id"], salt="password-reset")
            reset_url = request.host_url.rstrip("/") + f"/reset-password/{token}"
            send_email(
                to=user["email"],
                subject="Reset your password",
                html_body=f"""
                <div style="font-family:sans-serif;max-width:480px;margin:0 auto;padding:32px;">
                    <h2 style="color:#333;">Reset your password</h2>
                    <p style="color:#666;">Hi {user['name']},</p>
                    <p style="color:#666;">Click the button below to reset your password. This link expires in 1 hour.</p>
                    <p style="margin:24px 0;">
                        <a href="{reset_url}" style="background:#000;color:#fff;padding:12px 24px;border-radius:4px;text-decoration:none;font-weight:500;">Reset Password</a>
                    </p>
                    <p style="color:#999;font-size:13px;">If you didn't request this, you can safely ignore this email.</p>
                </div>
                """
            )
        # Always show success to avoid email enumeration
        sent = True
    return render_template("forgot_password.html", sent=sent)

@bp.route("/reset-password/<token>", methods=["GET", "POST"])
def reset_password(token):
    user_id = verify_token(token, salt="password-reset", max_age=3600)
    if not user_id:
        flash("This reset link has expired or is invalid.", "error")
        return redirect("/forgot-password")
    user = get_user_by_id(user_id)
    if not user:
        flash("User not found.", "error")
        return redirect("/forgot-password")
    err = None
    if request.method == "POST":
        password = request.form.get("password", "")
        password_confirm = request.form.get("password_confirm", "")
        if len(password) < 8:
            err = "Password must be at least 8 characters."
        elif password != password_confirm:
            err = "Passwords do not match."
        else:
            db = get_db()
            db.execute("UPDATE users SET password_hash = ? WHERE id = ?",
                       (generate_password_hash(password), user_id))
            db.commit()
            flash("Password updated! You can now log in.", "success")
            return redirect("/login")
    return render_template("reset_password.html", err=err, token=token)

# ── Email Verification ───────────────────────────────────────────

@bp.route("/verify-email/<token>")
def verify_email(token):
    user_id = verify_token(token, salt="email-verify", max_age=86400)  # 24 hours
    if not user_id:
        flash("This verification link has expired or is invalid.", "error")
        return redirect("/login")
    db = get_db()
    db.execute("UPDATE users SET email_verified = 1 WHERE id = ?", (user_id,))
    db.commit()
    flash("Email verified! Welcome to the community.", "success")
    if session.get("user_id"):
        return redirect("/dashboard")
    return redirect("/login")

@bp.route("/resend-verification", methods=["POST"])
@login_required
@limiter.limit("2 per minute")
def resend_verification():
    user = get_user_by_id(session["user_id"])
    if user and not user["email_verified"]:
        token = generate_token(user["id"], salt="email-verify")
        verify_url = request.host_url.rstrip("/") + f"/verify-email/{token}"
        send_email(
            to=user["email"],
            subject="Verify your email",
            html_body=f"""
            <div style="font-family:sans-serif;max-width:480px;margin:0 auto;padding:32px;">
                <h2 style="color:#333;">Verify your email</h2>
                <p style="color:#666;">Hi {user['name']},</p>
                <p style="color:#666;">Click the button below to verify your email address.</p>
                <p style="margin:24px 0;">
                    <a href="{verify_url}" style="background:#000;color:#fff;padding:12px 24px;border-radius:4px;text-decoration:none;font-weight:500;">Verify Email</a>
                </p>
            </div>
            """
        )
        flash("Verification email sent! Check your inbox.", "success")
    return redirect("/dashboard")
