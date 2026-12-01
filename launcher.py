"""The program the .exe runs. It loads your real app from the app_code folder,
so updating the app means replacing that folder - no new .exe needed."""
import json
import os
import runpy
import sys
import time

# PyInstaller only bundles what it can see here, so import everything app_code needs:
import kivy
import kivy.app
import kivy.clock
import kivy.lang
import kivy.uix.boxlayout
import kivy.uix.button
import kivy.uix.label

import updater

BASE = updater.base_dir()
CODE = os.path.join(BASE, "app_code")


def log(msg):
    try:
        os.makedirs(os.path.join(BASE, "update"), exist_ok=True)
        with open(os.path.join(BASE, "update", "launcher.log"), "a", encoding="utf-8") as f:
            f.write("%s  %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), msg))
    except OSError:
        pass


def load_repo():
    try:
        with open(os.path.join(BASE, "update_config.json"), encoding="utf-8") as f:
            repo = json.load(f).get("repo", "")
        return repo if "/" in repo and "YOUR_" not in repo else None
    except (OSError, ValueError):
        return None


def main():
    applied = updater.apply_staged(BASE)  # a downloaded update becomes active here
    if applied:
        log("installed update %s" % applied)
    repo = load_repo()
    if repo:
        updater.start_background_check(repo, BASE, log=log)
    sys.path.insert(0, CODE)
    os.chdir(CODE)
    updater.run_with_rollback(
        BASE, applied,
        lambda: runpy.run_path(os.path.join(CODE, "main.py"), run_name="__main__"), log=log)


if __name__ == "__main__":
    main()
