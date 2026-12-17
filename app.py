from flask import Flask, render_template, request, send_file, session, make_response
from PIL import Image, ImageDraw, ImageFont, UnidentifiedImageError
from io import BytesIO
from matplotlib.figure import Figure
from datetime import datetime, date
import os
import secrets
import numpy as np
import base64
import hashlib
import re

VERIFY_TOKEN = "TUSUR-KARTASHOV-20261215-426BA8F3"

app = Flask(__name__)
app.config["SECRET_KEY"] = (
    os.environ.get("SECRET_KEY") or secrets.token_hex(32)
)

def apply_wave(
        picture: Image.Image,
        period: float,
        function_name: str,
        axis: str,
    ) -> Image.Image:
    pixels = np.array(picture.convert("RGB"), dtype=np.float32)

    if axis == "x":
        length = picture.width
    else:
        length = picture.height

    positions = np.arange(length)
    position_in_period = positions / period
    angle = position_in_period * 2 * np.pi

    if function_name == "sin":
        function_values = np.sin(angle)
    else:
        function_values = np.cos(angle)

    # [-1, ..., 1] -> [0, ..., 2] -> [0, ..., 1]
    wave = (function_values + 1) / 2

    result = pixels.copy()
    if axis == "x":
        for x in range(picture.width):
            result[:, x, :] = pixels[:, x, :] * wave[x]
    else:
        for y in range(picture.height):
            result[y, :, :] = pixels[y, :, :] * wave[y]

    rounded = np.rint(result)
    pixels_uint8 = rounded.astype(np.uint8)
    return Image.fromarray(pixels_uint8)

def image_to_base64(picture: Image.Image) -> str:
    buffer = BytesIO()
    picture.convert("RGB").save(buffer, format="PNG")

    image_bytes = buffer.getvalue()
    encoded_bytes = base64.b64encode(image_bytes)

    return encoded_bytes.decode("ascii")

def create_histogram(picture: Image.Image) -> str:
    pixels = np.array(picture.convert("RGB"))

    figure = Figure(figsize=(6, 3))
    axes = figure.subplots()

    colors = ("red", "green", "blue")

    for channel in range(3):
        values = pixels[:, :, channel].ravel()
        counts = np.bincount(values, minlength=256)

        axes.plot(
            np.arange(256),
            counts,
            color=colors[channel],
            label=colors[channel],
        )

    axes.set_xlabel("Интенсивность канала")
    axes.set_ylabel("Число пикселей")
    axes.set_xlim(0, 255)
    axes.legend()

    buffer = BytesIO()
    figure.savefig(buffer, format="PNG", bbox_inches="tight")

    return base64.b64encode(buffer.getvalue()).decode("ascii")

def create_captcha() -> str:
    first = secrets.randbelow(9) + 1
    second = secrets.randbelow(9) + 1

    session["captcha_answer"] = str(first + second)

    return f"{first} + {second}"

def add_timestamp_to_image(picture: Image.Image) -> Image.Image:
    result = picture.copy()
    timestamp = datetime.now().strftime("%d.%m.%Y %H:%M:%S")

    draw = ImageDraw.Draw(result)
    font = ImageFont.load_default(size=20)

    draw.text(
        (10, 10),
        timestamp,
        font=font,
        fill="white",
        stroke_width=2,
        stroke_fill="black"
    )

    return result

def normalize_html(html: str) -> str:
    lines = [line.strip() for line in html.split("\n")]
    lines = [line for line in lines if line]
    lines = [re.sub(r"\s+", " ", line) for line in lines]

    return "\n".join(lines)


@app.route("/verify")
def verify():
    today = date.today().isoformat()

    html = f"""
    <!DOCTYPE html>
    <html lang="ru">
    <head>
        <meta charset="UTF-8">
        <title>Верификация</title>
    </head>
    <body>
        <h1>Верификация приложения</h1>
        <p>Token: {VERIFY_TOKEN}</p>
        <p>Date: {today}</p>
    </body>
    </html>
    """

    normalized = normalize_html(html)
    body_hash = hashlib.sha256(
        normalized.encode("utf-8")
    ).hexdigest()

    response = make_response(html)
    response.headers["X-Verify-Hash"] = body_hash

    return response

@app.route("/", methods=["GET", "POST"])
def index():
    if request.method == "POST":
        user_answer = request.form.get("captcha_answer", "").strip()
        correct_answer = session.pop("captcha_answer", None)

        if correct_answer is None or user_answer != correct_answer:
            return "Неверный ответ на проверку. Открой главную страницу заново.", 400

        image = request.files.get("image")

        if image is None or image.filename == "":
            return "Изображение не выбрано", 400

        try:
            picture = Image.open(image.stream)
            picture.load()
        except (UnidentifiedImageError, OSError):
            return "Не удалось прочитать изображение", 404

        try:
            period = int(request.form.get("period", "100"))
        except ValueError:
            return "Период должен быть целым числом", 400

        if period <= 0:
            return "Период должен быть больше нуля", 400

        function_name = request.form.get("function", "sin")
        if function_name not in ("sin", "cos"):
            return "Неизвестная функция", 400

        axis = request.form.get("axis", "x")
        if axis not in ("x", "y"):
            return "Неизвестное направление", 400

        processed_picture = apply_wave(picture, period, function_name, axis)
        add_timestamp = request.form.get("add_timestamp") == "on"

        if add_timestamp:
            processed_picture = add_timestamp_to_image(processed_picture)

        return render_template(
            "index.html",
            original_image=image_to_base64(picture),
            processed_image=image_to_base64(processed_picture),
            original_histogram=create_histogram(picture),
            processed_histogram=create_histogram(processed_picture),
            period=period,
            function_name=function_name,
            axis=axis,
            captcha_question=create_captcha(),
            add_timestamp=add_timestamp,
        )

    return render_template("index.html", captcha_question=create_captcha())