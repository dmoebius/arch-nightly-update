NAME    := arch-nightly-update
VERSION := $(shell sed -n 's/^pkgver=//p' pkg/PKGBUILD)
PREFIX  ?= /usr
DESTDIR ?=

.PHONY: all install test dist pkg clean

all:

install:
	install -Dm755 src/$(NAME)-run  $(DESTDIR)$(PREFIX)/lib/$(NAME)/$(NAME)-run
	install -Dm755 src/$(NAME)-tray $(DESTDIR)$(PREFIX)/bin/$(NAME)-tray
	install -Dm644 -t $(DESTDIR)$(PREFIX)/lib/systemd/system \
		data/$(NAME).service data/$(NAME).timer data/$(NAME)-news-ack.service
	install -Dm644 data/$(NAME).sysusers $(DESTDIR)$(PREFIX)/lib/sysusers.d/$(NAME).conf
	install -Dm644 data/$(NAME).tmpfiles $(DESTDIR)$(PREFIX)/lib/tmpfiles.d/$(NAME).conf
	install -Dm644 data/$(NAME).rules $(DESTDIR)$(PREFIX)/share/polkit-1/rules.d/50-$(NAME).rules
	install -Dm644 data/$(NAME)-tray.desktop $(DESTDIR)$(PREFIX)/share/applications/$(NAME)-tray.desktop
	install -Dm644 data/$(NAME).conf $(DESTDIR)/etc/$(NAME).conf
	install -dm750 $(DESTDIR)/etc/sudoers.d
	install -m440 data/$(NAME).sudoers $(DESTDIR)/etc/sudoers.d/$(NAME)
	install -Dm644 README.md $(DESTDIR)$(PREFIX)/share/doc/$(NAME)/README.md
	install -Dm644 LICENSE $(DESTDIR)$(PREFIX)/share/licenses/$(NAME)/LICENSE

test:
	python3 -m unittest discover -s tests -v

# Source tarball as GitHub would generate it for tag v$(VERSION)
dist:
	mkdir -p build
	tar --transform 's,^,$(NAME)-$(VERSION)/,' -czf build/$(NAME)-$(VERSION).tar.gz \
		Makefile README.md LICENSE src data

# Build the package locally from the working tree (uses pkg/PKGBUILD)
pkg: dist
	sed 's,^source=.*,source=("$(NAME)-$(VERSION).tar.gz"),' pkg/PKGBUILD > build/PKGBUILD
	cp pkg/$(NAME).install build/
	cd build && makepkg -f --skipchecksums

clean:
	rm -rf build
