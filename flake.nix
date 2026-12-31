{
  description = "Kitty kitten overlay for browsing and transferring files over kitten ssh with fzf";

  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";
  };

  outputs = { self, nixpkgs }:
    let
      supportedSystems = [
        "x86_64-linux"
        "aarch64-linux"
        "x86_64-darwin"
        "aarch64-darwin"
      ];
      forAllSystems = nixpkgs.lib.genAttrs supportedSystems;
      version = nixpkgs.lib.trim (builtins.readFile ./VERSION);
    in
    {
      packages = forAllSystems (system:
        let
          pkgs = import nixpkgs { inherit system; };
        in
        {
          kitty-side-transfer = pkgs.stdenvNoCC.mkDerivation {
            pname = "kitty-side-transfer";
            inherit version;
            src = self;
            dontBuild = true;

            installPhase = ''
              runHook preInstall
              install -d "$out/share/kitty-side-transfer" "$out/bin" \
                "$out/share/doc/kitty-side-transfer" "$out/share/licenses/kitty-side-transfer"
              install -m 0644 side_transfer.py side_transfer_core.py side_transfer_ui.py \
                "$out/share/kitty-side-transfer/"
              install -m 0755 scripts/kitty-side-transfer-setup "$out/bin/"
              install -m 0644 README.md "$out/share/doc/kitty-side-transfer/"
              install -m 0644 LICENSE "$out/share/licenses/kitty-side-transfer/"
              runHook postInstall
            '';

            meta = with pkgs.lib; {
              description = "Kitty kitten overlay for browsing and transferring files over kitten ssh with fzf";
              homepage = "https://github.com/jacostag/kitty_side_transfer";
              license = licenses.gpl3Plus;
              platforms = supportedSystems;
              mainProgram = "kitty-side-transfer-setup";
            };
          };

          default = self.packages.${system}.kitty-side-transfer;
        });

      apps = forAllSystems (system: {
        default = {
          type = "app";
          program = "${self.packages.${system}.kitty-side-transfer}/bin/kitty-side-transfer-setup";
        };
      });

      devShells = forAllSystems (system:
        let
          pkgs = import nixpkgs { inherit system; };
        in
        {
          default = pkgs.mkShell {
            packages = with pkgs; [
              python3
              fzf
              shellcheck
              actionlint
            ];
          };
        });
    };
}
