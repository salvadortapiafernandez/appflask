import os
import requests
from flask import Flask, render_template, redirect, url_for, request, abort, flash
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, UserMixin, login_user, logout_user, login_required, current_user
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from PIL import Image

# -------------------
# CONFIGURACIÓN
# -------------------

app = Flask(__name__)
app.config["SECRET_KEY"] = os.getenv("SECRET_KEY", "cambia_esto_por_un_valor_seguro")
app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///gallery.db"
app.config['UPLOAD_FOLDER'] = os.path.join('static', 'uploads')
app.config["MAX_CONTENT_LENGTH"] = 16 * 1024 * 1024  # 16MB máximo

# Seguridad extra en cookies
app.config['SESSION_COOKIE_HTTPONLY'] = True
app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'

db = SQLAlchemy(app)

# -------------------
# CLAVES
# -------------------
UNSPLASH_KEY = os.getenv("UNSPLASH_KEY", "TU_ACCESS_KEY")
A2E_API_KEY = os.getenv("A2E_API_KEY", "TU_API_KEY_REAL")

login_manager = LoginManager()
login_manager.login_view = "login"
login_manager.init_app(app)

# Crear carpeta si no existe
os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)

# -------------------
# MODELOS
# -------------------

class User(UserMixin, db.Model):
    __tablename__ = "users"
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(100), unique=True, nullable=False)
    password = db.Column(db.String(200), nullable=False)

    photos = db.relationship("Photo", backref="owner", lazy=True)

class Photo(db.Model):
    __tablename__ = "photos"
    id = db.Column(db.Integer, primary_key=True)
    filename = db.Column(db.String(200), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    tags = db.Column(db.String(300), nullable=True)

# -------------------
# LOGIN MANAGER
# -------------------

@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))

# -------------------
# RUTAS
# -------------------

@app.route("/")
@login_required
def home():
    photos = Photo.query.order_by(Photo.id.desc()).all()
    return render_template("index.html", photos=photos)

@app.route("/mis_fotos", methods=["GET", "POST"])
@login_required
def mis_fotos():
    query = None
    photos = Photo.query.filter_by(user_id=current_user.id).order_by(Photo.id.desc()).all()

    if request.method == "POST":
        query = request.form.get("query")
        if query:
            photos = Photo.query.filter(
                Photo.user_id == current_user.id,
                Photo.tags.ilike(f"%{query}%")
            ).all()

    return render_template("mis_fotos.html", photos=photos, query=query)

@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username = request.form["username"]
        password = generate_password_hash(request.form["password"], method="pbkdf2:sha256")
        user = User(username=username, password=password)
        db.session.add(user)
        db.session.commit()
        return redirect(url_for("login"))
    return render_template("register.html")

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        user = User.query.filter_by(username=request.form["username"]).first()
        if user and check_password_hash(user.password, request.form["password"]):
            login_user(user)
            return redirect(url_for("home"))
        flash("Usuario o contraseña incorrectos")
    return render_template("login.html")

@app.route("/logout")
@login_required
def logout():
    logout_user()
    return redirect(url_for("home"))

@app.route("/upload", methods=["GET", "POST"])
@login_required
def upload():
    if request.method == "POST":
        file = request.files.get("file") or request.files.get("photo")
        if file:
            filename = secure_filename(file.filename)
            filepath = os.path.join(app.config["UPLOAD_FOLDER"], filename)

            if not filename.lower().endswith((".jpg", ".jpeg", ".png")):
                flash("Formato no permitido. Solo JPG y PNG.")
                return redirect(url_for("upload"))

            image = Image.open(file)
            image.thumbnail((1200, 1200))
            image.save(filepath, optimize=True, quality=85)

            tags = request.form.get("tags")
            new_photo = Photo(filename=filename, user_id=current_user.id, tags=tags)
            db.session.add(new_photo)
            db.session.commit()

            flash("Foto subida con éxito")
            return redirect(url_for("home"))
    return render_template("upload.html")

@app.route("/delete/<int:photo_id>")
@login_required
def delete_photo(photo_id):
    photo = Photo.query.get_or_404(photo_id)
    if photo.user_id != current_user.id:
        abort(403)

    filepath = os.path.join(app.config["UPLOAD_FOLDER"], photo.filename)
    if os.path.exists(filepath):
        os.remove(filepath)

    db.session.delete(photo)
    db.session.commit()
    return redirect(url_for("mis_fotos"))

@app.route("/unsplash", methods=["GET", "POST"])
def unsplash_photos():
    query = "familia"
    if request.method == "POST":
        query = request.form.get("query") or "familia"

    url = f"https://api.unsplash.com/search/photos?query={query}&client_id={UNSPLASH_KEY}&per_page=6"
    response = requests.get(url)
    data = response.json()

    photos = []
    for item in data.get("results", []):
        photos.append({
            "url": item["urls"]["small"],
            "author": item["user"]["name"],
            "link": item["links"]["html"]
        })

    return render_template("unsplash.html", photos=photos, query=query)

# 🌟 Generar video con IA (A2E)
@app.route("/video/<tag>")
@login_required
def video_from_tag(tag):
    photos = Photo.query.filter(Photo.tags.ilike(f"%{tag}%")).all()
    if not photos:
        flash(f"No hay fotos con la etiqueta {tag}")
        return redirect(url_for("home"))

    image_url = url_for("static", filename="uploads/" + photos[0].filename, _external=True)
    prompt = f"Genera un video collage mostrando fotos de {tag}"

    url = "https://api.a2e.ai/api/v1/userImage2Video/start"
    headers = {"Authorization": f"Bearer {A2E_API_KEY}"}
    response = requests.post(url, headers=headers, json={
        "name": f"Video de {tag}",
        "image_url": image_url,
        "prompt": prompt
    })

    data = response.json()
    task_id = data.get("task_id")

    if not task_id:
        flash("Error al crear la tarea en A2E")
        return redirect(url_for("home"))

    status_url = f"https://api.a2e.ai/api/v1/userImage2Video/status?task_id={task_id}"
    status_response = requests.get(status_url, headers=headers)
    status_data = status_response.json()

    video_url = status_data.get("video_url")

    if not video_url:
        flash("El video está en proceso, vuelve a intentarlo en unos minutos.")
        return redirect(url_for("home"))

    return render_template("video.html", tag=tag, video_url=video_url)

# -------------------
# INICIALIZAR DB
# -------------------
if __name__ == "__main__":
    with app.app_context():
        db.create_all()
    app.run(debug=True)
