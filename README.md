Grab Tumblr posts from whisky feed
Parse
Upload to Wordpress


Docker Stuff:

docker build -t instadram .

docker run --rm -it --env-file .env -v /home/jason/dev/instadram/data:/instadram/data -v /home/jason/dev/instadram/logs:/instadram/logs instadram


Building on Unraid:

The image is built locally on the Unraid box, not pulled from Docker Hub. The box reaches this repo with a **read-only deploy key** (repo Settings → Deploy keys): it can clone and pull, but not push. If Unraid is rebuilt or the key is lost, generate a new one and replace it there.

From the checkout on Unraid, on `main`:

    git pull
    docker build --pull -t instadram:local .

Then click Apply on each Unraid template (Repository: `instadram:local`) to recreate the container from the new image. Restarting a container keeps the old image.

The GitHub workflow still pushes `jasonbstanding/instadram` to Docker Hub on each merge to `main`, but Unraid doesn't use it.


Yearly collage:

`collate.py` makes a collage of every bottle bought, opened or finished in a year, using each bottle's featured image.

    python collate.py [year] [--order date|distillery] [--upload] [--draft-post]

In the Docker image the script is `app/collate.py`, as in the commands below.

`year` defaults to last year. It writes `collage-<year>-full.jpg` (zoomable) and `collage-<year>-social.jpg` (1080x1350) to `output/`. `--upload` also adds both to the WordPress media library; running it twice adds them twice.

`--order distillery` arranges the collage by distillery (blanks last), then bottler (blanks first), instead of by date. The order is added to the file names.

`--draft-post` uploads the images and creates a draft post, "Whisky in <year>", with the collage and tables of bottles bought, opened and finished by month, distillery and bottler. Nothing is published, and each run makes a new draft. Names and counts in the tables link to the matching view on whisky.jasonbstanding.com.

Only `WP_URL` is needed, plus `WP_JWT` (or `WP_USER` and `WP_PASS`) for `--upload` and `--draft-post`.

    docker run --rm --env-file .env -v /home/jason/dev/instadram/output:/instadram/output instadram python app/collate.py 2026

To run it yearly and create the draft post, add a scheduled job on Unraid for 6am on 7 January (`0 6 7 1 *`), after merging any duplicate bottles (the `.env` needs the WordPress login):

    docker run --rm --env-file /path/to/.env -v /path/to/output:/instadram/output instadram:local python app/collate.py --draft-post

To run it manually in Unraid, switch the Docker template out of Basic mode then add this to Post Arguments: python app/collate.py 2026

Files should be visible on Beehouse:/maindrv/dev/instadram-data/output