Output assets/demo.gif

Require fzf
Require python3

Set Shell "bash"
Set FontSize 15
Set Width 1200
Set Height 680
Set Padding 16
Set Theme "Catppuccin Mocha"
Set TypingSpeed 80ms

Hide
Type "./scripts/run-demo.sh"
Enter
Sleep 1.2s
Show

# Remote dual-pane browsing with cached local preview
Sleep 1.2s
Screenshot assets/screenshots/remote-browse.png

# Toggle dotfiles on both active and preview panes (Alt-.)
Alt+.
Sleep 1.0s

# Peek at highlighted file on demand (Ctrl-P)
Down
Sleep 300ms
Down
Sleep 300ms
Down
Sleep 300ms
Down
Sleep 300ms
Ctrl+p
Sleep 1.2s
Screenshot assets/screenshots/peek-file.png
Type " "
Sleep 600ms

# Mark multiple items for transfer (Tab on adipiscing.toml + consectetur.log)
Down
Sleep 200ms
Down
Sleep 200ms
Down
Sleep 200ms
Down
Sleep 200ms
Down
Sleep 250ms
Tab
Sleep 350ms
Down
Sleep 250ms
Tab
Sleep 900ms
Screenshot assets/screenshots/multi-select.png

# Open transfer confirmation prompt showing count + total size (Ctrl-T)
Ctrl+t
Sleep 1.2s
Screenshot assets/screenshots/confirm-transfer.png

# Cancel confirmation and switch to local side (Ctrl-O)
Type "n"
Enter
Sleep 900ms
Ctrl+o
Sleep 1.1s
Screenshot assets/screenshots/local-browse.png

# Close overlay
Escape
Sleep 500ms
