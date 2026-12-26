# Changelog

## Unreleased

### Added

- `collate.py`: a collage of every bottle bought, opened or finished in a given year (default: last year), ordered by each bottle's latest event that year. Saves a high-resolution image and a 1080x1350 social image to `output/`.
- `--upload` option to add both images to the WordPress media library.
- Tests in `test_collate.py`.
- Pillow dependency.

### Changed

- The Docker image now includes `collate.py`.
