"""Collage of every whisky bottle bought, opened or finished in a year."""
import argparse
import base64
import io
import logging
import math
import os
import sys
from datetime import date
from urllib.parse import urljoin

import requests
from dotenv import load_dotenv
from PIL import Image, ImageOps

OUTPUT_DIR = "./output"
TILE = (400, 533)
SOCIAL = (1080, 1350)
DATE_FIELDS = ("date_bought", "date_opened", "date_finished")
# same User-Agent as main.py
HEADERS = {"User-Agent": "curl/8.5.0"}


def select_bottles(bottles, year):
    """Bottles with an event in the year, ordered by their latest event in it."""
    dated = []
    for bottle in bottles:
        dates = [bottle[f] for f in DATE_FIELDS if (bottle.get(f) or "").startswith(f"{year}-")]
        if dates:
            dated.append((max(dates), bottle["id"], bottle))
    return [bottle for _, _, bottle in sorted(dated, key=lambda d: d[:2])]


def fetch_tiles(bottles):
    tiles = []
    for bottle in bottles:
        if not bottle.get("image_lg"):
            logging.warning(f"No photo, leaving out: {bottle['title']}")
            continue
        try:
            response = requests.get(bottle["image_lg"], headers=HEADERS, timeout=60)
            response.raise_for_status()
            photo = ImageOps.exif_transpose(Image.open(io.BytesIO(response.content)))
            # resize straight away so the originals aren't all held in memory
            tiles.append(ImageOps.fit(photo.convert("RGB"), TILE))
        except Exception as e:
            raise RuntimeError(f"Photo failed for '{bottle['title']}' (id {bottle['id']}): {e}") from e
    return tiles


def render(tiles):
    columns = math.ceil(math.sqrt(len(tiles)))
    rows = math.ceil(len(tiles) / columns)
    canvas = Image.new("RGB", (columns * TILE[0], rows * TILE[1]), "black")
    for i, tile in enumerate(tiles):
        canvas.paste(tile, (i % columns * TILE[0], i // columns * TILE[1]))
    return canvas


def save(canvas, year):
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    full = os.path.join(OUTPUT_DIR, f"collage-{year}-full.jpg")
    social = os.path.join(OUTPUT_DIR, f"collage-{year}-social.jpg")
    canvas.save(full, quality=90)
    ImageOps.pad(canvas, SOCIAL, color="black").save(social, quality=90)
    return [full, social]


def auth_headers():
    # mirrors the header building in main.py
    jwt = os.getenv("WP_JWT")
    if jwt:
        return {**HEADERS, "Authorization": f"Bearer {jwt}"}
    user, password = os.getenv("WP_USER"), os.getenv("WP_PASS")
    if not (user and password):
        raise RuntimeError("--upload needs WP_JWT, or WP_USER and WP_PASS")
    token = base64.b64encode(f"{user}:{password}".encode()).decode()
    return {**HEADERS, "Authorization": f"Basic {token}"}


def upload(path, wordpress_url, headers):
    """Add the file to the media library, returning the URL of the full-size original."""
    with open(path, "rb") as image:
        response = requests.post(
            f"{wordpress_url}/wp-json/wp/v2/media",
            headers=headers,
            files={"file": (os.path.basename(path), image, "image/jpeg")},
            timeout=300,
        )
    if response.status_code != 201:
        raise RuntimeError(f"Upload of {path} failed: {response.status_code} - {response.text}")
    media = response.json()
    # WordPress serves a scaled copy of anything over 2560px
    original = media.get("media_details", {}).get("original_image")
    return urljoin(media["source_url"], original) if original else media["source_url"]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("year", nargs="?", type=int, default=date.today().year - 1,
                        help="default: last year")
    parser.add_argument("--upload", action="store_true", help="also add the images to WordPress")
    args = parser.parse_args(argv)

    load_dotenv(override=True)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")

    try:
        wordpress_url = os.getenv("WP_URL")
        if not wordpress_url:
            raise RuntimeError("WP_URL is not set")
        # fail on missing credentials before downloading anything
        headers = auth_headers() if args.upload else None

        response = requests.get(f"{wordpress_url}/wp-json/jbs/v2/whisky", headers=HEADERS, timeout=60)
        response.raise_for_status()
        bottles = select_bottles(response.json(), args.year)
        logging.info(f"{len(bottles)} bottles with activity in {args.year}")

        tiles = fetch_tiles(bottles)
        if not tiles:
            raise RuntimeError(f"Nothing to show for {args.year}")

        paths = save(render(tiles), args.year)
        logging.info(f"Saved {', '.join(paths)}")

        if args.upload:
            for path in paths:
                logging.info(f"Uploaded {path}: {upload(path, wordpress_url, headers)}")
    except Exception as e:
        logging.error(f"Error: {e}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
