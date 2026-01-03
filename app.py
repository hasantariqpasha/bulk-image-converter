from flask import Flask, render_template, request, send_file, abort
from werkzeug.utils import secure_filename
from PIL import Image, ImageFile
from io import BytesIO
import zipfile
import os
import datetime

# Fix truncated images issue
ImageFile.LOAD_TRUNCATED_IMAGES = True

app = Flask(__name__)

# Limit total upload size (important for free hosting)
# Unlimited files, but total request size capped
app.config["MAX_CONTENT_LENGTH"] = 25 * 1024 * 1024  # 25 MB

# Allowed input extensions (case-insensitive)
ALLOWED_EXT = {"jpg", "jpeg", "png", "gif", "bmp", "webp", "tiff", "tif", "ico"}

# Map of output format to PIL save-format and mime-type
FORMAT_MAP = {
    "JPG": ("JPEG", "image/jpeg"),
    "PNG": ("PNG", "image/png"),
    "GIF": ("GIF", "image/gif"),
    "BMP": ("BMP", "image/bmp"),
    "WEBP": ("WEBP", "image/webp"),
    "TIFF": ("TIFF", "image/tiff")
}

def allowed_filename(filename: str) -> bool:
    if "." not in filename:
        return False
    ext = filename.rsplit(".", 1)[1].lower()
    return ext in ALLOWED_EXT

def convert_image_file(file_storage, target_format):
    """
    Convert an uploaded file (werkzeug FileStorage) to target format.
    Returns (BytesIO, output_filename)
    """
    file_storage.stream.seek(0)
    try:
        img = Image.open(file_storage.stream)
    except Exception as e:
        raise ValueError(f"Could not open image: {e}")

    save_format, _ = FORMAT_MAP[target_format]
    out = BytesIO()

    name = secure_filename(file_storage.filename)
    base, _ = os.path.splitext(name)
    out_name = f"{base}.{target_format.lower()}"

    # Handle JPEG separately (no alpha support)
    if save_format == "JPEG":
        if img.mode in ("RGBA", "LA", "P"):
            rgb = Image.new("RGB", img.size, (255, 255, 255))
            rgb.paste(img.convert("RGBA"), mask=img.convert("RGBA").split()[-1])
            img = rgb
        else:
            img = img.convert("RGB")

        img.save(out, save_format, quality=85, optimize=True)
    else:
        try:
            img.save(out, save_format, optimize=True)
        except Exception:
            img.convert("RGBA").save(out, save_format)

    out.seek(0)
    return out, out_name

@app.route("/", methods=["GET"])
def index():
    return render_template("index.html", formats=list(FORMAT_MAP.keys()))

@app.route("/convert", methods=["POST"])
def convert():
    target = request.form.get("target_format", "").upper()
    if target not in FORMAT_MAP:
        abort(400, description="Invalid target format.")

    files = request.files.getlist("files")
    if not files or all(f.filename == "" for f in files):
        abort(400, description="No files uploaded.")

    converted = []
    errors = []

    for f in files:
        if f and allowed_filename(f.filename):
            try:
                buf, out_name = convert_image_file(f, target)
                converted.append((out_name, buf))
            except Exception as e:
                errors.append(f"{f.filename}: {str(e)}")
        else:
            errors.append(f"{f.filename}: unsupported or missing extension")

    if not converted:
        abort(400, description="No valid images to convert.")

    # Single file → direct download
    if len(converted) == 1:
        out_name, buf = converted[0]
        return send_file(
            buf,
            as_attachment=True,
            download_name=out_name,
            mimetype=FORMAT_MAP[target][1]
        )

    # Multiple files → ZIP
    zip_buf = BytesIO()
    with zipfile.ZipFile(zip_buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for fname, bio in converted:
            bio.seek(0)
            zf.writestr(fname, bio.read())

    zip_buf.seek(0)
    zip_name = f"converted_images_{datetime.datetime.utcnow().strftime('%Y%m%d%H%M%S')}.zip"

    return send_file(
        zip_buf,
        as_attachment=True,
        download_name=zip_name,
        mimetype="application/zip"
    )

if __name__ == "__main__":
    # Use the PORT environment variable provided by the host, default to 10000 if not found
    port = int(os.environ.get("PORT", 10000))
    app.run(host="0.0.0.0", port=port)