# Changelog

## Unreleased

### Added

- `collate.py`: a collage of every bottle bought, opened or finished in a given year (default: last year), ordered by each bottle's latest event that year. Saves a high-resolution image and a 1080x1350 social image to `output/`.
- `--upload` option to add both images to the WordPress media library.
- `--order distillery` option to arrange the collage by distillery and bottler.
- `--draft-post` option to create a draft blog post with the collage and monthly, distillery and bottler tallies, linked to the matching views on whisky.jasonbstanding.com.
- Tests in `test_collate.py`.
- Pillow dependency.
- The blog's "(none)" distillery and bottler are treated as not recorded, and the blank table rows link to them.

### Changed

- The Docker image now includes `collate.py`.
