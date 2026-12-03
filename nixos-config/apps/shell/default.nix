{ pkgs ? import <nixpkgs> {}
, ui ? pkgs.callPackage ../../ui {}      # homy-ui: the .riv files
, hmi ? pkgs.callPackage ../hmi {}       # homy-hmi: Rive's native renderer
}:

# Homy shell — drives homy-hmi (homy-neo-hmi, the whole screen) and connects it to Qtile and
# the theme service. Plain Python, no Qt. See main.py.
pkgs.stdenv.mkDerivation {
  pname   = "homy-shell";
  version = "0.10.0";

  src = ./.;

  installPhase = ''
    install -Dm644 main.py $out/lib/homy-shell/main.py
    install -Dm644 home.py $out/lib/homy-shell/home.py
    install -Dm644 lights.py $out/lib/homy-shell/lights.py
    install -Dm644 scenes.py $out/lib/homy-shell/scenes.py
    install -Dm644 music.py $out/lib/homy-shell/music.py
    install -Dm644 power.py $out/lib/homy-shell/power.py
    # shared with the PyQt apps: Home Assistant client, AirPlay remote (both stdlib only)
    install -Dm644 ${../home/ha_client.py} $out/lib/homy-shell/ha_client.py
    install -Dm644 ${../common/airplay.py} $out/lib/homy-shell/airplay.py
    # the Lights app's client: all states at once, LightSender (smooth fades, pacing per light)
    install -Dm644 ${../lights/ha_client.py} $out/lib/homy-shell/light_client.py
    mkdir -p $out/bin
    cat > $out/bin/homy-shell <<EOF
    #!/bin/sh
    export HOMY_UI_DIR="${ui}/share/homy/ui"
    export HOMY_HMI="${hmi}/bin/homy-hmi"
    export HOMY_XSET="${pkgs.xset}/bin/xset"     # the power popup's sleep: display off
    exec ${pkgs.python3}/bin/python3 $out/lib/homy-shell/main.py "\$@"
    EOF
    chmod +x $out/bin/homy-shell
  '';
}
