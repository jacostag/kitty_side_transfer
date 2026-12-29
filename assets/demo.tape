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
Sleep 1.1s

# Mark multiple items for transfer (Tab)
Down
Sleep 400ms
Tab
Sleep 400ms
Down
Sleep 400ms
Tab
Sleep 900ms
Screenshot assets/screenshots/multi-select.png

# Open transfer confirmation prompt (Ctrl-T)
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
