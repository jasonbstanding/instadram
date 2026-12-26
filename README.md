Grab Tumblr posts from whisky feed
Parse
Upload to Wordpress


Docker Stuff:

docker build -t instadram .

docker run --rm -it --env-file .env -v /home/jason/dev/instadram/data:/instadram/data -v /home/jason/dev/instadram/logs:/instadram/logs instadram


Yearly collage:

`collate.py` makes a collage of every bottle bought, opened or finished in a year, using each bottle's featured image.

    python app/collate.py [year] [--upload]

`year` defaults to last year. It writes `collage-<year>-full.jpg` (zoomable) and `collage-<year>-social.jpg` (1080x1350) to `output/`. `--upload` also adds both to the WordPress media library; running it twice adds them twice.

Only `WP_URL` is needed, plus `WP_JWT` (or `WP_USER` and `WP_PASS`) for `--upload`.

    docker run --rm --env-file .env -v /home/jason/dev/instadram/output:/instadram/output instadram python app/collate.py 2026

To run it yearly, add a scheduled job on Unraid for 6am on 7 January (`0 6 7 1 *`), after merging any duplicate bottles:

    docker run --rm --env-file /path/to/.env -v /path/to/output:/instadram/output jasonbstanding/instadram python app/collate.py
