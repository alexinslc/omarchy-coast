ifeq ($(CXX),g++)
    EXTRA_FLAGS = --no-gnu-unique
else
    EXTRA_FLAGS =
endif

CXX ?= g++
CXXFLAGS ?= -O2
CXXFLAGS += -shared -fPIC -std=c++26 -DWLR_USE_UNSTABLE -Wno-c++11-narrowing
INCLUDES = $(shell pkg-config --cflags pixman-1 libdrm hyprland libinput libudev wayland-server xkbcommon)

SRC = src/plugin.cpp src/physics.cpp src/policy.cpp
TARGET = coast.so

TEST_CXXFLAGS = -O2 -std=c++26 -I src
TEST_SRC = tests/physics_test.cpp src/physics.cpp src/policy.cpp
TEST_BIN = tests/physics_test

PLUGIN_ID = io.github.alexinslc.coast
PLUGIN_DIR = $(HOME)/.config/omarchy/plugins/$(PLUGIN_ID)

.PHONY: all test clean install-ui

all: $(TARGET)

$(TARGET): $(SRC) src/physics.hpp src/policy.hpp src/types.hpp
	$(CXX) $(CXXFLAGS) $(LDFLAGS) $(EXTRA_FLAGS) $(INCLUDES) $(SRC) -o $@

$(TEST_BIN): $(TEST_SRC) src/physics.hpp src/policy.hpp src/types.hpp
	$(CXX) $(TEST_CXXFLAGS) $(TEST_SRC) -o $@

test: $(TEST_BIN)
	./$(TEST_BIN)

clean:
	rm -f $(TARGET) $(TEST_BIN)

install-ui:
	mkdir -p $(PLUGIN_DIR)/bin
	cp plugin/manifest.json plugin/BarWidget.qml plugin/Panel.qml plugin/Model.js $(PLUGIN_DIR)/
	install -m 755 plugin/bin/coast-settings $(PLUGIN_DIR)/bin/coast-settings
	omarchy plugin validate $(PLUGIN_DIR)
	omarchy-shell shell rescanPlugins
	omarchy plugin enable $(PLUGIN_ID)
	omarchy bar put $(PLUGIN_ID) --section right
