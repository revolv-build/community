"""Resource hub: file uploads and video embeds, plus serving uploaded files."""
from datetime import datetime
from flask import Blueprint, flash, g, redirect, render_template, request, send_from_directory, session
from werkzeug.utils import secure_filename

from core import ALLOWED_EXTENSIONS, UPLOAD_DIR, _detect_video_embed, community_member_required, get_db, login_required

bp = Blueprint("resources", __name__)

# ── Community: Resources ─────────────────────────────────────────

SAFE_MIMES = {
    "application/pdf", "application/msword", "application/vnd.ms-excel", "application/zip",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "text/plain", "text/csv",
    "image/png", "image/jpeg", "image/gif", "image/svg+xml", "image/webp",
    "video/mp4", "video/quicktime", "video/webm",
}

def _allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS

def _validate_upload(file_storage):
    """Check both extension and MIME type to prevent disguised uploads."""
    if not file_storage or not file_storage.filename:
        return False
    if not _allowed_file(file_storage.filename):
        return False
    # Read first 8KB to sniff content type, then reset
    header = file_storage.read(8192)
    file_storage.seek(0)
    # Block HTML/JS/PHP disguised as other files
    if b"<script" in header.lower() or b"<?php" in header.lower() or b"<html" in header.lower():
        return False
    # Check declared MIME
    if file_storage.content_type and file_storage.content_type not in SAFE_MIMES:
        # Allow if content_type is generic (application/octet-stream) — browsers sometimes misreport
        if file_storage.content_type != "application/octet-stream":
            return False
    return True

def _human_file_size(size_bytes):
    if size_bytes < 1024:
        return f"{size_bytes} B"
    elif size_bytes < 1024 * 1024:
        return f"{size_bytes / 1024:.0f} KB"
    else:
        return f"{size_bytes / (1024 * 1024):.1f} MB"

@bp.route("/c/<slug>/resources")
@community_member_required
def community_resources(slug):
    db = get_db()
    community = g.community
    q = request.args.get("q", "").strip()
    rtype = request.args.get("type", "")
    tag = request.args.get("tag", "").strip()

    sql = """
        SELECT r.*, u.name AS author_name
        FROM resources r JOIN users u ON r.user_id = u.id
        WHERE r.community_id = ?
    """
    params = [community["id"]]

    if q:
        sql += " AND (r.title LIKE ? OR r.description LIKE ? OR r.tags LIKE ?)"
        params += [f"%{q}%", f"%{q}%", f"%{q}%"]
    if rtype:
        sql += " AND r.resource_type = ?"
        params.append(rtype)
    if tag:
        sql += " AND (r.tags LIKE ? OR r.tags LIKE ? OR r.tags LIKE ? OR r.tags = ?)"
        params += [f"{tag},%", f"%, {tag},%", f"%, {tag}", tag]

    sql += " ORDER BY r.created DESC"
    resources = db.execute(sql, params).fetchall()

    # Collect all unique tags for the filter sidebar
    all_tags_raw = db.execute(
        "SELECT DISTINCT tags FROM resources WHERE community_id = ? AND tags != ''",
        (community["id"],)
    ).fetchall()
    all_tags = set()
    for row in all_tags_raw:
        for t in row["tags"].split(","):
            t = t.strip()
            if t:
                all_tags.add(t)
    all_tags = sorted(all_tags)

    return render_template("community/resources.html", community=community,
                           membership=g.membership, resources=resources,
                           all_tags=all_tags, q=q, rtype=rtype, tag=tag,
                           human_file_size=_human_file_size)

@bp.route("/c/<slug>/resources/new", methods=["GET", "POST"])
@community_member_required
def community_new_resource(slug):
    community = g.community
    if request.method == "POST":
        title = request.form.get("title", "").strip()
        description = request.form.get("description", "").strip()
        tags = request.form.get("tags", "").strip()
        url = request.form.get("url", "").strip()
        file = request.files.get("file")

        if not title:
            flash("Title is required.", "error")
            return redirect(f"/c/{slug}/resources/new")

        db = get_db()
        now = datetime.utcnow().isoformat()
        resource_type = "link"
        file_path = ""
        file_name = ""
        file_size = 0

        # Handle file upload
        if file and file.filename:
            if not _validate_upload(file):
                flash("File type not allowed or file contains unsafe content.", "error")
                return redirect(f"/c/{slug}/resources/new")
            file_name = secure_filename(file.filename)
            ext = file_name.rsplit(".", 1)[1].lower()
            # Store in community-specific subfolder
            community_dir = UPLOAD_DIR / str(community["id"])
            community_dir.mkdir(exist_ok=True)
            # Unique filename
            unique_name = f"{int(datetime.utcnow().timestamp())}_{file_name}"
            dest = community_dir / unique_name
            file.save(str(dest))
            file_size = dest.stat().st_size
            file_path = f"{community['id']}/{unique_name}"

            if ext in ("mp4", "mov", "webm"):
                resource_type = "video"
            elif ext == "pdf":
                resource_type = "pdf"
            elif ext in ("png", "jpg", "jpeg", "gif", "svg"):
                resource_type = "image"
            else:
                resource_type = "file"
        elif url:
            embed = _detect_video_embed(url)
            if embed:
                resource_type = "video"
            else:
                resource_type = "link"
        else:
            flash("Please upload a file or provide a URL.", "error")
            return redirect(f"/c/{slug}/resources/new")

        db.execute("""
            INSERT INTO resources (community_id, user_id, title, description,
                                   resource_type, file_path, file_name, file_size,
                                   url, tags, created)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (community["id"], session["user_id"], title, description,
              resource_type, file_path, file_name, file_size, url, tags, now))
        db.commit()
        flash("Resource added!", "success")
        return redirect(f"/c/{slug}/resources")

    return render_template("community/new_resource.html", community=community,
                           membership=g.membership, resource=None)

@bp.route("/c/<slug>/resources/<int:rid>")
@community_member_required
def community_view_resource(slug, rid):
    db = get_db()
    community = g.community
    resource = db.execute("""
        SELECT r.*, u.name AS author_name
        FROM resources r JOIN users u ON r.user_id = u.id
        WHERE r.id = ? AND r.community_id = ?
    """, (rid, community["id"])).fetchone()
    if not resource:
        flash("Resource not found.", "error")
        return redirect(f"/c/{slug}/resources")

    embed_url = _detect_video_embed(resource["url"]) if resource["url"] else None

    return render_template("community/resource_detail.html", community=community,
                           membership=g.membership, resource=resource,
                           embed_url=embed_url, human_file_size=_human_file_size)

@bp.route("/c/<slug>/resources/<int:rid>/delete", methods=["POST"])
@community_member_required
def community_delete_resource(slug, rid):
    db = get_db()
    community = g.community
    resource = db.execute("SELECT * FROM resources WHERE id = ? AND community_id = ?",
                          (rid, community["id"])).fetchone()
    is_admin = g.membership["role"] in ("owner", "admin")
    if not resource or (resource["user_id"] != session["user_id"] and not is_admin):
        flash("Not allowed.", "error")
        return redirect(f"/c/{slug}/resources")
    # Delete file if exists
    if resource["file_path"]:
        fpath = UPLOAD_DIR / resource["file_path"]
        if fpath.exists():
            fpath.unlink()
    db.execute("DELETE FROM resources WHERE id = ?", (rid,))
    db.commit()
    flash("Resource deleted.", "success")
    return redirect(f"/c/{slug}/resources")

@bp.route("/uploads/<path:filepath>")
@login_required
def serve_upload(filepath):
    return send_from_directory(str(UPLOAD_DIR), filepath)
