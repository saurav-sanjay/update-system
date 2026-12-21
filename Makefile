VERSION := $(shell cat VERSION)
DIST_DIR := dist
ARCHIVE_NAME := update-system-v$(VERSION)
DEB_NAME := update-system_$(VERSION)_all.deb
DEB_ROOT := $(DIST_DIR)/deb-pkg

.PHONY: all lint test install install-link install-system uninstall deb dist clean

all: lint test

lint:
	python3 -m py_compile bin/update-system
	bash -n install.sh uninstall.sh
	@actual="$$(python3 bin/update-system --version | awk '{print $$2}')"; \
	if [ "$$actual" != "$(VERSION)" ]; then \
		echo "Version mismatch: VERSION=$(VERSION) vs CLI=$$actual" >&2; \
		exit 1; \
	fi
	@echo "Lint and version check passed ($(VERSION))."

test:
	python3 -m unittest discover -s tests -v

install:
	./install.sh

install-link:
	./install.sh --link

install-system:
	./install.sh --system

uninstall:
	./uninstall.sh

deb: lint
	@command -v dpkg-deb >/dev/null 2>&1 || { echo "Error: dpkg-deb is required to build .deb packages (Debian/Ubuntu only)." >&2; exit 1; }
	rm -rf "$(DEB_ROOT)"
	mkdir -p "$(DEB_ROOT)/DEBIAN" \
		"$(DEB_ROOT)/usr/bin" \
		"$(DEB_ROOT)/usr/share/doc/update-system"
	install -m 0755 bin/update-system "$(DEB_ROOT)/usr/bin/update-system"
	sed -i '1s|^#!.*|#!/usr/bin/python3|' "$(DEB_ROOT)/usr/bin/update-system"
	install -m 0644 README.md CHANGELOG.md "$(DEB_ROOT)/usr/share/doc/update-system/"
	install -m 0644 LICENSE "$(DEB_ROOT)/usr/share/doc/update-system/copyright"
	{ \
		echo "Package: update-system"; \
		echo "Version: $(VERSION)"; \
		echo "Section: admin"; \
		echo "Priority: optional"; \
		echo "Architecture: all"; \
		echo "Maintainer: Saurav Sanjay <sauravsanjay2002@gmail.com>"; \
		echo "Depends: python3 (>= 3.10), apt"; \
		echo "Recommends: snapd, curl, sudo"; \
		echo "Description: Interactive Ubuntu/Debian updater with terminal checklist"; \
		echo " Select individual APT packages, Snap applications, and optional"; \
		echo " Antigravity desktop releases to update, confirm cleanup tasks,"; \
		echo " and check system reboot status."; \
	} > "$(DEB_ROOT)/DEBIAN/control"
	dpkg-deb --build --root-owner-group "$(DEB_ROOT)" "$(DIST_DIR)/$(DEB_NAME)"
	rm -rf "$(DEB_ROOT)"
	@echo "Built $(DIST_DIR)/$(DEB_NAME)"

dist: clean lint test deb
	mkdir -p "$(DIST_DIR)/$(ARCHIVE_NAME)/bin" \
		"$(DIST_DIR)/$(ARCHIVE_NAME)/tests" \
		"$(DIST_DIR)/$(ARCHIVE_NAME)/docs/releases"
	cp bin/update-system "$(DIST_DIR)/$(ARCHIVE_NAME)/bin/"
	cp tests/test_update_system.py "$(DIST_DIR)/$(ARCHIVE_NAME)/tests/"
	cp docs/releases/v*.md "$(DIST_DIR)/$(ARCHIVE_NAME)/docs/releases/" 2>/dev/null || true
	cp README.md CHANGELOG.md CONTRIBUTING.md LICENSE VERSION install.sh uninstall.sh install.ps1 uninstall.ps1 Makefile \
		"$(DIST_DIR)/$(ARCHIVE_NAME)/"
	tar -czf "$(DIST_DIR)/$(ARCHIVE_NAME).tar.gz" -C "$(DIST_DIR)" "$(ARCHIVE_NAME)"
	rm -rf "$(DIST_DIR)/$(ARCHIVE_NAME)"
	cd "$(DIST_DIR)" && sha256sum "$(ARCHIVE_NAME).tar.gz" "$(DEB_NAME)" > SHA256SUMS
	@echo "Built $(DIST_DIR)/$(ARCHIVE_NAME).tar.gz and $(DIST_DIR)/$(DEB_NAME)"

clean:
	rm -rf "$(DIST_DIR)" __pycache__ tests/__pycache__ .pytest_cache
