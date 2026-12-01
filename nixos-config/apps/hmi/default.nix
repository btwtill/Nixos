{ pkgs ? import <nixpkgs> {}
, rive ? pkgs.callPackage ./rive-runtime.nix {}
}:

# homy-hmi — Rive's native renderer in a window, driven over stdin/stdout (see
# hmi.cpp). Two GPU backends (backend.hpp): OpenGL ES through EGL, loaded at
# runtime (glad) from the system's Mesa, and Vulkan through the Vulkan loader
# (dlopen'ed by rive_vk_bootstrap by name; linked here too, so it is a real
# dependency and Nix keeps its path in the binary; drivers from /run/opengl-driver).
# libX11 + libXext (MIT-SHM) hand offscreen frames to the window (x11_copy.cpp).
# stb_image decodes PNG/JPEG (images in the .riv, `image` commands).
# Scripting (Luau + WGSL shaders) comes with the runtime (rive-runtime.nix); the
# defines below must match the ones it was built with.
pkgs.clangStdenv.mkDerivation {
  pname   = "homy-hmi";
  version = "0.5.0";

  src = ./.;

  buildInputs = [ pkgs.glfw pkgs.xorg.libX11 pkgs.xorg.libXext pkgs.vulkan-loader ];

  # keep symbols while the native path is new: backtraces with function names
  dontStrip = true;

  # C++17 like rive-runtime: with C++20, header-inline statics such as
  # ComponentBase::name()'s empty string become read-only constants, and the
  # library (C++17, initialising them at runtime) crashes writing to them.
  # The defines must match the ones rive-runtime was built with.
  buildPhase = ''
    runHook preBuild
    $CXX -std=c++17 -O2 -g -fno-rtti -fno-exceptions \
      -DRIVE_DESKTOP_GL -DWITH_RIVE_TEXT -DWITH_RIVE_LAYOUT -DYOGA_EXPORT= -DNDEBUG -DRELEASE \
      -DRIVE_VULKAN -DVK_NO_PROTOTYPES -DVMA_STATIC_VULKAN_FUNCTIONS=0 -DVMA_DYNAMIC_VULKAN_FUNCTIONS=1 \
      -DWITH_VULKAN_ATOMICS \
      -DWITH_RIVE_SCRIPTING -DWITH_RIVE_SCRIPTING_LUAU -DWITH_RIVE_TOOLS \
      -DRIVE_CANVAS -DRIVE_ORE -DORE_BACKEND_VK -DORE_BACKEND_GL -include rive_luau.hpp \
      -I${rive}/include -I${rive}/share/rive_vk_bootstrap/src -I${pkgs.stb}/include/stb \
      hmi.cpp backend_gl.cpp backend_vulkan.cpp x11_copy.cpp \
      ${rive}/share/rive_vk_bootstrap/src/*.cpp \
      -o homy-hmi \
      -L${rive}/lib -Wl,--start-group -lrive_pls_renderer -lrive -lrive_yoga -lrive_harfbuzz -lrive_sheenbidi -lluau_vm -Wl,--end-group \
      -lglfw -lX11 -lXext -ldl -lpthread \
      -Wl,--no-as-needed -lvulkan -Wl,--as-needed
    runHook postBuild
  '';

  installPhase = ''
    runHook preInstall
    install -Dm755 homy-hmi $out/bin/homy-hmi
    runHook postInstall
  '';
}
