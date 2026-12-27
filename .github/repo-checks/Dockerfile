# Pins the tool images that repo-checks.yml runs. The file is never built into
# a product: each stage is only a pinned base that the workflow pulls by its
# target name. Dependabot raises each tag in a weekly pull request.
FROM ghcr.io/zizmorcore/zizmor:1.33.1 AS zizmor
FROM rhysd/actionlint:1.7.12 AS actionlint
FROM ghcr.io/google/osv-scanner:v2.8.1 AS osv-scanner
FROM lycheeverse/lychee:0.24.2 AS lychee
