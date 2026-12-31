class KittySideTransfer < Formula
  desc "Kitty kitten overlay for browsing and transferring files over kitten ssh with fzf"
  homepage "https://github.com/jacostag/kitty_side_transfer"
  url "https://github.com/jacostag/kitty_side_transfer/releases/download/v0.2.1/kitty-side-transfer-0.2.1.tar.gz"
  sha256 "REPLACE_ON_RELEASE"
  license "GPL-3.0-or-later"

  depends_on "fzf"

  def install
    (share/"kitty-side-transfer").install "side_transfer.py",
                                          "side_transfer_core.py",
                                          "side_transfer_ui.py"
    bin.install "kitty-side-transfer-setup"
    doc.install "README.md", "LICENSE"
  end

  def caveats
    <<~EOS
      Link the kitten into your kitty config:
        kitty-side-transfer-setup

      Then add to ~/.config/kitty/kitty.conf:
        map kitty_mod+y kitten side_transfer/side_transfer.py

      Note: on macOS, local working directory detection falls back to ~ because
      /proc/<pid>/cwd is Linux-only.
    EOS
  end

  test do
    assert_match "Usage: kitty-side-transfer-setup", shell_output("#{bin}/kitty-side-transfer-setup --help")
  end
end
