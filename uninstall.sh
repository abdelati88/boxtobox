#!/bin/bash
# Stops the factory on this Mac. Your recordings and videos stay in this folder.
NAME=com.boxtobox.factory
launchctl bootout "gui/$(id -u)/$NAME" 2>/dev/null
rm -f "$HOME/Library/LaunchAgents/$NAME.plist"
echo "المصنع وقف. تسجيلاتك وفيديوهاتك لسه في الفولدر."
