CXX := /usr/bin/g++
PKG_CONFIG := /usr/bin/pkg-config
CXXFLAGS := -O2 -shared -fPIC -std=c++26 -DWLR_USE_UNSTABLE -Wno-c++11-narrowing --no-gnu-unique
INCLUDES = $(shell $(PKG_CONFIG) --cflags pixman-1 libdrm hyprland libinput libudev wayland-server xkbcommon)

SRC = src/plugin.cpp src/physics.cpp src/policy.cpp
TARGET = coast.so

TEST_CXXFLAGS = -O2 -std=c++26 -I src
TEST_SRC = tests/physics_test.cpp src/physics.cpp src/policy.cpp
TEST_BIN = tests/physics_test

PLUGIN_ID = io.github.alexinslc.coast
PLUGIN_DIR = $(HOME)/.config/omarchy/plugins/$(PLUGIN_ID)
HERE = $(abspath .)

.PHONY: all test security clean install uninstall install-ui install-hook

ifeq ($(shell $(PKG_CONFIG) --exists hyprland && echo yes),)
$(error hyprland.pc not found. Install the hyprland package so headers match this compositor.)
endif

all: $(TARGET)

$(TARGET): $(SRC) src/physics.hpp src/policy.hpp src/types.hpp
	$(CXX) $(CXXFLAGS) $(INCLUDES) $(SRC) -o $@.tmp
	mv -f $@.tmp $@

$(TEST_BIN): $(TEST_SRC) src/physics.hpp src/policy.hpp src/types.hpp
	$(CXX) $(TEST_CXXFLAGS) $(TEST_SRC) -o $@

test: $(TEST_BIN)
	./$(TEST_BIN)
	python3 tests/coast_lib_test.py
	bash tests/hooks_test.sh

# Same scanner the marketplace bot runs on plugin submissions.
security:
	node scripts/marketplace-security-check.mjs

clean:
	rm -f $(TARGET) $(TEST_BIN)

# Developer copy into ~/.config/omarchy/plugins/<id>/. End users should
# `omarchy plugin add` then run install.sh in that directory. Always unload
# Coast before replacing coast.so. Overwriting a mapped plugin binary SIGSEGV'd
# Hyprland.
install:
	@if [ "$(HERE)" != "$(abspath $(PLUGIN_DIR))" ]; then \
		mkdir -p $(PLUGIN_DIR)/bin $(PLUGIN_DIR)/src $(PLUGIN_DIR)/hooks; \
		cp -f manifest.json BarWidget.qml Panel.qml Model.js Makefile hyprpm.toml LICENSE README.md SECURITY.md install.sh $(PLUGIN_DIR)/; \
		cp -f src/* $(PLUGIN_DIR)/src/; \
		install -m 644 bin/coast_lib.py $(PLUGIN_DIR)/bin/coast_lib.py; \
		install -m 755 bin/coast-settings $(PLUGIN_DIR)/bin/coast-settings; \
		install -m 755 hooks/rebuild-coast hooks/cleanup hooks/watch hooks/load-plugin $(PLUGIN_DIR)/hooks/; \
		install -m 755 install.sh $(PLUGIN_DIR)/install.sh; \
	fi
	omarchy plugin validate $(PLUGIN_DIR)
	omarchy-shell shell rescanPlugins
	sleep 0.3
	-omarchy plugin enable $(PLUGIN_ID)
	omarchy bar put $(PLUGIN_ID) --section right
	$(PLUGIN_DIR)/bin/coast-settings install
	$(MAKE) install-hook

install-ui: install

install-hook:
	omarchy hook install post-update hooks/rebuild-coast

uninstall:
	-$(PLUGIN_DIR)/bin/coast-settings uninstall-hypr
	-omarchy plugin disable $(PLUGIN_ID)
	-rm -f $(HOME)/.config/omarchy/hooks/post-update.d/rebuild-coast
	@echo "Compositor plugin unloaded. Remove the bar widget with: omarchy plugin remove $(PLUGIN_ID)"
