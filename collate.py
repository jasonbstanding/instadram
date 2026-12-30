"""Collage of every whisky bottle bought, opened or finished in a year."""
import argparse
import base64
import calendar
import html
import io
import logging
import math
import os
import sys
from datetime import date
from urllib.parse import quote, urlencode, urljoin

import requests
from dotenv import load_dotenv
from PIL import Image, ImageOps

OUTPUT_DIR = "./output"
APP_URL = "https://whisky.jasonbstanding.com/#/"
TILE = (400, 533)
SOCIAL = (1080, 1350)
DATE_FIELDS = ("date_bought", "date_opened", "date_finished")
EVENT_NAMES = ("Bought", "Opened", "Finished")
NONE = "(none)"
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


def name_of(bottle, field):
    # WordPress returns term names HTML-encoded; NONE means nothing is recorded
    value = bottle.get(field) or ""
    return "" if value == NONE else html.unescape(value)


def distillery_order(bottle):
    """Distillery A-Z with blanks last, then bottler with blanks (official) first."""
    distillery = name_of(bottle, "distillery").casefold()
    return (not distillery, distillery, name_of(bottle, "bottler").casefold())


def app_link(text, **filters):
    """A table cell linking to the app filtered to match it."""
    return (text, f"{APP_URL}?{urlencode(filters, quote_via=quote)}")


def html_table(header, rows):
    def cell(c):
        if isinstance(c, tuple):
            return f'<a href="{html.escape(c[1])}">{html.escape(str(c[0]))}</a>'
        return html.escape(str(c))

    def row(cells, tag):
        return "<tr>" + "".join(f"<{tag}>{cell(c)}</{tag}>" for c in cells) + "</tr>"

    body = "".join(row(r, "td") for r in rows)
    return ('<!-- wp:table -->\n<figure class="wp-block-table"><table>'
            f"<thead>{row(header, 'th')}</thead><tbody>{body}</tbody>"
            "</table></figure>\n<!-- /wp:table -->")


def events(bottle, field, year):
    return (bottle.get(field) or "").startswith(f"{year}-")


def monthly_rows(bottles, year):
    rows = []
    for field, label in zip(DATE_FIELDS, EVENT_NAMES):
        months = [int(b[field][5:7]) for b in bottles if events(b, field, year)]
        rows.append([label] + [months.count(m) for m in range(1, 13)] + [len(months)])
    return rows


def name_rows(bottles, year, field, blank):
    """[name, bottles, bought, opened, finished], most bottles first, blank last."""
    counts = {}
    for bottle in bottles:
        row = counts.setdefault(name_of(bottle, field), [0, 0, 0, 0])
        row[0] += 1
        for i, date_field in enumerate(DATE_FIELDS, 1):
            row[i] += events(bottle, date_field, year)
    ordered = sorted(counts.items(), key=lambda c: (not c[0], -c[1][0], c[0].casefold()))
    return [[name or blank] + row for name, row in ordered]


def linked_monthly_rows(bottles, year):
    # the app has no month filter, so only each event's total can be linked
    rows = monthly_rows(bottles, year)
    for event, row in zip(EVENT_NAMES, rows):
        if row[-1]:
            row[-1] = app_link(row[-1], event=event.lower(), year=year)
    return rows


def linked_name_rows(bottles, year, field, blank):
    # The app matches names exactly as the API sends them, still HTML-encoded.
    # With no event its year filter only looks at a bottle's first date, so the
    # Bottles column isn't linked.
    raw = {name_of(b, field): b[field] for b in bottles if b.get(field)}
    # the app can't filter for empty values, only NONE, so a mix can't be linked
    if any(not b.get(field) for b in bottles):
        raw.pop("", None)
    rows = name_rows(bottles, year, field, blank)
    for row in rows:
        value = raw.get("" if row[0] == blank else row[0])
        if not value:
            continue
        for i, event in enumerate(EVENT_NAMES, 2):
            if row[i]:
                row[i] = app_link(row[i], **{field: value}, event=event.lower(), year=year)
        row[0] = app_link(row[0], **{field: value})
    return rows


def post_content(bottles, year, image_url, full_url):
    columns = ["Bottles", *EVENT_NAMES]
    return "\n\n".join([
        f'<!-- wp:image -->\n<figure class="wp-block-image"><a href="{html.escape(full_url)}">'
        f'<img src="{html.escape(image_url)}" alt="Whisky bottles of {year}"/></a></figure>\n<!-- /wp:image -->',
        "<h2>By month</h2>",
        html_table(["", *calendar.month_abbr[1:], "Total"], linked_monthly_rows(bottles, year)),
        "<h2>By distillery</h2>",
        html_table(["Distillery", *columns], linked_name_rows(bottles, year, "distillery", "Not recorded")),
        "<h2>By bottler</h2>",
        html_table(["Bottler", *columns], linked_name_rows(bottles, year, "bottler", "Official / not recorded")),
    ])


def create_draft(title, content, wordpress_url, headers):
    """Create an unpublished post, returning its edit link."""
    response = requests.post(
        f"{wordpress_url}/wp-json/wp/v2/posts",
        headers=headers,
        json={"title": title, "content": content, "status": "draft"},
        timeout=60,
    )
    if response.status_code != 201:
        raise RuntimeError(f"Draft post failed: {response.status_code} - {response.text}")
    return f"{wordpress_url}/wp-admin/post.php?post={response.json()['id']}&action=edit"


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


def save(canvas, name):
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    full = os.path.join(OUTPUT_DIR, f"collage-{name}-full.jpg")
    social = os.path.join(OUTPUT_DIR, f"collage-{name}-social.jpg")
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
        raise RuntimeError("Uploading needs WP_JWT, or WP_USER and WP_PASS")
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
    parser.add_argument("--order", choices=("date", "distillery"), default="date",
                        help="collage order (default: date)")
    parser.add_argument("--draft-post", action="store_true",
                        help="upload the images and create a draft blog post with the year's tallies")
    args = parser.parse_args(argv)

    load_dotenv(override=True)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")

    try:
        wordpress_url = os.getenv("WP_URL")
        if not wordpress_url:
            raise RuntimeError("WP_URL is not set")
        # fail on missing credentials before downloading anything
        headers = auth_headers() if args.upload or args.draft_post else None

        response = requests.get(f"{wordpress_url}/wp-json/jbs/v2/whisky", headers=HEADERS, timeout=60)
        response.raise_for_status()
        bottles = select_bottles(response.json(), args.year)
        logging.info(f"{len(bottles)} bottles with activity in {args.year}")

        # stable sort, so date stays the tie-break
        arranged = sorted(bottles, key=distillery_order) if args.order == "distillery" else bottles
        tiles = fetch_tiles(arranged)
        if not tiles:
            raise RuntimeError(f"Nothing to show for {args.year}")

        name = str(args.year) if args.order == "date" else f"{args.year}-{args.order}"
        paths = save(render(tiles), name)
        logging.info(f"Saved {', '.join(paths)}")

        if headers:
            urls = []
            for path in paths:
                urls.append(upload(path, wordpress_url, headers))
                logging.info(f"Uploaded {path}: {urls[-1]}")

        if args.draft_post:
            full_url, social_url = urls
            content = post_content(bottles, args.year, social_url, full_url)
            link = create_draft(f"Whisky in {args.year}", content, wordpress_url, headers)
            logging.info(f"Draft post created: {link}")
    except Exception as e:
        logging.exception(f"Error: {e}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
