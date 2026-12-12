# Site-specific design overrides

This directory is reserved for future project-owned theme and composition overrides.

The current `legible/design.py` command reads the shared catalogue from
`legible/resources/design/`. It does **not** load files from this directory. No
override schema, fallback behaviour, conflict handling or precedence rule exists
yet; a file placed here has no effect on theme selection, the build or `dist/`.

Until an explicit override-resolution feature is implemented, tested and
documented, apply an official theme with `python3 -B -I legible/design.py theme
NAME` and keep site-specific visual changes in `src/css/site.css`. Do not edit
`legible/resources/design/` to customise one project.

The directory is intentionally excluded from the generated site. It is source
architecture documentation, not a public asset directory.
