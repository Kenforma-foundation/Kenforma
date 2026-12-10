# Public export check, owned by the QA seat.
# Not a required CI job: current main still has findings the redaction
# pull requests remove. Run this before cutting the public snapshot.
.PHONY: public-check
public-check:
	python3 scripts/public_export_check.py --report public-export-report.md
